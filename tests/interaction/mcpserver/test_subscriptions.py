"""Client.listen against MCPServer over the connect matrix (2026-07-28)."""

import anyio
import pytest
from inline_snapshot import snapshot
from mcp_types import METHOD_NOT_FOUND

from mcp import MCPError
from mcp.client.subscriptions import (
    ListenNotSupportedError,
    PromptsListChanged,
    ResourcesListChanged,
    ResourceUpdated,
    ToolsListChanged,
)
from mcp.server.mcpserver import Context, MCPServer
from mcp.server.subscriptions import InMemorySubscriptionBus
from tests.interaction._connect import Connect
from tests.interaction._requirements import requirement

pytestmark = pytest.mark.anyio


def _notebook() -> MCPServer:
    mcp = MCPServer("notebook")

    @mcp.tool()
    async def touch_tools(ctx: Context) -> str:
        await ctx.notify_tools_changed()
        return "ok"

    @mcp.tool()
    async def edit_note(name: str, ctx: Context) -> str:
        await ctx.notify_resource_updated(f"note://{name}")
        return "saved"

    return mcp


@requirement("subscriptions:listen:client:honored-surfacing")
@requirement("subscriptions:listen:client:iteration")
async def test_listen_surfaces_the_ack_and_iterates_typed_events(connect: Connect) -> None:
    """Entering waits for the ack (honored is set before any event); iteration yields
    only the typed event kinds this stream opted in to."""
    mcp = _notebook()
    async with connect(mcp) as client:
        with anyio.fail_after(10):
            async with client.listen(  # pragma: no branch
                tools_list_changed=True, resource_subscriptions=["note://todo"]
            ) as sub:
                assert sub.honored.tools_list_changed is True
                assert sub.honored.resource_subscriptions == ["note://todo"]

                await client.call_tool("edit_note", {"name": "journal"})  # unsubscribed URI: silent
                await client.call_tool("edit_note", {"name": "todo"})
                assert await anext(sub) == ResourceUpdated(uri="note://todo")

                await client.call_tool("touch_tools", {})
                assert await anext(sub) == ToolsListChanged()


@requirement("subscriptions:listen:client:era-guard")
async def test_listen_on_a_pre_2026_connection_raises_the_typed_steer(connect: Connect) -> None:
    """On 2025-era connections the guard fires before anything touches the wire, steering to the legacy verbs."""
    mcp = _notebook()
    async with connect(mcp) as client:
        with anyio.fail_after(10):
            # Entering is where the guard fires; __aenter__ directly avoids an unreachable with-body.
            with pytest.raises(ListenNotSupportedError) as exc_info:
                await client.listen(tools_list_changed=True).__aenter__()
            assert exc_info.value.negotiated_version == client.session.protocol_version
            assert "subscribe_resource" in str(exc_info.value)


@requirement("subscriptions:listen:list-changed")
async def test_list_changes_a_tool_announces_reach_another_client_that_is_listening(connect: Connect) -> None:
    """Spec-mandated: each list change reaches a client listening for it, whoever made the change."""
    mcp = MCPServer("plugins")

    @mcp.tool()
    async def reload(ctx: Context) -> None:
        await ctx.notify_tools_changed()
        await ctx.notify_prompts_changed()
        await ctx.notify_resources_changed()

    with anyio.fail_after(5):
        async with (
            connect(mcp) as caller,
            connect(mcp) as listener,
            listener.listen(tools_list_changed=True, prompts_list_changed=True, resources_list_changed=True) as sub,
        ):
            await caller.call_tool("reload", {})
            events = [await anext(sub), await anext(sub), await anext(sub)]

        assert events == snapshot([ToolsListChanged(), PromptsListChanged(), ResourcesListChanged()])


@requirement("subscriptions:listen:shared-bus")
async def test_an_update_on_one_replica_reaches_a_client_watching_that_resource_on_another(connect: Connect) -> None:
    """Servers on one bus share their changes (SDK-defined), and only watched URIs arrive (spec-mandated)."""
    bus = InMemorySubscriptionBus()
    first = MCPServer("notes", subscriptions=bus)
    second = MCPServer("notes", subscriptions=bus)

    @first.tool()
    async def edit(name: str, ctx: Context) -> None:
        await ctx.notify_resource_updated(f"note://{name}")

    with anyio.fail_after(5):
        async with (
            connect(first) as editor,
            connect(second) as viewer,
            viewer.listen(resource_subscriptions=["note://work"]) as changes,
        ):
            await editor.call_tool("edit", {"name": "home"})
            await editor.call_tool("edit", {"name": "work"})
            change = await anext(changes)
        assert change == snapshot(ResourceUpdated(uri="note://work"))


@requirement("subscriptions:listen:disabled")
async def test_a_server_with_subscriptions_off_refuses_to_be_listened_to(connect: Connect) -> None:
    """Entering `listen` raises when the server was built with `subscriptions=False`. SDK-defined."""
    async with connect(MCPServer("static", subscriptions=False)) as client:
        with anyio.fail_after(5), pytest.raises(MCPError) as exc_info:
            await client.listen(tools_list_changed=True).__aenter__()

    assert exc_info.value.error.code == METHOD_NOT_FOUND
