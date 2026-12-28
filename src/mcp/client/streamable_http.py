"""Implements StreamableHTTP transport for MCP clients."""

from __future__ import annotations as _annotations

import contextlib
import logging
import math
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass

import anyio
import anyio.lowlevel
import httpx2
from anyio.abc import TaskGroup
from httpx2 import EventSource, ServerSentEvent
from mcp_types import (
    CONNECTION_CLOSED,
    INTERNAL_ERROR,
    INVALID_REQUEST,
    METHOD_NOT_FOUND,
    PARSE_ERROR,
    ErrorData,
    JSONRPCError,
    JSONRPCMessage,
    JSONRPCNotification,
    JSONRPCRequest,
    JSONRPCResponse,
    RequestId,
    jsonrpc_message_adapter,
)
from mcp_types.version import MODERN_PROTOCOL_VERSIONS
from pydantic import ValidationError

from mcp.client._message_kind import MESSAGE_KIND_EXTENSION, message_kind
from mcp.client._transport import TransportStreams
from mcp.shared._compat import resync_tracer
from mcp.shared._context_streams import ContextReceiveStream, ContextSendStream, create_context_streams
from mcp.shared._error_metadata import ErrorMetadata
from mcp.shared._httpx_utils import (
    NO_INTERACTIVE_LOGIN,
    create_mcp_http_client,
    redirect_location,
    request_within_origin,
    sse_within_origin,
    stream_within_origin,
)
from mcp.shared._per_request_error import PerRequestError
from mcp.shared.exceptions import ConnectionClosedError, MCPError, SessionNotFoundError
from mcp.shared.inbound import MCP_PROTOCOL_VERSION_HEADER
from mcp.shared.jsonrpc_dispatcher import cancelled_request_id_from_params
from mcp.shared.message import ClientMessageMetadata, SessionMessage

logger = logging.getLogger(__name__)


# TODO(Marcelo): Put the TransportStreams in a module under shared, so we can import here.
SessionMessageOrError = SessionMessage | Exception
StreamWriter = ContextSendStream[SessionMessageOrError]
StreamReader = ContextReceiveStream[SessionMessage]

MCP_SESSION_ID = "mcp-session-id"
LAST_EVENT_ID = "last-event-id"

# Reconnection defaults
DEFAULT_RECONNECTION_DELAY_MS = 1000  # 1 second fallback when server doesn't provide retry
MAX_RECONNECTION_ATTEMPTS = 2  # Max retry attempts before giving up
DEFAULT_MAX_SSE_EVENT_SIZE = 1024 * 1024

_TERMINATION_GRACE_SECONDS = 5


class StreamableHTTPError(Exception):
    """Base exception for StreamableHTTP transport errors."""


class ResumptionError(StreamableHTTPError):
    """Raised when resumption request is invalid."""


def _unfollowed_redirect(response: httpx2.Response) -> str | None:
    """Describe a redirect `stream_within_origin` left unfollowed, or None if `response` is not one."""
    location = redirect_location(response)
    if location is None:
        return None
    if response.request.url.scheme == "https" and location.scheme == "http":
        return (
            f"Redirect to {location} not followed: it would downgrade this HTTPS endpoint to plain HTTP.\n"
            "The server is likely behind a TLS-terminating proxy whose forwarded headers it does not trust,\n"
            f"often combined with a trailing-slash difference. Try {location.copy_with(scheme='https')} instead, "
            "or fix the proxy settings."
        )
    return f"Redirect to {location} not followed; use that URL as the endpoint if it is the intended server"


@dataclass
class RequestContext:
    """Context for a request operation."""

    client: httpx2.AsyncClient
    session_id: str | None
    session_message: SessionMessage
    metadata: ClientMessageMetadata | None
    read_stream_writer: StreamWriter


@dataclass(slots=True)
class _InFlightPost:
    """A request POST in flight: its abort scope and the era it was sent under.

    `modern` is the negotiated-version cache as of this request's dequeue, so a
    later cancel frame is interpreted under the era the request actually ran
    with, not whatever the cache says by then.
    """

    scope: anyio.CancelScope
    modern: bool


