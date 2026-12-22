"""Behaviour of the streamable-HTTP client transport itself, observed at the wire.

These tests connect a real `Client` to a real server over the in-process bridge, recording every
HTTP request the SDK client issues, so the assertions are about what the transport sends (headers,
methods, ordering) rather than what the protocol layer on top of it returns. The recording is the
wire-level instrument; the SDK client never exposes these details.
"""

import json
from collections.abc import AsyncIterator

import anyio
import httpx2
import mcp_types as types
import pytest
from inline_snapshot import snapshot
from mcp_types import (
    CONNECTION_CLOSED,
    INTERNAL_ERROR,
    INVALID_REQUEST,
    METHOD_NOT_FOUND,
    CallToolResult,
    ErrorData,
    ListToolsResult,
    TextContent,
    Tool,
)
from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import Receive, Scope, Send

from mcp import ConnectionClosedError, MCPError, SessionNotFoundError
from mcp.client.client import Client
from mcp.client.streamable_http import streamable_http_client
from mcp.server import MCPServer, Server, ServerRequestContext
from mcp.shared.message import ClientMessageMetadata
from tests.interaction._connect import BASE_URL, NO_DNS_REBINDING_PROTECTION, client_via_http, mounted_app
from tests.interaction._requirements import requirement
from tests.interaction.transports._bridge import StreamingASGITransport
from tests.interaction.transports._event_store import SequencedEventStore

pytestmark = pytest.mark.anyio


def _tooled_server() -> Server:
    """A low-level server with one echo tool, used by every test in this file."""

    async def list_tools(ctx: ServerRequestContext, params: types.PaginatedRequestParams | None) -> ListToolsResult:
        return ListToolsResult(tools=[Tool(name="echo", description="Echo text.", input_schema={"type": "object"})])

    async def call_tool(ctx: ServerRequestContext, params: types.CallToolRequestParams) -> CallToolResult:
        assert params.name == "echo"
        assert params.arguments is not None
        return CallToolResult(content=[TextContent(text=str(params.arguments["text"]))])

    return Server("echoer", on_list_tools=list_tools, on_call_tool=call_tool)


@pytest.fixture
async def recorded() -> AsyncIterator[list[httpx2.Request]]:
    """Connect a `Client` over a recording HTTP client, list tools, exit, and yield every request sent.

    The HTTP client carries one caller-supplied header (`x-trace`) so its propagation can be
    asserted; the recording captures the closing DELETE because it is read after the `Client` has
    fully exited.
    """
    requests: list[httpx2.Request] = []

    async def record(request: httpx2.Request) -> None:
        requests.append(request)

    async with mounted_app(_tooled_server(), on_request=record, headers={"x-trace": "abc"}) as (http, _):
        async with client_via_http(http) as client:
            result = await client.list_tools()
        assert [tool.name for tool in result.tools] == ["echo"]

    yield requests


def _after_initialize(recorded: list[httpx2.Request]) -> list[httpx2.Request]:
    """Every recorded request after the initialize POST (which carries no session yet)."""
    assert recorded[0].method == "POST"
    assert "mcp-session-id" not in recorded[0].headers
    return recorded[1:]


@requirement("client-transport:http:custom-client")
@requirement("client-transport:http:custom-headers")
async def test_the_client_uses_the_supplied_http_client_and_propagates_its_headers(
    recorded: list[httpx2.Request],
) -> None:
    """A caller-supplied `httpx2.AsyncClient` is used for every request and carries its own headers.

    The recording itself proves the supplied client is the one in use; the propagated header
    proves the SDK transport does not replace the caller's client configuration.
    """
    # Exact ordering past the first request is not guaranteed (the standalone GET stream is
    # scheduled concurrently with later POSTs), so methods are asserted as a multiset.
    assert sorted(request.method for request in recorded) == snapshot(["DELETE", "GET", "POST", "POST", "POST"])
    assert all(request.headers["x-trace"] == "abc" for request in recorded)


