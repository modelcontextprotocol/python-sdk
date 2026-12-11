"""The Timeouts section of `docs/client/index.md`, on a virtual clock so that no test really waits.

In memory, `mode="legacy"` selects the JSON-RPC dispatcher, whose timeout is the one stdio and HTTP use.
"""

import anyio
import pytest
from inline_snapshot import snapshot
from mcp_types import REQUEST_TIMEOUT
from trio.testing import MockClock

from docs_src.client import tutorial008
from mcp import Client, MCPError
from mcp.server import MCPServer
from mcp.server.mcpserver import Context

# See test_index.py for why this is a per-module mark and not a conftest hook.
pytestmark = [pytest.mark.anyio, pytest.mark.filterwarnings("error::mcp.MCPDeprecationWarning")]


@pytest.fixture(autouse=True)
def _module_runner_lease() -> None:
    """Opt out of the shared per-module event loop: this module overrides `anyio_backend`."""


@pytest.fixture
def anyio_backend() -> tuple[str, dict[str, MockClock]]:
    return "trio", {"clock": MockClock(autojump_threshold=0)}


def slow_bookshop(seconds: float) -> MCPServer:
    mcp = MCPServer("Bookshop")

    @mcp.tool()
    async def search_books(query: str, ctx: Context) -> str:
        for step in range(2):
            await ctx.report_progress(step)
            await anyio.sleep(seconds / 2)  # Virtual time: the clock jumps ahead.
        return query

    return mcp


async def test_a_call_has_no_time_limit_by_default() -> None:
    """SDK-defined: a tool that takes a day still returns."""
    async with Client(slow_bookshop(86_400), mode="legacy") as client:
        result = await client.call_tool("search_books", {"query": "dune"})
    assert result.structured_content == {"result": "dune"}


async def test_the_limit_on_a_call_replaces_the_limit_on_the_client(capsys: pytest.CaptureFixture[str]) -> None:
    """tutorial008: a 100-second search finishes on a client limited to 30."""
    async with Client(slow_bookshop(100), mode="legacy", read_timeout_seconds=30) as client:
        await tutorial008.search(client)
    assert capsys.readouterr().out == snapshot("{'result': 'dune'}\n")


async def test_the_client_is_still_usable_after_a_timeout(capsys: pytest.CaptureFixture[str]) -> None:
    """tutorial008: a 130-second search is reported as too long, and the next request works."""
    async with Client(slow_bookshop(130), mode="legacy", read_timeout_seconds=30) as client:
        await tutorial008.search(client)
        assert [tool.name for tool in (await client.list_tools()).tools] == ["search_books"]
    assert capsys.readouterr().out == snapshot("The search took too long.\n")


async def test_progress_does_not_restart_the_clock() -> None:
    """SDK-defined: a tool that reports every 20 seconds still runs into the client's 30-second limit."""
    updates: list[float] = []

    async def on_progress(progress: float, total: float | None, message: str | None) -> None:
        updates.append(progress)

    async with Client(slow_bookshop(40), mode="legacy", read_timeout_seconds=30) as client:
        with pytest.raises(MCPError) as exc_info:
            await client.call_tool("search_books", {"query": "dune"}, progress_callback=on_progress)
    assert exc_info.value.code == REQUEST_TIMEOUT
    assert str(exc_info.value) == snapshot("Request 'tools/call' timed out")
    assert updates == [0, 1]
