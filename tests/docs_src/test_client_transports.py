"""`docs/client/transports.md`: every claim the page makes, proved against the real SDK."""

import inspect
from functools import partial
from typing import Any

import anyio
import httpx2
import pytest

from docs_src.client_transports import tutorial001, tutorial002, tutorial003, tutorial004, tutorial006, tutorial007
from mcp import Client
from mcp.client.stdio import get_default_environment
from mcp.client.streamable_http import streamable_http_client
from mcp.server import CacheHint, MCPServer
from mcp.server.mcpserver import Context

# See test_index.py for why this is a per-module mark and not a conftest hook.
pytestmark = [pytest.mark.anyio, pytest.mark.filterwarnings("error::mcp.MCPDeprecationWarning")]


async def test_the_in_memory_program_on_the_page_runs(capsys: pytest.CaptureFixture[str]) -> None:
    """tutorial001's `main()` is the literal client program on the page; it runs clean end to end."""
    await tutorial001.main()
    assert "Found 3 books matching 'dune'." in capsys.readouterr().out


async def test_in_memory_client_talks_to_the_server_object() -> None:
    """tutorial001: passing the server object connects in-process. No subprocess, no port."""
    async with Client(tutorial001.mcp) as client:
        assert client.server_info is not None
        assert client.server_info.name == "Bookshop"
        assert client.protocol_version == "2026-07-28"
        result = await client.call_tool("search_books", {"query": "dune"})
        assert result.structured_content == {"result": "Found 3 books matching 'dune'."}


async def test_constructing_a_client_does_not_connect_it() -> None:
    """tutorial002: a URL string is accepted as-is, and nothing happens until `async with`."""
    client = Client("http://localhost:8000/mcp")
    with pytest.raises(RuntimeError, match="Client must be used within an async context manager"):
        client.session


async def test_streamable_http_configuration_lives_on_the_httpx_client() -> None:
    """tutorial003: HTTP settings use `http_client=`, while SSE event size is a transport setting."""
    assert list(inspect.signature(streamable_http_client).parameters) == [
        "url",
        "http_client",
        "terminate_on_close",
        "max_sse_event_size",
        "keep_open_on_network_error",
    ]


