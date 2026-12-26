from __future__ import annotations

import mcp_types as types
import pytest
from inline_snapshot import snapshot
from logfire.testing import CaptureLogfire
from mcp_types.version import LATEST_HANDSHAKE_VERSION, LATEST_MODERN_VERSION
from opentelemetry.trace import StatusCode
from opentelemetry.util.types import AttributeValue

from mcp.client.client import Client
from mcp.server import Server, ServerRequestContext
from mcp.server.context import CallNext, HandlerResult
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.shared._otel import extract_trace_context
from mcp.shared.exceptions import MCPError
from tests.interaction._connect import connect_over_streamable_http

pytestmark = pytest.mark.anyio


def test_extract_trace_context_degrades_to_no_parent_on_malformed_traceparent() -> None:
    """A non-string `traceparent` makes `extract()` raise; the helper must return `None`, not propagate."""
    assert extract_trace_context({"traceparent": 123}) is None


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
        raise MCPError(types.INTERNAL_ERROR, message)

    server = Server("test", on_list_tools=list_tools, on_list_prompts=list_prompts)

    async with Client(server, mode="legacy") as client:
        await client.list_tools()
        with pytest.raises(MCPError) as exc_info:
            await client.list_prompts()

    assert exc_info.value.error.code == types.INTERNAL_ERROR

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
    assert failed.attributes["error.type"] == str(types.INTERNAL_ERROR)
    assert failed.attributes["rpc.response.status_code"] == str(types.INTERNAL_ERROR)


async def test_client_span_stays_unset_for_caller_error_codes(capfire: CaptureLogfire):
    """Caller-error JSON-RPC codes (-32602 etc.) keep client span UNSET and omit error.type (#3811)."""

    async def list_prompts(
        ctx: ServerRequestContext, params: types.PaginatedRequestParams | None
    ) -> types.ListPromptsResult:
        raise MCPError(types.INVALID_PARAMS, "unknown cursor")

    server = Server("test", on_list_prompts=list_prompts)
    async with Client(server, mode="legacy") as client:
        with pytest.raises(MCPError) as exc_info:
            await client.list_prompts()

    assert exc_info.value.error.code == types.INVALID_PARAMS
    spans = {
        span.name: span
        for span in capfire.exporter.exported_spans
        if (span.attributes or {}).get("logfire.span_type") != "pending_span"
    }
    caller_err = spans["MCP send prompts/list"]
    assert caller_err.status.status_code == StatusCode.UNSET
    assert caller_err.attributes is not None
    assert "error.type" not in caller_err.attributes
    assert caller_err.attributes["rpc.response.status_code"] == str(types.INVALID_PARAMS)


def span_outcomes(capfire: CaptureLogfire, method: str) -> dict[str, tuple[StatusCode, AttributeValue | None]]:
    """The status and `error.type` of each finished span for `method`, by span name."""
    return {
        span.name: (span.status.status_code, span.attributes.get("error.type"))
        for span in capfire.exporter.exported_spans
        if span.attributes
        and span.attributes.get("mcp.method.name") == method
        and span.attributes.get("logfire.span_type") != "pending_span"
    }


@pytest.mark.parametrize("spec_version", [LATEST_HANDSHAKE_VERSION, LATEST_MODERN_VERSION])
async def test_client_and_server_spans_agree_on_whether_a_tool_call_failed(
    spec_version: str, capfire: CaptureLogfire
) -> None:
    """An `isError` result fails both spans and a successful result fails neither (OpenTelemetry MCP
    semantic conventions). The `tool_error` value is SDK-defined.
    """
    server = MCPServer("test")

    @server.tool()
    def search() -> str:
        return "Dune"

    @server.tool()
    def order() -> str:
        raise ToolError("Out of stock")

    async with connect_over_streamable_http(server, spec_version=spec_version) as client:
        searched = await client.call_tool("search")
        ordered = await client.call_tool("order")

    assert not searched.is_error
    assert ordered.is_error
    assert span_outcomes(capfire, "tools/call") == snapshot(
        {
            "tools/call search": (StatusCode.UNSET, None),
            "MCP send tools/call search": (StatusCode.UNSET, None),
            "tools/call order": (StatusCode.ERROR, "tool_error"),
            "MCP send tools/call order": (StatusCode.ERROR, "tool_error"),
        }
    )


async def test_tool_error_returned_by_a_middleware_fails_both_spans(capfire: CaptureLogfire) -> None:
    """SDK-defined: a middleware's own `CallToolResult`, which the server span sees before it is
    serialized, counts the same as a tool's.
    """

    async def refuse_tool_calls(ctx: ServerRequestContext, call_next: CallNext) -> HandlerResult:
        if ctx.method == "tools/call":
            return types.CallToolResult(content=[], is_error=True)
        return await call_next(ctx)

    server = Server("test")
    server.middleware.append(refuse_tool_calls)

    async with Client(server, mode="legacy") as client:
        result = await client.call_tool("order")

    assert result.is_error
    assert span_outcomes(capfire, "tools/call") == snapshot(
        {
            "tools/call order": (StatusCode.ERROR, "tool_error"),
            "MCP send tools/call order": (StatusCode.ERROR, "tool_error"),
        }
    )


async def test_is_error_in_the_result_of_another_method_fails_neither_span(capfire: CaptureLogfire) -> None:
    """SDK-defined: `isError` is only read as a failure on a `tools/call` result."""

    class JobStatus(types.Result):
        is_error: bool

    async def job_status(ctx: ServerRequestContext, params: types.RequestParams) -> JobStatus:
        return JobStatus(is_error=True)

    server = Server("test")
    server.add_request_handler("jobs/status", types.RequestParams, job_status)

    async with Client(server, mode="legacy") as client:
        result = await client.session.send_request(types.Request(method="jobs/status", params=None), JobStatus)

    assert result.is_error
    assert span_outcomes(capfire, "jobs/status") == snapshot(
        {"jobs/status": (StatusCode.UNSET, None), "MCP send jobs/status": (StatusCode.UNSET, None)}
    )