class StreamableHTTPTransport:
    """StreamableHTTP client transport implementation."""

    def __init__(
        self,
        url: str,
        *,
        max_sse_event_size: int | None = DEFAULT_MAX_SSE_EVENT_SIZE,
        keep_open_on_network_error: bool = False,
    ) -> None:
        """Initialize the StreamableHTTP transport.

        Args:
            url: The endpoint URL.
            max_sse_event_size: Maximum bytes in one SSE event. None disables the limit.
            keep_open_on_network_error: If True, the transport stays open after a network error.
        """
        if max_sse_event_size is not None and max_sse_event_size <= 0:
            raise ValueError("max_sse_event_size must be positive or None")
        self.url = url
        self.max_sse_event_size = max_sse_event_size
        self._keep_open_on_network_error = keep_open_on_network_error
        self.session_id: str | None = None
        # Captured from each stamped message's metadata, synchronously in the
        # post_writer loop so the cache always reflects wire order (a POST task's
        # scheduling is arbitrary). Reused on outbound HTTP that carries no
        # per-message header (transport-internal GET/DELETE, and dispatcher-written
        # response/error POSTs that bypass the session's stamp), and consulted by
        # `_consume_modern_cancellation`. Cleared when an `initialize` message is
        # dequeued so a probe-stamped value cannot leak onto the handshake.
        self._protocol_version_header: str | None = None
        # Every request's POST runs inside one of these so an outbound
        # `notifications/cancelled` at 2026 can abort it; see
        # `_consume_modern_cancellation`. Keys are verbatim-typed ("1" is not 1).
        self._in_flight_posts: dict[RequestId, _InFlightPost] = {}
        self._post_succeeded: anyio.Event | None = None

    def _prepare_headers(self) -> dict[str, str]:
        """Build MCP-specific request headers for any outbound HTTP request.

        These are merged with the ``httpx2.AsyncClient`` defaults (these take
        precedence). The cached ``MCP-Protocol-Version`` is included whenever
        present so messages that don't pass through the session's stamp —
        response/error POSTs, legacy cancel frames, transport-internal
        GET/DELETE — still carry the negotiated version. Per-message headers
        are layered on top by the caller.
        """
        headers: dict[str, str] = {
            "accept": "application/json, text/event-stream",
            "content-type": "application/json",
        }
        if self.session_id:
            headers[MCP_SESSION_ID] = self.session_id
        if self._protocol_version_header:
            headers[MCP_PROTOCOL_VERSION_HEADER] = self._protocol_version_header
        return headers

    def _is_initialization_request(self, message: JSONRPCMessage) -> bool:
        """Check if the message is an initialization request."""
        return isinstance(message, JSONRPCRequest) and message.method == "initialize"

    def _is_initialized_notification(self, message: JSONRPCMessage) -> bool:
        """Check if the message is an initialized notification."""
        return isinstance(message, JSONRPCNotification) and message.method == "notifications/initialized"

    def _maybe_extract_session_id_from_response(self, response: httpx2.Response) -> None:
        """Extract and store session ID from response headers."""
        new_session_id = response.headers.get(MCP_SESSION_ID)
        if new_session_id:
            self.session_id = new_session_id
            logger.info(f"Received session ID: {self.session_id}")

    async def _handle_sse_event(
        self,
        sse: ServerSentEvent,
        read_stream_writer: StreamWriter,
        original_request_id: RequestId | None = None,
        resumption_callback: Callable[[str], Awaitable[None]] | None = None,
    ) -> bool:
        """Handle an SSE event, returning True if the response is complete."""
        if sse.event == "message":
            # Handle priming events (empty data with ID) for resumability
            if not sse.data:
                # Call resumption callback for priming events that have an ID
                if sse.id and resumption_callback:
                    await resumption_callback(sse.id)
                return False
            try:
                message = jsonrpc_message_adapter.validate_json(sse.data, by_name=False)
            except Exception as exc:  # pragma: lax no cover
                logger.exception("Error parsing SSE message")
                if original_request_id is not None:
                    error_data = ErrorData(code=PARSE_ERROR, message=f"Failed to parse SSE message: {exc}")
                    error_msg = SessionMessage(JSONRPCError(jsonrpc="2.0", id=original_request_id, error=error_data))
                    try:
                        await read_stream_writer.send(error_msg)
                    except (anyio.ClosedResourceError, anyio.BrokenResourceError):
                        logger.debug("SSE read stream closed; dropping parse error response")
                    return True
                try:
                    await read_stream_writer.send(exc)
                except (anyio.ClosedResourceError, anyio.BrokenResourceError):
                    logger.debug("SSE read stream closed; dropping parse error")
                return False

            logger.debug("SSE message: %s", message)

            # If this is a response and we have original_request_id, replace it
            if original_request_id is not None and isinstance(message, JSONRPCResponse | JSONRPCError):
                message.id = original_request_id

            session_message = SessionMessage(message)
            try:
                await read_stream_writer.send(session_message)
            except (anyio.ClosedResourceError, anyio.BrokenResourceError):
                # Forwarding to a closed read stream is not a parse failure: the message
                # arrived intact, but the caller cancelled or tore down the stream.
                logger.debug("SSE message arrived after read stream closed; dropping message")
                return isinstance(message, JSONRPCResponse | JSONRPCError)

            # Call resumption token callback if we have an ID
            if sse.id and resumption_callback:
                await resumption_callback(sse.id)

            # If this is a response or error return True indicating completion
            # Otherwise, return False to continue listening
            return isinstance(message, JSONRPCResponse | JSONRPCError)
        else:  # pragma: no cover
            logger.warning(f"Unknown SSE event: {sse.event}")
            return False

    async def handle_get_stream(self, client: httpx2.AsyncClient, read_stream_writer: StreamWriter) -> None:
        """Handle GET stream for server-initiated messages with auto-reconnect."""
        last_event_id: str | None = None
        retry_interval_ms: int | None = None
        attempt: int = 0
        restarted = False

        while attempt < MAX_RECONNECTION_ATTEMPTS:  # pragma: no branch
            self._post_succeeded = anyio.Event()
            try:
                if not self.session_id:
                    return

                headers = self._prepare_headers()
                if last_event_id:
                    headers[LAST_EVENT_ID] = last_event_id

                async with sse_within_origin(
                    client, self.url, headers=headers, max_event_size=self.max_sse_event_size
                ) as event_source:
                    if (redirect := _unfollowed_redirect(event_source.response)) is not None:
                        # The same GET would be redirected again, so retrying cannot help.
                        logger.warning(f"GET stream not opened: {redirect}")
                        return
                    if event_source.response.status_code == 405:
                        logger.debug("GET stream not opened: server does not offer one")
                        return
                    event_source.response.raise_for_status()
                    logger.debug("GET SSE connection established")
                    restarted = False

                    async for sse in event_source:
                        # Track last event ID for reconnection
                        if sse.id:
                            last_event_id = sse.id
                        # Track retry interval from server
                        if sse.retry is not None:
                            retry_interval_ms = sse.retry

                        await self._handle_sse_event(sse, read_stream_writer)

                    # Stream ended normally (server closed) - reset attempt counter
                    attempt = 0

            except PerRequestError as exc:
                logger.debug("GET stream error: %s", exc)  # A traceback could contain tokens.
                attempt += 1
                if attempt == MAX_RECONNECTION_ATTEMPTS and not restarted:
                    await self._post_succeeded.wait()  # Start again when a POST shows that authorization works.
                    attempt, restarted = 0, True
                    continue
            except Exception:
                logger.debug("GET stream error", exc_info=True)
                attempt += 1

            if attempt >= MAX_RECONNECTION_ATTEMPTS:
                logger.debug(f"GET stream max reconnection attempts ({MAX_RECONNECTION_ATTEMPTS}) exceeded")
                return

            # Wait before reconnecting
            delay_ms = retry_interval_ms if retry_interval_ms is not None else DEFAULT_RECONNECTION_DELAY_MS
            logger.info(f"GET stream disconnected, reconnecting in {delay_ms}ms...")
            await anyio.sleep(delay_ms / 1000.0)

    async def _handle_resumption_request(self, ctx: RequestContext) -> None:
        """Handle a resumption request using GET with SSE."""
        headers = self._prepare_headers()
        if ctx.metadata and ctx.metadata.resumption_token:
            headers[LAST_EVENT_ID] = ctx.metadata.resumption_token
        else:
            raise ResumptionError("Resumption request requires a resumption token")  # pragma: no cover

        # Extract original request ID to map responses
        original_request_id = None
        if isinstance(ctx.session_message.message, JSONRPCRequest):  # pragma: no branch
            original_request_id = ctx.session_message.message.id

        async with sse_within_origin(
            ctx.client, self.url, headers=headers, max_event_size=self.max_sse_event_size
        ) as event_source:
            if (redirect := _unfollowed_redirect(event_source.response)) is not None:
                logger.warning(redirect)
                assert original_request_id is not None
                await self._resolve_abandoned_request(
                    ctx.read_stream_writer, original_request_id, redirect, code=INVALID_REQUEST
                )
                return
            event_source.response.raise_for_status()
            logger.debug("Resumption GET SSE connection established")

            try:
                async for sse in event_source:  # pragma: no branch
                    is_complete = await self._handle_sse_event(
                        sse,
                        ctx.read_stream_writer,
                        original_request_id,
                        ctx.metadata.on_resumption_token_update if ctx.metadata else None,
                    )
                    if is_complete:
                        await event_source.response.aclose()
                        break
            except httpx2.SSEError as exc:
                assert original_request_id is not None
                await self._resolve_abandoned_request(
                    ctx.read_stream_writer, original_request_id, f"SSE stream failed: {exc}"
                )

    def _consume_modern_cancellation(self, session_message: SessionMessage) -> bool:
        """Translate an outbound `notifications/cancelled` at 2026; True means "do not POST".

        The 2026 wire defines no client-to-server notifications over streamable
        HTTP: closing a request's response stream IS its cancellation signal.
        The dispatcher still emits the courtesy frame as its abandon signal
        (every outbound cancel names one of our own request ids - the spec
        forbids cancelling a request the sender did not issue), so this
        transport translates it: when the named request's POST is in flight,
        that POST's own recorded era decides - abort-and-swallow at 2026, POST
        the frame below it (where the frame is the signal and a disconnect
        explicitly is not). With no POST to consult, the cached negotiated
        version decides; at 2026 the frame is swallowed even unmatched, so a
        late cancel racing the response cannot leak onto the wire.
        """
        message = session_message.message
        if not (isinstance(message, JSONRPCNotification) and message.method == "notifications/cancelled"):
            return False
        request_id = cancelled_request_id_from_params(message.params)
        post = self._in_flight_posts.get(request_id) if request_id is not None else None
        if post is not None:
            if not post.modern:
                return False
            logger.debug("aborting in-flight POST for cancelled request %r", request_id)
            post.scope.cancel()
            return True
        return self._protocol_version_header in MODERN_PROTOCOL_VERSIONS

    async def _run_request_post(
        self,
        post_fn: Callable[[], Awaitable[None]],
        post: _InFlightPost,
        request_id: RequestId,
    ) -> None:
        """Run one request's POST inside its abort scope (see `_consume_modern_cancellation`)."""
        try:
            with post.scope:
                await post_fn()
        finally:
            # Identity-guarded: a reused id may already have a successor
            # registered while this task unwinds - popping by key alone would
            # evict the live entry and leave the new POST unabortable.
            if self._in_flight_posts.get(request_id) is post:
                del self._in_flight_posts[request_id]

    async def _handle_post_request(self, ctx: RequestContext) -> None:
        """Handle a POST request with response processing."""
        message = ctx.session_message.message
        headers = self._prepare_headers()
        if ctx.metadata is not None and ctx.metadata.headers is not None:
            headers.update(ctx.metadata.headers)

        async with stream_within_origin(
            ctx.client,
            "POST",
            self.url,
            json=message.model_dump(by_alias=True, mode="json", exclude_unset=True),
            headers=headers,
            extensions={MESSAGE_KIND_EXTENSION: message_kind(message)},
        ) as response:
            if self._post_succeeded and response.is_success and "Authorization" in response.request.headers:
                self._post_succeeded.set()

            if response.status_code == 202:
                logger.debug("Received 202 Accepted")
                if isinstance(message, JSONRPCRequest):
                    # A request's response arrives on this POST's body; 202 says
                    # none will follow. Resolve rather than park the caller forever.
                    await self._resolve_abandoned_request(
                        ctx.read_stream_writer,
                        message.id,
                        "server answered a request with 202 Accepted",
                        code=INVALID_REQUEST,
                    )
                return

            if (redirect := _unfollowed_redirect(response)) is not None:
                logger.warning(redirect)
                if isinstance(message, JSONRPCRequest):
                    await self._resolve_abandoned_request(
                        ctx.read_stream_writer, message.id, redirect, code=INVALID_REQUEST
                    )
                return

            if response.status_code >= 400:
                if isinstance(message, JSONRPCRequest):
                    session_lost = (
                        response.status_code == 404
                        # Not `self.session_id`: a caller resumes a session by setting the header on its HTTP client.
                        and MCP_SESSION_ID in response.request.headers
                        and headers.get(MCP_PROTOCOL_VERSION_HEADER) not in MODERN_PROTOCOL_VERSIONS
                    )
                    metadata = ErrorMetadata(error_type=SessionNotFoundError) if session_lost else None
                    # A spec-correct server may return the JSON-RPC error in the
                    # body at a non-2xx status (e.g. 400 for INVALID_PARAMS, 404
                    # for METHOD_NOT_FOUND). Surface that error rather than the
                    # status-derived stand-in below.
                    if response.headers.get("content-type", "").lower().startswith("application/json"):
                        try:
                            body = await response.aread()
                            parsed = jsonrpc_message_adapter.validate_json(body, by_name=False)
                            if isinstance(parsed, JSONRPCError):
                                # The server may have set `id: null` (request rejected before its
                                # id was parsed); use this request's id so correlation works.
                                reply = JSONRPCError(jsonrpc="2.0", id=message.id, error=parsed.error)
                                await ctx.read_stream_writer.send(SessionMessage(reply, metadata))
                                return
                        except (httpx2.StreamError, ValidationError):
                            pass
                        logger.debug("Non-2xx body was not a JSON-RPC error; using fallback")
                    if response.status_code == 404:
                        if self.session_id is None:
                            # No session yet → 404 is the HTTP-level spelling of
                            # METHOD_NOT_FOUND (gateway / legacy server doesn't know
                            # this method); "Session terminated" would be a lie here.
                            error_data = ErrorData(code=METHOD_NOT_FOUND, message="Not Found")
                        else:
                            error_data = ErrorData(code=INVALID_REQUEST, message="Session terminated")
                    else:
                        error_data = ErrorData(code=INTERNAL_ERROR, message="Server returned an error response")
                    reply = JSONRPCError(jsonrpc="2.0", id=message.id, error=error_data)
                    await ctx.read_stream_writer.send(SessionMessage(reply, metadata))
                return

            if self._is_initialization_request(message):
                self._maybe_extract_session_id_from_response(response)

            # Per https://modelcontextprotocol.io/specification/2025-06-18/basic#notifications:
            # The server MUST NOT send a response to notifications.
            if isinstance(message, JSONRPCRequest):
                content_type = response.headers.get("content-type", "").lower()
                if content_type.startswith("application/json"):
                    await self._handle_json_response(response, ctx.read_stream_writer, request_id=message.id)
                elif content_type.startswith("text/event-stream"):
                    await self._handle_sse_response(response, ctx)
                else:
                    logger.error(f"Unexpected content type: {content_type}")
                    error_data = ErrorData(code=INVALID_REQUEST, message=f"Unexpected content type: {content_type}")
                    error_msg = SessionMessage(JSONRPCError(jsonrpc="2.0", id=message.id, error=error_data))
                    await ctx.read_stream_writer.send(error_msg)

    async def _handle_json_response(
        self,
        response: httpx2.Response,
        read_stream_writer: StreamWriter,
        *,
        request_id: RequestId,
    ) -> None:
        """Handle JSON response from the server."""
        try:
            content = await response.aread()
            message = jsonrpc_message_adapter.validate_json(content, by_name=False)
            if isinstance(message, JSONRPCError):
                # An error may carry `id: null`; it still answers this POST's request.
                message = JSONRPCError(jsonrpc="2.0", id=request_id, error=message.error)
            session_message = SessionMessage(message)
            await read_stream_writer.send(session_message)
        except (httpx2.StreamError, ValidationError) as exc:
            logger.exception("Error parsing JSON response")
            error_data = ErrorData(code=PARSE_ERROR, message=f"Failed to parse JSON response: {exc}")
            error_msg = SessionMessage(JSONRPCError(jsonrpc="2.0", id=request_id, error=error_data))
            await read_stream_writer.send(error_msg)

    async def _handle_sse_response(
        self,
        response: httpx2.Response,
        ctx: RequestContext,
    ) -> None:
        """Handle SSE response from the server."""
        last_event_id: str | None = None
        retry_interval_ms: int | None = None
        cause: Exception | None = None

        # The caller (_handle_post_request) only reaches here inside
        # isinstance(message, JSONRPCRequest), so this is always a JSONRPCRequest.
        assert isinstance(ctx.session_message.message, JSONRPCRequest)
        original_request_id = ctx.session_message.message.id

        try:
            event_source = EventSource(response, max_event_size=self.max_sse_event_size)
            async for sse in event_source:  # pragma: no branch
                # Track last event ID for potential reconnection
                if sse.id:
                    last_event_id = sse.id

                # Track retry interval from server
                if sse.retry is not None:
                    retry_interval_ms = sse.retry

                is_complete = await self._handle_sse_event(
                    sse,
                    ctx.read_stream_writer,
                    original_request_id=original_request_id,
                    resumption_callback=(ctx.metadata.on_resumption_token_update if ctx.metadata else None),
                )
                # If the SSE event indicates completion, like returning response/error
                # break the loop
                if is_complete:
                    await response.aclose()
                    return  # Normal completion, no reconnect needed
        except httpx2.SSEError as exc:
            await self._resolve_abandoned_request(
                ctx.read_stream_writer, original_request_id, f"SSE stream failed: {exc}"
            )
            return
        except Exception as exc:
            logger.debug("SSE stream ended", exc_info=True)
            cause = self._network_cause(exc)

        # Stream ended without response - reconnect if we received an event with ID
        if last_event_id is not None:
            logger.info("SSE stream disconnected, reconnecting...")
            await self._handle_reconnection(ctx, last_event_id, retry_interval_ms, cause=cause)
        else:
            # Not resumable: resolve the waiter, else a listen stream's consumer
            # would hang forever instead of learning the subscription is lost.
            await self._resolve_abandoned_request(
                ctx.read_stream_writer,
                original_request_id,
                "SSE stream ended without a response",
                error_type=ConnectionClosedError,
                cause=cause,
            )

    def _network_cause(self, exc: Exception) -> Exception | None:
        """Return `exc` if it should be the `__cause__` of the request's `ConnectionClosedError`.

        Opt-in, because a cause also stops `mode="auto"` from falling back to `initialize`.
        """
        return exc if self._keep_open_on_network_error and isinstance(exc, httpx2.RequestError) else None

    async def _report_send_error(self, ctx: RequestContext, exc: httpx2.RequestError | PerRequestError) -> None:
        """Fail the request that hit `exc`, or log it for a message that has no caller waiting."""
        message = ctx.session_message.message
        if not isinstance(message, JSONRPCRequest):
            logger.exception("Failed to send a notification or response")
            return
        await self._resolve_abandoned_request(
            ctx.read_stream_writer,
            message.id,
            # Not `str(exc)`: it can quote a header value, and a server relays an `MCPError` to its own client.
            f"HTTP request failed: {type(exc).__name__}",
            error_type=ConnectionClosedError,
            cause=exc,
        )

    async def _report_per_request_error(self, ctx: RequestContext, exc: PerRequestError) -> None:
        """Fail the request that could not be sent.

        If a response could not be sent, fail every in-flight request, because any of them may depend on it.
        """
        kind = message_kind(ctx.session_message.message)
        if kind == "request":
            await self._report_send_error(ctx, exc)
            return
        logger.error("Failed to send a notification or response: %s", exc)  # A traceback could contain tokens.
        if kind == "response":
            reason = "Failed to send a response that the server is waiting for"
            for request_id, post in list(self._in_flight_posts.items()):
                post.scope.cancel()
                await self._resolve_abandoned_request(
                    ctx.read_stream_writer, request_id, reason, error_type=ConnectionClosedError
                )

    async def _resolve_abandoned_request(
        self,
        read_stream_writer: StreamWriter,
        request_id: RequestId,
        message: str,
        *,
        code: int = CONNECTION_CLOSED,
        error_type: type[MCPError] | None = None,
        cause: Exception | None = None,
    ) -> None:
        """Resolve a request whose response can never arrive with a synthesized error.

        Best-effort: a closed read stream means the session is tearing down.
        """
        error_data = ErrorData(code=code, message=message)
        metadata = ErrorMetadata(error_type=error_type, cause=cause) if error_type is not None else None
        error_msg = SessionMessage(JSONRPCError(jsonrpc="2.0", id=request_id, error=error_data), metadata)
        try:
            await read_stream_writer.send(error_msg)
        except (anyio.BrokenResourceError, anyio.ClosedResourceError):
            logger.debug("read stream closed before request %r could be resolved", request_id)

    async def _handle_reconnection(
        self,
        ctx: RequestContext,
        last_event_id: str,
        retry_interval_ms: int | None = None,
        attempt: int = 0,
        cause: Exception | None = None,
    ) -> None:
        """Reconnect with Last-Event-ID to resume stream after server disconnect."""
        # Only requests reconnect: every caller arrives from a request's response stream.
        assert isinstance(ctx.session_message.message, JSONRPCRequest)
        original_request_id = ctx.session_message.message.id

        if attempt >= MAX_RECONNECTION_ATTEMPTS:
            # Resolve on give-up: a request with no read timeout (a listen
            # stream) would otherwise hang its caller forever.
            logger.debug(f"Max reconnection attempts ({MAX_RECONNECTION_ATTEMPTS}) exceeded")
            await self._resolve_abandoned_request(
                ctx.read_stream_writer,
                original_request_id,
                "SSE stream ended and reconnection attempts were exhausted",
                error_type=ConnectionClosedError,
                cause=cause,
            )
            return

        # Always wait - use server value or default
        delay_ms = retry_interval_ms if retry_interval_ms is not None else DEFAULT_RECONNECTION_DELAY_MS
        await anyio.sleep(delay_ms / 1000.0)

        headers = self._prepare_headers()
        headers[LAST_EVENT_ID] = last_event_id

        is_sse_response = False
        try:
            async with sse_within_origin(
                ctx.client, self.url, headers=headers, max_event_size=self.max_sse_event_size
            ) as event_source:
                event_source.response.raise_for_status()
                content_type = event_source.response.headers.get("content-type", "").partition(";")[0]
                is_sse_response = content_type.strip().lower() == "text/event-stream"
                logger.info("Reconnected to SSE stream")

                # Track for potential further reconnection
                reconnect_last_event_id: str = last_event_id
                reconnect_retry_ms = retry_interval_ms

                async for sse in event_source:
                    if sse.id:  # pragma: no branch
                        reconnect_last_event_id = sse.id
                    if sse.retry is not None:
                        reconnect_retry_ms = sse.retry

                    is_complete = await self._handle_sse_event(
                        sse,
                        ctx.read_stream_writer,
                        original_request_id,
                        ctx.metadata.on_resumption_token_update if ctx.metadata else None,
                    )
                    if is_complete:
                        await event_source.response.aclose()
                        return

                # Stream ended again without response - reconnect again (reset attempt counter)
                logger.info("SSE stream disconnected, reconnecting...")
                await self._handle_reconnection(ctx, reconnect_last_event_id, reconnect_retry_ms, 0)
        except httpx2.SSEError as exc:
            if is_sse_response:
                await self._resolve_abandoned_request(
                    ctx.read_stream_writer, original_request_id, f"SSE stream failed: {exc}"
                )
            else:
                await self._handle_reconnection(ctx, last_event_id, retry_interval_ms, attempt + 1, cause)
        except Exception as e:
            logger.debug(f"Reconnection failed: {e}")
            cause = self._network_cause(e) or cause
            # Try to reconnect again if we still have an event ID
            await self._handle_reconnection(ctx, last_event_id, retry_interval_ms, attempt + 1, cause)

    async def post_writer(
        self,
        client: httpx2.AsyncClient,
        write_stream_reader: StreamReader,
        read_stream_writer: StreamWriter,
        write_stream: ContextSendStream[SessionMessage],
        start_get_stream: Callable[[], None],
        tg: TaskGroup,
    ) -> None:
        """Handle writing requests to the server."""
        try:
            async with write_stream_reader, read_stream_writer, write_stream:

                async def _handle_message(session_message: SessionMessage) -> None:
                    message = session_message.message
                    if self._consume_modern_cancellation(session_message):
                        return
                    metadata = (
                        session_message.metadata
                        if isinstance(session_message.metadata, ClientMessageMetadata)
                        else None
                    )

                    # Check if this is a resumption request
                    is_resumption = bool(metadata and metadata.resumption_token)

                    logger.debug("Sending client message: %s", message)

                    # Handle initialized notification
                    if self._is_initialized_notification(message):
                        start_get_stream()

                    if self._is_initialization_request(message):
                        # `initialize` is the negotiation, not a "subsequent request" — discard any
                        # probe-stamped value so the discover→fallback path can't leak it onto the handshake.
                        self._protocol_version_header = None
                    elif metadata is not None and metadata.headers is not None:
                        stamped_version = metadata.headers.get(MCP_PROTOCOL_VERSION_HEADER)
                        if stamped_version is not None:
                            self._protocol_version_header = stamped_version

                    ctx = RequestContext(
                        client=client,
                        session_id=self.session_id,
                        session_message=session_message,
                        metadata=metadata,
                        read_stream_writer=read_stream_writer,
                    )

                    async def handle_request_async():
                        try:
                            if is_resumption:
                                await self._handle_resumption_request(ctx)
                            else:
                                await self._handle_post_request(ctx)
                        except PerRequestError as exc:
                            await self._report_per_request_error(ctx, exc)
                        except httpx2.RequestError as exc:
                            if not self._keep_open_on_network_error:
                                raise
                            await self._report_send_error(ctx, exc)

                    # If this is a request, start a new task to handle it
                    if isinstance(message, JSONRPCRequest):
                        # Register the abort scope before the spawn: the next
                        # message through this loop can already be the abandon
                        # signal for this id, ahead of the task ever running.
                        post = _InFlightPost(
                            scope=anyio.CancelScope(),
                            modern=self._protocol_version_header in MODERN_PROTOCOL_VERSIONS,
                        )
                        superseded = self._in_flight_posts.get(message.id)
                        if superseded is not None:
                            # A reused id means the waiter belongs to this attempt now:
                            # sever the old POST so its zombie stream cannot answer,
                            # fail, or resolve the successor's request.
                            superseded.scope.cancel()
                        self._in_flight_posts[message.id] = post
                        tg.start_soon(self._run_request_post, handle_request_async, post, message.id)
                    else:
                        await handle_request_async()

                async for session_message in write_stream_reader:
                    sender_ctx = write_stream_reader.last_context
                    if sender_ctx is not None:
                        async with anyio.create_task_group() as tg_local:
                            sender_ctx.run(tg_local.start_soon, _handle_message, session_message)
                    else:
                        await _handle_message(session_message)  # pragma: no cover

        except Exception:  # pragma: lax no cover
            logger.exception("Error in post_writer")

    async def terminate_session(self, client: httpx2.AsyncClient) -> None:
        """Terminate the session by sending a DELETE request.

        Inside an already cancelled scope the request is still sent, but it is abandoned after
        5 seconds and does not start an interactive OAuth login.
        """
        if not self.session_id:
            return  # pragma: no cover

        cancelled = anyio.current_effective_deadline() == -math.inf
        try:
            headers = self._prepare_headers()
            with anyio.fail_after(_TERMINATION_GRACE_SECONDS if cancelled else None, shield=cancelled):
                response = await request_within_origin(
                    client, "DELETE", self.url, headers=headers, extensions={NO_INTERACTIVE_LOGIN: cancelled}
                )

            if response.status_code == 405:
                logger.debug("Server does not allow session termination")
            elif response.status_code not in (200, 204):
                logger.warning(f"Session termination failed: {response.status_code}")
        except TimeoutError:
            logger.warning("Session termination timed out")
        except Exception as exc:
            logger.warning(f"Session termination failed: {exc}")

        # Raise any pending cancellation now: on asyncio, the rest of the transport's cleanup may not raise it.
        await anyio.lowlevel.checkpoint_if_cancelled()


