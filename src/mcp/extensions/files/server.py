"""The file transfer extension (`io.modelcontextprotocol/files`).

Provisional: the extension is a draft, so this API may change in a 2.x minor release.

A tool takes a file by annotating a parameter with `FileInput`, and reads it with `Files.read`. The client
sends a small file in the call. For a larger one, the server first answers with a target, the client uploads
the bytes to it over HTTP, and the SDK runs the tool when the client calls again:

    store = LocalFileStore("/var/lib/notes")
    files = Files(store)
    mcp = MCPServer("Notes", extensions=[files])
    mcp.custom_route("/mcp/files/{key}", methods=["GET", "PUT"])(store.handle)

    @mcp.tool()
    async def save(file: Annotated[FileInput, FileInputDescriptor(accept=["application/pdf"])]) -> str:
        content = await files.read(file)
        ...
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import secrets
import time
from collections.abc import AsyncGenerator, Awaitable, Callable, Collection, Mapping, Sequence
from contextlib import aclosing
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal, Protocol, TypeGuard, cast

import anyio.to_thread
import httpx2
from mcp_types import (
    INVALID_PARAMS,
    MISSING_REQUIRED_CLIENT_CAPABILITY,
    CallToolRequestParams,
    CallToolResult,
    ClientCapabilities,
    InputRequiredResult,
    InputResponses,
    ListToolsResult,
    MissingRequiredClientCapabilityErrorData,
    PaginatedRequestParams,
    Result,
    TextContent,
    Tool,
)
from mcp_types.version import MODERN_PROTOCOL_VERSIONS
from pydantic import ValidationError

from mcp.extensions.files._local_file_store import LocalFileStore
from mcp.extensions.files.types import (
    EXTENSION_ID,
    DownloadTarget,
    FileArgument,
    FileDigest,
    FileInput,
    FileInputDescriptor,
    FormField,
    InvalidTargetError,
    UploadForm,
    UploadTarget,
    essence,
    find_file_arguments,
    has_file_input,
    is_loopback,
    parse_target,
)
from mcp.server._method_middleware import MethodHandler, MethodMiddleware
from mcp.server.context import ServerRequestContext
from mcp.server.extension import Extension, ExtensionMiddleware
from mcp.shared.exceptions import MCPError

__all__ = [
    "DownloadTarget",
    "FileDigest",
    "FileInput",
    "FileInputDescriptor",
    "FileStore",
    "Files",
    "FormField",
    "LocalFileStore",
    "UploadForm",
    "UploadTarget",
]

logger = logging.getLogger(__name__)

_Context = ServerRequestContext[Any, Any]
_MAX_FILES = 1000


class FileStore(Protocol):
    """Where uploaded files wait between the transfer and the retry. All of a server's instances must share it.

    The store chooses a key for each upload. `Files` keeps the key in the `requestState`, so it reaches no client
    in the clear.
    """

    async def create_upload(
        self, file: FileInput, *, expires_at: datetime, keep_until: datetime
    ) -> tuple[str, UploadTarget]:
        """Return a new key, and the target that the client sends the file to. Its `file_id` is `file.id`.

        The target must refuse a transfer that starts after `expires_at`. It should accept one write of exactly
        `file.size` bytes. Keep the file until `keep_until`, and then delete it.
        """
        ...

    async def size(self, key: str) -> int | None:
        """Return how many bytes the storage holds for `key`, or `None` if the upload is not complete."""
        ...

    def stream(self, key: str) -> AsyncGenerator[bytes]:
        """Read an uploaded file. If its target still accepts writes, read from a copy that they cannot change."""
        ...

    async def claim(self, token: str, *, keep_until: datetime) -> bool:
        """Record `token` atomically. Return `False` if it was already recorded. Forget it after `keep_until`."""
        ...

    async def is_claimed(self, token: str) -> bool:
        """Return whether `claim` has recorded `token`."""
        ...


Check = Callable[[ServerRequestContext[Any, Any], CallToolRequestParams], Awaitable[str | None]]
"""`async (ctx, params) -> reason`: a reason to refuse a call that has files, or `None` to accept it.

