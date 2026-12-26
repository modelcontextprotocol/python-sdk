"""Regression tests for lone-surrogate serialization failures over stdio."""

from __future__ import annotations

import io

import anyio
import pytest
from mcp_types import (
    INTERNAL_ERROR,
    JSONRPCError,
    JSONRPCNotification,
    JSONRPCResponse,
    jsonrpc_message_adapter,
)

from mcp.server.stdio import stdio_server
from mcp.shared.message import SessionMessage


@pytest.mark.anyio
async def test_stdio_server_contains_lone_surrogate_response_and_stays_alive() -> None:
    stdin = io.StringIO()
    stdout = io.StringIO()

    with anyio.fail_after(5):
        async with stdio_server(stdin=anyio.AsyncFile(stdin), stdout=anyio.AsyncFile(stdout)) as (
            _read_stream,
            write_stream,
        ):
            # A lone surrogate fails model_dump_json() inside stdout_writer.
            await write_stream.send(
                SessionMessage(JSONRPCResponse(jsonrpc="2.0", id=1, result={"text": "\udcff"}))
            )
            # A subsequent notification with a surrogate is dropped without killing the writer.
            await write_stream.send(
                SessionMessage(JSONRPCNotification(jsonrpc="2.0", method="note", params={"text": "\udcff"}))
            )
            # A valid response after the failures must still be delivered.
            await write_stream.send(
                SessionMessage(JSONRPCResponse(jsonrpc="2.0", id=2, result={"ok": True}))
            )
            await write_stream.aclose()

    stdout.seek(0)
    lines = stdout.readlines()
    assert len(lines) == 2

    first = jsonrpc_message_adapter.validate_json(lines[0].strip())
    assert isinstance(first, JSONRPCError)
    assert first.id == 1
    assert first.error.code == INTERNAL_ERROR

    second = jsonrpc_message_adapter.validate_json(lines[1].strip())
    assert second == JSONRPCResponse(jsonrpc="2.0", id=2, result={"ok": True})