@asynccontextmanager
async def streamable_http_client(
    url: str,
    *,
    http_client: httpx2.AsyncClient | None = None,
    terminate_on_close: bool = True,
    max_sse_event_size: int | None = DEFAULT_MAX_SSE_EVENT_SIZE,
    keep_open_on_network_error: bool = False,
) -> AsyncGenerator[TransportStreams, None]:
    """Client transport for StreamableHTTP.

    Args:
        url: The MCP server endpoint URL.
        http_client: Optional pre-configured httpx2.AsyncClient. If None, a default
            client with recommended MCP timeouts will be created. To configure headers,
            authentication, or other HTTP settings, create an httpx2.AsyncClient and pass it here.
            Whichever client is used, MCP requests follow a redirect only when it stays on the
            endpoint's origin (same scheme, host and port, or http to https on the same host with
            default ports) and keeps the request method (307/308 for a POST; any status for the GET
            stream); any other redirect is not followed and the message it answered fails with an
            error naming the location. The
            client's `follow_redirects` setting is not consulted; the SDK's OAuth providers apply the
            same rule to the requests they make.
        terminate_on_close: If True, send a DELETE request to terminate the session when the context exits.
            Inside an already cancelled scope the request is still sent, and is abandoned after 5 seconds.
        max_sse_event_size: Maximum bytes buffered for one SSE event. None disables the limit.
            JSON responses are not affected.
        keep_open_on_network_error: If True, the transport stays open after a network error (any
            `httpx2.RequestError`). A failed request raises `ConnectionClosedError`, and a failed
            notification or response is logged and dropped. If False, the transport closes, and the
            `async with` block raises a failed request's error in an `ExceptionGroup`.

    Yields:
        Tuple containing:
            - read_stream: Stream for reading messages from the server
            - write_stream: Stream for sending messages to the server

    Example:
        See examples/snippets/clients/ for usage patterns.
    """
    # Determine if we need to create and manage the client
    client_provided = http_client is not None
    client = http_client

    if client is None:
        # Create default client with recommended MCP timeouts
        client = create_mcp_http_client()

    transport = StreamableHTTPTransport(
        url, max_sse_event_size=max_sse_event_size, keep_open_on_network_error=keep_open_on_network_error
    )

    logger.debug(f"Connecting to StreamableHTTP endpoint: {url}")

    async with contextlib.AsyncExitStack() as stack:
        # Only manage client lifecycle if we created it
        if not client_provided:
            await stack.enter_async_context(client)

        read_stream_writer, read_stream = create_context_streams[SessionMessage | Exception](0)
        write_stream, write_stream_reader = create_context_streams[SessionMessage](0)

        async with (
            read_stream_writer,
            read_stream,
            write_stream,
            write_stream_reader,
            anyio.create_task_group() as tg,
        ):

            def start_get_stream() -> None:
                tg.start_soon(transport.handle_get_stream, client, read_stream_writer)

            tg.start_soon(
                transport.post_writer,
                client,
                write_stream_reader,
                read_stream_writer,
                write_stream,
                start_get_stream,
                tg,
            )

            try:
                yield read_stream, write_stream
            finally:
                if transport.session_id and terminate_on_close:
                    await transport.terminate_session(client)
                tg.cancel_scope.cancel()
        await resync_tracer()
