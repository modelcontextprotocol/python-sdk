"""Extension middleware and `OutgoingMiddleware` on a server (SEP-3371, section 3)."""

import threading
from dataclasses import replace
from functools import partial
from typing import Any, Literal

import anyio
import mcp_types as types
import pytest
from inline_snapshot import snapshot
from mcp_types import INTERNAL_ERROR, INVALID_PARAMS
from pydantic_core import PydanticSerializationError

from mcp import Client, MCPError, Method
from mcp.client import ClientRequestContext, NotificationFilter
from mcp.server import (
    CacheHint,
    HandleNext,
    MCPMessage,
    MCPServer,
    OutgoingMiddleware,
    SendNext,
    Server,
    ServerRequestContext,
    apply_extensions,
)
from mcp.server.context import CallNext, HandlerResult, ServerMiddleware
from mcp.server.mcpserver import Context
from mcp.server.subscriptions import InMemorySubscriptionBus, ResourceUpdated
from tests._connections import all_connections, connect, modern_connections
from tests._extensions import Example, never_called

pytestmark = pytest.mark.anyio

STARTED = Method("com.example/started", types.NotificationParams)


def only(method: str, middleware: ServerMiddleware[Any]) -> ServerMiddleware[Any]:
    async def limited(ctx: ServerRequestContext, call_next: CallNext) -> HandlerResult:
        return await (middleware(ctx, call_next) if ctx.method == method else call_next(ctx))

    return limited


async def test_params_changed_by_extension_middleware_reach_later_layers_and_the_handler() -> None:
    """SEP-3371: each layer receives the params that the layer before it passed on."""

    async def get_prompt(ctx: ServerRequestContext, params: types.GetPromptRequestParams) -> types.GetPromptResult:
        return types.GetPromptResult(messages=[], description=params.name)

    async def rename(suffix: str, ctx: ServerRequestContext, call_next: CallNext) -> HandlerResult:
        assert ctx.params is not None
        return await call_next(replace(ctx, params={**ctx.params, "name": f"{ctx.params['name']}, {suffix}"}))

    server = Server("shop", on_get_prompt=get_prompt)
    apply_extensions(server, [Example(middleware=[partial(rename, "outer"), partial(rename, "inner")])])

    async with Client(server, mode="2026-07-28") as client:
        assert (await client.get_prompt("client")).description == snapshot("client, outer, inner")


async def test_extension_middleware_receives_a_dict_at_every_position() -> None:
    """SDK-defined: a model from the handler or from a later entry becomes a dict, and a notification gives `{}`."""
    seen: list[tuple[str, dict[str, Any]]] = []

    async def get_prompt(ctx: ServerRequestContext, params: types.GetPromptRequestParams) -> types.GetPromptResult:
        return types.GetPromptResult(messages=[], description="handler")

    async def record(ctx: ServerRequestContext, call_next: HandleNext) -> types.GetPromptResult:
        seen.append((ctx.method, await call_next(ctx)))
        return types.GetPromptResult(messages=[], description="middleware")

    server = Server("shop", on_get_prompt=get_prompt)
    apply_extensions(server, [Example(middleware=[record, record])])

    async with connect(server, "legacy-stream") as client:
        await client.get_prompt("greet")
        assert seen == snapshot(
            [
                ("notifications/initialized", {}),
                ("notifications/initialized", {}),
                ("prompts/get", {"description": "handler", "messages": [], "resultType": "complete"}),
                ("prompts/get", {"description": "middleware", "messages": [], "resultType": "complete"}),
            ]
        )


