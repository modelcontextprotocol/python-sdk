"""Tells an `httpx2.Auth` which kind of JSON-RPC message a POST request carries, and which transport sends it."""

from typing import Literal

from mcp_types import JSONRPCMessage, JSONRPCNotification, JSONRPCRequest, JSONRPCResponse

MESSAGE_KIND_EXTENSION = "mcp.message_kind"
SSE_TRANSPORT_EXTENSION = "mcp.sse_transport"


def message_kind(message: JSONRPCMessage) -> Literal["request", "response", "initialized", "background"]:
    """Classify `message`. A session can continue without its `"background"` messages."""
    if isinstance(message, JSONRPCRequest):
        return "request"
    if isinstance(message, JSONRPCNotification):
        return "initialized" if message.method == "notifications/initialized" else "background"
    if isinstance(message, JSONRPCResponse) and not message.result:  # The result of a ping is empty.
        return "background"
    return "response"