async def test_the_timeout_on_the_page_is_the_sdk_clients_and_a_client_without_one_has_five_seconds(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """tutorial002 and tutorial003: the `timeout=` tutorial003 passes is what `Client(url)` builds for itself
    (30 seconds, 300 for reads); an `httpx2.AsyncClient` built without one has httpx2's 5-second default."""
    async with httpx2.AsyncClient() as bare:
        assert bare.timeout == httpx2.Timeout(5.0)

    mcp = MCPServer("Bookshop")

    @mcp.tool()
    def search_books(query: str) -> str:
        """Search the catalog."""
        raise NotImplementedError

    app = mcp.streamable_http_app()
    built: list[httpx2.Timeout] = []

    class InProcessClient(httpx2.AsyncClient):
        """Every `httpx2.AsyncClient` the two programs build, routed to the server above."""

        def __init__(self, **kwargs: Any) -> None:
            super().__init__(transport=httpx2.ASGITransport(app=app), **kwargs)
            built.append(self.timeout)

    monkeypatch.setattr(httpx2, "AsyncClient", InProcessClient)
    async with mcp.session_manager.run():
        await tutorial002.main()
        await tutorial003.main()

    assert capsys.readouterr().out == "['search_books']\n['search_books']\n"
    assert built == [httpx2.Timeout(30.0, read=300.0), httpx2.Timeout(30.0, read=300.0)]


async def test_clients_sharing_a_pool_each_send_their_own_token(monkeypatch: pytest.MonkeyPatch) -> None:
    """tutorial006: both users' calls go through one pool, which is closed once, after the last of them."""
    mcp = MCPServer("Bookshop")
    seen: list[str] = []

    @mcp.tool()
    async def search_books(query: str, ctx: Context) -> None:
        assert ctx.headers is not None
        seen.append(f"{query}: {ctx.headers['authorization']}")

    app = mcp.streamable_http_app()

    class Pool(httpx2.ASGITransport):
        def __init__(self, limits: httpx2.Limits) -> None:
            super().__init__(app=app)

        async def aclose(self) -> None:
            seen.append("pool closed")

    monkeypatch.setattr(httpx2, "AsyncHTTPTransport", Pool)
    async with mcp.session_manager.run():
        await tutorial006.main()

    assert seen == ["dune: Bearer alice-token", "emma: Bearer bob-token", "pool closed"]


async def test_meta_passed_to_a_call_reaches_the_handler_without_http() -> None:
    """The per-request headers tip: `meta=` arrives in `ctx.request_context.meta` on a transport with no headers."""
    mcp = MCPServer("Bookshop")
    order = "order-1"
    seen: list[object] = []

    @mcp.tool()
    async def search_books(ctx: Context) -> None:
        assert ctx.request_context.meta is not None
        seen.append(ctx.request_context.meta.get("com.example/order"))

    async with Client(mcp) as client:
        await client.call_tool("search_books", meta={"com.example/order": order})

    assert seen == [order]


async def test_each_order_sends_its_own_correlation_id(monkeypatch: pytest.MonkeyPatch) -> None:
    """tutorial007: the program on the page sends each order's ID with that order's call."""
    mcp = MCPServer("Bookshop")
    seen: list[tuple[str, str]] = []

    @mcp.tool()
    async def search_books(query: str, ctx: Context) -> None:
        assert ctx.headers is not None
        seen.append((query, ctx.headers["x-correlation-id"]))

    asgi = httpx2.ASGITransport(app=mcp.streamable_http_app())
    monkeypatch.setattr(httpx2, "AsyncClient", partial(httpx2.AsyncClient, transport=asgi))
    async with mcp.session_manager.run():
        await tutorial007.main()

    assert sorted(seen) == [("dune", "order-1"), ("emma", "order-2")]


@pytest.mark.parametrize("mode", ["auto", "legacy"])
async def test_tasks_sharing_a_client_each_send_their_own_header_value(mode: str) -> None:
    """tutorial007: the hook sees the calling task's value, even when another task has set its own since."""
    mcp = MCPServer("Bookshop")
    seen: dict[str, str] = {}
    orders = {"dune": "order-1", "emma": "order-2"}
    value_set = {query: anyio.Event() for query in orders}

    @mcp.tool()
    async def search_books(query: str, ctx: Context) -> None:
        assert ctx.headers is not None
        seen[query] = ctx.headers["x-correlation-id"]

    async def search(client: Client, query: str) -> None:
        tutorial007.correlation_id.set(orders[query])
        value_set[query].set()
        with anyio.fail_after(5):
            for event in value_set.values():
                await event.wait()
            await client.call_tool("search_books", {"query": query})

    asgi = httpx2.ASGITransport(app=mcp.streamable_http_app())
    async with (
        mcp.session_manager.run(),
        httpx2.AsyncClient(transport=asgi, event_hooks={"request": [tutorial007.add_correlation_id]}) as http_client,
        Client(streamable_http_client("http://localhost:8000/mcp", http_client=http_client), mode=mode) as client,
        anyio.create_task_group() as tg,
    ):
        tg.start_soon(search, client, "dune")
        tg.start_soon(search, client, "emma")

    assert seen == orders


async def test_a_cached_resource_is_served_again_after_the_token_changes() -> None:
    """The shared-client warning: the cache ignores headers, so Bob gets the result read for Alice."""
    mcp = MCPServer("Bookshop", cache_hints={"resources/read": CacheHint(ttl_ms=60_000, scope="private")})

    @mcp.resource("account://{page}")
    async def account(page: str, ctx: Context) -> str:
        assert ctx.headers is not None
        return f"{page} for {ctx.headers['authorization']}"

    asgi = httpx2.ASGITransport(app=mcp.streamable_http_app())
    async with (
        mcp.session_manager.run(),
        httpx2.AsyncClient(transport=asgi, headers={"Authorization": "Bearer alice"}) as http_client,
        Client(streamable_http_client("http://localhost:8000/mcp", http_client=http_client)) as client,
    ):
        alice = await client.read_resource("account://orders")
        http_client.headers["Authorization"] = "Bearer bob"
        bob = await client.read_resource("account://orders")
        bob_uncached = await client.read_resource("account://orders", cache_mode="bypass")

    assert bob.contents == alice.contents
    assert bob_uncached.contents != alice.contents


async def test_stdio_parameters_go_straight_to_client() -> None:
    """tutorial004: `Client` takes the `StdioServerParameters` directly, and nothing is spawned until you enter it."""
    client = Client(tutorial004.server)
    with pytest.raises(RuntimeError, match="Client must be used within an async context manager"):
        client.session


async def test_the_child_environment_is_an_allowlist(monkeypatch: pytest.MonkeyPatch) -> None:
    """tutorial004: a variable set in the parent process is not inherited; `env=` adds it back explicitly."""
    monkeypatch.setenv("BOOKSHOP_API_KEY", "from-the-parent")
    inherited = get_default_environment()
    assert "PATH" in inherited
    assert "BOOKSHOP_API_KEY" not in inherited
    extra = tutorial004.server.env
    assert extra is not None
    assert (inherited | extra)["BOOKSHOP_API_KEY"] == "secret"
