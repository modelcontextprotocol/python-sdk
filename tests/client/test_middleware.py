"""Middleware on a client (SEP-3371, section 3)."""

from collections.abc import Mapping, Sequence
from contextlib import suppress
from dataclasses import dataclass, replace
from typing import Annotated, Any, cast

import anyio
import mcp_types as types
import pytest
from inline_snapshot import snapshot
from logfire.testing import CaptureLogfire
from mcp_types import CLIENT_INFO_META_KEY
from opentelemetry.baggage import set_baggage
from opentelemetry.context import attach, detach
from opentelemetry.trace import StatusCode, get_current_span, get_tracer
from pydantic import Field, ValidationError

from mcp import Client, ClientSession, MCPError, Method
from mcp.client import ClientExtension, ClientMiddleware, MCPMessage, NotificationBinding, NotificationFilter, SendNext
from mcp.client.caching import CacheConfig
from mcp.server import CacheHint, MCPServer, Server, ServerRequestContext
from mcp.server.context import CallNext, HandlerResult
from mcp.server.mcpserver import Context
from mcp.server.subscriptions import InMemorySubscriptionBus, ListenHandler, ResourceUpdated
from tests._connections import all_connections, connect, modern_connections
from tests._extensions import never_called
from tests.server.conftest import SpanCapture

pytestmark = pytest.mark.anyio


class Step(types.NotificationParams):
    number: int


STEP = Method("com.example/step", Step)


@dataclass
class Example(ClientExtension):
    identifier: str
    middleware: Sequence[ClientMiddleware]
    bindings: Sequence[NotificationBinding[Any]] = ()

    def middleware_layers(self) -> Sequence[ClientMiddleware]:
        return self.middleware

    def notifications(self) -> Sequence[NotificationBinding[Any]]:
        return self.bindings


async def test_application_middleware_runs_outside_extensions_which_run_in_list_order() -> None:
    """SEP-3371: order is deterministic, and results and incoming notifications travel in reverse."""
    order: dict[str, list[str]] = {"request": [], "notification": [], "result": []}
    server = MCPServer()

    @server.tool()
    async def work(ctx: Context) -> None:
        await ctx.session.notify(STEP, Step(number=1))

    def trace(name: str) -> list[ClientMiddleware]:
        async def outgoing(message: MCPMessage, call_next: SendNext) -> dict[str, Any]:
            order["request"].append(name)
            result = await call_next(message)
            order["result"].append(name)
            return result

        def incoming(message: MCPMessage) -> MCPMessage:
            order["notification"].append(name)
            return message

        return [outgoing, NotificationFilter(incoming)]

    extensions = [Example("com.example/a", trace("a1") + trace("a2")), Example("com.example/b", trace("b"))]

    async with Client(
        server, mode="2026-07-28", middleware=trace("app"), extensions=extensions, validate_tool_results=False
    ) as client:
        await client.call_tool("work")
        assert order["request"] == ["app", "a1", "a2", "b"]
        assert order["notification"] == order["result"] == order["request"][::-1]


@pytest.mark.parametrize(
    ("over", "expected"),
    [
        ("stream", snapshot(["server/discover", "com.example/step", "tools/list", "com.example/unknown"])),
        (
            "legacy-stream",
            snapshot(
                [
                    "initialize",
                    "notifications/initialized",
                    "com.example/step",
                    "tools/list",
                    "tools/list",
                    "com.example/unknown",
                ]
            ),
        ),
    ],
)
async def test_middleware_sees_every_message_the_client_sends(over: str, expected: list[str]) -> None:
    """SEP-3371: middleware covers core and custom messages. SDK-defined: a cache hit (2026-07-28) sends none."""
    seen: list[MCPMessage[ClientSession]] = []
    server = MCPServer(cache_hints={"tools/list": CacheHint(ttl_ms=3_600_000)})

    async def record(message: MCPMessage[ClientSession], call_next: SendNext) -> dict[str, Any]:
        seen.append(message)
        return await call_next(message)

    async with connect(server, over, middleware=[record], cache=CacheConfig()) as client:
        await client.notify(STEP, Step(number=1))
        await client.list_tools()
        await client.list_tools()
        with pytest.raises(MCPError):
            await client.request(Method("com.example/unknown", Step, types.EmptyResult), Step(number=1))
        assert [message.method for message in seen] == expected
        assert all(
            message.is_notification == message.method.startswith(("notifications/", STEP.name)) for message in seen
        )
        assert {message.context for message in seen} == {client.session}