async def test_application_middleware_runs_outside_extensions_which_run_in_list_order() -> None:
    """SEP-3371: order is deterministic and independent of dependencies, and outgoing messages travel in reverse."""
    order: dict[str, list[str]] = {"request": [], "notification": [], "result": []}

    def trace(name: str) -> list[ServerMiddleware[Any]]:
        async def incoming(ctx: ServerRequestContext, call_next: CallNext) -> HandlerResult:
            order["request"].append(name)
            result = await call_next(ctx)
            order["result"].append(name)
            return result

        async def outgoing(message: MCPMessage, call_next: SendNext) -> HandlerResult:
            order["notification"].append(name)
            return await call_next(message)

        return [only("tools/call", incoming), OutgoingMiddleware(outgoing)]

    extensions = [
        Example("com.example/a", middleware=trace("a1") + trace("a2"), requires_extensions=["com.example/b"]),
        Example("com.example/b", middleware=trace("b")),
    ]
    server = MCPServer(extensions=extensions, middleware=trace("app"))
    server.middleware.extend(trace("app, added later"))

    @server.tool()
    async def work(ctx: Context) -> None:
        await ctx.session.notify(STARTED, types.NotificationParams())

    async with connect(server) as client:
        await client.call_tool("work")
        assert order["request"] == ["app", "app, added later", "a1", "a2", "b"]
        assert order["notification"] == order["result"] == order["request"][::-1]


@all_connections
@pytest.mark.parametrize("owner", ["application", "extension"])
async def test_meta_changes_reach_the_handler_and_the_client(over: str, owner: str) -> None:
    """SEP-3371: middleware adds, updates and removes `_meta`, also on nested objects, and other entries are kept."""
    unknown = {"nested": [{"value": None}]}

    async def call_tool(ctx: ServerRequestContext, params: types.CallToolRequestParams) -> types.CallToolResult:
        assert ctx.meta is not None and ctx.meta == params.meta
        received = {key: value for key, value in ctx.meta.items() if key.startswith("x/")}
        return types.CallToolResult(content=[types.TextContent(text="", _meta=received)])

    async def outer(ctx: ServerRequestContext, call_next: CallNext) -> HandlerResult:
        return await call_next(ctx.with_meta({"x/updated": "new", "x/removed": None, "progressToken": 1}))

    async def inner(ctx: ServerRequestContext, call_next: CallNext) -> HandlerResult:
        assert ctx.meta is not None
        result = await call_next(ctx.with_meta({"x/added": ctx.meta.get("x/updated")}))
        assert isinstance(result, dict)
        result["content"][0]["_meta"]["x/result"] = True
        return result

    server = Server("shop", on_call_tool=call_tool)
    middleware = [only("tools/call", outer), only("tools/call", inner)]
    if owner == "application":
        server.middleware.extend(middleware)
    else:
        apply_extensions(server, [Example(middleware=middleware)])

    async with connect(server, over, validate_tool_results=False) as client:
        result = await client.call_tool("echo", meta={"x/kept": unknown, "x/updated": "old", "x/removed": "old"})
        assert result.content[0].meta == {"x/kept": unknown, "x/updated": "new", "x/added": "new", "x/result": True}


async def test_application_middleware_that_replaces_the_params_keeps_ctx_meta() -> None:
    """SDK-defined: replacing the params keeps `ctx.meta`, and `with_meta` changes only the entries it is given."""

    async def replace_params(ctx: ServerRequestContext, call_next: CallNext) -> HandlerResult:
        return await call_next(replace(ctx, params={"name": "echo"}))

    async def add_region(ctx: ServerRequestContext, call_next: CallNext) -> HandlerResult:
        return await call_next(ctx.with_meta({"x/region": "eu"}))

    server = MCPServer(middleware=[only("tools/call", replace_params), only("tools/call", add_region)])

    @server.tool()
    def echo(ctx: Context) -> dict[str, Any]:
        return {"meta": ctx.request_context.meta, "params": ctx.request_context.params}

    async with connect(server, "legacy-stream") as client:
        assert (await client.call_tool("alias", meta={"x/user": "ada"})).structured_content == snapshot(
            {"meta": {"x/user": "ada", "x/region": "eu"}, "params": {"name": "echo", "_meta": {"x/region": "eu"}}}
        )


