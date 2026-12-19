"""Tests for `mcp.extensions.files.server.LocalFileStore`.

The directory is temporary, and every request goes to the ASGI app in this process.
"""

import hashlib
import stat
import sys
from collections.abc import AsyncGenerator
from contextlib import AsyncExitStack, aclosing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import anyio
import httpx2
import pytest
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.routing import Route
from starlette.types import Message

import mcp.extensions.files._local_file_store as store_module
from mcp import Client
from mcp.extensions.files.client import FilesClientExtension
from mcp.extensions.files.server import DownloadTarget, FileDigest, FileInput, Files, LocalFileStore, UploadTarget
from mcp.server import MCPServer
from tests.interaction.transports._bridge import StreamingASGITransport

pytestmark = pytest.mark.anyio

CONTENT = b"made up for this test"
FILE = FileInput(id="file-1", mime_type="text/plain", size=len(CONTENT))


def soon(minutes: int = 5) -> datetime:
    return datetime.now(UTC) + timedelta(minutes=minutes)


def serve(store: LocalFileStore) -> httpx2.AsyncClient:
    """A client whose requests can only reach `store`."""
    app = Starlette(routes=[Route("/files/{key}", store.handle, methods=["GET", "PUT", "POST"])])
    return httpx2.AsyncClient(transport=httpx2.ASGITransport(app), base_url="https://drive.test")


async def send(store: LocalFileStore, target: UploadTarget, content: bytes = CONTENT) -> int:
    async with serve(store) as http:
        return (await http.put(str(target.path), content=content, headers=target.headers)).status_code


async def read(store: LocalFileStore, key: str) -> bytes:
    return b"".join([chunk async for chunk in store.stream(key)])


async def test_a_target_accepts_the_file_once(tmp_path: Path) -> None:
    """Spec-recommended (Staging): a target accepts one write, so a later one cannot replace the file."""
    store = LocalFileStore(tmp_path / "new")
    key, target = await store.create_upload(FILE, expires_at=soon(), keep_until=soon())
    assert (target.file_id, target.path, target.credentials) == ("file-1", f"/files/{key}", "omit")
    assert await store.size(key) is None
    assert await send(store, target) == 201
    assert await send(store, target, CONTENT.upper()) == 409
    assert await store.size(key) == len(CONTENT)
    assert await read(store, key) == CONTENT


@pytest.mark.parametrize("content", [b"", CONTENT[:-1], CONTENT + b"!"])
async def test_a_target_refuses_a_file_of_another_size(tmp_path: Path, content: bytes) -> None:
    """Spec-recommended (Staging): the storage enforces the declared size."""
    store = LocalFileStore(tmp_path)
    key, target = await store.create_upload(FILE, expires_at=soon(), keep_until=soon())
    assert await send(store, target, content) == 400
    assert await store.size(key) is None
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("sent", [CONTENT[:-1], CONTENT + b"!"])
async def test_the_size_is_checked_on_the_bytes_and_not_only_in_the_header(tmp_path: Path, sent: bytes) -> None:
    """SDK-defined. A client can send another number of bytes than its `Content-Length` if a proxy allows it."""
    store = LocalFileStore(tmp_path)
    key, target = await store.create_upload(FILE, expires_at=soon(), keep_until=soon())

    async def body() -> AsyncGenerator[bytes]:
        yield sent

    headers = {**(target.headers or {}), "Content-Length": str(len(CONTENT))}
    async with serve(store) as http:
        response = await http.put(f"/files/{key}", content=body(), headers=headers)
    assert response.status_code == 400
    assert list(tmp_path.iterdir()) == []


async def test_the_rest_of_a_file_that_is_too_large_is_not_read(tmp_path: Path) -> None:
    """Spec-recommended (Staging): the storage enforces the declared size, so a client cannot fill the disk."""
    store = LocalFileStore(tmp_path)
    key, target = await store.create_upload(FILE, expires_at=soon(), keep_until=soon())

    async def body() -> AsyncGenerator[bytes]:
        yield CONTENT + b"!"
        raise NotImplementedError

    headers = {**(target.headers or {}), "Content-Length": str(len(CONTENT))}
    async with serve(store) as http:
        response = await http.put(f"/files/{key}", content=body(), headers=headers)
    assert response.status_code == 400