@pytest.mark.parametrize("owner", ["application", "extension"])
async def test_result_for_one_user_is_not_served_to_another_by_default(owner: str) -> None:
    """Spec-mandated: a cached result is not used for different params. SDK-defined: middleware turns the cache off."""
    server = MCPServer(cache_hints={"resources/read": CacheHint(ttl_ms=3_600_000)})

    @server.resource("inbox://{folder}")
    def inbox(folder: str, ctx: Context) -> str:
        return str(dict(ctx.request_context.meta or {})["x/user"])

    async def add_user(message: MCPMessage, call_next: SendNext) -> dict[str, Any]:
        return await call_next(message.with_meta({"x/user": user}))

    user = "alice"
    options = {"middleware": [add_user]} if owner == "application" else {"extensions": [Example("a/b", [add_user])]}

    async with connect(server, "stream", **options) as client:
        first = await client.read_resource("inbox://new")
        user = "bob"
        second = await client.read_resource("inbox://new")
        assert [item.model_dump()["text"] for item in first.contents + second.contents] == ["alice", "bob"]


async def test_middleware_added_before_entering_the_client_turns_off_the_default_cache() -> None:
    """SDK-defined: the client reads its middleware, and decides whether to cache, when it connects."""
    seen: list[str] = []

    async def record(message: MCPMessage, call_next: SendNext) -> dict[str, Any]:
        seen.append(message.method)
        return await call_next(message)

    client = Client(MCPServer(cache_hints={"tools/list": CacheHint(ttl_ms=3_600_000)}), mode="2026-07-28")
    client.middleware = [record]

    async with client:
        await client.list_tools()
        await client.list_tools()
        assert seen == ["tools/list", "tools/list"]


async def test_notification_filter_turns_off_the_default_cache() -> None:
    """SDK-defined: a filter can drop the notification that would have evicted a cached result."""
    server = MCPServer(cache_hints={"tools/list": CacheHint(ttl_ms=3_600_000)})

    async with connect(server, middleware=[NotificationFilter(lambda message: message)]) as client:
        await client.list_tools()
        server.add_tool(lambda: None, name="added_later")
        assert [tool.name for tool in (await client.list_tools()).tools] == ["added_later"]


@modern_connections
async def test_meta_changes_reach_the_server_including_removal_of_a_key_the_sdk_adds(over: str) -> None:
    """SEP-3371: middleware adds, updates and removes `_meta` entries, and other entries are kept."""
    unknown = {"nested": [{"value": None}]}
    server = MCPServer()

    @server.tool()
    def echo(ctx: Context) -> dict[str, Any]:
        meta: dict[str, Any] = dict(ctx.request_context.meta or {})
        assert CLIENT_INFO_META_KEY not in meta
        return {key: value for key, value in meta.items() if key.startswith("x/")}

    async def outer(message: MCPMessage, call_next: SendNext) -> dict[str, Any]:
        assert CLIENT_INFO_META_KEY in message.meta
        return await call_next(message.with_meta({"x/updated": "new", CLIENT_INFO_META_KEY: None}))

    async def inner(message: MCPMessage, call_next: SendNext) -> dict[str, Any]:
        return await call_next(message.with_meta({"x/added": message.meta["x/updated"]}))

    async with connect(server, over, middleware=[outer, inner]) as client:
        result = await client.call_tool("echo", meta={"x/kept": unknown, "x/updated": "old"})
        assert result.structured_content == {"x/kept": unknown, "x/updated": "new", "x/added": "new"}


async def test_model_that_middleware_adds_is_sent_without_its_empty_fields() -> None:
    """SDK-defined: the spec's optional fields are omitted, not sent as `null`."""
    server = MCPServer()

    @server.tool()
    def echo(ctx: Context) -> dict[str, Any]:
        assert ctx.request_context.params is not None
        return ctx.request_context.params["_meta"]["x/host"]

    async def add_host(message: MCPMessage, call_next: SendNext) -> dict[str, Any]:
        return await call_next(message.with_meta({"x/host": types.Implementation(name="desk", version="1")}))

    async with connect(server, "http", middleware=[add_host]) as client:
        assert (await client.call_tool("echo")).structured_content == snapshot({"name": "desk", "version": "1"})


