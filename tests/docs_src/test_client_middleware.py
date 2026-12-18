"""`docs/client/middleware.md`: the page's examples, proved against the real SDK."""

import io
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import anyio
import httpx2
import pytest
from inline_snapshot import snapshot
from mcp_types import CallToolResult, InputRequiredResult, ListToolsResult, PaginatedRequestParams, TextContent

from docs_src.client_middleware import tutorial001, tutorial002, tutorial003
from mcp import Client, ConnectionClosedError
from mcp.client import CacheConfig
from mcp.client.streamable_http import streamable_http_client
from mcp.server import MCPServer, Server, ServerRequestContext
from mcp.server.mcpserver import Context

# See test_index.py for why this is a per-module mark and not a conftest hook.
pytestmark = [pytest.mark.anyio, pytest.mark.filterwarnings("error::mcp.MCPDeprecationWarning")]


def _bookshop(calls: list[str]) -> MCPServer:
    """A server that appends the name of each tool it runs to `calls`."""
    mcp = MCPServer("Bookshop")

    @mcp.tool()
    def search_books(query: str) -> str:
        calls.append("search_books")
        return f"Found {query}."

    @mcp.tool()
    def order_book(title: str) -> str:
        calls.append("order_book")
        return f"Ordered {title}."

    return mcp


async def test_concurrent_conversations_each_send_their_own_id() -> None:
    """tutorial001: both tasks set their ID before either calls the tool, which reads it from `_meta`."""
    received: dict[str, str | None] = {}
    mcp = MCPServer("Bookshop")

    @mcp.tool()
    def search_books(query: str, ctx: Context) -> None:
        assert ctx.request_context.meta is not None
        received[query] = ctx.request_context.meta.get("com.example/conversationId")

    ids = {"dune": "chat-1", "emma": "chat-2"}
    ready = {query: anyio.Event() for query in ids}

    async def chat(client: Client, query: str) -> None:
        tutorial001.conversation_id.set(ids[query])
        ready[query].set()
        with anyio.fail_after(5):
            for event in ready.values():
                await event.wait()
        await client.call_tool("search_books", {"query": query})

    async with Client(mcp, middleware=[tutorial001.add_conversation_id]) as client, anyio.create_task_group() as tg:
        tg.start_soon(chat, client, "dune")
        tg.start_soon(chat, client, "emma")
    assert received == ids


async def test_a_declined_call_returns_an_error_result_and_never_reaches_the_server(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """tutorial002: the search runs without a question, and the order asks the question the page shows."""
    monkeypatch.setattr("sys.stdin", io.StringIO("n\n"))
    calls: list[str] = []

    async with Client(_bookshop(calls), middleware=[tutorial002.ask_first]) as client:
        await client.call_tool("search_books", {"query": "dune"})
        result = await client.call_tool("order_book", {"title": "Dune"})
    assert capsys.readouterr().out == snapshot("Run 'order_book' with {'title': 'Dune'}? [y/N] ")
    assert result == CallToolResult(content=[TextContent(text="The user declined this tool call.")], is_error=True)
    assert calls == ["search_books"]


async def test_an_approved_call_runs_and_the_user_is_asked_once_per_round(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """tutorial002: a call that takes two rounds goes through the middleware twice."""
    monkeypatch.setattr("sys.stdin", io.StringIO("y\ny\n"))
    mcp = MCPServer("Bookshop")

    @mcp.tool()
    def order_book(ctx: Context) -> str | InputRequiredResult:
        return "Ordered." if ctx.request_state else InputRequiredResult(request_state="reserved")

    async with Client(mcp, middleware=[tutorial002.ask_first]) as client:
        result = await client.call_tool("order_book")
    assert capsys.readouterr().out == "Run 'order_book' with {}? [y/N] " * 2
    assert result.content == [TextContent(text="Ordered.")]


@asynccontextmanager
async def _retrying_client(calls: list[str], *, lost_responses: int) -> AsyncIterator[Client]:
    """Connect over HTTP. The first `lost_responses` tool calls fail with a network error after the tool has run."""

    async def lose(response: httpx2.Response) -> None:
        if b"tools/call" in response.request.content and len(calls) <= lost_responses:
            raise httpx2.ReadError("reset")

    mcp = _bookshop(calls)
    asgi = httpx2.ASGITransport(app=mcp.streamable_http_app())
    http = httpx2.AsyncClient(transport=asgi, event_hooks={"response": [lose]})
    transport = streamable_http_client("http://localhost:8000/mcp", http_client=http, keep_open_on_network_error=True)
    async with mcp.session_manager.run(), http, Client(transport, middleware=[tutorial003.retry]) as client:
        yield client


async def test_a_search_succeeds_after_three_network_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    """tutorial003: each `call_next` sends the request again, and the caller sees only the final result."""
    monkeypatch.setattr(tutorial003, "RETRY_DELAYS", [0, 0, 0])
    calls: list[str] = []

    async with _retrying_client(calls, lost_responses=3) as client:
        result = await client.call_tool("search_books", {"query": "dune"})
        assert result.content == [TextContent(text="Found dune.")]
        assert calls == ["search_books"] * 4


async def test_an_order_is_not_repeated_after_a_network_error() -> None:
    """tutorial003: the server ran the tool before the connection dropped, and the caller gets the error."""
    calls: list[str] = []

    async with _retrying_client(calls, lost_responses=1) as client:
        with pytest.raises(ConnectionClosedError):
            await client.call_tool("order_book", {"title": "Dune"})
        assert calls == ["order_book"]


async def test_a_client_with_middleware_caches_only_when_given_a_cache_config() -> None:
    """The Caching section: two identical calls are two requests by default, and one with `cache=CacheConfig()`."""
    requests: list[str] = []

    async def list_tools(ctx: ServerRequestContext, params: PaginatedRequestParams | None) -> ListToolsResult:
        requests.append(ctx.method)
        return ListToolsResult(tools=[], ttl_ms=60_000)

    server = Server("Bookshop", on_list_tools=list_tools)

    async with Client(server, middleware=[tutorial003.retry]) as client:
        await client.list_tools()
        await client.list_tools()
    assert requests == ["tools/list", "tools/list"]

    requests.clear()
    async with Client(server, middleware=[tutorial003.retry], cache=CacheConfig()) as client:
        await client.list_tools()
        await client.list_tools()
    assert requests == ["tools/list"]