@requirement("client-transport:http:session-stored")
async def test_every_request_after_initialize_carries_the_issued_session_id(recorded: list[httpx2.Request]) -> None:
    """The session id from the initialize response is sent on every subsequent request."""
    session_ids = {request.headers["mcp-session-id"] for request in _after_initialize(recorded)}
    assert len(session_ids) == 1
    (session_id,) = session_ids
    assert session_id


@requirement("client-transport:http:protocol-version-stored")
@requirement("client-transport:http:protocol-version-header")
async def test_every_request_after_initialize_carries_the_negotiated_protocol_version(
    recorded: list[httpx2.Request],
) -> None:
    """The negotiated protocol version is sent on every subsequent request (and not on initialize)."""
    assert "mcp-protocol-version" not in recorded[0].headers
    versions = {request.headers["mcp-protocol-version"] for request in _after_initialize(recorded)}
    assert versions == snapshot({"2025-11-25"})


@requirement("client-transport:http:accept-header-post")
@requirement("client-transport:http:accept-header-get")
async def test_accept_headers_cover_the_response_representations_the_transport_handles(
    recorded: list[httpx2.Request],
) -> None:
    """POSTs accept both JSON and SSE; the standalone GET stream accepts SSE."""
    for request in recorded:
        if request.method == "POST":
            assert "application/json" in request.headers["accept"]
            assert "text/event-stream" in request.headers["accept"]
        if request.method == "GET":
            assert "text/event-stream" in request.headers["accept"]


@requirement("client-transport:http:no-reconnect-after-close")
async def test_closing_the_client_sends_delete_and_does_not_reconnect(recorded: list[httpx2.Request]) -> None:
    """Client teardown sends DELETE and issues no further requests (no resumption GET)."""
    assert recorded[-1].method == "DELETE"
    assert all("last-event-id" not in request.headers for request in recorded)


@requirement("client-transport:http:concurrent-streams")
async def test_concurrent_tool_calls_each_open_a_post_stream_and_receive_their_own_response() -> None:
    """Three tool calls issued at once each open their own POST stream and get the right answer."""
    requests: list[httpx2.Request] = []
    results: dict[int, CallToolResult] = {}

    async def record(request: httpx2.Request) -> None:
        requests.append(request)

    async with mounted_app(_tooled_server(), on_request=record) as (http, _), client_via_http(http) as client:

        async def call(n: int) -> None:
            results[n] = await client.call_tool("echo", {"text": str(n)})

        with anyio.fail_after(5):  # pragma: no branch
            async with anyio.create_task_group() as tg:  # pragma: no branch
                for n in (1, 2, 3):
                    tg.start_soon(call, n)

    assert results == snapshot(
        {
            1: CallToolResult(content=[TextContent(text="1")]),
            2: CallToolResult(content=[TextContent(text="2")]),
            3: CallToolResult(content=[TextContent(text="3")]),
        }
    )
    tools_call_posts = [r for r in requests if r.method == "POST" and b'"tools/call"' in r.content]
    assert len(tools_call_posts) == 3


