"""The base class and helpers for this package's `httpx2.Auth` classes."""

from typing import NoReturn

import httpx2

from mcp.client._message_kind import MESSAGE_KIND_EXTENSION
from mcp.client.oauth._challenge import Challenge
from mcp.client.oauth._errors import OAuthError
from mcp.shared._httpx_utils import SERVER_URL_EXTENSION
from mcp.shared._request_clock import request_was_abandoned


class AsyncAuth(httpx2.Auth):
    def sync_auth_flow(self, request: httpx2.Request) -> NoReturn:
        raise RuntimeError(f"{type(self).__name__} needs an httpx2.AsyncClient")


def server_url_of(request: httpx2.Request) -> str:
    """Return the MCP server URL that the application gave the transport, or else the request's URL."""
    return request.extensions.get(SERVER_URL_EXTENSION) or str(request.url)


async def read_challenge(response: httpx2.Response, server_url: str) -> Challenge | None:
    if challenge := Challenge.from_response(response, server_url):
        await response.aread()  # Release the connection, because a token request may use the same pool.
    return challenge


def with_token(request: httpx2.Request, token: str | None) -> httpx2.Request:
    # In protocol versions before 2026-07-28, cancelling a request doesn't stop the transport from sending it.
    if request.extensions.get(MESSAGE_KIND_EXTENSION) == "request" and request_was_abandoned():
        raise OAuthError("The request was cancelled while it waited for a token", reason="interrupted")
    request.headers.pop("Authorization", None)  # The application may have copied it from an incoming request.
    if token:
        request.headers["Authorization"] = f"Bearer {token}"
    return request