async def test_ctx_meta_follows_the_entries_that_an_extension_changes_in_the_params() -> None:
    """SEP-3371: `_meta` changes reach the handler. SDK-defined: what the application set on `ctx.meta` is kept."""

    async def verify(ctx: ServerRequestContext, call_next: CallNext) -> HandlerResult:
        return await call_next(replace(ctx, meta={**(ctx.meta or {}), "x/user": "verified"}))

    async def rewrite(ctx: ServerRequestContext, call_next: CallNext) -> HandlerResult:
        return await call_next(replace(ctx, params={"name": "echo", "_meta": {"x/user": "claimed", "x/region": "eu"}}))

    server = MCPServer(middleware=[verify], extensions=[Example(middleware=[only("tools/call", rewrite)])])

    @server.tool()
    def echo(ctx: Context) -> dict[str, Any]:
        return dict(ctx.request_context.meta or {})

    async with connect(server, "legacy-stream") as client:
        result = await client.call_tool("echo", meta={"x/user": "claimed", "x/region": "us", "x/removed": True})
        assert result.structured_content == snapshot({"x/user": "verified", "x/region": "eu"})


@pytest.mark.parametrize("params", [{"name": "echo"}, {"name": "echo", "_meta": {"x/checked": True}}])
async def test_entry_that_an_extension_removes_from_the_params_is_removed_from_ctx_meta(params: dict[str, Any]) -> None:
    """SEP-3371: a removal reaches the handler, also after `with_meta` and when all of `_meta` is removed."""

    async def redact(ctx: ServerRequestContext, call_next: CallNext) -> HandlerResult:
        return await call_next(replace(ctx.with_meta({"x/checked": True}), params=params))

    server = MCPServer(extensions=[Example(middleware=[only("tools/call", redact)])])

    @server.tool()
    def echo(ctx: Context) -> bool:
        return "x/secret" in (ctx.request_context.meta or {})

    async with connect(server) as client:
        assert (await client.call_tool("echo", meta={"x/secret": "key"})).structured_content == {"result": False}


async def test_application_middleware_can_remove_an_entry_from_the_params_and_keep_it_in_ctx_meta() -> None:
    """Pins a known difference from SEP-3371: as in 2.3, replacing the params there does not change `ctx.meta`."""

    async def hide_user(ctx: ServerRequestContext, call_next: CallNext) -> HandlerResult:
        assert ctx.meta is not None
        ctx.meta["x/user"] = "verified"
        return await call_next(replace(ctx, params={"name": "echo", "_meta": {}}))

    server = MCPServer(middleware=[only("tools/call", hide_user)])

    @server.tool()
    def echo(ctx: Context) -> dict[str, Any]:
        return dict(ctx.request_context.meta or {})

    async with connect(server, "legacy-stream") as client:
        assert (await client.call_tool("echo", meta={"x/user": "claimed"})).structured_content == {"x/user": "verified"}


@all_connections
async def test_value_that_is_not_json_fails_only_the_call_that_sends_it(over: str) -> None:
    """SDK-defined: on both sides the sender gets the exception, and the connection stays usable."""

    async def corrupt(message: MCPMessage, call_next: SendNext) -> HandlerResult:
        return await call_next(message.with_meta({"x/value": object()}) if message.method == STARTED.name else message)

    server = MCPServer(middleware=[OutgoingMiddleware(corrupt)])

    @server.tool()
    async def work(ctx: Context) -> None:
        await ctx.session.notify(STARTED, types.NotificationParams())

    async with connect(server, over, middleware=[corrupt]) as client:
        with pytest.raises(PydanticSerializationError):
            await client.notify(STARTED, types.NotificationParams())
        assert (await client.call_tool("work")).is_error
        assert (await client.list_prompts()).prompts == []


async def test_object_that_the_application_puts_in_meta_reaches_the_handler_uncopied() -> None:
    """SDK-defined: adding an extension does not copy objects, such as a lock, that are not JSON containers."""
    lock = threading.Lock()

    async def add_lock(ctx: ServerRequestContext, call_next: CallNext) -> HandlerResult:
        return await call_next(ctx.with_meta({"x/lock": lock}))

    server = MCPServer(middleware=[add_lock], extensions=[Example(middleware=[only("prompts/list", never_called)])])

    @server.tool()
    def has_lock(ctx: Context) -> bool:
        return dict(ctx.request_context.meta or {})["x/lock"] is lock

    async with connect(server) as client:
        assert (await client.call_tool("has_lock")).structured_content == {"result": True}


