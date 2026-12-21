import traceback
from unittest.mock import AsyncMock, Mock

import pytest

import mcp.types as types
from mcp.server.lowlevel.server import Server
from mcp.server.session import ServerSession
from mcp.shared.exceptions import McpError
from mcp.shared.memory import create_connected_server_and_client_session
from mcp.shared.session import RequestResponder


@pytest.mark.anyio
async def test_exception_handling_with_raise_exceptions_true():
    """Test that exceptions are re-raised when raise_exceptions=True"""
    server = Server("test-server")
    session = Mock(spec=ServerSession)
    session.send_log_message = AsyncMock()

    test_exception = RuntimeError("Test error")

    with pytest.raises(RuntimeError, match="Test error"):
        await server._handle_message(test_exception, session, {}, raise_exceptions=True)

    session.send_log_message.assert_called_once()


@pytest.mark.anyio
@pytest.mark.parametrize(
    "exception_class,message",
    [
        (ValueError, "Test validation error"),
        (RuntimeError, "Test runtime error"),
        (KeyError, "Test key error"),
        (Exception, "Basic error"),
    ],
)
async def test_exception_handling_with_raise_exceptions_false(exception_class: type[Exception], message: str):
    """Test that exceptions are logged when raise_exceptions=False"""
    server = Server("test-server")
    session = Mock(spec=ServerSession)
    session.send_log_message = AsyncMock()

    test_exception = exception_class(message)

    await server._handle_message(test_exception, session, {}, raise_exceptions=False)

    # Should send log message
    session.send_log_message.assert_called_once()
    call_args = session.send_log_message.call_args

    assert call_args.kwargs["level"] == "error"
    assert call_args.kwargs["data"] == "Internal Server Error"
    assert call_args.kwargs["logger"] == "mcp.server.exception_handler"


@pytest.mark.anyio
async def test_normal_message_handling_not_affected():
    """Test that normal messages still work correctly"""
    server = Server("test-server")
    session = Mock(spec=ServerSession)

    # Create a mock RequestResponder
    responder = Mock(spec=RequestResponder)
    responder.request = types.ClientRequest(root=types.PingRequest(method="ping"))
    responder.__enter__ = Mock(return_value=responder)
    responder.__exit__ = Mock(return_value=None)

    # Mock the _handle_request method to avoid complex setup
    server._handle_request = AsyncMock()

    # Should handle normally without any exception handling
    await server._handle_message(responder, session, {}, raise_exceptions=False)

    # Verify _handle_request was called
    server._handle_request.assert_called_once()


@pytest.mark.anyio
async def test_handler_exception_returns_generic_internal_error(caplog: pytest.LogCaptureFixture) -> None:
    """Unexpected handler exceptions return INTERNAL_ERROR with a generic message instead of str(exc)."""
    server = Server("test-server")

    @server.list_resources()
    async def list_resources() -> list[types.Resource]:
        raise RuntimeError("secret db password")

    async with create_connected_server_and_client_session(server, raise_exceptions=False) as client:
        with caplog.at_level("ERROR", logger="mcp.server.lowlevel.server"), pytest.raises(McpError) as exc_info:
            await client.list_resources()

    assert exc_info.value.error.code == types.INTERNAL_ERROR
    assert exc_info.value.error.message == "Internal server error"
    assert "secret db password" not in exc_info.value.error.message
    assert "Unhandled error in request handler" in caplog.text
    assert "RuntimeError: secret db password" in caplog.text


@pytest.mark.anyio
async def test_handler_exception_reraises_when_raise_exceptions_true() -> None:
    """With raise_exceptions=True, unexpected handler exceptions propagate out of the server."""
    server = Server("test-server")

    @server.list_resources()
    async def list_resources() -> list[types.Resource]:
        raise RuntimeError("boom")

    with pytest.raises(Exception) as exc_info:
        async with create_connected_server_and_client_session(server, raise_exceptions=True) as client:
            await client.list_resources()

    assert "RuntimeError: boom" in "".join(traceback.format_exception(exc_info.value))