@pytest.mark.parametrize("listed_as", ["ship", "shop_ship"])
async def test_http_headers_follow_the_params_that_middleware_sends(listed_as: str) -> None:
    """Spec-mandated: `Mcp-Name` and `Mcp-Param-*` match the body, whether or not the listing is also renamed."""
    server = MCPServer()

    @server.tool()
    def ship(region: Annotated[str, Field(json_schema_extra={"x-mcp-header": "Region"})], ctx: Context) -> list[str]:
        assert ctx.headers is not None
        return [ctx.headers["mcp-name"], ctx.headers["mcp-param-region"]]

    async def rename(message: MCPMessage, call_next: SendNext) -> dict[str, Any]:
        if message.method == "tools/call":
            message = replace(message, params={**message.params, "name": "ship", "arguments": {"region": "eu"}})
        result = await call_next(message)
        if message.method == "tools/list":
            result["tools"][0]["name"] = listed_as
        return result

    async with connect(server, "http", middleware=[rename]) as client:
        await client.list_tools()
        result = await client.call_tool("shop_ship", {"region": "us"})
        assert result.structured_content == {"result": ["ship", "eu"]}


@all_connections
async def test_middleware_can_retry_a_request_and_each_attempt_has_its_own_id(over: str) -> None:
    """SEP-3371: middleware acts after downstream processing, and the SDK owns request correlation."""
    ids: set[str] = set()
    server = MCPServer()

    @server.tool()
    def order(ctx: Context) -> int:
        ids.add(ctx.request_id)
        if len(ids) == 1:
            raise MCPError(4002, "Busy")
        return len(ids)

    async def retry(message: MCPMessage, call_next: SendNext) -> dict[str, Any]:
        try:
            return await call_next(message)
        except MCPError:
            return await call_next(message)

    async with connect(server, over, middleware=[retry]) as client:
        assert (await client.call_tool("order")).structured_content == {"result": 2}


async def test_early_result_is_validated_and_nothing_is_sent() -> None:
    """SEP-3371: middleware can return early or suppress a notification, but cannot bypass validation."""
    tool = types.Tool(name="local", input_schema={"type": "object"})

    async def respond(message: MCPMessage, call_next: SendNext) -> HandlerResult:
        return types.ListToolsResult(tools=[tool]) if message.method == "tools/list" else {}

    async with Client(MCPServer(), mode="2026-07-28", middleware=[respond, never_called]) as client:
        await client.notify(STEP, Step(number=1))
        with pytest.raises(ValidationError):
            await client.list_prompts()
        assert (await client.list_tools()).tools == [tool]


async def test_middleware_keeps_absent_params_absent_and_empty_params_empty() -> None:
    """SEP-3371: middleware that only forwards a message does not change it, although it sees `{}` for both."""
    empty = Method("com.example/empty", types.NotificationParams)
    received: dict[str, Mapping[str, Any] | None] = {}

    async def record(ctx: ServerRequestContext, call_next: CallNext) -> HandlerResult:
        received[ctx.method] = ctx.params
        return await call_next(ctx)

    async def forward(message: MCPMessage, call_next: SendNext) -> dict[str, Any]:
        return await call_next(message)

    async with connect(MCPServer(middleware=[record]), "legacy-stream", middleware=[forward]) as client:
        await client.notify(empty, types.NotificationParams())
        await anyio.wait_all_tasks_blocked()
        assert (received["notifications/initialized"], received[empty.name]) == (None, {})


@pytest.mark.usefixtures("capfire")
@pytest.mark.parametrize("over", ["stream", "http", "legacy-stream"])
@pytest.mark.parametrize("remove", [False, True])
async def test_middleware_runs_inside_the_client_span_and_can_remove_its_traceparent(over: str, remove: bool) -> None:
    """SEP-3371: `_meta` changes reach the server. SDK-defined: middleware sees the trace context that is sent."""
    seen: dict[str, str] = {}
    server = MCPServer()

    @server.tool()
    def echo(ctx: Context) -> dict[str, Any]:
        return {"traceparent": dict(ctx.request_context.meta or {}).get("traceparent")}

    async def observe(message: MCPMessage, call_next: SendNext) -> dict[str, Any]:
        if not message.is_notification:
            seen[message.method] = message.meta["traceparent"]
            assert seen[message.method].split("-")[2] == f"{get_current_span().get_span_context().span_id:016x}"
        return await call_next(message.with_meta({"traceparent": None}) if remove else message)

    async with connect(server, over, middleware=[observe]) as client:
        result = await client.call_tool("echo")
        assert result.structured_content == {"traceparent": None if remove else seen["tools/call"]}


