import logging
from collections.abc import Callable
from contextlib import asynccontextmanager, suppress
from typing import Any
from urllib.parse import parse_qs, urljoin, urlparse

import anyio
import httpx2
import mcp_types as types
from anyio.abc import TaskStatus
from httpx2 import SSEError

from mcp.client._message_kind import MESSAGE_KIND_EXTENSION, SSE_TRANSPORT_EXTENSION, message_kind
from mcp.client.streamable_http import DEFAULT_MAX_SSE_EVENT_SIZE
from mcp.shared._compat import resync_tracer
from mcp.shared._context_streams import ContextSendStream, create_context_streams
from mcp.shared._error_metadata import ErrorMetadata
from mcp.shared._httpx_utils import (
    SERVER_URL_EXTENSION,
    McpHttpClientFactory,
    create_mcp_http_client,
    request_within_origin,
    sse_within_origin,
)
from mcp.shared._per_request_error import PerRequestError
from mcp.shared.exceptions import MCPError
from mcp.shared.message import SessionMessage

logger = logging.getLogger(__name__)


def remove_request_params(url: str) -> str:
    return urljoin(url, urlparse(url).path)


def _extract_session_id_from_endpoint(endpoint_url: str) -> str | None:
    query_params = parse_qs(urlparse(endpoint_url).query)
    return query_params.get("sessionId", [None])[0] or query_params.get("session_id", [None])[0]


async def _report_send_error(
    writer: ContextSendStream[SessionMessage | Exception], message: types.JSONRPCMessage, exc: PerRequestError
) -> None:
    """Fail the request that hit `exc`, or log it for a message that has no caller waiting."""
    if not isinstance(message, types.JSONRPCRequest):
        logger.error("Failed to send a notification or response: %s", exc)  # A traceback could contain tokens.
        return
    error = types.ErrorData(code=types.CONNECTION_CLOSED, message=f"HTTP request failed: {type(exc).__name__}")
    reply = types.JSONRPCError(jsonrpc="2.0", id=message.id, error=error)
    with suppress(anyio.BrokenResourceError, anyio.ClosedResourceError):  # The session is closing.
        await writer.send(SessionMessage(reply, ErrorMetadata(error_type=MCPError, cause=exc)))


