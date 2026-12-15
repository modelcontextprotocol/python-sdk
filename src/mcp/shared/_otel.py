"""OpenTelemetry helpers for MCP."""

from __future__ import annotations

from collections.abc import Generator, Mapping
from contextlib import contextmanager
from typing import Any

from mcp_types import CallToolResult
from opentelemetry.context import Context, attach, detach
from opentelemetry.propagate import extract, inject
from opentelemetry.trace import SpanKind, StatusCode, get_current_span, get_tracer
from opentelemetry.trace.span import Span
from pydantic import BaseModel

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
    # Passing `context` to start_as_current_span only selects the parent; it
    # does not make the extracted context (including baggage) current inside
    # the span. Attach it for the duration so baggage propagates to handlers.
    token = attach(context) if context is not None else None
    try:
        with _tracer.start_as_current_span(
            name,
            kind=kind,
            attributes=attributes,
            context=context,
            record_exception=record_exception,
            set_status_on_exception=set_status_on_exception,
        ) as span:
            yield span
    finally:
        if token is not None:
            detach(token)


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
