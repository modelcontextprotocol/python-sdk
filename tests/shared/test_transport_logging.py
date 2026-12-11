"""What the HTTP transports log, client and server side."""

import logging

import pytest
from inline_snapshot import snapshot

from mcp.server.mcpserver import Context, MCPServer
from tests.interaction._connect import Connect, connect_over_sse, connect_over_streamable_http

pytestmark = pytest.mark.anyio


@pytest.mark.parametrize(
    ("connect", "templates"),
    [
        (connect_over_streamable_http, snapshot({"SSE message: %s", "Sending client message: %s"})),
        (
            connect_over_sse,
            snapshot(
                {
                    "Received JSON: %s",
                    "Received server message: %s",
                    "Sending client message: %s",
                    "Sending message via SSE: %s",
                    "Validated client message: %s",
                }
            ),
        ),
    ],
    ids=["streamable-http", "sse"],
)
async def test_transports_leave_payload_formatting_to_the_logger(
    connect: Connect, templates: set[str], caplog: pytest.LogCaptureFixture
) -> None:
    """SDK-defined: a payload is passed as a log argument and never built into the template,
    so `logging` only pays to render it when DEBUG is on."""
    payload = "a very large document"
    server = MCPServer("echo")

    @server.tool()
    def echo(text: str) -> str:
        return text

    with caplog.at_level(logging.DEBUG, logger="mcp"):
        async with connect(server) as client:
            await client.call_tool("echo", {"text": payload})

    records = [record for record in caplog.records if record.name.startswith("mcp.")]
    assert {record.msg for record in records if payload in record.getMessage()} == templates


async def test_stateless_requests_log_no_session_termination(caplog: pytest.LogCaptureFixture) -> None:
    """SDK-defined: a stateless server has no session to end, so its transport serves a
    handshake-era client without logging anything at INFO or above."""
    server = MCPServer("stateless")

    with caplog.at_level(logging.INFO, logger="mcp"):
        async with connect_over_streamable_http(server, stateless_http=True) as client:
            await client.list_tools()

    assert [record.getMessage() for record in caplog.records if record.name == "mcp.server.streamable_http"] == []


async def test_ending_a_session_logs_its_id_at_info(caplog: pytest.LogCaptureFixture) -> None:
    """SDK-defined: when a client closes its session, the server logs that session's ID once, at INFO."""
    server = MCPServer("stateful")

    @server.tool()
    def get_session_id(ctx: Context) -> str:
        assert ctx.headers is not None
        return ctx.headers["mcp-session-id"]

    with caplog.at_level(logging.INFO, logger="mcp"):
        async with connect_over_streamable_http(server) as client:
            result = await client.call_tool("get_session_id")

    session_id = result.structured_content["result"]
    logged = [(level, message) for name, level, message in caplog.record_tuples if name == "mcp.server.streamable_http"]
    assert logged == [(logging.INFO, f"Terminating session: {session_id}")]
