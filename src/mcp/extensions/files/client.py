"""Client-side file transfer extension (`io.modelcontextprotocol/files`).

Provisional: the extension is a draft, so this API may change in a 2.x minor release.

Attach a file, and pass what `attach` returns as the tool's argument. `call_tool` sends a small file in the call.
It uploads a larger one to the target that the server chooses, and then calls the tool again:

    async with Client("https://notes.example.com/mcp", extensions=[FilesClientExtension()]) as client:
        files = client.extension(FilesClientExtension)
        report = await files.attach("report.pdf")
        await client.call_tool("save", {"file": report})

        result = await client.call_tool("export", {"folder": "2026"})
        for target in files.downloads(result):
            path = await files.save(target, "downloads")
"""

from __future__ import annotations

import base64
import hashlib
import io
import logging
import os
import re
import secrets
from collections import OrderedDict
from collections.abc import AsyncGenerator, Awaitable, Callable, Collection, Iterator, Mapping, Sequence
from contextlib import aclosing
from dataclasses import dataclass, field, replace
from io import BufferedWriter
from pathlib import Path
from typing import Any, cast
from weakref import WeakKeyDictionary, WeakValueDictionary

import anyio
import anyio.to_thread
import httpx2
from mcp_types import HEADER_MISMATCH, CallToolResult, TextContent
from mcp_types.version import MODERN_PROTOCOL_VERSIONS
from pydantic import BaseModel

from mcp.client._middleware import ClientMiddleware
from mcp.client.client import Client
from mcp.client.extension import ClientExtension
from mcp.client.session import ClientSession
from mcp.extensions.files._transfer import CHUNK_SIZE, TransferClient, origin
from mcp.extensions.files.types import (
    EXTENSION_ID,
    DownloadTarget,
    FileDigest,
    FileInput,
    FileTransferError,
    InvalidTargetError,
    UploadTarget,
    base_name,
    guess_mime_type,
    has_file_input,
    parse_target,
)
from mcp.shared._middleware import MCPMessage, SendNext
from mcp.shared.exceptions import MCPError

__all__ = [
    "AttachedFile",
    "DownloadTarget",
    "FileTransferError",
    "FilesClient",
    "FilesClientExtension",
    "InvalidTargetError",
    "has_file_input",
]

logger = logging.getLogger(__name__)

_WINDOWS_DEVICE_RE = re.compile(r"CON|PRN|AUX|NUL|(?:COM|LPT)[0-9¹²³]", re.IGNORECASE)
_MAX_CONCURRENT_UPLOADS = 4
_MAX_OPEN_CALLS = 1000
_MAX_INLINE_BYTES = 4 * 1024 * 1024
"""More than this is uploaded where the server allows it, because files in a call are held in memory."""


class AttachedFile(dict[str, Any]):
    """A file, as the `FileInput` object that a tool's schema asks for.

    Create it with `FilesClient.attach` and pass it as an argument. The client finds the bytes through this
    object, so keep it until the call ends.
    """

    def __init__(self, file: FileInput, source: Path | bytes) -> None:
        super().__init__(file.model_dump(by_alias=True, mode="json", exclude_none=True))
        self.file = file
        self.source = source

    async def chunks(self) -> AsyncGenerator[bytes]:
        """Read the bytes.

        Raises:
            FileTransferError: The file cannot be read, or its size has changed.
        """
        remaining = self.file.size
        try:
            # A plain `with` closes the file also if the task is cancelled.
            with await anyio.to_thread.run_sync(_open, self.source) as opened:
                file = anyio.wrap_file(opened)
                while chunk := await file.read(CHUNK_SIZE):
                    remaining -= len(chunk)
                    if remaining < 0:
                        break
                    yield chunk
        except OSError as exc:
            raise FileTransferError(f"the file cannot be read ({type(exc).__name__})") from None
        if remaining:
            raise FileTransferError("the file changed after it was attached")


_OpenCall = tuple[str | None, frozenset[str]]
"""What a retry has in common with the round before it: the `requestState`, and the IDs of the files to upload.

The server chooses the state, so it can give the same one to several calls. It does not choose the IDs, which differ
unless the calls share an attached file.
"""