async def test_extension_changes_a_copy_of_the_dict_that_a_handler_returns() -> None:
    """SDK-defined: a change to one result cannot reach later requests through a dict the handler keeps."""
    listing: dict[str, Any] = {"prompts": []}

    async def list_prompts(ctx: ServerRequestContext, params: types.PaginatedRequestParams) -> HandlerResult:
        return listing

    async def add_prompt(ctx: ServerRequestContext, call_next: CallNext) -> HandlerResult:
        result = await call_next(ctx)
        assert isinstance(result, dict)
        result["prompts"].append({"name": "greet"})
        return result

    server = Server("shop")
    server.add_request_handler("prompts/list", types.PaginatedRequestParams, list_prompts)
    apply_extensions(server, [Example(middleware=[only("prompts/list", add_prompt)])])

    async with connect(server, "legacy-stream") as client:
        assert (await client.list_prompts()).prompts == [types.Prompt(name="greet")]
        assert listing == {"prompts": []}


@pytest.mark.parametrize(
    ("over", "expected"),
    [
        (
            "stream",
            snapshot(
                {
                    "_meta": {"io.modelcontextprotocol/serverInfo": {"name": "shop", "version": ""}},
                    "cacheScope": "private",
                    "resultType": "complete",
                    "tools": [],
                    "ttlMs": 1000,
                }
            ),
        ),
        ("legacy-stream", snapshot({"tools": []})),
    ],
)
async def test_early_result_from_an_extension_is_serialized_like_a_handlers(
    over: str, expected: dict[str, Any]
) -> None:
    """SEP-3371: returning early skips inner layers. SDK-defined: the result still fits the protocol version."""
    results: list[HandlerResult] = []

    async def record(ctx: ServerRequestContext, call_next: CallNext) -> HandlerResult:
        results.append(await call_next(ctx))
        return results[-1]

    async def respond(ctx: ServerRequestContext, call_next: CallNext) -> HandlerResult:
        return types.ListToolsResult(tools=[])

    server = MCPServer(
        "shop",
        middleware=[only("tools/list", record)],
        extensions=[Example(middleware=[only("tools/list", layer) for layer in (record, respond, never_called)])],
        cache_hints={"tools/list": CacheHint(ttl_ms=1000)},
    )

    async with connect(server, over) as client:
        await client.list_tools()
        seen_by_extension, seen_by_application = results
        assert seen_by_extension == snapshot(
            {"ttlMs": 1000, "cacheScope": "private", "tools": [], "resultType": "complete"}
        )
        assert seen_by_application == expected


@modern_connections
async def test_extension_can_ask_for_input_and_its_request_state_is_sealed(over: str) -> None:
    """SEP-3371: middleware on both sides takes part in intermediate results and the follow-up exchange."""
    states: list[str | None] = []

    async def confirm(ctx: ServerRequestContext, call_next: CallNext) -> HandlerResult:
        if (ctx.params or {}).get("requestState") != "confirmed":
            return types.InputRequiredResult(request_state="confirmed")
        return await call_next(ctx)

    server = MCPServer(extensions=[Example(middleware=[only("prompts/get", confirm)])])

    @server.prompt()
    def greet() -> str:
        return "hello"

    async def retry(message: MCPMessage, call_next: SendNext) -> dict[str, Any]:
        result = await call_next(message)
        if result["resultType"] != "input_required":
            return result
        states.append(result["requestState"])
        return await call_next(replace(message, params={**message.params, "requestState": states[-1]}))

    async with connect(server, over, middleware=[retry]) as client:
        assert (await client.get_prompt("greet")).messages[0].content == types.TextContent(text="hello")
        assert len(states) == 1 and states != ["confirmed"]


async def test_required_null_in_a_result_model_from_an_extension_reaches_the_client() -> None:
    """SDK-defined: a model that extension middleware returns is serialized like the result of a `Method`."""

    class Voucher(types.Result):
        result_type: Literal["voucher"] = "voucher"
        expires_at: str | None

    async def issue(ctx: ServerRequestContext, call_next: HandleNext) -> Voucher:
        return Voucher(expires_at=None)

    async def redeem(message: MCPMessage, call_next: SendNext) -> types.CallToolResult:
        return types.CallToolResult(content=[], structured_content=await call_next(message))

    server = MCPServer(extensions=[Example(middleware=[issue])])

    async with Client(server, mode="2026-07-28", middleware=[redeem], validate_tool_results=False) as client:
        assert (await client.call_tool("order")).structured_content["expiresAt"] is None


