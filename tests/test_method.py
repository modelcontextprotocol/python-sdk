"""Custom requests and notifications declared with `Method` (SEP-3371, section 2)."""

from collections.abc import Sequence
from typing import Any, assert_type, cast

import anyio
import mcp_types as types
import pytest
from inline_snapshot import snapshot
from mcp_types import INTERNAL_ERROR, INVALID_PARAMS, METHOD_NOT_FOUND
from mcp_types.methods import MONOLITH_NOTIFICATIONS, MONOLITH_REQUESTS
from pydantic import BaseModel, ValidationError

from mcp import Client, MCPError, Method, RequestTimeoutError
from mcp.client import ClientExtension, NotificationBinding, NotificationFilter
from mcp.server import MCPServer, Server, ServerRequestContext, apply_extensions
from mcp.server.context import CallNext, HandlerResult, ServerMiddleware
from mcp.server.extension import MethodBinding
from tests._connections import all_connections, connect
from tests._extensions import Example, never_called
from tests.interaction._connect import mounted_app

pytestmark = pytest.mark.anyio


class Query(types.RequestParams):
    search_text: str


class Matches(types.Result):
    names: list[str]


class Match(types.NotificationParams):
    name: str


SEARCH = Method("com.example/search", Query, Matches, name_param="searchText")
MATCHED = Method("com.example/matched", Match)
TEA = Query(search_text="tea")


def serve(*bindings: MethodBinding, middleware: Sequence[ServerMiddleware[Any]] = ()) -> MCPServer:
    return MCPServer("shop", extensions=[Example(bindings=bindings, middleware=middleware)])


@all_connections
async def test_request_returns_the_typed_result_and_reports_progress(over: str) -> None:
    """SEP-3371: an extension handles a custom request with typed params and a typed result."""
    reports: list[float] = []
    reported = anyio.Event()

    async def search(ctx: ServerRequestContext, params: Query) -> Matches:
        await ctx.session.report_progress(1)
        await reported.wait()
        return Matches(names=[params.search_text])

    async def on_progress(progress: float, total: float | None, message: str | None) -> None:
        reports.append(progress)
        reported.set()

    async with connect(serve(SEARCH.server_binding(search)), over) as client:
        result = await client.request(SEARCH, TEA, progress_callback=on_progress)
        assert assert_type(result, Matches).names == [TEA.search_text]
        assert reports == [1]


@all_connections
async def test_low_level_server_handles_a_method_without_an_extension(over: str) -> None:
    """SDK-defined: `add_method` serializes a result as an extension's binding does, and advertises nothing."""

    class BestMatch(types.Result):
        name: str | None

    async def best_match(ctx: ServerRequestContext, params: Query) -> BestMatch:
        return BestMatch(name=None)

    method = Method("com.example/best-match", Query, BestMatch)
    server = Server("shop")
    server.add_method(method, best_match)

    async with connect(server, over) as client:
        assert (await client.request(method, TEA)).name is None
        assert client.server_capabilities.extensions is None


@all_connections
async def test_client_notification_reaches_its_handler_through_middleware(over: str) -> None:
    """SEP-3371: an extension handles a custom notification, and middleware covers it."""
    received: list[tuple[str, str]] = []
    done = anyio.Event()

    async def matched(ctx: ServerRequestContext, params: Match) -> None:
        assert ctx.request_id is None and params.meta is not None
        received.append((params.name, params.meta["com.example/region"]))
        done.set()

    async def add_region(ctx: ServerRequestContext, call_next: CallNext) -> HandlerResult:
        return await call_next(ctx.with_meta({"com.example/region": "eu"}))

    server = serve(MATCHED.server_binding(matched), middleware=[add_region])

    async with connect(server, over) as client:
        await client.notify(MATCHED, Match(name="tea"))
        await done.wait()
        assert received == [("tea", "eu")]


