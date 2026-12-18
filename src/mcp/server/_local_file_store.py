"""A `FileStore` in a directory, which serves its own targets."""

import base64
import hashlib
import hmac
import io
import json
import math
import os
import re
import secrets
import time
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import anyio
import anyio.to_thread
from starlette.requests import ClientDisconnect, Request
from starlette.responses import FileResponse, Response

from mcp.shared.files import DEFAULT_MIME_TYPE, DownloadTarget, FileDigest, FileInput, UploadTarget

_TICKET_HEADER = "MCP-File-Ticket"
_KEY_RE = re.compile(r"\d{1,12}-[A-Za-z0-9_-]{22}")
_FILE_NAME_RE = re.compile(rf"(?:{_KEY_RE.pattern}(?:\.[0-9a-f]{{16}}\.partial)?|\d{{1,12}}-[0-9a-f]{{64}}\.claimed)")
"""Every file that the store creates. The number is the time after which it can be deleted."""
_CHUNK_SIZE = 64 * 1024


class LocalFileStore:
    """Keeps files in a directory, and serves the targets for them from the MCP server itself.

    It suits a server that runs on one machine. Add its route below the MCP endpoint:

        store = LocalFileStore("/var/lib/drive")
        mcp.custom_route("/mcp/files/{key}", methods=["GET", "PUT"])(store.handle)

    Each target is accepted only with a ticket, which is in its headers, so no secret is in a URL or an access log.

    Provisional: may change in a 2.x minor release.
    """

    def __init__(
        self,
        directory: str | os.PathLike[str],
        *,
        secret: bytes | None = None,
        path: str = "/files",
        base_url: str | None = None,
    ) -> None:
        """Create the store.

        Args:
            directory: Where to keep the files. The store creates it if it is missing.
            secret: Signs tickets. The default is random, so pass one to use the directory from several processes.
            path: The route's path below the MCP endpoint, without the key.
            base_url: The public `https` URL of the route, without the key, for a server that clients reach over
                stdio or that has its route somewhere else. It replaces `path`.
        """
        self._directory = Path(directory)
        self._secret = secret or secrets.token_bytes(32)
        self._path = path.rstrip("/")
        self._base_url = base_url.rstrip("/") if base_url is not None else None

    async def create_upload(
        self, file: FileInput, *, expires_at: datetime, keep_until: datetime
    ) -> tuple[str, UploadTarget]:
        """See `FileStore.create_upload`."""
        await anyio.to_thread.run_sync(self._prepare_directory)
        key = _new_key(keep_until)
        ticket = {"do": "PUT", "key": key, "size": file.size, "until": expires_at.timestamp()}
        return key, UploadTarget(file_id=file.id, expires_at=expires_at, **self._address(key, ticket))

    async def size(self, key: str) -> int | None:
        """See `FileStore.size`."""
        try:
            return (await anyio.Path(self._file(key)).stat()).st_size
        except FileNotFoundError:
            return None

    async def stream(self, key: str) -> AsyncIterator[bytes]:
        """See `FileStore.stream`."""
        # A plain `with` closes the file also if the task is cancelled.
        with await anyio.to_thread.run_sync(open, self._file(key), "rb") as opened:
            file = anyio.wrap_file(opened)
            while chunk := await file.read(_CHUNK_SIZE):
                yield chunk

    async def claim(self, token: str, *, keep_until: datetime) -> bool:
        """See `FileStore.claim`."""
        path = self._directory / f"{_expiry(keep_until)}-{_claim_name(token)}"

        def create() -> bool:
            try:
                path.touch(mode=0o600, exist_ok=False)
            except FileExistsError:
                return False
            return True

        return await anyio.to_thread.run_sync(create)

    async def is_claimed(self, token: str) -> bool:
        """See `FileStore.is_claimed`."""
        return await anyio.to_thread.run_sync(lambda: any(self._directory.glob(f"*-{_claim_name(token)}")))

    async def publish(
        self,
        content: bytes | os.PathLike[str],
        *,
        name: str | None = None,
        mime_type: str = DEFAULT_MIME_TYPE,
        lifetime: timedelta = timedelta(minutes=10),
    ) -> DownloadTarget:
        """Copy `content` into the store, and return a target for `Files.add_download`.

        Args:
            content: The bytes, or the path of a file to copy.
            name: What to call the file. Defaults to the name of the file at the path.
            mime_type: The file's media type.
            lifetime: How long clients can start to download it.
        """
        until = datetime.now(UTC) + lifetime
        key = _new_key(until)

        def copy() -> tuple[int, bytes]:
            self._prepare_directory()
            sha256 = hashlib.sha256()
            with open(self._file(key), "xb", opener=_open_private) as target:
                with io.BytesIO(content) if isinstance(content, bytes) else open(content, "rb") as source:
                    while chunk := source.read(_CHUNK_SIZE):
                        target.write(chunk)
                        sha256.update(chunk)
                return target.tell(), sha256.digest()

        size, sha256 = await anyio.to_thread.run_sync(copy)
        if name is None and not isinstance(content, bytes):
            name = Path(content).name
        ticket = {"do": "GET", "key": key, "type": mime_type, "until": until.timestamp()}
        return DownloadTarget(
            name=name,
            mime_type=mime_type,
            size=size,
            digest=FileDigest.from_hash(sha256),
            expires_at=until,
            **self._address(key, ticket),
        )

    async def handle(self, request: Request) -> Response:
        """Receive an upload (`PUT`) or serve a download (`GET`). The route needs a `key` path parameter."""
        ticket = self._verify(request)
        if ticket is None:
            return Response(status_code=403)
        path = self._file(ticket["key"])
        if ticket["do"] == "PUT":
            return Response(status_code=await _receive(request, path, ticket["size"]))
        if not await anyio.Path(path).exists():
            return Response(status_code=404)
        headers = {
            "Cache-Control": "no-store",
            "Content-Disposition": "attachment",
            "X-Content-Type-Options": "nosniff",
        }
        return FileResponse(path, media_type=ticket["type"], headers=headers)

    def _address(self, key: str, ticket: dict[str, Any]) -> dict[str, Any]:
        payload = base64.urlsafe_b64encode(json.dumps(ticket).encode()).decode()
        address = {"path": f"{self._path}/{key}"} if self._base_url is None else {"url": f"{self._base_url}/{key}"}
        return {**address, "headers": {_TICKET_HEADER: f"{payload}.{self._sign(payload)}"}}

    def _sign(self, payload: str) -> str:
        return hmac.new(self._secret, payload.encode(), hashlib.sha256).hexdigest()

    def _verify(self, request: Request) -> dict[str, Any] | None:
        payload, _, signature = request.headers.get(_TICKET_HEADER, "").partition(".")
        if not hmac.compare_digest(self._sign(payload).encode(), signature.encode()):
            return None
        ticket = json.loads(base64.urlsafe_b64decode(payload))
        matches = (ticket["do"], ticket["key"]) == (request.method, request.path_params["key"])
        return ticket if matches and time.time() < ticket["until"] else None

    def _file(self, key: str) -> Path:
        if not _KEY_RE.fullmatch(key):
            raise ValueError("Not a key of this store")
        return self._directory / key

    def _prepare_directory(self) -> None:
        """Create the directory, and delete what has expired."""
        self._directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        now = time.time()
        for path in self._directory.iterdir():
            if _FILE_NAME_RE.fullmatch(path.name) and _expires(path) < now:
                path.unlink(missing_ok=True)