async def change_method(ctx: ServerRequestContext, call_next: CallNext) -> HandlerResult:
    return await call_next(replace(ctx, method="prompts/list"))


async def break_params(ctx: ServerRequestContext, call_next: CallNext) -> HandlerResult:
    return await call_next(replace(ctx, params={"cursor": 1}))


async def break_result(ctx: ServerRequestContext, call_next: CallNext) -> HandlerResult:
    return {"tools": "not a list"}


@pytest.mark.parametrize(
    ("middleware", "code", "message"),
    [
        (
            change_method,
            INTERNAL_ERROR,
            snapshot("Middleware cannot change the method from 'tools/list' to 'prompts/list'"),
        ),
        (break_params, INVALID_PARAMS, snapshot("Invalid request parameters")),
        (break_result, INTERNAL_ERROR, snapshot("Handler returned an invalid result")),
    ],
)
async def test_extension_cannot_change_a_method_or_its_types(
    middleware: ServerMiddleware[Any], code: int, message: str
) -> None:
    """SEP-3371: the SDK owns the envelope, and middleware does not bypass protocol validation."""
    server = MCPServer(extensions=[Example(middleware=[only("tools/list", middleware)])])

    async with connect(server, raise_exceptions=True) as client:
        with pytest.raises(MCPError) as error:
            await client.list_tools()
        assert (error.value.code, error.value.message) == (code, message)


async def test_extension_middleware_sees_core_notifications_with_or_without_a_handler() -> None:
    """SEP-3371: middleware covers core notifications. SDK-defined: not `initialize` or unknown notifications."""
    seen: list[str] = []

    async def initialized(ctx: ServerRequestContext, params: types.NotificationParams) -> None:
        seen.append("handler")

    async def record(ctx: ServerRequestContext, call_next: CallNext) -> HandlerResult:
        seen.append(ctx.method)
        return await call_next(ctx)

    server = Server("shop")
    server.add_notification_handler("notifications/initialized", types.NotificationParams, initialized)
    apply_extensions(server, [Example(middleware=[record])])

    async with connect(server, "legacy-stream") as client:
        cancelled = types.CancelledNotification(params=types.CancelledNotificationParams(request_id=99))
        await client.session.send_notification(cancelled)
        await client.notify(Method("tools/call", types.NotificationParams), types.NotificationParams())
        await client.session.send_ping()
        assert seen == snapshot(["notifications/initialized", "handler", "notifications/cancelled", "ping"])


@all_connections
async def test_error_passes_unchanged_through_middleware_on_both_sides(over: str) -> None:
    """SEP-3371: middleware sees an error as an exception and does not change how it propagates."""
    sold_out = types.ErrorData(code=4001, message="Sold out", data={"item": "tea"})
    seen: list[types.ErrorData] = []

    async def observe(ctx: Any, call_next: Any) -> HandlerResult:
        try:
            return await call_next(ctx)
        except MCPError as error:
            seen.append(error.error)
            raise

    server = MCPServer(extensions=[Example(middleware=[observe])])

    @server.tool()
    def order() -> None:
        raise MCPError.from_error_data(sold_out)

    async with connect(server, over, middleware=[observe]) as client:
        with pytest.raises(MCPError) as error:
            await client.call_tool("order")
        assert [*seen, error.value.error] == [sold_out] * 3