@all_connections
async def test_server_notification_reaches_its_observer_before_the_request_ends(over: str) -> None:
    """SEP-3371: a server sends a custom notification, and a client extension receives typed params."""
    sent = Match(name="green tea")
    received: list[Match] = []
    observed = anyio.Event()

    async def search(ctx: ServerRequestContext, params: Query) -> Matches:
        await ctx.session.notify(MATCHED, sent)
        await observed.wait()
        return Matches(names=[])

    class Observer(ClientExtension):
        identifier = "com.example/search"

        async def matched(self, params: Match) -> None:
            received.append(params)
            observed.set()

        def notifications(self) -> Sequence[NotificationBinding[Any]]:
            return [MATCHED.client_binding(self.matched)]

    async with connect(serve(SEARCH.server_binding(search)), over, extensions=[Observer()]) as client:
        await client.request(SEARCH, TEA)
        assert received == [sent]


@all_connections
async def test_client_does_not_wait_for_a_notification_handler(over: str) -> None:
    """SDK-defined: a handler that never returns does not block `notify`, later requests or closing the client."""
    started = anyio.Event()

    async def matched(ctx: ServerRequestContext, params: Match) -> None:
        started.set()
        await anyio.sleep_forever()

    async with connect(serve(MATCHED.server_binding(matched)), over) as client:
        await client.notify(MATCHED, Match(name="tea"))
        await started.wait()
        assert (await client.list_tools()).tools == []


@all_connections
@pytest.mark.parametrize("layers", [0, 1])
async def test_none_is_sent_as_null_unless_it_is_the_fields_default(over: str, layers: int) -> None:
    """SDK-defined: nullable fields keep their value in params and results, at any depth and through middleware."""

    class Job(BaseModel):
        owner: str | None
        limit: int | None = 10
        note: str | None = None
        state: str = "queued"

    class Jobs(BaseModel):
        jobs: dict[str, list[Job]]

    method, updated = Method("com.example/echo", Jobs, Jobs), Method("com.example/updated", Jobs)
    jobs = Jobs(jobs={"today": [Job(owner=None, limit=None, note=None)]})
    notified: list[Any] = []

    async def echo(ctx: ServerRequestContext, params: Jobs) -> Jobs:
        await ctx.session.notify(updated, params)
        return params

    async def forward(ctx: ServerRequestContext, call_next: CallNext) -> HandlerResult:
        return await call_next(ctx)

    server = serve(method.server_binding(echo), middleware=[forward] * layers)
    record = NotificationFilter(lambda message: notified.append(message.params["jobs"]["today"]))

    async with connect(server, over, middleware=[record]) as client:
        assert await client.request(method, jobs) == jobs
        assert notified.pop() == snapshot([{"owner": None, "limit": None, "state": "queued"}])


async def test_name_param_is_sent_in_the_mcp_name_header() -> None:
    """SDK-defined: `name_param` does for a `Method` what `Request.name_param` does for `send_request`."""

    async def search(ctx: ServerRequestContext, params: Query) -> Matches:
        assert ctx.request is not None
        return Matches(names=[ctx.request.headers["mcp-name"]])

    async with connect(serve(SEARCH.server_binding(search)), "http") as client:
        assert (await client.request(SEARCH, TEA)).names == [TEA.search_text]


@pytest.mark.parametrize("name_header", [{}, {"mcp-name": "coffee"}], ids=["missing", "different"])
async def test_request_is_rejected_unless_its_mcp_name_header_matches(name_header: dict[str, str]) -> None:
    """Spec-mandated: headers match the body. SDK-defined: also after the application replaces the handler.

    This uses raw HTTP because `Client` always sends the right header.
    """
    server = Server("shop")
    apply_extensions(server, [Example(bindings=[SEARCH.server_binding(never_called)])])
    server.add_request_handler(SEARCH.name, Query, never_called)
    meta: dict[str, Any] = {types.PROTOCOL_VERSION_META_KEY: "2026-07-28", types.CLIENT_CAPABILITIES_META_KEY: {}}
    body = {"jsonrpc": "2.0", "id": 1, "method": SEARCH.name, "params": {"searchText": "tea", "_meta": meta}}
    headers = {"mcp-protocol-version": "2026-07-28", "mcp-method": SEARCH.name, **name_header}

    async with mounted_app(server) as (http, _):
        response = await http.post("/mcp", json=body, headers=headers)
        assert (response.status_code, response.json()["error"]["code"]) == (400, types.HEADER_MISMATCH)