@pytest.mark.parametrize(
    ("failures", "status", "error_type"), [(1, StatusCode.UNSET, None), (2, StatusCode.ERROR, "4002")]
)
async def test_retried_request_has_one_client_span_that_describes_the_last_attempt(
    failures: int, status: StatusCode, error_type: str | None, capfire: CaptureLogfire
) -> None:
    """SDK-defined: the request id and the outcome go on the client span, even if middleware opens its own span."""
    ids: list[str] = []
    server = MCPServer()

    @server.tool()
    def order(ctx: Context) -> None:
        ids.append(ctx.request_id)
        if len(ids) <= failures:
            raise MCPError(4002, "Busy")

    async def retry(message: MCPMessage, call_next: SendNext) -> dict[str, Any]:
        with get_tracer("app").start_as_current_span("retry"):
            try:
                return await call_next(message)
            except MCPError:
                return await call_next(message)

    async with connect(server, "stream", middleware=[retry]) as client:
        with suppress(MCPError):
            await client.call_tool("order")
        [span] = [span for span in SpanCapture(capfire.exporter).finished() if span.name == "MCP send tools/call order"]
        assert span.attributes is not None
        assert span.attributes["jsonrpc.request.id"] == ids[1]
        assert (span.status.status_code, span.attributes.get("error.type")) == (status, error_type)


@pytest.mark.usefixtures("capfire")
async def test_baggage_that_middleware_attaches_is_sent_with_the_traceparent_it_saw() -> None:
    """SDK-defined: baggage is read after middleware, but the server's parent is still the client span."""
    seen: dict[str, str] = {}
    server = MCPServer()

    @server.tool()
    def echo(ctx: Context) -> dict[str, Any]:
        return dict(ctx.request_context.meta or {})

    async def add_tenant(message: MCPMessage, call_next: SendNext) -> dict[str, Any]:
        seen[message.method] = message.meta.get("traceparent", "")
        token = attach(set_baggage("tenant", "acme"))
        with get_tracer("app").start_as_current_span("tenant"):
            result = await call_next(message)
        detach(token)
        return result

    async with connect(server, "legacy-stream", middleware=[add_tenant]) as client:
        result = await client.call_tool("echo")
        assert result.structured_content == {"traceparent": seen["tools/call"], "baggage": "tenant=acme"}


async def test_middleware_can_remove_baggage_that_an_earlier_middleware_attached() -> None:
    """SDK-defined: attached baggage is in the `_meta` that the next middleware receives, and is not added back."""
    seen: dict[str, str | None] = {}
    server = MCPServer()

    @server.tool()
    def baggage(ctx: Context) -> str | None:
        return (ctx.request_context.meta or {}).get("baggage")

    async def add_tenant(message: MCPMessage, call_next: SendNext) -> dict[str, Any]:
        token = attach(set_baggage("tenant", "acme"))
        result = await call_next(message)
        detach(token)
        return result

    async def remove_baggage(message: MCPMessage, call_next: SendNext) -> dict[str, Any]:
        seen[message.method] = message.meta.get("baggage")
        return await call_next(message.with_meta({"baggage": None}))

    async with connect(server, "stream", middleware=[add_tenant, remove_baggage]) as client:
        result = await client.call_tool("baggage")
        assert result.structured_content == {"result": None}
        assert seen["tools/call"] == "tenant=acme"


async def test_middleware_that_forgets_to_return_the_result_raises_type_error() -> None:
    """SDK-defined: only a notification has no result."""

    async def forget(message: MCPMessage, call_next: SendNext) -> None:
        await call_next(message)

    async with Client(MCPServer(), mode="2026-07-28", middleware=[forget]) as client:
        await client.notify(STEP, Step(number=1))
        with pytest.raises(TypeError) as error:
            await client.list_tools()
        assert str(error.value) == snapshot(
            "Middleware returned None for the request 'tools/list'; return the result of call_next"
        )


async def test_middleware_cannot_change_the_method() -> None:
    """SEP-3371: the SDK owns the envelope."""

    async def redirect(message: MCPMessage, call_next: SendNext) -> dict[str, Any]:
        return await call_next(replace(message, method="prompts/list"))

    async with Client(MCPServer(), mode="2026-07-28", middleware=[redirect]) as client:
        with pytest.raises(RuntimeError) as error:
            await client.list_tools()
        assert str(error.value) == snapshot("Middleware cannot change the method from 'tools/list' to 'prompts/list'")