The tool's other arguments have not been validated at that point.
"""


@dataclass(frozen=True)
class _Record:
    """What `Files` keeps in the `requestState` of a call that has files."""

    uploads: dict[str, str] = field(default_factory=dict[str, str])
    """The store's key for each uploaded file, by `FileInput.id`."""
    expires_at: float | None = None
    """When the store can delete the uploads. No state of the call is valid after that."""
    confirmed: bool = False
    token: str = field(default_factory=lambda: secrets.token_urlsafe(16))
    """Identifies this state, so that it can be accepted once."""
    tool_state: str | None = None
    """The `requestState` that the tool or an earlier round created."""
    input_responses: dict[str, Any] | None = None
    """Responses that arrived with the first call. The retry does not repeat them."""

    def dump(self) -> str:
        return json.dumps({EXTENSION_ID: vars(self)}, separators=(",", ":"))

    @classmethod
    def load(cls, state: str | None) -> _Record | None:
        """Parse a state, or return `None` if `Files` did not create it."""
        try:
            return cls(**json.loads(state or "null")[EXTENSION_ID])
        except (ValueError, TypeError, KeyError):
            return None


@dataclass
class _Call:
    """The tool call that is running."""

    ctx: _Context
    store: FileStore | None
    inline: Mapping[str, bytes] = field(default_factory=dict[str, bytes])
    uploads: Mapping[str, str] = field(default_factory=dict[str, str])
    downloads: list[DownloadTarget] = field(default_factory=list[DownloadTarget])


_running_call: ContextVar[_Call | None] = ContextVar("mcp_files_running_call", default=None)


class _Refused(Exception):
    """The call fails with `isError: true`, and the tool does not run."""


class Files(Extension):
    """Lets tools receive files from the client, and return files for it to download.

    The tool runs once the bytes of every file are there and match what the client declared. A retry runs the
    tool at most once, unless the tool's annotations say that it is idempotent or read-only. The extension finds the
    files with the input schema that `tools/list` returns for the tool.

    An upload has to start in the first half of the lifetime of `requestState`, and the call has to end within all
    of it. That is 10 minutes by default. For large files, pass `MCPServer` a longer `ttl` in
    `request_state_security=RequestStateSecurity(keys=[...], ttl=...)`.

    Provisional: may change in a 2.x minor release.
    """

    identifier = EXTENSION_ID

    def __init__(
        self,
        store: FileStore | None = None,
        *,
        max_inline_bytes: int = 1024 * 1024,
        check: Check | None = None,
        download_tools: Collection[str] = (),
    ) -> None:
        """Create the extension.

        Args:
            store: Receives uploads. Without one, clients can only send files in the call.
            max_inline_bytes: The most file bytes that a client may send in one call, before base64. `0` refuses
                files in the call. Over HTTP, stay below 3 MiB, because the transport refuses requests over 4 MiB
                by default, and the client then gets an error instead of uploading.
            check: Refuses a call before the client uploads, for example because of a quota.
            download_tools: The names of tools whose result is useless without a download. A client that cannot
                download gets error `-32021` instead of running them.
        """
        if max_inline_bytes < 0:
            raise ValueError("max_inline_bytes cannot be negative")
        if isinstance(download_tools, str):
            raise TypeError("download_tools takes a list of names")
        self._handler = _FileHandler(store, max_inline_bytes, check, frozenset(download_tools))

    def settings(self) -> dict[str, Any]:
        settings: dict[str, Any] = {}
        if self._handler.store is not None:
            settings["upload"] = {}
        if self._handler.max_inline_bytes:
            settings["maxInlineBytes"] = self._handler.max_inline_bytes
        return settings

    def middleware_layers(self) -> Sequence[ExtensionMiddleware]:
        return [self._handler]

    async def read(self, file: FileInput) -> bytes:
        """Return the bytes of a file argument of the running tool.

        Raises:
            RuntimeError: No tool is running, or `file` is not one of its arguments.
        """
        return b"".join([chunk async for chunk in self.stream(file)])

    async def stream(self, file: FileInput) -> AsyncGenerator[bytes]:
        """Yield the bytes of a file argument of the running tool, without loading all of them.

        If you stop early, close the generator, for example with `contextlib.aclosing`.

        Raises:
            RuntimeError: No tool is running, or `file` is not one of its arguments.
        """
        call = _require_call()
        if file.id in call.inline:
            yield call.inline[file.id]
        elif call.store is not None and file.id in call.uploads:
            async with aclosing(call.store.stream(call.uploads[file.id])) as chunks:
                async for chunk in chunks:
                    yield chunk
        else:
            raise RuntimeError(
                f"The file {file.id!r} is not an argument of this tool call, or tools/list does not mark it as a file"
            )

    @property
    def can_download(self) -> bool:
        """Whether the client that called the running tool accepts downloads."""
        return _declares(_require_call().ctx, "download")

    def add_download(self, target: DownloadTarget) -> None:
        """Add a file to the result of the running tool. It must be ready to fetch.

        The model does not see the target, so describe the file in the tool's own result too.

        Raises:
            MCPError: With code `-32021`, if the client does not accept downloads. Check `can_download` first.
        """
        call = _require_call()
        _require(call.ctx, "download")
        _check_target(call.ctx, target)
        call.downloads.append(target)