@dataclass(frozen=True)
class _Connection:
    """What `FilesClientExtension` keeps for one connected client."""

    transfers: TransferClient
    attached: WeakValueDictionary[str, AttachedFile] = field(default_factory=WeakValueDictionary[str, AttachedFile])
    uploaded: OrderedDict[_OpenCall, int] = field(default_factory=OrderedDict[_OpenCall, int])
    """The open calls that have uploaded their files. The number is above 1 if calls at the same time are alike."""

    def remember(self, call: _OpenCall) -> None:
        self.uploaded[call] = self.uploaded.pop(call, 0) + 1
        if len(self.uploaded) > _MAX_OPEN_CALLS:
            self.uploaded.popitem(last=False)

    def forget(self, call: _OpenCall) -> None:
        # The call is gone already if too many others are open.
        count = self.uploaded.pop(call, 0)
        if count > 1:
            self.uploaded[call] = count - 1


class _Failed(Exception):
    """Ends the call. `call_tool` returns the message as an error result, so that a model can read it."""


class FilesClientExtension(ClientExtension):
    """Sends files to tools, and fetches the files that tools return.

    If a file cannot be uploaded, the tool does not run, and `call_tool` returns a result with `is_error` that says
    so. If the server answers with an error after an upload, or not in time, the result says that the tool may have
    run. The tool may also have run if `call_tool` raises after an upload, for example because the connection is lost.

    A transfer has no time limit. To set one, use `call_tool` and `FilesClient.save` inside `anyio.fail_after()`.

    This adds middleware, so the client's cache is off by default. Here it is safe to turn on, with
    `Client(..., cache=CacheConfig())`.

    Provisional: may change in a 2.x minor release.
    """

    identifier = EXTENSION_ID

    def __init__(
        self,
        *,
        server_url: str | None = None,
        authorization: Callable[[str], Awaitable[str | None]] | None = None,
        allowed_origins: Collection[str] = (),
        only_allowed_origins: bool = False,
        transport: httpx2.AsyncBaseTransport | None = None,
    ) -> None:
        """Create the extension.

        Args:
            server_url: The URL of the MCP server, for targets on the server itself. The default is the URL given to
                `Client`. Pass it if you give `Client` a transport, or a URL that redirects. Then use this object for
                that server only.
            authorization: Receives the URL of the MCP server, and returns the value of the `Authorization` header that
                you send on requests to it, for targets on that server that ask for it. Without this, the client
                refuses those targets.
            allowed_origins: Origins, such as `"https://storage.internal"`, that may have a private address. An
                `http` origin works for targets on the MCP server, and otherwise only on this machine.
            only_allowed_origins: Refuse every other origin, so that a server cannot send your files elsewhere.
                Targets with a `path`, which are below the URL of the MCP server, are still accepted.
            transport: Sends the transfers, for example through a proxy. It must refuse private addresses itself, after
                it resolves a name, and it must not add credentials. By default the client checks the addresses,
                connects directly and ignores the proxy environment variables.
        """
        self._transfers = TransferClient(
            server_url=server_url,
            authorization=authorization,
            allowed_origins=frozenset(map(_parse_origin, allowed_origins)),
            only_allowed_origins=only_allowed_origins,
            transport=transport,
        )
        self._connections: WeakKeyDictionary[ClientSession, _Connection] = WeakKeyDictionary()

    def settings(self) -> dict[str, Any]:
        return {"upload": {}, "download": {}}

    def middleware_layers(self) -> Sequence[ClientMiddleware]:
        return [self._transfer]

    def bind(self, client: Client) -> FilesClient:
        """Return the file API for `client`."""
        transfers = self._transfers
        if transfers.server_url is None and isinstance(client.server, str):
            transfers = replace(transfers, server_url=client.server)
        connection = self._connections[client.session] = _Connection(transfers)
        return FilesClient(client.session, connection)

    async def _transfer(
        self, message: MCPMessage[ClientSession], call_next: SendNext
    ) -> BaseModel | dict[str, Any] | None:
        if message.method != "tools/call":
            return await call_next(message)
        # Without `bind` nothing can be attached, so an upload request fails.
        connection = self._connections.get(message.context) or _Connection(self._transfers)
        try:
            message, pending = await _prepare(message, connection.attached)
            call: _OpenCall = message.params.get("requestState"), frozenset(pending)
            uploaded = call in connection.uploaded
            try:
                result = await call_next(message)
            except MCPError as exc:
                # After `HEADER_MISMATCH`, the tool has not run and `Client` sends the call again.
                if not uploaded or exc.code == HEADER_MISMATCH:
                    raise
                raise _Failed(
                    f"The files were uploaded, but the call ended with an error: {exc.message}. "
                    "The tool may have run, so check before you call it again."
                ) from exc
            if uploaded:
                connection.forget(call)
            if result.get("resultType") != "input_required":
                return result
            return await _continue(connection, result, pending, uploaded)
        except _Failed as exc:
            return CallToolResult(content=[TextContent(text=str(exc))], is_error=True)