@asynccontextmanager
async def sse_client(
    url: str,
    headers: dict[str, Any] | None = None,
    timeout: float = 5.0,
    sse_read_timeout: float = 300.0,
    httpx_client_factory: McpHttpClientFactory = create_mcp_http_client,
    auth: httpx2.Auth | None = None,
    on_session_created: Callable[[str], None] | None = None,
    *,
    max_sse_event_size: int | None = DEFAULT_MAX_SSE_EVENT_SIZE,
):
    """Client transport for SSE.

    `sse_read_timeout` determines how long (in seconds) the client will wait for a new
    event before disconnecting. All other HTTP operations are controlled by `timeout`.

    Args:
        url: The SSE endpoint URL.
        headers: Optional headers to include in requests.
        timeout: HTTP timeout for regular operations (in seconds).
        sse_read_timeout: Timeout for SSE read operations (in seconds).
        httpx_client_factory: Factory function for creating the httpx2 client. Whichever client it
            returns, MCP requests follow a redirect only when it stays on the endpoint's origin
            (same scheme, host and port, or http to https on the same host with default ports) and
            keeps the request method (any status for the SSE GET, 307/308 for a message POST); any
            other redirect is not followed, so connecting fails with
            `httpx2.HTTPStatusError` for the redirect response. The client's `follow_redirects`
            setting is not consulted; the SDK's OAuth providers apply the same rule to the requests
            they make.
        auth: Optional httpx2 authentication handler.
        on_session_created: Optional callback invoked with the session ID when received.
        max_sse_event_size: Maximum bytes buffered for one SSE event. None disables the limit.

    Raises:
        ValueError: If the server initially announces a cross-origin endpoint or sends a nonempty message
            before the endpoint. The error propagates inside an `ExceptionGroup`.
        httpx2.SSEError: If an event exceeds `max_sse_event_size`. This ends the session, and the
            error leaves the `async with` block inside an `ExceptionGroup`.
    """
    if max_sse_event_size is not None and max_sse_event_size <= 0:
        raise ValueError("max_sse_event_size must be positive or None")

    logger.debug(f"Connecting to SSE endpoint: {remove_request_params(url)}")
    async with httpx_client_factory(
        headers=headers, auth=auth, timeout=httpx2.Timeout(timeout, read=sse_read_timeout)
    ) as client:
        async with sse_within_origin(client, url, max_event_size=max_sse_event_size) as event_source:
            event_source.response.raise_for_status()
            logger.debug("SSE connection established")

            read_stream_writer, read_stream = create_context_streams[SessionMessage | Exception](0)
            write_stream, write_stream_reader = create_context_streams[SessionMessage](0)

            async def sse_reader(task_status: TaskStatus[str] = anyio.TASK_STATUS_IGNORED):
                started = False
                try:
                    async for sse in event_source:  # pragma: no branch
                        logger.debug(f"Received SSE event: {sse.event}")
                        match sse.event:
                            case "endpoint":
                                endpoint_url = urljoin(url, sse.data)
                                logger.debug(f"Received endpoint URL: {endpoint_url}")

                                url_parsed = urlparse(url)
                                endpoint_parsed = urlparse(endpoint_url)
                                if (
                                    url_parsed.netloc != endpoint_parsed.netloc
                                    or url_parsed.scheme != endpoint_parsed.scheme
                                ):
                                    error_msg = (
                                        f"Endpoint origin does not match connection origin: {endpoint_url}"
                                    )
                                    logger.error(error_msg)
                                    raise ValueError(error_msg)

                                if on_session_created:
                                    session_id = _extract_session_id_from_endpoint(endpoint_url)
                                    if session_id:
                                        on_session_created(session_id)

                                task_status.started(endpoint_url)
                                started = True

                            case "message":
                                # Skip empty data (keep-alive pings)
                                if not sse.data:
                                    continue
                                if not started:
                                    raise ValueError("Received message before endpoint event")
                                try:
                                    message = types.jsonrpc_message_adapter.validate_json(sse.data, by_name=False)
                                    logger.debug("Received server message: %s", message)
                                except Exception as exc:  # pragma: no cover
                                    logger.exception("Error parsing server message")  # pragma: no cover
                                    await read_stream_writer.send(exc)  # pragma: no cover
                                    continue  # pragma: no cover

                                session_message = SessionMessage(message)
                                await read_stream_writer.send(session_message)
                            case _:  # pragma: no cover
                                logger.warning(f"Unknown SSE event: {sse.event}")  # pragma: no cover
                except SSEError as sse_exc:  # pragma: lax no cover
                    logger.exception("Encountered SSE exception")
                    raise sse_exc
                except Exception as exc:
                    logger.exception("Error in sse_reader")
                    if not started:
                        raise
                    await read_stream_writer.send(exc)
                finally:
                    await read_stream_writer.aclose()

            reader_scope = anyio.CancelScope()  # Cancelling this ends the session.

            async def run_reader(task_status: TaskStatus[str]) -> None:
                with reader_scope:
                    await sse_reader(task_status)

            async def post_writer(endpoint_url: str):
                try:
                    async with write_stream_reader, write_stream:

                        async def _send_message(session_message: SessionMessage) -> None:
                            logger.debug("Sending client message: %s", session_message.message)
                            message = session_message.message
                            body = message.model_dump(by_alias=True, mode="json", exclude_unset=True)
                            extensions = {
                                SERVER_URL_EXTENSION: str(url),
                                MESSAGE_KIND_EXTENSION: message_kind(message),
                                SSE_TRANSPORT_EXTENSION: True,
                            }
                            try:
                                response = await request_within_origin(
                                    client, "POST", endpoint_url, json=body, extensions=extensions
                                )
                            except PerRequestError as exc:
                                await _report_send_error(read_stream_writer, message, exc)
                                if message_kind(message) == "response":  # The server would wait for it forever.
                                    reader_scope.cancel()
                                return
                            response.raise_for_status()
                            logger.debug(f"Client message sent successfully: {response.status_code}")

                        async for session_message in write_stream_reader:
                            sender_ctx = write_stream_reader.last_context
                            if sender_ctx is not None:
                                async with anyio.create_task_group() as tg:
                                    sender_ctx.run(tg.start_soon, _send_message, session_message)
                            else:
                                await _send_message(session_message)  # pragma: no cover
                except Exception:  # pragma: lax no cover
                    logger.exception("Error in post_writer")

            # On Python 3.14, coverage.py reports a phantom branch arc on this
            # line (->yield) when nested two async-with levels deep. The branch
            # is the unreachable "did __aexit__ suppress?" arm for memory streams.
            async with (  # pragma: no branch
                read_stream_writer,
                read_stream,
                write_stream,
                write_stream_reader,
                anyio.create_task_group() as tg,
            ):
                endpoint_url = await tg.start(run_reader)
                logger.debug(f"Starting post writer with endpoint URL: {endpoint_url}")
                tg.start_soon(post_writer, endpoint_url)

                yield read_stream, write_stream
                tg.cancel_scope.cancel()
            await resync_tracer()