async def test_other_users_of_the_machine_cannot_read_a_file(tmp_path: Path) -> None:
    """SDK-defined. Windows has no such modes: there the files inherit the permissions of the directory above."""
    directory = tmp_path / "new"
    store = LocalFileStore(directory)
    _, target = await store.create_upload(FILE, expires_at=soon(), keep_until=soon())
    await send(store, target)
    modes = [stat.S_IMODE(path.stat().st_mode) for path in (directory, *directory.iterdir())]
    assert modes == ([0o777, 0o666] if sys.platform == "win32" else [0o700, 0o600])


async def test_a_ticket_is_for_one_file_and_one_method(tmp_path: Path) -> None:
    """SDK-defined: a target's authorization works for that target only."""
    store = LocalFileStore(tmp_path)
    key, target = await store.create_upload(FILE, expires_at=soon(), keep_until=soon())
    other, _ = await store.create_upload(FILE, expires_at=soon(), keep_until=soon())
    assert target.headers is not None
    ticket = target.headers["MCP-File-Ticket"]
    async with serve(store) as http:
        responses = [
            await http.put(f"/files/{other}", content=CONTENT, headers=target.headers),
            await http.post(f"/files/{key}", content=CONTENT, headers=target.headers),
            await http.get(f"/files/{key}", headers=target.headers),
            await http.put(f"/files/{key}", content=CONTENT),
            await http.put(f"/files/{key}", content=CONTENT, headers=[(b"MCP-File-Ticket", b"\xe9")]),
            await http.put(f"/files/{key}", content=CONTENT, headers={"MCP-File-Ticket": "e30=." + ticket[-64:]}),
        ]
    assert {response.status_code for response in responses} == {403}
    assert list(tmp_path.iterdir()) == []


async def test_a_target_stops_working_when_it_expires(tmp_path: Path) -> None:
    """Spec-mandated (Upload Request): no target outlives its `requestState`."""
    store = LocalFileStore(tmp_path)
    _, target = await store.create_upload(FILE, expires_at=soon(-1), keep_until=soon())
    assert await send(store, target) == 403


async def test_an_upload_that_ends_too_late_is_dropped(tmp_path: Path) -> None:
    """SDK-defined: the target was valid when the upload started, but nothing can use the file any more."""
    store = LocalFileStore(tmp_path)
    key, target = await store.create_upload(FILE, expires_at=soon(), keep_until=soon(-1))
    assert await send(store, target) == 403
    assert await store.size(key) is None


