"""Regression coverage for the StreamableHTTP per-session response router."""

import anyio
import anyio.lowlevel
import pytest
from mcp_types import JSONRPCMessage, JSONRPCNotification, JSONRPCResponse
from sse_starlette import EventSourceResponse
from starlette.types import Message, Receive, Scope, Send

from mcp.server.streamable_http import (
    GET_STREAM_KEY,
    REQUEST_STREAM_BUFFER_SIZE,
    EventCallback,
    EventId,
    EventMessage,
    EventStore,
    StreamableHTTPServerTransport,
    StreamId,
)
from mcp.shared.message import SessionMessage


class _PrimingFailingStore(EventStore):
    async def store_event(self, stream_id: StreamId, message: JSONRPCMessage | None) -> EventId:
        raise RuntimeError("backend unavailable")

    async def replay_events_after(self, last_event_id: EventId, send_callback: EventCallback) -> StreamId | None:
        raise NotImplementedError


class _AsgiGet:
    scope: Scope = {
        "type": "http",
        "method": "GET",
        "path": "/mcp",
        "query_string": b"",
        "headers": [(b"accept", b"text/event-stream"), (b"mcp-session-id", b"sid")],
    }

    def __init__(self) -> None:
        self.started = anyio.Event()
        self.status: int | None = None

    async def receive(self) -> Message:
        await anyio.sleep_forever()
        raise AssertionError

    async def send(self, message: Message) -> None:
        if message["type"] == "http.response.start":
            self.status = message["status"]
            self.started.set()

    async def run(self, transport: StreamableHTTPServerTransport) -> None:
        await transport.handle_request(self.scope, self.receive, self.send)


@pytest.fixture
def delayed_first_response(monkeypatch: pytest.MonkeyPatch) -> tuple[anyio.Event, anyio.Event]:
    """Pause the first response before it schedules any SSE tasks."""
    entered, release = anyio.Event(), anyio.Event()
    respond = EventSourceResponse.__call__

    async def gated(response: EventSourceResponse, scope: Scope, receive: Receive, send: Send) -> None:
        if not entered.is_set():
            entered.set()
            await release.wait()
        await respond(response, scope, receive, send)

    monkeypatch.setattr(EventSourceResponse, "__call__", gated)
    return entered, release


@pytest.mark.anyio
async def test_second_get_conflicts_before_first_writer_starts(
    delayed_first_response: tuple[anyio.Event, anyio.Event],
) -> None:
    """SDK #3891: a GET owns the slot even before the SSE response schedules its writer."""
    transport = StreamableHTTPServerTransport(mcp_session_id="sid")
    first, second = _AsgiGet(), _AsgiGet()
    entered, release = delayed_first_response
    async with transport.connect(), anyio.create_task_group() as tg:
        with anyio.fail_after(5):
            tg.start_soon(first.run, transport)
            await entered.wait()
            tg.start_soon(second.run, transport)
            await second.started.wait()
            assert second.status == 409
            release.set()
            await first.started.wait()
            assert first.status == 200
            transport.close_standalone_sse_stream()


@pytest.mark.anyio
@pytest.mark.parametrize("exit_mode", ["disconnect", "exception", "cancellation"])
async def test_get_can_reconnect_after_early_exit(monkeypatch: pytest.MonkeyPatch, exit_mode: str) -> None:
    """SDK #3891: an SSE response that exits before starting its writer releases both stream ends."""
    transport = StreamableHTTPServerTransport(mcp_session_id="sid")
    first, retry = _AsgiGet(), _AsgiGet()
    respond = EventSourceResponse.__call__
    streams = transport._request_streams
    claimed = streams.get(GET_STREAM_KEY)
    startup = anyio.CancelScope()

    async def early_exit(response: EventSourceResponse, scope: Scope, receive: Receive, send: Send) -> None:
        nonlocal claimed
        if claimed is not None:
            await respond(response, scope, receive, send)
            return
        claimed = streams[GET_STREAM_KEY]
        if exit_mode == "exception":
            raise RuntimeError("SSE startup failed")
        if exit_mode == "cancellation":
            startup.cancel()
            await anyio.lowlevel.checkpoint()

    monkeypatch.setattr(EventSourceResponse, "__call__", early_exit)
    async with transport.connect(), anyio.create_task_group() as tg:
        with anyio.fail_after(5):
            with startup:
                await first.run(transport)
            assert GET_STREAM_KEY not in streams
            assert claimed is not None
            sender, receiver = claimed
            assert sender.statistics().open_send_streams == 0
            assert receiver.statistics().open_receive_streams == 0
            tg.start_soon(retry.run, transport)
            await retry.started.wait()
            assert retry.status == 200
            transport.close_standalone_sse_stream()


