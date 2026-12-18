"""`docs/advanced/files.md`: the page's examples, proved against the real SDK.

Every file is made up here, and the clients reach the servers inside this process.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import anyio
import httpx2
import pytest
from inline_snapshot import snapshot

from docs_src.files import tutorial001, tutorial001_client, tutorial002, tutorial002_client
from mcp import Client
from mcp.client.extensions.files import Files
from mcp.server import MCPServer
from mcp.server.files import FileInput, LocalFileStore
from mcp.server.files import Files as ServerFiles
from tests.interaction.transports._bridge import StreamingASGITransport

# See test_index.py for why this is a per-module mark and not a conftest hook.
pytestmark = [pytest.mark.anyio, pytest.mark.filterwarnings("error::mcp.MCPDeprecationWarning")]


@asynccontextmanager
async def serving(server: MCPServer, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[list[str]]:
    """Send every HTTP request of this process to `server`. Yields the requests that carried files."""
    app = server.streamable_http_app()
    transfers: list[str] = []
    with anyio.fail_after(5):
        async with app.router.lifespan_context(app), StreamingASGITransport(app) as bridge:

            async def connect(transport: httpx2.AsyncHTTPTransport, request: httpx2.Request) -> httpx2.Response:
                if request.url.path != "/mcp":
                    transfers.append(f"{request.method} {request.url.path.rpartition('/')[0]}")
                return await bridge.handle_async_request(request)

            monkeypatch.setattr(httpx2.AsyncHTTPTransport, "handle_async_request", connect)
            yield transfers


@pytest.mark.parametrize(("words", "transfers"), [(3, []), (300_000, ["PUT /mcp/files"])])
async def test_the_client_sends_a_small_file_in_the_call_and_uploads_a_large_one(
    words: int,
    transfers: list[str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """tutorial001_client, run against tutorial001, with a file on each side of the default limit of 1 MiB."""
    monkeypatch.chdir(tmp_path)
    Path("notes.txt").write_text("word " * words, encoding="utf-8")
    async with serving(tutorial001.mcp, monkeypatch) as seen:
        await tutorial001_client.main()
    assert f"notes.txt has {words} words." in capsys.readouterr().out
    assert seen == transfers


async def test_a_test_in_memory_needs_no_upload() -> None:
    """The page's first snippet in "Testing", against tutorial001."""
    async with Client(tutorial001.mcp, extensions=[Files()]) as client:
        files = client.extension(Files)
        document = await files.attach(b"three made-up words", name="notes.txt")
        result = await client.call_tool("count_words", {"document": document})
    assert result.structured_content == {"result": "notes.txt has 3 words."}


async def test_a_test_in_memory_can_upload_to_the_app(tmp_path: Path) -> None:
    """The page's second snippet in "Testing", with a file that is made up here and does not fit in the call."""
    store = LocalFileStore(tmp_path, base_url="https://notes.test/mcp/files")
    files = ServerFiles(store)
    mcp = MCPServer("Notes", extensions=[files])
    mcp.custom_route("/mcp/files/{key}", methods=["GET", "PUT"])(store.handle)

    @mcp.tool()
    async def count_words(document: FileInput) -> int:
        return len((await files.read(document)).split())

    transport = httpx2.ASGITransport(mcp.streamable_http_app())
    client = Client(mcp, extensions=[Files(transport=transport)])
    async with client:
        document = await client.extension(Files).attach(b"word " * 300_000, name="notes.txt")
        result = await client.call_tool("count_words", {"document": document})
    assert result.structured_content == {"result": 300_000}
    assert len(list(tmp_path.iterdir())) == 2, "the file, and the record that its tool has run"


async def test_a_client_without_the_extension_does_not_see_the_tool() -> None:
    """tutorial001: the tool needs a file argument, which only the extension can fill in."""
    async with Client(tutorial001.mcp) as client:
        assert (await client.list_tools()).tools == []


async def test_the_client_saves_the_file_that_the_tool_returns(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """tutorial002_client, run against tutorial002."""
    monkeypatch.chdir(tmp_path)
    Path("downloads").mkdir()
    async with serving(tutorial002.mcp, monkeypatch) as seen:
        await tutorial002_client.main()
    assert capsys.readouterr().out == f"Saved {Path('downloads', 'orders-2026.csv')}\n"
    assert Path("downloads", "orders-2026.csv").read_text(encoding="utf-8") == snapshot("""\
id,total
1,12.50
2,8.00
""")
    assert seen == ["GET /mcp/files"]