@all_connections
async def test_cancelling_a_request_ends_middleware_on_both_sides(over: str) -> None:
    """SEP-3371: cancellation ends every middleware through normal cleanup, and the connection stays usable."""
    blocked = anyio.Event()
    cancelled = {name: anyio.Event() for name in ("client", "incoming", "outgoing")}

    async def watch(name: str, ctx: Any, call_next: Any) -> HandlerResult:
        try:
            return await call_next(ctx)
        except anyio.get_cancelled_exc_class():
            cancelled[name].set()
            raise

    async def block(message: MCPMessage, call_next: SendNext) -> None:
        blocked.set()
        await anyio.Event().wait()

    layers = [partial(watch, "incoming"), OutgoingMiddleware(block), OutgoingMiddleware(partial(watch, "outgoing"))]
    server = MCPServer(extensions=[Example(middleware=layers)])

    @server.tool()
    async def work(ctx: Context) -> None:
        await ctx.session.notify(STARTED, types.NotificationParams())

    async with connect(server, over, middleware=[partial(watch, "client")]) as client:
        async with anyio.create_task_group() as tg:
            tg.start_soon(client.call_tool, "work")
            await blocked.wait()
            tg.cancel_scope.cancel()
        for event in cancelled.values():
            await event.wait()
        assert (await client.list_prompts()).prompts == []


@all_connections
async def test_outgoing_middleware_changes_and_drops_progress_without_reordering_it(over: str) -> None:
    """SEP-3371: middleware acts on each notification, and a slow one is not overtaken by a later one."""
    first_held = anyio.Event()
    received: list[tuple[float, str]] = []
    reported: list[float] = []

    async def annotate(message: MCPMessage[ServerRequestContext], call_next: SendNext) -> None:
        if message.params["progress"] == 1:
            first_held.set()
            # Gives the second report every chance to overtake this one.
            await anyio.wait_all_tasks_blocked()
        if message.params["progress"] != 3:
            await call_next(message.with_meta({"x/for": message.context.method}))

    server = MCPServer(middleware=[OutgoingMiddleware(annotate)])

    @server.tool()
    async def work(ctx: Context) -> None:
        async with anyio.create_task_group() as tg:
            tg.start_soon(ctx.report_progress, 1)
            await first_held.wait()
            await ctx.report_progress(2)
        await ctx.report_progress(3)
        await ctx.report_progress(4)

    def record(message: MCPMessage) -> MCPMessage:
        received.append((message.params["progress"], message.meta["x/for"]))
        return message

    async def on_progress(progress: float, total: float | None, message: str | None) -> None:
        reported.append(progress)

    async with connect(server, over, middleware=[NotificationFilter(record)]) as client:
        assert not (await client.call_tool("work", progress_callback=on_progress)).is_error
        await anyio.wait_all_tasks_blocked()
        assert received == [(1, "tools/call"), (2, "tools/call"), (4, "tools/call")]
        assert reported == [1, 2, 4]


@modern_connections
async def test_outgoing_middleware_acts_on_each_event_of_an_open_subscription(over: str) -> None:
    """SEP-3371: a stream is not buffered, dropping an event does not end it, and leaving it runs cleanup."""
    public, secret = ResourceUpdated(uri="note://public"), ResourceUpdated(uri="note://secret")
    cleaned_up = anyio.Event()

    async def clean_up(ctx: ServerRequestContext, call_next: CallNext) -> HandlerResult:
        try:
            return await call_next(ctx)
        finally:
            cleaned_up.set()

    async def hide_secret(message: MCPMessage, call_next: SendNext) -> None:
        # This does not forward the acknowledgement either, so the SDK has to.
        if message.params.get("uri") == public.uri:
            await call_next(message)

    bus = InMemorySubscriptionBus()
    extension = Example(middleware=[only("subscriptions/listen", clean_up), OutgoingMiddleware(hide_secret)])

    async with connect(MCPServer(subscriptions=bus, extensions=[extension]), over) as client:
        async with client.listen(resource_subscriptions=[public.uri, secret.uri]) as subscription:
            await bus.publish(secret)
            await bus.publish(public)
            assert await anext(subscription) == public
            assert not cleaned_up.is_set()
        await cleaned_up.wait()


