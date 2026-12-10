from __future__ import annotations

import mcp_types as types
import pytest
from logfire.testing import CaptureLogfire
from opentelemetry import baggage
from opentelemetry.trace import StatusCode, get_current_span

from mcp.client.client import Client
from mcp.server import Server, ServerRequestContext
from mcp.server.mcpserver import MCPServer
from mcp.shared._otel import _STRING_ONLY_GETTER, extract_trace_context
from mcp.shared.exceptions import MCPError

pytestmark = pytest.mark.anyio


def test_extract_trace_context_degrades_to_no_parent_on_malformed_traceparent() -> None:
    """A non-string `traceparent` makes `extract()` raise; the helper must return `None`, not propagate."""
    assert extract_trace_context({"traceparent": 123}) is None


_VALID_TRACEPARENT = "00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01"


@pytest.mark.parametrize("baggage", [-1, True, [123], None, {"a": 1}])
def test_extract_trace_context_ignores_non_string_baggage(baggage: object) -> None:
    """Non-string `baggage` must not raise out of the helper (it used to fail requests with -32603)."""
    assert extract_trace_context({"baggage": baggage}) is None


@pytest.mark.parametrize("baggage", [-1, True, [123]])
def test_extract_trace_context_keeps_valid_traceparent_next_to_non_string_baggage(baggage: object) -> None:
    """A malformed sibling key must not discard a valid `traceparent`."""
    ctx = extract_trace_context({"traceparent": _VALID_TRACEPARENT, "baggage": baggage})

    assert ctx is not None
    span_context = get_current_span(ctx).get_span_context()
    assert span_context.is_valid
    assert format(span_context.trace_id, "032x") == "4bf92f3577b34da6a3ce929d0e0e4736"


def test_extract_trace_context_keeps_valid_traceparent_next_to_non_string_tracestate() -> None:
    """The getter filters by value type, so a non-string `tracestate` is dropped without losing the parent."""
    ctx = extract_trace_context({"traceparent": _VALID_TRACEPARENT, "tracestate": 123})

    assert ctx is not None
    span_context = get_current_span(ctx).get_span_context()
    assert span_context.is_valid
    assert format(span_context.trace_id, "032x") == "4bf92f3577b34da6a3ce929d0e0e4736"


def test_extract_trace_context_still_reads_valid_traceparent_and_baggage() -> None:
    ctx = extract_trace_context({"traceparent": _VALID_TRACEPARENT, "baggage": "user=alice"})

    assert ctx is not None
    assert get_current_span(ctx).get_span_context().is_valid
    assert baggage.get_baggage("user", ctx) == "alice"


def test_string_only_getter_keys_excludes_non_string_values() -> None:
    """Prefix-scanning propagators iterate `getter.keys(carrier)`; non-string `_meta` entries must be omitted."""
    carrier = {"traceparent": _VALID_TRACEPARENT, "baggage": -1, "custom": "ok"}
    assert _STRING_ONLY_GETTER.keys(carrier) == ["traceparent", "custom"]


def test_extract_trace_context_degrades_to_none_when_propagator_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    """A custom propagator raising `ValueError` or `TypeError` on malformed string input still degrades to `None`."""

    def _raising_extract(carrier: object, context: object = None, getter: object = None) -> None:
        raise ValueError("malformed carrier value")

    monkeypatch.setattr("mcp.shared._otel.extract", _raising_extract)
    assert extract_trace_context({"traceparent": "malformed"}) is None


async def test_client_and_server_spans(capfire: CaptureLogfire):
    """Verify that calling a tool produces client and server spans with correct attributes."""
    server = MCPServer("test")

    @server.tool()
    def greet(name: str) -> str:
        """Greet someone."""
        return f"Hello, {name}!"

    async with Client(server, mode="legacy") as client:
        result = await client.call_tool("greet", {"name": "World"})

    assert isinstance(result.content[0], types.TextContent)
    assert result.content[0].text == "Hello, World!"

    spans = capfire.exporter.exported_spans_as_dict()
    span_names = {s["name"] for s in spans}

    assert "MCP send tools/call greet" in span_names
    assert "tools/call greet" in span_names

    client_span = next(s for s in spans if s["name"] == "MCP send tools/call greet")
    server_span = next(s for s in spans if s["name"] == "tools/call greet")

    assert client_span["attributes"]["mcp.method.name"] == "tools/call"
    assert server_span["attributes"]["mcp.method.name"] == "tools/call"

    # Server span should be in the same trace as the client span (context propagation).
    assert server_span["context"]["trace_id"] == client_span["context"]["trace_id"]


async def test_client_span_records_error_status_when_peer_answers_with_jsonrpc_error(capfire: CaptureLogfire):
    """A request the peer answers with a JSON-RPC error ends its client span with status ERROR, the peer's
    message as the description, and the code in `error.type` and `rpc.response.status_code` (OpenTelemetry
    MCP semantic conventions, client span). A request that succeeds stays UNSET.
    """
    message = "unknown cursor"

    async def list_tools(
        ctx: ServerRequestContext, params: types.PaginatedRequestParams | None
    ) -> types.ListToolsResult:
        return types.ListToolsResult(tools=[])

    async def list_prompts(
        ctx: ServerRequestContext, params: types.PaginatedRequestParams | None
    ) -> types.ListPromptsResult:
        raise MCPError(types.INVALID_PARAMS, message)

    server = Server("test", on_list_tools=list_tools, on_list_prompts=list_prompts)

    async with Client(server, mode="legacy") as client:
        await client.list_tools()
        with pytest.raises(MCPError) as exc_info:
            await client.list_prompts()

    assert exc_info.value.error.code == types.INVALID_PARAMS

    # logfire also exports a `pending_span` marker under each span's name when it starts.
    spans = {
        span.name: span
        for span in capfire.exporter.exported_spans
        if (span.attributes or {}).get("logfire.span_type") != "pending_span"
    }
    succeeded = spans["MCP send tools/list"]
    failed = spans["MCP send prompts/list"]

    assert succeeded.status.status_code == StatusCode.UNSET
    assert failed.status.status_code == StatusCode.ERROR
    assert failed.status.description == message
    assert failed.attributes is not None
    assert failed.attributes["error.type"] == str(types.INVALID_PARAMS)
    assert failed.attributes["rpc.response.status_code"] == str(types.INVALID_PARAMS)