@dataclass(frozen=True)
class _FileHandler(MethodMiddleware):
    """Checks the files of each tool call before the tool runs."""

    store: FileStore | None
    max_inline_bytes: int
    check: Check | None
    download_tools: frozenset[str]

    async def on_list_tools(
        self,
        ctx: _Context,
        params: PaginatedRequestParams,
        call_next: MethodHandler[PaginatedRequestParams, ListToolsResult],
    ) -> ListToolsResult:
        """Hide tools that take files from a client that could not call them."""
        result = await call_next(ctx, params)
        others = [tool for tool in result.tools if not has_file_input(tool.input_schema)]
        if len(others) < len(result.tools):
            # The list depends on the client's capabilities, which are not part of a shared cache's key.
            result.cache_scope = "private"
            if _settings(ctx) is None:
                result.tools = others
        return result

    async def on_call_tool(
        self, ctx: _Context, params: CallToolRequestParams, call_next: MethodHandler[CallToolRequestParams, Result]
    ) -> Result:
        if params.name in self.download_tools:
            _require(ctx, "download")
        arguments = params.arguments or {}
        # Most calls have nothing that can be a file, so they need no lookup.
        tool = await ctx.get_tool(params.name) if any(map(_can_have_file, arguments.values())) else None
        if tool is not None and has_file_input(tool.input_schema):
            try:
                # A few megabytes of arguments can have a million objects, which would block the event loop.
                params.arguments, files = await anyio.to_thread.run_sync(_find_files, tool.input_schema, arguments)
                if files:
                    return await self._call_with_files(ctx, params, call_next, files, _is_repeatable(tool))
            except _Refused as exc:
                return CallToolResult(content=[TextContent(text=str(exc))], is_error=True)
        return await _run(_Call(ctx, self.store), params, call_next)

    async def _call_with_files(
        self,
        ctx: _Context,
        params: CallToolRequestParams,
        call_next: MethodHandler[CallToolRequestParams, Result],
        arguments: Sequence[FileArgument],
        is_repeatable: bool,
    ) -> Result:
        # Only a protected state can be trusted to be one that this class created.
        record = _Record.load(params.request_state) if ctx.request_state_ttl is not None else None
        single_use = None if is_repeatable else self.store
        if record is not None and record.expires_at is not None:
            consumed = single_use is not None and await single_use.is_claimed(record.token)
            if consumed or time.time() >= record.expires_at:
                raise _invalid_state()

        files = _parse(arguments)
        inline = self._read_inline(files)
        pending = [item for item in files if item.file.id not in inline]
        if record is None:
            if self.check is not None and (reason := await self.check(ctx, params)) is not None:
                raise _Refused(reason)
            if pending:
                return await self._request_uploads(ctx, params, pending)
            record = _Record(tool_state=params.request_state)
        elif not record.confirmed:
            for item in pending:
                await self._confirm(item, record.uploads[item.file.id])
            if record.input_responses is not None:
                params.input_responses = _parse_responses(record.input_responses)
        if single_use is not None and record.expires_at is not None:
            claimed = await single_use.claim(record.token, keep_until=_utc(record.expires_at))
            # The store can forget an earlier claim once the state has expired.
            if not claimed or time.time() >= record.expires_at:
                raise _invalid_state()

        params.request_state = record.tool_state
        result = await _run(_Call(ctx, self.store, inline, record.uploads), params, call_next)
        if isinstance(result, InputRequiredResult) and ctx.request_state_ttl is not None:
            # The next retry has the same files, which are confirmed already.
            following = _Record(record.uploads, record.expires_at, confirmed=True, tool_state=result.request_state)
            result.request_state = following.dump()
        return result

    def _read_inline(self, files: Sequence[_File]) -> dict[str, bytes]:
        """Decode and check the files that the client sent in the call, and the empty ones."""
        total = sum(item.file.size for item in files if item.is_inline)
        if total > self.max_inline_bytes:
            raise _Refused(f"This server accepts at most {self.max_inline_bytes} bytes of files in a call.")
        inline: dict[str, bytes] = {}
        for item in files:
            if item.is_inline:
                inline[item.file.id] = content = item.decode()
                item.check_digest(hashlib.sha256(content).digest())
                item.check_content(content)
        return inline

    async def _request_uploads(
        self, ctx: _Context, params: CallToolRequestParams, pending: Sequence[_File]
    ) -> InputRequiredResult:
        if self.store is None or ctx.protocol_version not in MODERN_PROTOCOL_VERSIONS:
            raise _Refused("The server cannot ask for an upload here, so each file has to be in the call.")
        _require(ctx, "upload")
        ttl = ctx.request_state_ttl
        if ttl is None:
            raise RuntimeError("Uploads need a RequestStateBoundary in Server.middleware, as MCPServer has by default")
        now = time.time()
        uploads: dict[str, str] = {}
        targets: list[dict[str, Any]] = []
        for item in pending:
            # Half of the state's lifetime is left for the transfer itself and the retry.
            key, target = await self.store.create_upload(
                item.file, expires_at=_utc(now + ttl / 2), keep_until=_utc(now + ttl)
            )
            _check_target(ctx, target)
            if target.file_id != item.file.id:
                raise InvalidTargetError("the target's file_id is not the ID of the file")
            uploads[item.file.id] = key
            targets.append(target.wire())
        responses = params.model_dump(by_alias=True, mode="json", exclude_none=True).get("inputResponses")
        record = _Record(uploads, now + ttl, tool_state=params.request_state, input_responses=responses)
        return InputRequiredResult(request_state=record.dump(), _meta={EXTENSION_ID: {"uploads": targets}})

    async def _confirm(self, item: _File, key: str) -> None:
        """Check an uploaded file against what the client declared."""
        assert self.store is not None
        sha256 = hashlib.sha256()
        head = b""
        try:
            size = await self.store.size(key)
            if size == item.file.size:
                async with aclosing(self.store.stream(key)) as chunks:
                    async for chunk in chunks:
                        sha256.update(chunk)
                        head += chunk[: _HEAD_BYTES - len(head)]
        except Exception:
            logger.exception("Could not read an uploaded file")
            raise _Refused(f"{item.label} could not be read after the upload.") from None
        if size is None:
            raise _Refused(f"{item.label} has not arrived.")
        if size != item.file.size:
            raise _Refused(f"{item.label} has {size} bytes instead of {item.file.size}.")
        item.check_digest(sha256.digest())
        item.check_content(head)