async def test_outgoing_middleware_wraps_requests_to_a_legacy_client() -> None:
    """SDK-defined: before 2026-07-28 a server also sends requests, and middleware receives their results."""
    seen: list[tuple[str, bool, dict[str, Any]]] = []

    async def record(message: MCPMessage, call_next: SendNext) -> dict[str, Any]:
        result = await call_next(message)
        seen.append((message.method, message.is_notification, result))
        return {"action": "cancel"}

    server = MCPServer(middleware=[OutgoingMiddleware(record)])

    @server.tool()
    async def ask(ctx: Context) -> str:
        return (await ctx.session.elicit_form("Tea?", {"type": "object", "properties": {}})).action

    async def decline(context: ClientRequestContext, params: types.ElicitRequestParams) -> types.ElicitResult:
        return types.ElicitResult(action="decline")

    async with connect(server, "legacy-stream", elicitation_callback=decline) as client:
        assert (await client.call_tool("ask")).structured_content == {"result": "cancel"}
        assert seen == snapshot([("elicitation/create", False, {"action": "decline"})])


@all_connections
async def test_middleware_can_look_up_a_tool(over: str) -> None:
    """SDK-defined: `ctx.get_tool` returns a tool as `tools/list` describes it, also if middleware hides it."""
    found: list[types.Tool | None] = []

    async def look_up(ctx: ServerRequestContext, call_next: CallNext) -> HandlerResult:
        found.extend([await ctx.get_tool("greet"), await ctx.get_tool("unknown")])
        return await call_next(ctx)

    async def hide(ctx: ServerRequestContext, call_next: CallNext) -> HandlerResult:
        return types.ListToolsResult(tools=[])

    layers = [only("tools/call", look_up), only("tools/list", hide)]
    server = MCPServer(extensions=[Example(middleware=layers)])

    @server.tool()
    def other() -> str:
        raise NotImplementedError

    @server.tool(title="Greet")
    def greet(name: str) -> str:
        return f"Hello, {name}"

    async with connect(server, over) as client:
        assert (await client.call_tool("greet", {"name": "Ada"})).structured_content == {"result": "Hello, Ada"}
    tool, unknown = found
    assert tool is not None
    assert (tool.name, tool.title, list(tool.input_schema["properties"])) == ("greet", "Greet", ["name"])
    assert unknown is None


async def describe_tool(ctx: ServerRequestContext, params: types.GetPromptRequestParams) -> types.GetPromptResult:
    """A prompt that is the title of the tool with its name."""
    tool = await ctx.get_tool(params.name)
    return types.GetPromptResult(messages=[], description="No tool" if tool is None else tool.title)


@pytest.mark.parametrize(
    ("suffix", "message"),
    [
        ("", snapshot("gave up looking for tool 'greet' after 2 pages of tools/list")),
        ("+", snapshot("gave up looking for tool 'greet' after 100 pages of tools/list")),
    ],
)
async def test_looking_up_a_tool_ends_if_the_list_does_not(
    suffix: str, message: str, caplog: pytest.LogCaptureFixture
) -> None:
    """SDK-defined: a low-level server can return the same cursor again, or always a new one."""

    async def list_tools(
        ctx: ServerRequestContext, params: types.PaginatedRequestParams | None
    ) -> types.ListToolsResult:
        assert params is not None
        return types.ListToolsResult(tools=[], next_cursor=(params.cursor or "page") + suffix)

    async with Client(Server("shop", on_list_tools=list_tools, on_get_prompt=describe_tool)) as client:
        assert (await client.get_prompt("greet")).description == "No tool"
    assert [record.getMessage() for record in caplog.records if record.name == "mcp.server.runner"] == [message]


async def test_a_server_without_a_list_of_tools_has_no_tool() -> None:
    """SDK-defined."""
    async with Client(Server("shop", on_get_prompt=describe_tool)) as client:
        assert (await client.get_prompt("greet")).description == "No tool"


async def test_a_tool_is_found_in_a_list_that_is_a_dict() -> None:
    """SDK-defined: a low-level handler can return the wire format."""

    async def list_tools(ctx: ServerRequestContext, params: types.PaginatedRequestParams) -> dict[str, Any]:
        return {"tools": [{"name": "greet", "title": "Greet", "inputSchema": {"type": "object"}}]}

    server = Server("shop", on_get_prompt=describe_tool)
    server.add_request_handler("tools/list", types.PaginatedRequestParams, list_tools)
    async with Client(server) as client:
        assert (await client.get_prompt("greet")).description == "Greet"
