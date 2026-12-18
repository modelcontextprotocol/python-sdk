"""Recognise requests that fail to decode, so the server transports can still answer them."""

import json
from typing import Any

import pydantic_core
from mcp_types import (
    INVALID_REQUEST,
    PARSE_ERROR,
    ErrorData,
    JSONRPCError,
    JSONRPCMessage,
    JSONRPCNotification,
    JSONRPCRequest,
    RequestId,
)
from pydantic import ValidationError

from mcp.shared.dispatcher import as_request_id


def _is_request(decoded: Any) -> bool:
    match decoded:
        case {"id": request_id, "method": str(method)} if method.startswith("notifications/"):
            # Tolerate clients that serialise a notification's absent id as a placeholder such as null.
            return as_request_id(request_id) is not None
        case {"id": _, "method": _}:
            return True
        case _:
            return False


def check_request_id(message: JSONRPCMessage, raw: str | bytes) -> None:
    """Reject a request that only validated because `JSONRPCNotification` ignores its invalid `id`.

    Raises:
        ValidationError: `raw`, which decoded to `message`, is a request with an invalid id.
    """
    if isinstance(message, JSONRPCNotification) and _is_request(decoded := pydantic_core.from_json(raw)):
        JSONRPCRequest.model_validate(decoded)


def recover_request_id(raw: str | bytes) -> RequestId | None:
    """The id to answer a malformed message with, or `None` unless it is a request with a valid one."""
    try:
        # The stdlib parser accepts lone surrogates, and deeper nesting than pydantic's does.
        decoded = json.loads(raw)
        request_id = as_request_id(decoded["id"]) if _is_request(decoded) else None
        if isinstance(request_id, str):
            request_id.encode()  # Raises on a lone surrogate, which could not be sent back.
    except (ValueError, RecursionError):
        return None
    return request_id


def error_reply(raw: str, exc: ValidationError) -> JSONRPCError | None:
    """The reply to a message that failed with `exc`, or `None` if it is not a request."""
    try:
        if not _is_request(json.loads(raw)):
            return None
    except json.JSONDecodeError:
        return None
    except (ValueError, RecursionError):
        pass  # Past the stdlib's integer or nesting limit too, so a request can't be ruled out.

    if exc.errors()[0]["type"] == "json_invalid":
        error = ErrorData(code=PARSE_ERROR, message="Parse error")
    else:
        error = ErrorData(code=INVALID_REQUEST, message="Invalid request")
    return JSONRPCError(jsonrpc="2.0", id=recover_request_id(raw), error=error)