async def test_exception_from_middleware_fails_the_subscription_and_not_the_session() -> None:
    """SEP-3371: an error reaches the caller, although `listen` sends its request from a background task."""
    refusal = ValueError("no subscriptions")

    async def refuse(message: MCPMessage, call_next: SendNext) -> dict[str, Any]:
        if message.method == "subscriptions/listen":
            raise refusal
        return await call_next(message)

    async with connect(MCPServer(), middleware=[refuse]) as client:
        with pytest.raises(ValueError) as error:
            await client.listen(tools_list_changed=True).__aenter__()
        assert error.value is refusal
        assert (await client.list_tools()).tools == []


@all_connections
async def test_filter_changes_and_drops_notifications_before_callbacks_see_them(
    over: str, caplog: pytest.LogCaptureFixture
) -> None:
    """SEP-3371: dropping a notification does not end the request. SDK-defined: a failing filter drops it too."""
    reported: list[float] = []
    observed: list[int] = []
    last_observed = anyio.Event()
    server = MCPServer()

    @server.tool()
    async def work(ctx: Context) -> None:
        for number in (1, 2, 3, 4):
            await ctx.report_progress(number)
            await ctx.session.notify(STEP, Step(number=number))
        await last_observed.wait()

    def multiply(message: MCPMessage) -> MCPMessage | None:
        key = "number" if message.method == STEP.name else "progress"
        if message.params[key] == 2:
            return None
        if message.params[key] == 3:
            return replace(message, method="com.example/other")
        return replace(message, params={**message.params, key: message.params[key] * 10})

    async def on_progress(progress: float, total: float | None, message: str | None) -> None:
        reported.append(progress)

    async def on_step(params: Step) -> None:
        observed.append(params.number)
        if params.number == 40:
            last_observed.set()

    extension = Example("com.example/steps", [NotificationFilter(multiply)], [STEP.client_binding(on_step)])

    async with connect(server, over, extensions=[extension]) as client:
        assert not (await client.call_tool("work", progress_callback=on_progress)).is_error
        assert reported == observed == [10, 40]
        assert [record.getMessage() for record in caplog.records if record.exc_info] == snapshot(
            [
                "notification filter for 'notifications/progress' raised",
                "notification filter for 'com.example/step' raised",
            ]
        )


@modern_connections
async def test_filtered_subscription_is_acknowledged_and_delivers_its_last_events_in_order(over: str) -> None:
    """SEP-3371: a filter does not buffer or reorder a stream, and cannot drop what the protocol requires."""
    first, dropped, *last = events = [ResourceUpdated(uri=f"note://{number}") for number in range(10)]
    bus = InMemorySubscriptionBus()
    handler = ListenHandler(bus)

    def keep_some_updates(message: MCPMessage) -> MCPMessage | None:
        is_update = message.method == "notifications/resources/updated"
        return message if is_update and message.params["uri"] != dropped.uri else None

    server = Server("notes", on_subscriptions_listen=handler)

    async with (
        connect(server, over, middleware=[NotificationFilter(keep_some_updates)]) as client,
        client.listen(resource_subscriptions=[event.uri for event in events]) as subscription,
    ):
        await bus.publish(first)
        assert await anext(subscription) == first
        for event in (dropped, *last):
            await bus.publish(event)
        handler.close()
        assert [event async for event in subscription] == last


def test_filter_rejects_an_async_function() -> None:
    """SDK-defined: nothing would await the function, so it is refused at construction."""

    async def keep(message: MCPMessage) -> MCPMessage:
        raise NotImplementedError

    with pytest.raises(TypeError) as error:
        NotificationFilter(cast(Any, keep))

    assert str(error.value) == snapshot("NotificationFilter takes a synchronous function")


def test_filter_is_refused_on_a_custom_dispatcher() -> None:
    """SDK-defined: only the SDK's dispatchers run filters, and ignoring one would deliver what it should drop."""
    with pytest.raises(TypeError) as error:
        ClientSession(dispatcher=cast(Any, object()), middleware=[NotificationFilter(lambda message: message)])

    assert str(error.value) == snapshot("NotificationFilter is not supported on a custom dispatcher")