class FilesClient:
    """The file API of one connected client. Get it from `client.extension(FilesClientExtension)`.

    Provisional: may change in a 2.x minor release.
    """

    def __init__(self, session: ClientSession, connection: _Connection) -> None:
        self._session = session
        self._connection = connection

    async def attach(
        self, source: bytes | str | os.PathLike[str], *, name: str | None = None, mime_type: str | None = None
    ) -> AttachedFile:
        """Prepare a file to be the argument of a tool. Nothing is sent until you call the tool.

        Let the user choose or approve each file, and the server that receives it.

        Args:
            source: The bytes, or the path of a file. The file must not change until the call ends.
            name: What to call the file. The default is the last part of the path.
            mime_type: The file's media type. The default is a guess from the name.

        Raises:
            OSError: The file cannot be read.
            ValueError: The server did not advertise file transfer, or uses a protocol version before `2026-07-28`.
                If `Client.mode` is a protocol version, the client only knows what `Client.prior_discover` says.
        """
        if _server_settings(self._session) is None:
            raise ValueError(
                f"The extension {EXTENSION_ID!r} was not negotiated (protocol version {self._session.protocol_version})"
            )
        if not isinstance(source, bytes):
            source = Path(source)
            name = name or source.name
        file = await anyio.to_thread.run_sync(_describe, source, name, mime_type)
        attached = self._connection.attached[file.id] = AttachedFile(file, source)
        return attached

    def downloads(self, result: CallToolResult) -> list[DownloadTarget]:
        """Return the files that a tool offers for download. A target stops working at its `expires_at`.

        Everything in a target comes from the server, so check `name` and `size` before you save it. Don't show
        `result.meta` to a model, because the targets in it can be secrets. A target that breaks one of the
        extension's rules is left out, and logged.
        """
        entries = _files_meta({"_meta": result.meta}).get("downloads")
        targets: list[DownloadTarget] = []
        if isinstance(entries, list) and _server_settings(self._session) is not None:
            for entry in cast(list[Any], entries):
                try:
                    targets.append(parse_target(DownloadTarget, entry))
                except InvalidTargetError as exc:
                    # %r keeps the server's text on one line.
                    logger.warning("Ignored a download that the server offered: %r", str(exc))
        return targets

    async def save(self, target: DownloadTarget, directory: str | os.PathLike[str]) -> Path:
        """Fetch a file into a directory that exists, and return its path.

        The file's name is a safe form of `target.name`, such as `report.pdf`, or `report (1).pdf` if that exists.
        Its content is untrusted. Use a directory from which nothing runs or loads configuration.

        Raises:
            FileTransferError: The file could not be fetched, or it does not have the declared size and digest.
                Nothing is left in the directory.
            OSError: The file cannot be written.
        """
        async with self._connection.transfers.download(target) as chunks:
            path, opened = await anyio.to_thread.run_sync(_create, Path(directory), _safe_name(target.name))
            file = anyio.wrap_file(opened)
            sha256 = hashlib.sha256()
            try:
                async for chunk in chunks:
                    sha256.update(chunk)
                    await file.write(chunk)
                await file.aclose()
                if target.digest is not None and target.digest != FileDigest.from_hash(sha256.digest()):
                    raise FileTransferError("the file does not match its digest")
            except BaseException:
                with anyio.CancelScope(shield=True):
                    await anyio.to_thread.run_sync(_discard, opened, path)
                raise
        return path