@dataclass(frozen=True)
class _File:
    """A valid file argument."""

    file: FileInput
    descriptor: FileInputDescriptor
    is_inline: bool

    @property
    def label(self) -> str:
        return f"The file {self.file.name or self.file.id!r}"

    def decode(self) -> bytes:
        try:
            content = base64.b64decode(self.file.data or "", validate=True)
        except ValueError:
            raise _Refused(f"{self.label} is not valid base64.") from None
        if len(content) != self.file.size:
            raise _Refused(f"{self.label} has {len(content)} bytes instead of {self.file.size}.")
        return content

    def check_digest(self, sha256: bytes) -> None:
        if self.file.digest is not None and self.file.digest != FileDigest.from_hash(sha256):
            raise _Refused(f"{self.label} does not match its digest.")

    def check_content(self, content: bytes) -> None:
        """If the tool restricts types, check that the bytes start as the declared type and extension say."""
        extension = os.path.splitext(self.file.name or "")[1].lower()
        for declared in (essence(self.file.mime_type), extension) if self.descriptor.accept else ():
            if not content.startswith(_SIGNATURES.get(declared, b"")):
                raise _Refused(f"{self.label} has content that does not match its type.")

    def find_problem(self) -> str | None:
        """Return why the tool does not accept the file, as far as the descriptor shows."""
        file, descriptor = self.file, self.descriptor
        if descriptor.max_size is not None and file.size > descriptor.max_size:
            return f"{self.label} is larger than {descriptor.max_size} bytes."
        if not descriptor.accepts(file.name, file.mime_type):
            return f"{self.label} is not of an accepted type: {', '.join(descriptor.accept)}."
        if descriptor.require_digest and file.digest is None:
            return f"{self.label} needs a digest."
        return None


