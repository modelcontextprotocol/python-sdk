"""How the HTTP transports, client and server side, log the messages they carry."""

import logging

import pytest
from inline_snapshot import snapshot

from mcp.server.mcpserver import MCPServer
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