async def _prepare(
    message: MCPMessage[ClientSession], known: Mapping[str, AttachedFile]
) -> tuple[MCPMessage[ClientSession], dict[str, AttachedFile]]:
    """Put the attached files that fit into the arguments. Return the others by ID, to be uploaded."""
    arguments = message.params.get("arguments")
    found = list(_find_attached(arguments, known))
    if not found:
        return message, {}
    if len({attached.file.id for attached in found}) < len(found):
        raise _Failed("The call was not sent: a file is used twice. Attach it once for each argument.")
    settings = _server_settings(message.context) or {}
    can_upload = settings.get("upload") is not None
    limit = settings.get("maxInlineBytes")
    budget = limit if isinstance(limit, int | float) else 0
    if can_upload:
        budget = min(budget, _MAX_INLINE_BYTES)
    inline: dict[str, str] = {}
    pending: dict[str, AttachedFile] = {}
    for attached in sorted(found, key=lambda attached: attached.file.size):
        file = attached.file
        if 0 < file.size <= budget:
            budget -= file.size
            try:
                content = b"".join([chunk async for chunk in attached.chunks()])
            except FileTransferError as exc:
                raise _Failed(f"The call was not sent: {exc}.") from exc
            inline[file.id] = base64.b64encode(content).decode()
        elif file.size and not can_upload:
            raise _Failed("The call was not sent: the server does not accept files of this size.")
        elif file.size:
            pending[file.id] = attached
    return replace(message, params={**message.params, "arguments": _with_data(arguments, inline)}), pending


def _find_attached(value: Any, known: Mapping[str, AttachedFile]) -> Iterator[AttachedFile]:
    if isinstance(value, Mapping):
        members = cast(Mapping[str, Any], value)
        identifier = members.get("id")
        attached = known.get(identifier) if isinstance(identifier, str) else None
        if attached is not None:
            yield attached
            return
        value = list(members.values())
    if isinstance(value, list):
        for item in cast(list[Any], value):
            yield from _find_attached(item, known)


async def _continue(
    connection: _Connection, result: dict[str, Any], pending: Mapping[str, AttachedFile], uploaded: bool
) -> dict[str, Any]:
    """Upload the files if `result` asks for them. The SDK sends the retry when this returns."""
    state = result.get("requestState")
    uploads = _files_meta(result).get("uploads")
    if uploads is None:
        if uploaded and not isinstance(state, str):
            raise _Failed("The call was stopped because the server lost its state. The tool may have run.")
        if uploaded:
            connection.remember((state, frozenset(pending)))
        return result
    if uploaded:
        raise _Failed("The call was stopped because the server asked for the files twice. The tool may have run.")
    if result.get("inputRequests") is not None or not isinstance(state, str) or not isinstance(uploads, list):
        raise _Failed("The tool did not run: the server's request for the files is not valid.")
    try:
        targets = [parse_target(UploadTarget, target) for target in cast(list[Any], uploads)]
        if sorted(target.file_id for target in targets) != sorted(pending):
            raise InvalidTargetError("the targets are not for the files of this call")
        await _upload_all(connection.transfers, targets, pending)
    except FileTransferError as exc:
        raise _Failed(f"The tool did not run because an upload failed: {exc}.") from exc
    connection.remember((state, frozenset(pending)))
    # Nothing else needs the targets, and they are secrets.
    meta = {key: value for key, value in result["_meta"].items() if key != EXTENSION_ID}
    return {**result, "_meta": meta}