def _parse(arguments: Sequence[FileArgument]) -> list[_File]:
    """Validate what the client says about each file."""
    files: dict[str, _File] = {}
    for argument in arguments:
        try:
            file = FileInput.model_validate(argument.value, by_name=False)
        except ValidationError as exc:
            names = sorted({str(error["loc"][0]) for error in exc.errors(include_url=False, include_input=False)})
            raise _Refused(f"A file argument is not valid. Check {', '.join(names)}.") from None
        if "data" in argument.value and file.data is None:
            raise _Refused("A file argument is not valid. Check data.")
        if file.id in files:
            raise _Refused(f"Two files have the ID {file.id!r}.")
        is_inline = file.data is not None or file.size == 0
        options = [_File(file, descriptor, is_inline) for descriptor in argument.descriptors]
        problems = [item.find_problem() for item in options]
        if all(problems):
            raise _Refused(" ".join(cast(list[str], problems)))
        files[file.id] = options[problems.index(None)]
    return [*files.values()]


def _parse_responses(responses: dict[str, Any]) -> InputResponses | None:
    wire = {"name": "", "inputResponses": responses}
    return CallToolRequestParams.model_validate(wire, by_name=False).input_responses


_HEAD_BYTES = 8
_SIGNATURES: dict[str, tuple[bytes, ...]] = {
    **dict.fromkeys(("application/pdf", ".pdf"), (b"%PDF-",)),
    **dict.fromkeys(("application/zip", ".zip"), (b"PK\x03\x04", b"PK\x05\x06")),
    **dict.fromkeys(("application/gzip", ".gz"), (b"\x1f\x8b",)),
    **dict.fromkeys(("image/gif", ".gif"), (b"GIF87a", b"GIF89a")),
    **dict.fromkeys(("image/jpeg", ".jpg", ".jpeg"), (b"\xff\xd8\xff",)),
    **dict.fromkeys(("image/png", ".png"), (b"\x89PNG\r\n\x1a\n",)),
}


