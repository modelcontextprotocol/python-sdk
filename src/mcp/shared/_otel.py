"""OpenTelemetry helpers for MCP."""

from __future__ import annotations

from collections.abc import Generator, Mapping
from contextlib import contextmanager
from typing import Any

from mcp_types import CallToolResult, ErrorData, RequestId
from opentelemetry.context import Context
from opentelemetry.propagate import extract, inject
from opentelemetry.trace import SpanKind, StatusCode, get_current_span, get_tracer, set_span_in_context
from opentelemetry.trace.span import Span
from pydantic import BaseModel

from mcp.shared._per_request_error import PerRequestError

_tracer = get_tracer("mcp-python-sdk")


@contextmanager
def otel_span(
    name: str,
    *,
    kind: SpanKind,
    attributes: dict[str, Any] | None = None,
    context: Context | None = None,
    record_exception: bool = True,
    set_status_on_exception: bool = True,
) -> Generator[Span]:
    """Create an OTel span."""
    with _tracer.start_as_current_span(
        name,
        kind=kind,
        attributes=attributes,
        context=context,
        record_exception=record_exception,
        set_status_on_exception=set_status_on_exception,
    ) as span:
        yield span


class SendSpan:
    """The span of an outgoing request. If middleware retries the request, the span describes the last attempt."""

    def __init__(self, span: Span) -> None:
        self._span = span
        self.response: dict[str, Any] | ErrorData | None = None

    def trace_context(self) -> dict[str, Any]:
        """Return the `_meta` entries that identify this span and carry the current baggage."""
        entries: dict[str, Any] = {}
        inject(entries, set_span_in_context(self._span))
        return entries

    def start_attempt(self, request_id: RequestId) -> None:
        self._span.set_attribute("jsonrpc.request.id", str(request_id))
        self.response = None


# OTel GenAI MCP semantic conventions: caller-error JSON-RPC codes MUST NOT mark the client span ERROR (#3811).
_CALLER_ERROR_CODES: frozenset[int] = frozenset({-32700, -32600, -32601, -32602, -32002})


@contextmanager
def send_span(method: str, params: Mapping[str, Any]) -> Generator[SendSpan]:
    """Create the span of an outgoing request, and record the response when the span ends."""
    target = params.get("name")
    name = f"MCP send {method}{f' {target}' if isinstance(target, str) else ''}"
    error: PerRequestError | None = None
    with otel_span(name, kind=SpanKind.CLIENT, attributes={"mcp.method.name": method}) as span:
        sent = SendSpan(span)
        try:
            yield sent
        except PerRequestError as exc:  # The span would record its cause, which may contain a secret.
            error = exc
        finally:
            if isinstance(sent.response, ErrorData):
                code = str(sent.response.code)
                span.set_attribute("rpc.response.status_code", code)
                if sent.response.code not in _CALLER_ERROR_CODES:
                    span.set_attribute("error.type", code)
                    span.set_status(StatusCode.ERROR, sent.response.message)
            else:
                record_result(span, method, sent.response)
    if error is not None:
        raise error


def record_result(span: Span, method: str, result: BaseModel | dict[str, Any] | None) -> None:
    """Mark the span as failed if the result reports a tool error."""
    if method != "tools/call":
        return
    # A result is already a wire dict here, unless a server middleware supplied its own.
    match result:
        case CallToolResult(is_error=True) | {"isError": True}:
            span.set_attribute("error.type", "tool_error")
            span.set_status(StatusCode.ERROR)
        case _:
            pass


def inject_trace_context(meta: dict[str, Any]) -> None:
    """Inject W3C trace context (traceparent/tracestate) into a `_meta` dict."""
    inject(meta)


def extract_trace_context(meta: Mapping[str, Any] | None) -> Context | None:
    """Extract W3C trace context from a `_meta` dict.

    Returns `None` when the carrier is absent, malformed, or carries no
    valid `traceparent`, so callers fall through to ambient parenting; an
    explicit empty `Context` would orphan the span instead of nesting under
    the current one.
    """
    if not meta:
        return None
    try:
        ctx = extract(meta)
    except (ValueError, TypeError):
        return None
    if not get_current_span(ctx).get_span_context().is_valid:
        return None
    return ctx