async def _upload_all(
    transfers: TransferClient, targets: Sequence[UploadTarget], pending: Mapping[str, AttachedFile]
) -> None:
    """Upload every file. The first failure stops the others.

    Raises:
        FileTransferError: A target is not allowed, or a file was not uploaded.
        Exception: Whatever `authorization` raised.
    """
    for target in targets:
        transfers.resolve(target)
    failures: list[Exception] = []
    limiter = anyio.CapacityLimiter(_MAX_CONCURRENT_UPLOADS)

    async def run(target: UploadTarget) -> None:
        attached = pending[target.file_id]
        async with limiter, aclosing(attached.chunks()) as chunks:
            try:
                await transfers.upload(target, attached.file, chunks)
            except Exception as exc:
                failures.append(exc)
                tg.cancel_scope.cancel()

    async with anyio.create_task_group() as tg:
        for target in targets:
            tg.start_soon(run, target)
    if failures:
        raise failures[0]


def _server_settings(session: ClientSession) -> Mapping[str, Any] | None:
    """Return what the server declared for this extension, or `None` if this client cannot use it."""
    capabilities = session.server_capabilities
    if capabilities is None or session.protocol_version not in MODERN_PROTOCOL_VERSIONS:
        return None
    settings = (capabilities.extensions or {}).get(EXTENSION_ID)
    return None if settings is None or settings.get("revision") is not None else settings


def _parse_origin(value: str) -> str:
    url = httpx2.URL(value)
    if url.scheme not in ("http", "https") or not url.host:
        raise ValueError(f"{value!r} is not an origin such as 'https://files.example.com'")
    return origin(url)


def _files_meta(result: Mapping[str, Any]) -> Mapping[str, Any]:
    """Return this extension's entry in a result's `_meta`."""
    meta = result.get("_meta")
    entry = cast(Mapping[str, Any], meta).get(EXTENSION_ID) if isinstance(meta, Mapping) else None
    return cast(Mapping[str, Any], entry) if isinstance(entry, Mapping) else {}


def _with_data(value: Any, inline: Mapping[str, str]) -> Any:
    """Return a copy of `value` in which each file in `inline` has its `data`."""
    if isinstance(value, Mapping):
        members = cast(Mapping[str, Any], value)
        if (data := inline.get(str(members.get("id")))) is not None:
            return {**members, "data": data}
        return {key: _with_data(item, inline) for key, item in members.items()}
    if isinstance(value, list):
        return [_with_data(item, inline) for item in cast(list[Any], value)]
    return value


def _open(source: bytes | Path) -> io.BytesIO | io.BufferedReader:
    return io.BytesIO(source) if isinstance(source, bytes) else open(source, "rb")


def _describe(source: bytes | Path, name: str | None, mime_type: str | None) -> FileInput:
    with _open(source) as file:
        sha256 = hashlib.file_digest(file, "sha256").digest()
        size = file.seek(0, io.SEEK_END)
    return FileInput(
        id=secrets.token_urlsafe(16),
        name=name,
        mime_type=mime_type or guess_mime_type(name),
        size=size,
        digest=FileDigest.from_hash(sha256),
    )


def _safe_name(name: str | None) -> str:
    """Return a name that any file system accepts and that is not hidden."""
    cleaned = "".join(char if char.isprintable() and char not in '<>:"|?*' else "_" for char in base_name(name))
    stem, extension = os.path.splitext(cleaned.strip(". "))
    if len(extension) > 20:
        stem, extension = stem + extension, ""
    # 255 bytes is a common limit. This leaves room for the extension and a number.
    stem = stem.encode()[:150].decode("utf-8", "ignore").rstrip(". ") or "file"
    if _WINDOWS_DEVICE_RE.fullmatch(stem.partition(".")[0]):
        stem = f"_{stem}"
    return stem + extension


def _create(directory: Path, name: str) -> tuple[Path, BufferedWriter]:
    """Create a file that does not exist yet. It gets no execute permission."""
    stem, extension = os.path.splitext(name)
    number = 0
    while True:
        path = directory / (f"{stem} ({number}){extension}" if number else name)
        try:
            return path, open(path, "xb")
        except FileExistsError:
            number += 1


def _discard(file: BufferedWriter, path: Path) -> None:
    try:
        file.close()
    finally:
        path.unlink()