@pytest.mark.anyio
async def test_old_get_teardown_preserves_replacement(
    delayed_first_response: tuple[anyio.Event, anyio.Event],
) -> None:
    """SDK #3891: closing a pending GET allows a replacement that survives the old writer and response."""
    transport = StreamableHTTPServerTransport(mcp_session_id="sid")
    first, replacement, third = _AsgiGet(), _AsgiGet(), _AsgiGet()
    entered, release = delayed_first_response
    finished = anyio.Event()

    async def run_first() -> None:
        await first.run(transport)
        finished.set()

    async with transport.connect() as (_, write_stream), anyio.create_task_group() as tg:
        with anyio.fail_after(5):
            tg.start_soon(run_first)
            await entered.wait()
            # Keep the router blocked on the old stream as well as delaying its SSE writer.
            notification = JSONRPCNotification(jsonrpc="2.0", method="notifications/initialized")
            for _ in range(REQUEST_STREAM_BUFFER_SIZE + 1):
                await write_stream.send(SessionMessage(notification))
            await anyio.wait_all_tasks_blocked()
            assert transport._request_streams[GET_STREAM_KEY][0].statistics().tasks_waiting_send == 1
            # Queue the replacement before waking the blocked sender.
            tg.start_soon(replacement.run, transport)
            transport.close_standalone_sse_stream()
            await replacement.started.wait()
            assert replacement.status == 200
            assert GET_STREAM_KEY in transport._request_streams
            release.set()
            await finished.wait()
            tg.start_soon(third.run, transport)
            await third.started.wait()
            assert third.status == 409
            transport.close_standalone_sse_stream()


class _AsgiPost:
    """A one-shot POST driven straight at `handle_request`, capturing what the transport sends."""

    def __init__(self, body: bytes, headers: list[tuple[bytes, bytes]]) -> None:
        self.scope: Scope = {"type": "http", "method": "POST", "path": "/", "query_string": b"", "headers": headers}
        self.sent: list[Message] = []
        self._body = body
        self._body_sent = False

    async def receive(self) -> Message:
        if not self._body_sent:
            self._body_sent = True
            return {"type": "http.request", "body": self._body, "more_body": False}
        raise NotImplementedError

    async def send(self, message: Message) -> None:
        self.sent.append(message)


@pytest.mark.anyio
async def test_router_unconsumed_request_stream_does_not_block_siblings() -> None:
    """A response whose `sse_writer` is not yet receiving must not park the router (#1764).

    Drives the routing layer directly (the production race does not reproduce
    on loopback), so this pins the router semantics, not the call sites.
    """
    transport = StreamableHTTPServerTransport(mcp_session_id="sid", is_json_response_enabled=False)
    streams = transport._request_streams
    async with transport.connect() as (_read_stream, write_stream):
        # Model two concurrent POSTs at the point _handle_post_request has
        # registered the per-request stream but A's sse_writer has not yet
        # reached its first receive().
        streams["A"] = anyio.create_memory_object_stream[EventMessage](REQUEST_STREAM_BUFFER_SIZE)
        streams["B"] = anyio.create_memory_object_stream[EventMessage](REQUEST_STREAM_BUFFER_SIZE)
        a_send, a_recv = streams["A"]
        b_reader = streams["B"][1]
        b_received = anyio.Event()

        async def consume_b() -> None:
            async with b_reader:
                await b_reader.receive()
                b_received.set()

        async def server_writes() -> None:
            await write_stream.send(SessionMessage(JSONRPCResponse(jsonrpc="2.0", id="A", result={})))
            await write_stream.send(SessionMessage(JSONRPCResponse(jsonrpc="2.0", id="B", result={})))

        async with anyio.create_task_group() as tg:
            tg.start_soon(consume_b)
            tg.start_soon(server_writes)
            with anyio.fail_after(5):
                await b_received.wait()
            # A's response was buffered for its (late) consumer, not dropped.
            assert a_send.statistics().current_buffer_used == 1
            await a_recv.aclose()
            await a_send.aclose()


