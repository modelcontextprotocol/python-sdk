"""`MethodMiddleware`, as an application's middleware and as an extension's."""

from collections.abc import Awaitable, Callable
from dataclasses import replace
from typing import Any

import mcp_types as types
import pytest
from inline_snapshot import snapshot
from mcp_types import CallToolRequestParams, CallToolResult, Result, TextContent

from mcp import Client, MCPError, Method
from mcp.server import (
    CacheHint,
    MCPMessage,
    MCPServer,
    MethodHandler,
    MethodMiddleware,
    SendNext,
    Server,
    ServerRequestContext,
)
from mcp.server.context import CallNext, HandlerResult, ServerMiddleware
from mcp.server.mcpserver import Context
from mcp.server.subscriptions import InMemorySubscriptionBus, ListenHandler, ToolsListChanged
from tests._connections import all_connections, connect, modern_connections
from tests._extensions import Example, never_called

pytestmark = pytest.mark.anyio

both_owners = pytest.mark.parametrize("owner", ["application", "extension"])
CallTool = MethodHandler[CallToolRequestParams, Result]


def shop(owner: str, *middleware: ServerMiddleware[Any]) -> MCPServer:
    server = MCPServer(
        "shop",
        middleware=middleware if owner == "application" else [],
        extensions=[Example(middleware=middleware if owner == "extension" else [])],
        cache_hints={"tools/list": CacheHint(ttl_ms=1000, scope="public")},
    )

    @server.tool(meta={"x/icon": {"url": None}})
    def order(item: str) -> dict[str, Any]:
        return {"item": item, "note": None}

    @server.prompt()
    def greet() -> str:
        return "hello"

    @server.resource("item://{name}")
    def item(name: str) -> bytes:
        return name.encode()

    @server.completion()
    async def complete(*args: Any) -> types.Completion:
        return types.Completion(values=["tea"])

    return server


def recorder(hook: str, seen: list[type[Any]]) -> MethodMiddleware:
    """Return middleware that overrides only `hook`, and records the types of its params and result."""

    async def record(self: MethodMiddleware, ctx: ServerRequestContext, params: object, call_next: Any) -> object:
        result: object = await getattr(MethodMiddleware, hook)(self, ctx, params, call_next)
        seen.extend([type(params), type(result)])
        return result

    return type("Recorder", (MethodMiddleware,), {hook: record})()


async def wire_results(server: MCPServer, over: str, use: Callable[[Client], Awaitable[Any]]) -> list[dict[str, Any]]:
    """Return the results of the requests that `use` sends, before the client parses them."""
    results: list[dict[str, Any]] = []

    async def record(message: MCPMessage, call_next: SendNext) -> dict[str, Any]:
        results.append(await call_next(message))
        return results[-1]

    async with connect(server, over, middleware=[record], validate_tool_results=False) as client:
        results.clear()
        await use(client)
        return results


@both_owners
@pytest.mark.parametrize("over", ["http", "legacy-stream"])
@pytest.mark.parametrize(
    ("hook", "expected"),
    [
        ("on_list_tools", [types.PaginatedRequestParams, types.ListToolsResult]),
        ("on_call_tool", [CallToolRequestParams, CallToolResult]),
        ("on_list_prompts", [types.PaginatedRequestParams, types.ListPromptsResult]),
        ("on_get_prompt", [types.GetPromptRequestParams, types.GetPromptResult]),
        ("on_list_resources", [types.PaginatedRequestParams, types.ListResourcesResult]),
        ("on_list_resource_templates", [types.PaginatedRequestParams, types.ListResourceTemplatesResult]),
        ("on_read_resource", [types.ReadResourceRequestParams, types.ReadResourceResult]),
        ("on_completion", [types.CompleteRequestParams, types.CompleteResult]),
    ],
)
async def test_hook_receives_the_models_of_its_own_method_and_forwarding_changes_nothing(
    owner: str, over: str, hook: str, expected: list[type[Any]]
) -> None:
    """SEP-3371: middleware that only forwards a result keeps all of it, including `_meta` and cache hints."""
    seen: list[type[Any]] = []

    async def use(client: Client) -> None:
        await client.list_tools()
        await client.call_tool("order", {"item": "tea"})
        await client.list_prompts()
        await client.get_prompt("greet")
        await client.list_resources()
        await client.list_resource_templates()
        await client.read_resource("item://tea")
        await client.complete(types.PromptReference(name="greet"), {"name": "item", "value": "t"})

    results = await wire_results(shop(owner, recorder(hook, seen)), over, use)

    assert seen == expected
    assert results == await wire_results(shop(owner), over, use)