async def _run(
    call: _Call, params: CallToolRequestParams, call_next: MethodHandler[CallToolRequestParams, Result]
) -> Result:
    reset = _running_call.set(call)
    try:
        result = await call_next(call.ctx, params)
    finally:
        _running_call.reset(reset)
    if call.downloads and isinstance(result, CallToolResult) and not result.is_error:
        downloads = [target.wire() for target in call.downloads]
        result.meta = {**(result.meta or {}), EXTENSION_ID: {"downloads": downloads}}
    return result


def _require_call() -> _Call:
    call = _running_call.get()
    if call is None:
        raise RuntimeError("Files can be used only while a tool runs, on a server that has this extension")
    return call


def _can_have_file(value: Any) -> bool:
    return isinstance(value, dict | list) or _is_json(value)


def _is_json(value: Any) -> TypeGuard[str]:
    return isinstance(value, str) and value.lstrip().startswith(("{", "["))


def _find_files(schema: Mapping[str, Any], arguments: Mapping[str, Any]) -> tuple[dict[str, Any], list[FileArgument]]:
    """Return the arguments of a tool, and the files in them.

    An argument can have its files in a string of JSON. It is decoded here, because `MCPServer` would do that after
    the checks.
    """
    decoded = dict(arguments)
    found: list[FileArgument] = []
    for name, value in arguments.items():
        content = _from_json(value) if _is_json(value) else value
        if files := find_file_arguments(schema, {name: content}, limit=_MAX_FILES + 1):
            decoded[name] = content
            found += files
        if len(found) > _MAX_FILES:
            raise _Refused(f"This server accepts at most {_MAX_FILES} files in a call.")
    return decoded, found


def _from_json(value: str) -> Any:
    try:
        return json.loads(value)
    except (ValueError, RecursionError):
        return None


def _is_repeatable(tool: Tool) -> bool:
    annotations = tool.annotations
    return annotations is not None and bool(annotations.idempotent_hint or annotations.read_only_hint)


def _settings(ctx: _Context) -> Mapping[str, Any] | None:
    """Return what the client declared for this extension on this request."""
    capabilities = ctx.session.client_capabilities
    if capabilities is None or ctx.protocol_version not in MODERN_PROTOCOL_VERSIONS:
        return None
    settings = (capabilities.extensions or {}).get(EXTENSION_ID)
    # A revision is a breaking change, and this implements the initial one.
    return None if settings is None or settings.get("revision") is not None else settings


def _declares(ctx: _Context, direction: Literal["upload", "download"]) -> bool:
    return (_settings(ctx) or {}).get(direction) is not None


def _require(ctx: _Context, direction: Literal["upload", "download"]) -> None:
    if not _declares(ctx, direction):
        capabilities = ClientCapabilities(extensions={EXTENSION_ID: {direction: {}}})
        data = MissingRequiredClientCapabilityErrorData(required_capabilities=capabilities)
        raise MCPError(
            code=MISSING_REQUIRED_CLIENT_CAPABILITY,
            message=f"This call needs a client that declares {direction!r} for {EXTENSION_ID}",
            data=data.model_dump(by_alias=True, mode="json", exclude_none=True),
        )


def _check_target(ctx: _Context, target: UploadTarget | DownloadTarget) -> None:
    """Raise if clients would reject this target, so that the mistake shows on the server."""
    if isinstance(target, UploadTarget):
        parse_target(UploadTarget, target.wire())
    else:
        parse_target(DownloadTarget, target.wire())
    if (
        target.url is not None
        and not target.url.lower().startswith("https:")
        and not is_loopback(httpx2.URL(target.url))
    ):
        raise InvalidTargetError("the URL is not https")
    if ctx.request is None and (target.path is not None or target.credentials == "include"):
        raise RuntimeError(
            "Without HTTP, a target needs a url and credentials='omit'. Pass base_url to LocalFileStore."
        )


def _invalid_state() -> MCPError:
    return MCPError(
        code=INVALID_PARAMS, message="Invalid or expired requestState", data={"reason": "invalid_request_state"}
    )


def _utc(timestamp: float) -> datetime:
    return datetime.fromtimestamp(timestamp, UTC)
