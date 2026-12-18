"""Cache hints on MCPServer, and the Client cache that honours them."""

from typing import Literal

import anyio
import pytest
from inline_snapshot import snapshot
from mcp_types import ReadResourceResult, TextResourceContents

from mcp.client import CacheConfig, InMemoryResponseCacheStore
from mcp.server import CacheHint
from mcp.server.mcpserver import Context, MCPServer
from mcp.server.subscriptions import InMemorySubscriptionBus, ToolsListChanged
from tests.interaction._connect import Connect
from tests.interaction._requirements import requirement

pytestmark = pytest.mark.anyio


def counter(hint: CacheHint | None) -> MCPServer:
    """A server whose one resource says how many times it has been read, so a cached read repeats a number."""
    mcp = MCPServer("counter", cache_hints={"resources/read": hint} if hint else None)
    count = 0

    @mcp.resource("stats://reads")
    def reads() -> str:
        nonlocal count
        count += 1
        return str(count)

    return mcp


def text(result: ReadResourceResult) -> str:
    [contents] = result.contents
    assert isinstance(contents, TextResourceContents)
    return contents.text


@requirement("caching:hints")
async def test_each_listing_carries_the_hint_configured_for_it(connect: Connect) -> None:
    """`cache_hints` sets the TTL and scope of each method separately. SDK-defined."""
    mcp = MCPServer(
        "hinted",
        cache_hints={
            "tools/list": CacheHint(ttl_ms=1_000, scope="public"),
            "prompts/list": CacheHint(ttl_ms=2_000, scope="public"),
            "resources/list": CacheHint(ttl_ms=3_000),
            "resources/templates/list": CacheHint(ttl_ms=4_000),
        },
    )

    async with connect(mcp) as client:
        results = [
            await client.list_tools(),
            await client.list_prompts(),
            await client.list_resources(),
            await client.list_resource_templates(),
        ]

    assert [(result.ttl_ms, result.cache_scope) for result in results] == snapshot(
        [(1000, "public"), (2000, "public"), (3000, "private"), (4000, "private")]
    )


@requirement("caching:ttl")
async def test_a_result_is_reused_until_its_ttl_passes(connect: Connect) -> None:
    """The client answers from its cache while the result is fresh, then asks again. Spec-recommended."""
    now = 0
    async with connect(counter(CacheHint(ttl_ms=60_000)), cache=CacheConfig(clock=lambda: now)) as client:
        assert text(await client.read_resource("stats://reads")) == "1"
        now = 59
        assert text(await client.read_resource("stats://reads")) == "1"
        now = 60
        assert text(await client.read_resource("stats://reads")) == "2"


@requirement("caching:ttl")
async def test_nothing_is_cached_when_the_server_sets_no_hint(connect: Connect) -> None:
    """A server has to opt in to being cached. SDK-defined."""
    async with connect(counter(hint=None)) as client:
        assert text(await client.read_resource("stats://reads")) == "1"
        assert text(await client.read_resource("stats://reads")) == "2"


@requirement("caching:opt-out")
async def test_a_caller_can_bypass_or_refresh_a_cached_result(connect: Connect) -> None:
    """Both modes reach the server, and only "refresh" replaces what is cached. SDK-defined."""
    async with connect(counter(CacheHint(ttl_ms=60_000))) as client:
        assert text(await client.read_resource("stats://reads")) == "1"
        assert text(await client.read_resource("stats://reads", cache_mode="bypass")) == "2"
        assert text(await client.read_resource("stats://reads")) == "1"
        assert text(await client.read_resource("stats://reads", cache_mode="refresh")) == "3"
        assert text(await client.read_resource("stats://reads")) == "3"


@requirement("caching:opt-out")
async def test_a_client_with_its_cache_off_always_asks_the_server(connect: Connect) -> None:
    """`cache=None` overrides the server's hint. SDK-defined."""
    async with connect(counter(CacheHint(ttl_ms=60_000)), cache=None) as client:
        assert text(await client.read_resource("stats://reads")) == "1"
        assert text(await client.read_resource("stats://reads")) == "2"


@requirement("caching:invalidation")
async def test_a_change_notification_replaces_a_listing_that_is_still_fresh(connect: Connect) -> None:
    """A listening client sees a new tool without waiting for the TTL. Spec-recommended."""
    bus = InMemorySubscriptionBus()
    mcp = MCPServer("plugins", cache_hints={"tools/list": CacheHint(ttl_ms=60_000)}, subscriptions=bus)

    def search() -> str:
        raise NotImplementedError

    with anyio.fail_after(5):
        async with connect(mcp) as client, client.listen(tools_list_changed=True) as changes:
            await client.list_tools()
            mcp.add_tool(search)
            cached = await client.list_tools()
            await bus.publish(ToolsListChanged())
            await anext(changes)
            fresh = await client.list_tools()

        assert cached.tools == []
        assert [tool.name for tool in fresh.tools] == ["search"]


@requirement("caching:invalidation")
async def test_a_watched_resource_is_read_again_after_it_changes(connect: Connect) -> None:
    """An update notification drops the cached read. Spec-recommended."""
    mcp = counter(CacheHint(ttl_ms=60_000))

    @mcp.tool()
    async def touch(ctx: Context) -> None:
        await ctx.notify_resource_updated("stats://reads")

    with anyio.fail_after(5):
        async with connect(mcp) as client, client.listen(resource_subscriptions=["stats://reads"]) as changes:
            assert text(await client.read_resource("stats://reads")) == "1"
            assert text(await client.read_resource("stats://reads")) == "1"
            await client.call_tool("touch")
            await anext(changes)
            result = await client.read_resource("stats://reads")

        assert text(result) == "2"


@requirement("caching:shared-store")
@pytest.mark.parametrize(
    ("scope", "share_public", "bob_reads"), [("public", True, "1"), ("public", False, "2"), ("private", True, "2")]
)
async def test_users_of_one_store_share_only_public_results(
    connect: Connect, scope: Literal["public", "private"], share_public: bool, bob_reads: str
) -> None:
    """Private results stay with their user (spec-mandated), and public ones need `share_public` (SDK-defined)."""
    mcp = counter(CacheHint(ttl_ms=60_000, scope=scope))
    store = InMemoryResponseCacheStore()

    def cache_for(user: str) -> CacheConfig:
        return CacheConfig(store=store, target_id="counter", partition=user, share_public=share_public)

    async with connect(mcp, cache=cache_for("alice")) as alice, connect(mcp, cache=cache_for("bob")) as bob:
        assert text(await alice.read_resource("stats://reads")) == "1"
        assert text(await bob.read_resource("stats://reads")) == bob_reads