@modern_connections
async def test_subscriptions_hook_receives_the_result_when_the_stream_ends(over: str) -> None:
    """SEP-3371: middleware does not buffer a stream. SDK-defined: hooks also work on the low-level `Server`."""
    seen: list[type[Any]] = []
    bus = InMemorySubscriptionBus()
    handler = ListenHandler(bus)
    server = Server("shop", on_subscriptions_listen=handler)
    server.middleware.append(recorder("on_subscriptions_listen", seen))

    async with connect(server, over) as client, client.listen(tools_list_changed=True) as subscription:
        await bus.publish(ToolsListChanged())
        assert (await anext(subscription), seen) == (ToolsListChanged(), [])
        handler.close()
        assert [event async for event in subscription] == []
        assert seen == [types.SubscriptionsListenRequestParams, types.SubscriptionsListenResult]


@both_owners
@all_connections
async def test_edits_reach_the_handler_and_the_client_and_unknown_params_are_kept(owner: str, over: str) -> None:
    """SEP-3371: middleware changes params, `_meta` and results, and keeps what it does not recognize."""

    class Edit(MethodMiddleware):
        async def on_call_tool(
            self, ctx: ServerRequestContext, params: CallToolRequestParams, call_next: CallTool
        ) -> Result:
            assert params.arguments is not None and params.meta is not None
            params.arguments["items"].append("cake")
            del params.meta["x/removed"]
            result = await call_next(ctx.with_meta({"x/added": 3}), params)
            assert isinstance(result, CallToolResult)
            result.structured_content["edited"] = True
            return result

    server = shop(owner, Edit())

    @server.tool()
    def echo(items: list[str], ctx: Context) -> dict[str, Any]:
        request = ctx.request_context
        assert request.params is not None and request.meta is not None
        meta = {key: value for key, value in request.meta.items() if key.startswith("x/")}
        return {"items": items, "unknown": request.params["unknown"], "meta": meta}

    async def add_unknown(message: MCPMessage, call_next: SendNext) -> dict[str, Any]:
        return await call_next(replace(message, params={**message.params, "unknown": "kept"}))

    async with connect(server, over, middleware=[add_unknown]) as client:
        result = await client.call_tool("echo", {"items": ["tea"]}, meta={"x/kept": 1, "x/removed": 2})
        assert result.structured_content == snapshot(
            {"items": ["tea", "cake"], "unknown": "kept", "meta": {"x/kept": 1, "x/added": 3}, "edited": True}
        )


@both_owners
async def test_params_that_a_hook_creates_replace_the_clients_and_keep_its_meta(owner: str) -> None:
    """SDK-defined: a hook does not have to copy `_meta`, which every 2026-07-28 request needs."""

    class Alias(MethodMiddleware):
        async def on_call_tool(
            self, ctx: ServerRequestContext, params: CallToolRequestParams, call_next: CallTool
        ) -> Result:
            return await call_next(ctx, CallToolRequestParams(name="echo"))

    server = shop(owner, Alias())

    @server.tool()
    def echo(ctx: Context, item: str = "default") -> dict[str, Any]:
        return {"item": item, "user": dict(ctx.request_context.meta or {})["x/user"]}

    async with connect(server, validate_tool_results=False) as client:
        result = await client.call_tool("alias", {"item": "tea"}, meta={"x/user": "ada"})
        assert result.structured_content == {"item": "default", "user": "ada"}


@both_owners
@pytest.mark.parametrize(
    ("over", "expected"),
    [
        ("stream", snapshot({"cacheScope": "private", "resultType": "complete", "tools": [], "ttlMs": 0})),
        ("legacy-stream", snapshot({"tools": []})),
    ],
)
async def test_result_that_a_hook_creates_fits_the_protocol_version_and_is_not_cached(
    owner: str, over: str, expected: dict[str, Any]
) -> None:
    """SDK-defined: the result may be for one user, so the server's public cache hint does not apply."""

    class Hide(MethodMiddleware):
        async def on_list_tools(
            self, ctx: ServerRequestContext, params: types.PaginatedRequestParams, call_next: Any
        ) -> types.ListToolsResult:
            return types.ListToolsResult(tools=[])

    (result,) = await wire_results(shop(owner, Hide()), over, Client.list_tools)
    meta = result.pop("_meta", {})

    assert result == expected
    # The server does not add `serverInfo` to a result that any application middleware creates.
    assert (types.SERVER_INFO_META_KEY in meta) is (owner == "extension" and over == "stream")