async def test_request_fails_when_its_read_timeout_elapses() -> None:
    """SDK-defined: `read_timeout_seconds` applies to a custom request."""

    async def search(ctx: ServerRequestContext, params: Query) -> Matches:
        await anyio.sleep_forever()
        raise NotImplementedError

    async with connect(serve(SEARCH.server_binding(search))) as client:
        with pytest.raises(RequestTimeoutError) as error:
            await client.request(SEARCH, TEA, read_timeout_seconds=0)
        assert error.value.code == types.REQUEST_TIMEOUT


async def test_handler_replaced_by_the_application_keeps_the_methods_types() -> None:
    """SEP-3371: replacing a handler changes what a method does, within the registered types."""

    async def replacement(ctx: ServerRequestContext, params: Query) -> HandlerResult:
        return {"names": ["replaced"] if params.search_text else "not a list"}

    server = Server("shop")
    apply_extensions(server, [Example(bindings=[SEARCH.server_binding(never_called)])])
    server.add_request_handler(SEARCH.name, Query, replacement)

    async with connect(server) as client:
        assert (await client.request(SEARCH, TEA)).names == ["replaced"]
        with pytest.raises(MCPError) as bad_result:
            await client.request(SEARCH, Query(search_text=""))
        assert bad_result.value.code == INTERNAL_ERROR


async def test_invalid_params_are_rejected_before_any_extension_code_runs() -> None:
    """SEP-3371: params are validated, and middleware does not bypass validation."""
    server = serve(SEARCH.server_binding(never_called), middleware=[never_called])

    async with Client(server, mode="2026-07-28") as client:
        with pytest.raises(MCPError) as error:
            await client.request(Method(SEARCH.name, types.RequestParams, Matches), types.RequestParams())
        assert error.value.code == INVALID_PARAMS


async def test_validation_error_inside_a_handler_is_reported_as_an_internal_error() -> None:
    """SDK-defined: the params were valid, so failing to build the result is an internal error."""

    async def search(ctx: ServerRequestContext, params: Query) -> Matches:
        return Matches.model_validate({"names": "not a list"})

    async with connect(serve(SEARCH.server_binding(search))) as client:
        with pytest.raises(MCPError) as error:
            await client.request(SEARCH, TEA)
        assert error.value.code == INTERNAL_ERROR
        assert error.value.message == snapshot("Handler returned an invalid result")


@pytest.mark.parametrize("result", [{"names": "not a list"}, {"names": [], "resultType": "input_required"}])
async def test_server_does_not_send_a_result_outside_the_methods_type(result: dict[str, Any]) -> None:
    """SEP-3371: middleware cannot change a method's types. The spec limits `input_required` to core methods."""

    async def respond(ctx: ServerRequestContext, call_next: CallNext) -> HandlerResult:
        return result if ctx.method == SEARCH.name else await call_next(ctx)

    async with connect(serve(SEARCH.server_binding(never_called), middleware=[respond])) as client:
        with pytest.raises(MCPError) as error:
            await client.request(SEARCH, TEA)
        assert error.value.code == INTERNAL_ERROR


@pytest.mark.parametrize(
    ("result", "expected"),
    [({"names": "not a list"}, ValidationError), ({"names": [], "resultType": "input_required"}, RuntimeError)],
)
async def test_client_rejects_a_result_outside_the_methods_type(
    result: dict[str, Any], expected: type[Exception]
) -> None:
    """SEP-3371: the client validates the result even when the server does not."""

    async def search(ctx: ServerRequestContext, params: Query) -> HandlerResult:
        return result

    async with connect(serve(MethodBinding(SEARCH.name, Query, search))) as client:
        with pytest.raises(expected) as error:
            await client.request(SEARCH, TEA)
        assert error.type is expected