def _open_private(path: str, flags: int) -> int:
    """An `opener` that keeps other users of the machine out."""
    return os.open(path, flags, 0o600)


def _new_key(keep_until: datetime) -> str:
    return f"{_expiry(keep_until)}-{secrets.token_urlsafe(16)}"


def _expiry(keep_until: datetime) -> int:
    """Return what a file's name starts with: the time, in whole seconds, after which it can be deleted."""
    return math.ceil(keep_until.timestamp())


def _expires(path: Path) -> int:
    return int(path.name.partition("-")[0])


def _claim_name(token: str) -> str:
    return f"{hashlib.sha256(token.encode()).hexdigest()}.claimed"


async def _receive(request: Request, path: Path, size: int) -> int:
    """Write the body to `path`, which must not exist, and return the HTTP status."""
    if request.headers.get("content-length") != str(size):
        return 400
    partial = path.with_name(f"{path.name}.{secrets.token_hex(8)}.partial")
    file = await anyio.open_file(partial, "xb", opener=_open_private)
    try:
        received = 0
        async for chunk in request.stream():
            received += len(chunk)
            if received > size:
                return 400
            await file.write(chunk)
        await file.aclose()
        if received != size:
            return 400
        if time.time() >= _expires(path):
            return 403
        # A hard link fails if the file exists, so the target accepts one write, and only complete files get a key.
        await anyio.to_thread.run_sync(os.link, partial, path)
        return 201
    except FileExistsError:
        return 409
    except ClientDisconnect:
        return 400
    finally:
        with anyio.CancelScope(shield=True):
            await file.aclose()
            await anyio.Path(partial).unlink()