async def test_an_upload_that_is_too_slow_is_dropped(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """SDK-defined: a client that stops sending cannot keep a file on the disk for longer than its target allows."""
    store = LocalFileStore(tmp_path)
    key, target = await store.create_upload(FILE, expires_at=soon(10), keep_until=soon())
    almost_over = int(key.partition("-")[0]) - 0.01
    monkeypatch.setattr(store_module, "time", SimpleNamespace(time=lambda: almost_over))

    async def body() -> AsyncGenerator[bytes]:
        yield CONTENT[:5]
        await anyio.sleep_forever()

    headers = {**(target.headers or {}), "Content-Length": str(len(CONTENT))}
    with anyio.fail_after(5):
        async with serve(store) as http, aclosing(body()) as content:
            response = await http.put(f"/files/{key}", content=content, headers=headers)
    assert response.status_code == 403
    assert list(tmp_path.iterdir()) == []


async def test_a_target_takes_one_upload_at_a_time(tmp_path: Path) -> None:
    """SDK-defined: one target cannot fill the disk with many copies of its file."""
    store = LocalFileStore(tmp_path)
    key, target = await store.create_upload(FILE, expires_at=soon(), keep_until=soon())
    started, refused = anyio.Event(), anyio.Event()

    async def body() -> AsyncGenerator[bytes]:
        yield CONTENT[:5]
        started.set()
        await refused.wait()
        yield CONTENT[5:]

    async def send_slowly() -> None:
        headers = {**(target.headers or {}), "Content-Length": str(len(CONTENT))}
        assert (await http.put(f"/files/{key}", content=body(), headers=headers)).status_code == 201

    with anyio.fail_after(5):
        async with serve(store) as http, anyio.create_task_group() as tg:
            tg.start_soon(send_slowly)
            await started.wait()
            assert await send(store, target) == 409
            refused.set()
    assert await read(store, key) == CONTENT


async def test_servers_that_share_a_directory_and_a_secret_share_files(tmp_path: Path) -> None:
    """Spec-mandated (Uploads): any instance that can reach the storage can process the retry."""
    first, second = (LocalFileStore(tmp_path, secret=b"shared secret") for _ in range(2))
    key, target = await first.create_upload(FILE, expires_at=soon(), keep_until=soon())
    assert await send(second, target) == 201
    assert await read(first, key) == CONTENT
    assert await first.claim("token", keep_until=soon())
    assert await second.is_claimed("token")
    assert not await second.claim("token", keep_until=soon())
    assert not await second.is_claimed("other")


async def test_old_files_are_deleted(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Spec-recommended (Staging): bytes that nothing can use any more are deleted. Other files stay."""
    store = LocalFileStore(tmp_path)
    key, target = await store.create_upload(FILE, expires_at=soon(), keep_until=soon())
    await send(store, target)
    await store.claim("token", keep_until=soon())
    (tmp_path / "2024-report.txt").write_text("Not from the store", encoding="utf-8")
    monkeypatch.setattr(store_module, "time", SimpleNamespace(time=lambda: soon(10).timestamp()))
    await store.create_upload(FILE, expires_at=soon(), keep_until=soon())
    assert [path.name for path in tmp_path.iterdir()] == ["2024-report.txt"]
    assert await store.size(key) is None


async def test_old_files_are_looked_for_once_a_minute(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """SDK-defined: a call with many files does not read the whole directory for each of them."""
    now = [datetime.now(UTC).timestamp()]
    monkeypatch.setattr(store_module, "time", SimpleNamespace(time=lambda: now[0]))
    store = LocalFileStore(tmp_path)
    await store.create_upload(FILE, expires_at=soon(), keep_until=soon())
    await store.claim("token", keep_until=soon(-1))
    left: list[int] = []
    for seconds in (59, 2):
        now[0] += seconds
        await store.create_upload(FILE, expires_at=soon(), keep_until=soon())
        left.append(len(list(tmp_path.iterdir())))
    assert left == [1, 0]


async def fetch(store: LocalFileStore, target: DownloadTarget) -> httpx2.Response:
    async with serve(store) as http:
        return await http.get(str(target.path), headers=target.headers)


async def test_published_bytes_can_be_downloaded(tmp_path: Path) -> None:
    """SDK-defined: a browser that gets the file saves it, and does not guess another type."""
    store = LocalFileStore(tmp_path)
    target = await store.publish(CONTENT, name="note.txt")
    assert (target.name, target.mime_type, target.size) == ("note.txt", "text/plain", len(CONTENT))
    assert target.digest == FileDigest.from_hash(hashlib.sha256(CONTENT).digest())
    response = await fetch(store, target)
    assert (response.status_code, response.content) == (200, CONTENT)
    headers = ["cache-control", "content-disposition", "content-type", "x-content-type-options"]
    assert [response.headers[name] for name in headers] == [
        "no-store",
        "attachment",
        "text/plain; charset=utf-8",
        "nosniff",
    ]


async def test_a_published_path_is_copied(tmp_path: Path) -> None:
    """SDK-defined: the copy has the source's name, and stays the same if the source changes."""
    source = tmp_path / "made up.bin"
    source.write_bytes(CONTENT)
    store = LocalFileStore(tmp_path / "store")
    target = await store.publish(str(source))
    source.write_bytes(b"changed")
    assert (target.name, target.mime_type, target.size) == ("made up.bin", "application/octet-stream", len(CONTENT))
    assert (await fetch(store, target)).content == CONTENT


async def test_a_path_that_cannot_be_read_leaves_nothing(tmp_path: Path) -> None:
    """SDK-defined."""
    store = LocalFileStore(tmp_path)
    with pytest.raises(FileNotFoundError):
        await store.publish(tmp_path / "missing.txt")
    assert list(tmp_path.iterdir()) == []


async def test_a_download_that_was_deleted_is_not_found(tmp_path: Path) -> None:
    """SDK-defined."""
    store = LocalFileStore(tmp_path)
    target = await store.publish(CONTENT)
    for path in tmp_path.iterdir():
        path.unlink()
    assert (await fetch(store, target)).status_code == 404


async def test_targets_can_have_an_absolute_url(tmp_path: Path) -> None:
    """Spec-mandated (stdio): a server without HTTP needs targets with a `url`."""
    store = LocalFileStore(tmp_path, base_url="https://files.test/staging/")
    key, target = await store.create_upload(FILE, expires_at=soon(), keep_until=soon())
    assert (target.url, target.path) == (f"https://files.test/staging/{key}", None)


async def test_a_key_from_elsewhere_is_refused(tmp_path: Path) -> None:
    """SDK-defined: a key never leads out of the directory."""
    with pytest.raises(ValueError):
        await LocalFileStore(tmp_path).size("../secrets")


async def test_an_upload_that_breaks_off_leaves_nothing(tmp_path: Path) -> None:
    """SDK-defined: only complete files get their name."""
    store = LocalFileStore(tmp_path)
    key, target = await store.create_upload(FILE, expires_at=soon(), keep_until=soon())
    started = anyio.Event()

    async def body() -> AsyncGenerator[bytes]:
        yield CONTENT[:5]
        started.set()
        await anyio.sleep_forever()

    headers = {**(target.headers or {}), "Content-Length": str(len(CONTENT))}
    with anyio.fail_after(5):
        async with serve(store) as http, anyio.create_task_group() as tg:
            tg.start_soon(lambda: http.put(f"/files/{key}", content=body(), headers=headers))
            await started.wait()
            tg.cancel_scope.cancel()
    assert list(tmp_path.iterdir()) == []


async def test_an_upload_from_a_client_that_disconnects_leaves_nothing(tmp_path: Path) -> None:
    """SDK-defined: only complete files get their name. `httpx2.ASGITransport` never disconnects, so this test makes
    the ASGI request itself."""
    store = LocalFileStore(tmp_path)
    key, target = await store.create_upload(FILE, expires_at=soon(), keep_until=soon())
    assert target.headers is not None
    ticket = target.headers["MCP-File-Ticket"].encode()
    headers = [(b"content-length", b"21"), (b"mcp-file-ticket", ticket)]
    messages: list[Message] = [
        {"type": "http.disconnect"},
        {"type": "http.request", "body": CONTENT[:5], "more_body": True},
    ]

    async def receive() -> Message:
        return messages.pop()

    request = Request({"type": "http", "method": "PUT", "headers": headers, "path_params": {"key": key}}, receive)
    await store.handle(request)
    assert messages == []
    assert list(tmp_path.iterdir()) == []


async def test_files_pass_through_the_mcp_server_itself(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Spec-mandated (Resolving `path`): the client appends the target's path to the URL that it has for the server.
    The server here answers on a loopback URL, inside this process."""
    store = LocalFileStore(tmp_path / "store")
    files = Files(store, max_inline_bytes=0)
    mcp = MCPServer("Drive", extensions=[files])
    mcp.custom_route("/mcp/files/{key}", methods=["GET", "PUT"])(store.handle)

    @mcp.tool()
    async def shout(file: FileInput) -> str:
        files.add_download(await store.publish((await files.read(file)).upper(), name=file.name))
        return f"Shouted {file.name}"

    requests: list[tuple[str, str, int]] = []
    async with AsyncExitStack() as stack:
        stack.enter_context(anyio.fail_after(5))
        bridge = await stack.enter_async_context(StreamingASGITransport(mcp.streamable_http_app()))

        async def connect(transport: httpx2.AsyncHTTPTransport, request: httpx2.Request) -> httpx2.Response:
            response = await bridge.handle_async_request(request)
            requests.append((request.method, request.url.path.rpartition("/")[0], response.status_code))
            return response

        monkeypatch.setattr(httpx2.AsyncHTTPTransport, "handle_async_request", connect)
        await stack.enter_async_context(mcp.session_manager.run())
        client = await stack.enter_async_context(
            Client("http://127.0.0.1:8000/mcp", extensions=[FilesClientExtension()])
        )
        transfers = client.extension(FilesClientExtension)
        result = await client.call_tool("shout", {"file": await transfers.attach(CONTENT, name="note.txt")})
        [target] = transfers.downloads(result)
        path = await transfers.save(target, tmp_path)
    assert path == tmp_path / "note.txt"
    assert path.read_bytes() == CONTENT.upper()
    transferred = [request for request in requests if request[1]]
    assert transferred == [("PUT", "/mcp/files", 201), ("GET", "/mcp/files", 200)]