@pytest.mark.parametrize(
    ("over", "sent"), [("stream", {"meta", "ttl_ms", "cache_scope"}), ("legacy-stream", set[str]())]
)
async def test_cache_fields_are_sent_only_on_versions_that_define_them(over: str, sent: set[str]) -> None:
    """SDK-defined: like a core result, a custom `CacheableResult` has no cache fields before 2026-07-28."""
    method = Method("com.example/catalog", Query, types.CacheableResult)

    async def catalog(ctx: ServerRequestContext, params: Query) -> types.CacheableResult:
        return types.CacheableResult(ttl_ms=1000)

    async with connect(serve(method.server_binding(catalog)), over) as client:
        assert (await client.request(method, TEA)).model_fields_set == sent


async def test_methods_are_not_handled_outside_their_protocol_versions(caplog: pytest.LogCaptureFixture) -> None:
    """SDK-defined: on other versions the request is not found and the notification is ignored."""
    legacy = frozenset({"2025-11-25"})
    bindings = [method.server_binding(never_called, protocol_versions=legacy) for method in (SEARCH, MATCHED)]
    server = serve(*bindings, middleware=[never_called])

    async with Client(server, mode="2026-07-28") as client:
        await client.notify(MATCHED, Match(name="tea"))
        with pytest.raises(MCPError) as error:
            await client.request(SEARCH, TEA)
        assert error.value.code == METHOD_NOT_FOUND
        # Extension code that ran for the notification would have logged its `NotImplementedError`.
        assert [record for record in caplog.records if record.exc_info] == []


@pytest.mark.parametrize("name", ["tools/list", "roots/list", "notifications/cancelled", "notifications/message"])
def test_core_method_names_cannot_be_bound(name: str) -> None:
    """SEP-3371: an extension cannot reuse a core name, as a request or as a notification."""
    for register in (
        Method(name, Query, Matches).server_binding,
        Method(name, Match).server_binding,
        Method(name, Match).client_binding,
    ):
        with pytest.raises(ValueError) as error:
            register(never_called)
        assert str(error.value).removeprefix(repr(name)) == snapshot(
            " is a core method; use middleware to change what it does"
        )
    with pytest.raises(ValueError):
        MethodBinding(name, Query, never_called)
    with pytest.raises(ValueError):
        Server("shop").add_method(Method(name, Match), never_called)


def test_no_new_method_name_has_become_core() -> None:
    """SDK-defined: binding a core name raises, so a new one would break an installed extension that uses it.

    Before changing this count, make `Method`, `MethodBinding` and the runner treat the new name
    as core only on the protocol versions that define it.
    """
    assert len({*MONOLITH_REQUESTS, *MONOLITH_NOTIFICATIONS}) == 29


async def test_requests_and_notifications_cannot_be_used_in_place_of_each_other() -> None:
    """SDK-defined: code that is not type checked gets a `TypeError` rather than a message nobody handles."""
    request, notification = cast(Any, SEARCH), cast(Any, MATCHED)

    async def search(ctx: ServerRequestContext, params: Query) -> Matches:
        with pytest.raises(TypeError) as error:
            await ctx.session.notify(request, TEA)
        return Matches(names=[str(error.value)])

    with pytest.raises(TypeError):
        request.client_binding(never_called)
    async with connect(serve(SEARCH.server_binding(search))) as client:
        with pytest.raises(TypeError):
            await client.notify(request, TEA)
        with pytest.raises(TypeError):
            await client.request(notification, Match(name="tea"))
        assert (await client.request(SEARCH, TEA)).names == snapshot(
            ["'com.example/search' is a request, not a notification"]
        )