@requirement("client-transport:http:sse-405-tolerated")
@requirement("client-transport:http:terminate-405-ok")
async def test_client_tolerates_405_on_get_and_delete() -> None:
    """A 405 on the standalone GET stream or the closing DELETE does not fail the connection."""
    server = _tooled_server()
    real_app = server.streamable_http_app(transport_security=NO_DNS_REBINDING_PROTECTION)

    async def filter_methods(scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["method"] in ("GET", "DELETE"):
            await send({"type": "http.response.start", "status": 405, "headers": []})
            await send({"type": "http.response.body", "body": b""})
            return
        await real_app(scope, receive, send)

    async with (
        server.session_manager.run(),
        httpx2.AsyncClient(transport=StreamingASGITransport(filter_methods), base_url=BASE_URL) as http_client,
    ):
        transport = streamable_http_client(f"{BASE_URL}/mcp", http_client=http_client)
        with anyio.fail_after(5):  # pragma: no branch
            async with Client(transport, mode="legacy") as client:  # pragma: no branch
                result = await client.list_tools()

    assert [tool.name for tool in result.tools] == ["echo"]


@requirement("client-transport:http:no-reconnect-after-response")
async def test_a_completed_post_stream_is_not_reconnected() -> None:
    """A POST stream that delivered its response closes without a resumption GET.

    With an event store the server stamps every SSE event with an ID, so the client transport has a
    Last-Event-ID it could resume from -- the test proves it does not, because the response arrived
    and the stream completed normally.
    """
    requests: list[httpx2.Request] = []

    async def record(request: httpx2.Request) -> None:
        requests.append(request)

    server = _tooled_server()
    async with (
        mounted_app(server, event_store=SequencedEventStore(), retry_interval=0, on_request=record) as (http, _),
        client_via_http(http) as client,
    ):
        with anyio.fail_after(5):
            result = await client.list_tools()

    assert [tool.name for tool in result.tools] == ["echo"]
    resumption_gets = [r for r in requests if r.method == "GET" and "last-event-id" in r.headers]
    assert resumption_gets == []


@requirement("client-transport:http:404-surfaces")
async def test_a_404_mid_session_surfaces_as_a_session_terminated_error() -> None:
    """A 404 in response to a request after initialization is reported to the caller as an MCP error.

    The spec says the client MUST start a new session in this situation; the SDK instead surfaces a
    `Session terminated` error to the caller. The spec's MUST is tracked at
    client-transport:http:session-404-reinitialize; this test pins the SDK's current behaviour.
    """
    server = _tooled_server()
    real_app = server.streamable_http_app(transport_security=NO_DNS_REBINDING_PROTECTION)
    initialize_seen = anyio.Event()

    async def first_post_then_404(scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["method"] == "POST" and initialize_seen.is_set():
            await send({"type": "http.response.start", "status": 404, "headers": []})
            await send({"type": "http.response.body", "body": b""})
            return
        if scope["type"] == "http" and scope["method"] == "POST":
            initialize_seen.set()
        await real_app(scope, receive, send)

    async with (
        server.session_manager.run(),
        httpx2.AsyncClient(transport=StreamingASGITransport(first_post_then_404), base_url=BASE_URL) as http_client,
    ):
        transport = streamable_http_client(f"{BASE_URL}/mcp", http_client=http_client)
        with anyio.fail_after(5):  # pragma: no branch
            async with Client(transport, mode="legacy") as client:  # pragma: no branch
                with pytest.raises(SessionNotFoundError) as exc_info:  # pragma: no branch
                    await client.list_tools()

    assert exc_info.value.error == snapshot(ErrorData(code=INVALID_REQUEST, message="Session terminated"))


@requirement("client-transport:http:404-surfaces")
async def test_a_session_the_server_has_ended_raises_session_not_found_and_a_new_client_recovers() -> None:
    """SDK-defined: the 404 raises `SessionNotFoundError`, carrying the error from the response body."""
    requests: list[httpx2.Request] = []

    async def record(request: httpx2.Request) -> None:
        requests.append(request)

    with anyio.fail_after(5):
        async with mounted_app(_tooled_server(), on_request=record) as (http, _):
            async with client_via_http(http) as client:
                before = await client.list_tools()
                await http.delete("/mcp", headers={"mcp-session-id": requests[-1].headers["mcp-session-id"]})
                with pytest.raises(SessionNotFoundError) as exc_info:
                    await client.list_tools()

            async with client_via_http(http) as client:  # pragma: no branch
                after = await client.list_tools()

    assert exc_info.value.error == snapshot(ErrorData(code=INVALID_REQUEST, message="Session not found"))
    assert after == before


@requirement("client-transport:http:404-surfaces")
async def test_a_404_for_a_request_without_a_session_id_is_a_plain_mcp_error() -> None:
    """SDK-defined: a stateless server issues no session ID, so there is no session to have lost."""

    async def misroute(request: httpx2.Request) -> None:
        if b"tools/list" in request.content:
            request.url = request.url.copy_with(path="/missing")

    with anyio.fail_after(5):
        async with (
            mounted_app(_tooled_server(), stateless_http=True, on_request=misroute) as (http, _),
            client_via_http(http) as client,
        ):
            with pytest.raises(MCPError) as exc_info:  # pragma: no branch
                await client.list_tools()

    assert type(exc_info.value) is MCPError
    assert exc_info.value.error == snapshot(ErrorData(code=METHOD_NOT_FOUND, message="Not Found"))


@requirement("client-transport:http:404-surfaces")
async def test_a_404_at_2026_is_a_plain_mcp_error_even_with_a_session_id_header() -> None:
    """SDK-defined: 2026-07-28 has no sessions, so the server ignores the header and its 404 means an unknown method."""
    statuses: list[int] = []

    async def record(response: httpx2.Response) -> None:
        statuses.append(response.status_code)

    with anyio.fail_after(5):
        async with (
            mounted_app(_tooled_server(), headers={"mcp-session-id": "forwarded"}, on_response=record) as (http, _),
            Client(streamable_http_client(f"{BASE_URL}/mcp", http_client=http), mode="2026-07-28") as client,
        ):
            with pytest.raises(MCPError) as exc_info:  # pragma: no branch
                await client.list_prompts()

    assert statuses == [404]
    assert type(exc_info.value) is MCPError
    assert exc_info.value.code == METHOD_NOT_FOUND


@requirement("client-transport:http:404-surfaces")
async def test_another_http_error_within_a_session_is_a_plain_mcp_error() -> None:
    """SDK-defined: only a 404 means the session is gone, though the server's 406 carries the same error code."""

    async def spoil_accept_header(request: httpx2.Request) -> None:
        if b"tools/list" in request.content:
            request.headers["accept"] = "text/html"

    with anyio.fail_after(5):
        async with (
            mounted_app(_tooled_server(), on_request=spoil_accept_header) as (http, _),
            client_via_http(http) as client,
        ):
            with pytest.raises(MCPError) as exc_info:  # pragma: no branch
                await client.list_tools()

    assert type(exc_info.value) is MCPError
    assert exc_info.value.code == INVALID_REQUEST


@requirement("protocol:error:connection-closed")
async def test_a_response_stream_that_ends_before_the_response_raises_connection_closed() -> None:
    """SDK-defined: ending the session mid-call closes the call's SSE stream with no response on it."""
    started = anyio.Event()
    requests: list[httpx2.Request] = []

    async def record(request: httpx2.Request) -> None:
        requests.append(request)

    async def call_tool(ctx: ServerRequestContext, params: types.CallToolRequestParams) -> CallToolResult:
        assert params.name == "block"
        started.set()
        await anyio.Event().wait()
        raise NotImplementedError

    async def end_session(http: httpx2.AsyncClient) -> None:
        await started.wait()
        await http.delete("/mcp", headers={"mcp-session-id": requests[-1].headers["mcp-session-id"]})

    with anyio.fail_after(5):
        async with (
            mounted_app(Server("blocker", on_call_tool=call_tool), on_request=record) as (http, _),
            client_via_http(http) as client,
            anyio.create_task_group() as tg,
        ):
            tg.start_soon(end_session, http)
            with pytest.raises(ConnectionClosedError) as exc_info:
                await client.call_tool("block", {})
            assert exc_info.value.error == snapshot(
                ErrorData(code=CONNECTION_CLOSED, message="SSE stream ended without a response")
            )


@requirement("protocol:error:connection-closed")
async def test_a_response_stream_that_cannot_be_resumed_raises_connection_closed() -> None:
    """SDK-defined: the server had accepted the call, so 404s while resuming it are not `SessionNotFoundError`."""
    resumable = anyio.Event()

    async def call_tool(ctx: ServerRequestContext, params: types.CallToolRequestParams) -> CallToolResult:
        assert params.name == "block"
        assert ctx.close_sse_stream is not None
        # Once the client has seen an event, it has an ID to resume from.
        await ctx.session.report_progress(1)
        await resumable.wait()
        await ctx.close_sse_stream()
        await anyio.Event().wait()
        raise NotImplementedError

    server = Server("blocker", on_call_tool=call_tool)

    async def on_progress(progress: float, total: float | None, message: str | None) -> None:
        resumable.set()

    async def lose_session(request: httpx2.Request) -> None:
        if "last-event-id" in request.headers:
            request.headers["mcp-session-id"] = "unknown"

    app = mounted_app(server, event_store=SequencedEventStore(), retry_interval=0, on_request=lose_session)
    with anyio.fail_after(5):
        async with app as (http, _), client_via_http(http) as client:
            with pytest.raises(ConnectionClosedError) as exc_info:
                await client.call_tool("block", {}, progress_callback=on_progress)
            assert exc_info.value.error == snapshot(
                ErrorData(code=CONNECTION_CLOSED, message="SSE stream ended and reconnection attempts were exhausted")
            )


def _keep_open_client(http: httpx2.AsyncClient, mode: str) -> Client:
    return Client(
        streamable_http_client(f"{BASE_URL}/mcp", http_client=http, keep_open_on_network_error=True), mode=mode
    )


@requirement("client-transport:http:network-error")
async def test_by_default_a_network_error_comes_out_of_the_client_block() -> None:
    """SDK-defined: the documented `except* httpx2.TransportError` around the block depends on this."""

    async def drop(request: httpx2.Request) -> None:
        if b"tools/list" in request.content:
            raise httpx2.ReadError("reset")

    with anyio.fail_after(5):
        async with mounted_app(_tooled_server(), on_request=drop) as (http, _):
            transport = streamable_http_client(f"{BASE_URL}/mcp", http_client=http)
            with pytest.RaisesGroup(httpx2.ReadError, flatten_subgroups=True):  # pragma: no branch
                async with Client(transport) as client:  # pragma: no branch
                    await client.list_tools()


@requirement("client-transport:http:network-error")
@pytest.mark.parametrize("mode", ["legacy", "auto"])
async def test_keep_open_on_network_error_fails_one_call_and_leaves_the_others_running(mode: str) -> None:
    """SDK-defined: that call raises from the `httpx2` error with no retry, and another call in flight completes."""
    dropped: list[httpx2.Request] = []
    started = anyio.Event()
    release = anyio.Event()
    reset = httpx2.ReadError("reset")
    server = MCPServer("flaky")

    @server.tool()
    async def slow() -> str:
        started.set()
        await release.wait()
        return "done"

    async def drop(request: httpx2.Request) -> None:
        if b"prompts/list" in request.content:
            dropped.append(request)
            raise reset

    async def lose_a_call(client: Client) -> None:
        await started.wait()
        with pytest.raises(ConnectionClosedError) as exc_info:
            await client.list_prompts()
        assert exc_info.value.error == snapshot(
            ErrorData(code=CONNECTION_CLOSED, message="HTTP request failed: ReadError")
        )
        assert exc_info.value.__cause__ is reset
        assert len(dropped) == 1
        release.set()

    with anyio.fail_after(5):
        async with (
            mounted_app(server, on_request=drop) as (http, _),
            _keep_open_client(http, mode) as client,
            anyio.create_task_group() as tg,
        ):
            tg.start_soon(lose_a_call, client)
            result = await client.call_tool("slow", {})
            assert result.structured_content == {"result": "done"}


@requirement("client-transport:http:network-error")
async def test_a_response_body_that_cannot_be_decoded_leaves_the_client_open() -> None:
    """SDK-defined: `DecodingError` counts as a network error, though it is not a `TransportError`."""

    async def mislabel(response: httpx2.Response) -> None:
        if b"tools/call" in response.request.content:
            response.headers["content-encoding"] = "gzip"

    with anyio.fail_after(5):
        async with (
            mounted_app(_tooled_server(), json_response=True, on_response=mislabel) as (http, _),
            _keep_open_client(http, "auto") as client,
        ):
            with pytest.raises(ConnectionClosedError) as exc_info:
                await client.call_tool("echo", {"text": "hi"})
            assert isinstance(exc_info.value.__cause__, httpx2.DecodingError)
            assert [tool.name for tool in (await client.list_tools()).tools] == ["echo"]


@requirement("client-transport:http:network-error")
async def test_a_network_error_while_resuming_a_request_leaves_the_client_open() -> None:
    """SDK-defined: a resumed request is a GET, and fails like a POST. Only the session takes a resumption token."""
    reset = httpx2.ReadError("reset")

    async def drop(request: httpx2.Request) -> None:
        if "last-event-id" in request.headers:
            raise reset

    with anyio.fail_after(5):
        async with (
            mounted_app(_tooled_server(), on_request=drop) as (http, _),
            _keep_open_client(http, "legacy") as client,
        ):
            with pytest.raises(ConnectionClosedError) as exc_info:
                await client.session.send_request(
                    types.ListToolsRequest(), ListToolsResult, metadata=ClientMessageMetadata(resumption_token="1")
                )
            assert exc_info.value.__cause__ is reset
            assert [tool.name for tool in (await client.list_tools()).tools] == ["echo"]


@requirement("client-transport:http:network-error")
async def test_network_errors_that_no_caller_is_waiting_for_leave_the_client_open() -> None:
    """SDK-defined: the caller gives up, then its cancellation notification and its POST both fail."""
    caller = anyio.CancelScope()
    notification_failed = anyio.Event()
    post_failed = anyio.Event()

    async def black_hole(request: httpx2.Request) -> None:
        if b"tools/call" in request.content:
            caller.cancel()
            await notification_failed.wait()
            post_failed.set()
            raise httpx2.ConnectTimeout("timed out")
        if b"notifications/cancelled" in request.content:
            notification_failed.set()
            raise httpx2.ConnectTimeout("timed out")

    async def abandoned_call(client: Client) -> None:
        with caller:
            await client.call_tool("echo", {"text": "hi"})

    with anyio.fail_after(5):
        async with (
            mounted_app(_tooled_server(), on_request=black_hole) as (http, _),
            _keep_open_client(http, "legacy") as client,
            anyio.create_task_group() as tg,
        ):
            tg.start_soon(abandoned_call, client)
            await post_failed.wait()
            assert [tool.name for tool in (await client.list_tools()).tools] == ["echo"]


@requirement("client-transport:http:network-error")
async def test_a_network_error_on_the_discover_probe_does_not_fall_back_to_initialize() -> None:
    """SDK-defined: connecting fails, where falling back would downgrade a 2026 server over one lost request."""
    methods: list[str] = []

    def refuse(request: httpx2.Request) -> httpx2.Response:
        methods.append(json.loads(request.content)["method"])
        raise httpx2.ConnectError("refused")

    with anyio.fail_after(5):
        async with httpx2.AsyncClient(transport=httpx2.MockTransport(refuse)) as http:
            with pytest.RaisesGroup(ConnectionClosedError, flatten_subgroups=True):  # pragma: no branch
                async with _keep_open_client(http, "auto"):
                    raise NotImplementedError

    assert methods == ["server/discover"]


class _CutStream(httpx2.AsyncByteStream):
    """A response's body, with `error` raised in place of its last chunk."""

    def __init__(self, response: httpx2.Response, error: Exception) -> None:
        assert isinstance(response.stream, httpx2.AsyncByteStream)
        self._body = response.stream
        self._error = error

    async def __aiter__(self) -> AsyncIterator[bytes]:
        chunks = [chunk async for chunk in self._body]
        yield b"".join(chunks[:-1])
        raise self._error

    async def aclose(self) -> None:
        await self._body.aclose()


@requirement("client-transport:http:network-error")
@pytest.mark.parametrize("resumption", ["unsupported", "rejected", "unreachable"])
async def test_a_call_whose_response_stream_is_lost_raises_from_the_last_network_error(resumption: str) -> None:
    """SDK-defined: the cause is the error that broke the stream, or a later one hit while resuming it."""
    reset = httpx2.ReadError("reset")
    refused = httpx2.ConnectError("refused")

    async def cut(response: httpx2.Response) -> None:
        if b"tools/list" in response.request.content:
            response.stream = _CutStream(response, reset)

    async def fail_resume(request: httpx2.Request) -> None:
        if "last-event-id" in request.headers:
            if resumption == "unreachable":
                raise refused
            request.headers["mcp-session-id"] = "unknown"

    store = None if resumption == "unsupported" else SequencedEventStore()
    app = mounted_app(_tooled_server(), event_store=store, retry_interval=0, on_request=fail_resume, on_response=cut)
    with anyio.fail_after(5):
        async with app as (http, _), _keep_open_client(http, "legacy") as client:
            with pytest.raises(ConnectionClosedError) as exc_info:
                await client.list_tools()
            assert exc_info.value.__cause__ is (refused if resumption == "unreachable" else reset)


@requirement("client-transport:http:network-error")
async def test_a_lost_discover_stream_fails_the_connect_only_with_keep_open_on_network_error() -> None:
    """SDK-defined: the setting treats it like any lost probe, and the default falls back to `initialize`."""

    async def cut(response: httpx2.Response) -> None:
        if b"server/discover" in response.request.content:
            # This SDK answers the probe with JSON, but a server may stream it.
            response.headers["content-type"] = "text/event-stream"
            response.stream = _CutStream(response, httpx2.ReadError("reset"))

    with anyio.fail_after(5):
        async with mounted_app(_tooled_server(), on_response=cut) as (http, _):
            async with Client(streamable_http_client(f"{BASE_URL}/mcp", http_client=http)) as client:
                assert client.protocol_version == "2025-11-25"
            with pytest.RaisesGroup(ConnectionClosedError, flatten_subgroups=True):  # pragma: no branch
                async with _keep_open_client(http, "auto"):
                    raise NotImplementedError


@requirement("client-transport:http:null-id-error")
async def test_a_null_id_error_in_a_200_json_response_fails_only_the_call_it_answers() -> None:
    """SDK-defined: the call whose POST got the error raises it, and another call in flight completes.

    An SDK server never sends this response, so a gateway in front of the server does.
    """
    started = anyio.Event()
    release = anyio.Event()
    server = MCPServer("upstream")

    @server.tool()
    async def slow() -> str:
        started.set()
        await release.wait()
        return "done"

    app = server.streamable_http_app(transport_security=NO_DNS_REBINDING_PROTECTION)
    error = ErrorData(code=INTERNAL_ERROR, message="upstream failed", data={"trace": "abc"})
    rejection = JSONResponse({"jsonrpc": "2.0", "id": None, "error": error.model_dump()}, status_code=200)

    async def gateway(scope: Scope, receive: Receive, send: Send) -> None:
        respond = rejection if Headers(scope=scope).get("mcp-name") == "rejected" else app
        await respond(scope, receive, send)

    results: list[CallToolResult] = []

    async def call_slow(client: Client) -> None:
        results.append(await client.call_tool("slow"))

    with anyio.fail_after(5):
        async with (
            server.session_manager.run(),
            httpx2.AsyncClient(transport=StreamingASGITransport(gateway)) as http,
            Client(streamable_http_client(f"{BASE_URL}/mcp", http_client=http)) as client,
            anyio.create_task_group() as tg,
        ):
            tg.start_soon(call_slow, client)
            await started.wait()
            with pytest.raises(MCPError) as exc_info:
                await client.call_tool("rejected")
            assert exc_info.value.error == error
            release.set()

    assert [result.content for result in results] == [[TextContent(text="done")]]


def _blocking_server(started: anyio.Event, cancelled: anyio.Event) -> Server:
    """A server whose `block` tool parks until cancelled; `echo` answers normally."""

    async def list_tools(ctx: ServerRequestContext, params: types.PaginatedRequestParams | None) -> ListToolsResult:
        return ListToolsResult(tools=[Tool(name=name, input_schema={"type": "object"}) for name in ("block", "echo")])

    async def call_tool(ctx: ServerRequestContext, params: types.CallToolRequestParams) -> CallToolResult:
        if params.name == "block":
            started.set()
            try:
                await anyio.Event().wait()  # parked until the client's abandonment cancels it
            except anyio.get_cancelled_exc_class():
                cancelled.set()
                raise
        assert params.name == "echo"
        return CallToolResult(content=[TextContent(text="ok")])

    return Server("blocker", on_list_tools=list_tools, on_call_tool=call_tool)


@requirement("client-transport:http:cancel-closes-stream")
async def test_at_2026_abandoning_a_call_closes_its_stream_and_posts_nothing() -> None:
    """At 2026-07-28, abandoning an in-flight call aborts that call's own POST - the server sees
    the disconnect and cancels exactly that handler - and no notifications/cancelled is POSTed.

    The follow-up echo call bounds the negative: POSTs leave the client's writer serially, so a
    cancel frame would have to appear before the echo's POST.
    """
    handler_started = anyio.Event()
    handler_cancelled = anyio.Event()
    requests: list[tuple[str, bytes]] = []

    async def record(request: httpx2.Request) -> None:
        requests.append((request.method, request.content))

    server = _blocking_server(handler_started, handler_cancelled)
    async with mounted_app(server, on_request=record) as (http, _):
        transport = streamable_http_client(f"{BASE_URL}/mcp", http_client=http)
        async with Client(transport, mode="2026-07-28") as client:
            await client.list_tools()  # settles the schema cache so the calls below add no refresh POST
            abandon = anyio.CancelScope()

            async def call_and_abandon() -> None:
                with abandon:
                    await client.call_tool("block", {})
                    raise NotImplementedError  # unreachable: the call never resolves

            async with anyio.create_task_group() as tg:
                tg.start_soon(call_and_abandon)
                with anyio.fail_after(5):
                    await handler_started.wait()
                abandon.cancel()
                with anyio.fail_after(5):
                    await handler_cancelled.wait()

            result = await client.call_tool("echo", {})
            assert result.content == [TextContent(text="ok")]

    wire = [(method, json.loads(body)["method"] if body else None) for method, body in requests]
    assert wire == snapshot([("POST", "tools/list"), ("POST", "tools/call"), ("POST", "tools/call")])


@requirement("client-transport:http:cancel-posts-frame")
async def test_at_2025_abandoning_a_call_posts_exactly_one_cancelled_frame() -> None:
    """At 2025-era revisions, abandoning an in-flight call POSTs one notifications/cancelled
    naming the abandoned request's id - the frame is the legacy HTTP spelling of cancellation,
    and it interrupts the server-side handler.
    """
    handler_started = anyio.Event()
    handler_cancelled = anyio.Event()
    requests: list[tuple[str, bytes]] = []

    async def record(request: httpx2.Request) -> None:
        requests.append((request.method, request.content))

    server = _blocking_server(handler_started, handler_cancelled)
    async with mounted_app(server, on_request=record) as (http, _):
        async with client_via_http(http) as client:
            abandon = anyio.CancelScope()

            async def call_and_abandon() -> None:
                with abandon:
                    await client.call_tool("block", {})
                    raise NotImplementedError  # unreachable: the call never resolves

            async with anyio.create_task_group() as tg:
                tg.start_soon(call_and_abandon)
                with anyio.fail_after(5):
                    await handler_started.wait()
                abandon.cancel()
                with anyio.fail_after(5):
                    await handler_cancelled.wait()
            # Let the abandoned call's late error response arrive and be dropped while the
            # client is still open, so teardown never races its delivery.
            await anyio.wait_all_tasks_blocked()

    posts = [json.loads(body) for method, body in requests if method == "POST" and body]
    block_calls = [p for p in posts if p.get("method") == "tools/call" and p["params"]["name"] == "block"]
    cancels = [p for p in posts if p.get("method") == "notifications/cancelled"]
    assert len(block_calls) == 1
    assert [c["params"]["requestId"] for c in cancels] == [block_calls[0]["id"]]