@pytest.mark.anyio
async def test_priming_store_failure_leaves_no_per_request_state() -> None:
    """`EventStore.store_event` raising on the priming row must not leak per-request entries."""
    transport = StreamableHTTPServerTransport(
        mcp_session_id=None,
        is_json_response_enabled=False,
        event_store=_PrimingFailingStore(),
    )

    post = _AsgiPost(
        b'{"jsonrpc":"2.0","id":"req-1","method":"tools/list","params":{}}',
        [
            (b"accept", b"application/json, text/event-stream"),
            (b"content-type", b"application/json"),
            (b"mcp-protocol-version", b"2025-11-25"),
        ],
    )

    async with transport.connect() as (read_stream, _write_stream):
        async with anyio.create_task_group() as tg:
            tg.start_soon(transport.handle_request, post.scope, post.receive, post.send)
            with anyio.fail_after(5):
                forwarded = await read_stream.receive()
            assert isinstance(forwarded, Exception)
        # handle_request has returned; connect()'s finally (which clears
        # _request_streams unconditionally) has not yet run.
        assert transport._request_streams == {}
        assert transport._sse_stream_writers == {}

    assert post.sent[0]["type"] == "http.response.start"
    assert post.sent[0]["status"] == 500
    body = b"".join(m.get("body", b"") for m in post.sent if m["type"] == "http.response.body")
    assert b"backend unavailable" not in body


@pytest.mark.anyio
async def test_json_post_answers_500_when_session_terminates_mid_request() -> None:
    """A JSON-mode POST whose session is torn down before the handler answers gets a 500, not a stall."""
    transport = StreamableHTTPServerTransport(mcp_session_id="sid", is_json_response_enabled=True)
    post = _AsgiPost(
        b'{"jsonrpc":"2.0","id":"req-1","method":"tools/list","params":{}}',
        [
            (b"accept", b"application/json"),
            (b"content-type", b"application/json"),
            (b"mcp-session-id", b"sid"),
            (b"mcp-protocol-version", b"2025-11-25"),
        ],
    )

    async with transport.connect() as (read_stream, _write_stream):
        async with anyio.create_task_group() as tg:
            tg.start_soon(transport.handle_request, post.scope, post.receive, post.send)
            with anyio.fail_after(5):
                await read_stream.receive()  # the request reached the session; the POST is parked
            await transport.terminate()

    assert post.sent[0]["type"] == "http.response.start"
    assert post.sent[0]["status"] == 500


@pytest.mark.anyio
async def test_notification_still_unread_when_session_terminates_is_answered_once() -> None:
    """A notification left waiting on a busy session keeps its 202 when that session ends (SDK-defined).

    Drives the transport with no server attached, so that nothing reads the notification.
    """
    transport = StreamableHTTPServerTransport(mcp_session_id="sid")
    post = _AsgiPost(
        b'{"jsonrpc":"2.0","method":"notifications/initialized"}',
        [
            (b"accept", b"application/json, text/event-stream"),
            (b"content-type", b"application/json"),
            (b"mcp-session-id", b"sid"),
        ],
    )

    with anyio.fail_after(5):
        async with transport.connect(), anyio.create_task_group() as tg:
            tg.start_soon(transport.handle_request, post.scope, post.receive, post.send)
            await anyio.wait_all_tasks_blocked()
            await transport.terminate()

    assert [message["status"] for message in post.sent if message["type"] == "http.response.start"] == [202]


@pytest.mark.anyio
async def test_terminated_transport_answers_404() -> None:
    """A request that still reaches a transport after its session was terminated is answered 404."""
    transport = StreamableHTTPServerTransport(mcp_session_id="sid")
    post = _AsgiPost(
        b'{"jsonrpc":"2.0","id":"req-1","method":"ping"}',
        [(b"accept", b"application/json, text/event-stream"), (b"content-type", b"application/json")],
    )
    async with transport.connect():
        await transport.terminate()
        await transport.handle_request(post.scope, post.receive, post.send)

    assert post.sent[0]["type"] == "http.response.start"
    assert post.sent[0]["status"] == 404