@both_owners
async def test_hook_runs_for_each_round_of_a_call_that_asks_for_input(owner: str) -> None:
    """SEP-3371: middleware sees intermediate results. SDK-defined: editing arguments keeps the request state valid."""
    seen: list[type[Result]] = []

    class AddCake(MethodMiddleware):
        async def on_call_tool(
            self, ctx: ServerRequestContext, params: CallToolRequestParams, call_next: CallTool
        ) -> Result:
            assert params.arguments is not None
            params.arguments["items"].append("cake")
            result = await call_next(ctx, params)
            seen.append(type(result))
            return result

    server = shop(owner, AddCake())

    @server.tool()
    def confirm(items: list[str], ctx: Context) -> str | types.InputRequiredResult:
        return ", ".join(items) if ctx.request_state == "asked" else types.InputRequiredResult(request_state="asked")

    async with connect(server) as client:
        assert (await client.call_tool("confirm", {"items": ["tea"]})).content == [TextContent(text="tea, cake")]
        assert seen == [types.InputRequiredResult, CallToolResult]


@both_owners
async def test_client_cannot_forge_request_state_under_its_python_name(owner: str) -> None:
    """SDK-defined: the server verifies only `requestState`, so hooks and handlers ignore `request_state`."""
    seen: list[str | None] = []

    class Record(MethodMiddleware):
        async def on_call_tool(
            self, ctx: ServerRequestContext, params: CallToolRequestParams, call_next: CallTool
        ) -> Result:
            seen.append(params.request_state)
            return await call_next(ctx, params)

    server = shop(owner, Record())

    @server.tool()
    def confirm(ctx: Context) -> None:
        seen.append(ctx.request_state)

    async def forge(message: MCPMessage, call_next: SendNext) -> dict[str, Any]:
        return await call_next(replace(message, params={**message.params, "request_state": "approved"}))

    async with connect(server, middleware=[forge]) as client:
        await client.call_tool("confirm")
        assert seen == [None, None]


@both_owners
async def test_result_type_of_an_extension_passes_through_a_hook(owner: str) -> None:
    """SEP-3371: middleware keeps the fields of a result that it does not recognize."""
    voucher = {"resultType": "voucher", "code": "v-42", "expiresAt": None}

    async def issue(ctx: ServerRequestContext, call_next: CallNext) -> HandlerResult:
        return voucher

    server = shop(owner, recorder("on_call_tool", []), issue)
    sent: list[HandlerResult] = []

    async def record(message: MCPMessage, call_next: SendNext) -> CallToolResult:
        result = await call_next(message)
        sent.append({key: value for key, value in result.items() if key != "_meta"})
        return CallToolResult(content=[])

    async with Client(server, mode="2026-07-28", middleware=[record], validate_tool_results=False) as client:
        await client.call_tool("order")
        assert sent == [voucher]


async def test_applications_hook_refuses_a_request_before_later_middleware_and_extensions() -> None:
    """SDK-defined: an instance runs at its position in the list, and its `MCPError` reaches the client."""
    refusal = MCPError(403, "Staff only")

    class Refuse(MethodMiddleware):
        async def on_call_tool(
            self, ctx: ServerRequestContext, params: CallToolRequestParams, call_next: CallTool
        ) -> Result:
            raise refusal

    server = MCPServer(middleware=[Refuse(), never_called], extensions=[Example(middleware=[never_called])])

    async with Client(server, mode="2026-07-28") as client:
        with pytest.raises(MCPError) as error:
            await client.call_tool("order")
        assert error.value.error == refusal.error


@both_owners
async def test_invalid_params_are_the_clients_error_and_an_invalid_result_is_the_servers(owner: str) -> None:
    """SEP-3371: middleware does not bypass validation."""

    class WrongResult(MethodMiddleware):
        async def on_call_tool(
            self, ctx: ServerRequestContext, params: CallToolRequestParams, call_next: CallTool
        ) -> Result:
            return Result()

    async with connect(shop(owner, WrongResult())) as client:
        with pytest.raises(MCPError) as params:
            await client.request(Method("tools/call", types.RequestParams, Result), types.RequestParams())
        with pytest.raises(MCPError) as result:
            await client.call_tool("order")
        assert (params.value.code, result.value.code) == (types.INVALID_PARAMS, types.INTERNAL_ERROR)


def test_misspelt_hook_is_rejected_when_the_class_is_defined() -> None:
    """SDK-defined: an access check in a method that is not a hook would never run."""
    with pytest.raises(TypeError) as error:
        type("StaffOnly", (MethodMiddleware,), {"on_tool_call": never_called})

    assert str(error.value).partition(",")[0] == snapshot(
        "StaffOnly.on_tool_call is not a hook. The hooks are on_list_tools"
    )
