"""The `httpx2.Auth` for an access token that the application manages."""

import re
from collections.abc import AsyncGenerator, Awaitable, Callable

import httpx2

from mcp.client.oauth import _http
from mcp.client.oauth._errors import AuthorizationRequiredError, OAuthError, rejection_error, wrap_errors
from mcp.client.oauth._httpx_auth import AsyncAuth, read_challenge, server_url_of, with_token
from mcp.client.oauth._models import ACCESS_TOKEN_PATTERN
from mcp.client.oauth._settings import ServerSettings, check_https


class BearerAuth(AsyncAuth):
    """Send a token that you manage, and raise `AuthorizationRequiredError` if the MCP server rejects it.

    Args:
        token: The access token, or an async function that returns it. The SDK calls the function before each
            request. After a 401 it calls the function again, and retries once if the access token has changed.
        on_unauthorized: An async function that the SDK calls with the rejected access token after a 401, before it
            calls `token` again.
        allow_insecure_http: Allow an `http://` MCP server that is not on a loopback address.
    """

    def __init__(
        self,
        token: str | Callable[[], Awaitable[str | None]],
        *,
        on_unauthorized: Callable[[str], Awaitable[object]] | None = None,
        allow_insecure_http: bool = False,
    ) -> None:
        if on_unauthorized and isinstance(token, str):
            raise ValueError("on_unauthorized= requires token to be a function")
        self._token = token
        self._on_unauthorized = on_unauthorized
        self._settings = ServerSettings(allow_insecure_http=allow_insecure_http)

    async def async_auth_flow(self, request: httpx2.Request) -> AsyncGenerator[httpx2.Request, httpx2.Response]:
        check_https(self._settings, str(request.url))
        await request.aread()
        server_url = server_url_of(request)
        token = await self._current_token()
        response = yield with_token(request, token)
        challenge = await read_challenge(response, server_url)
        if token and challenge and not challenge.insufficient_scope:
            if new_token := await self._replacement(token):
                response = yield with_token(request, new_token)
                challenge = await read_challenge(response, server_url)
        if challenge:
            error = rejection_error(challenge) if token else AuthorizationRequiredError(reason="no_tokens")
            error.challenge = challenge
            error.response = _http.without_request(response)
            raise error

    async def _current_token(self) -> str | None:
        with wrap_errors("Your token function"):
            token = self._token if isinstance(self._token, str) else await self._token()
        if token and not re.fullmatch(ACCESS_TOKEN_PATTERN, token):  # httpx2's error would contain the token.
            raise OAuthError("The access token has a character that a header can't contain", reason="invalid_value")
        return token

    async def _replacement(self, rejected_token: str) -> str | None:
        if self._on_unauthorized:
            with wrap_errors("on_unauthorized"):
                await self._on_unauthorized(rejected_token)
        token = await self._current_token()
        return None if token == rejected_token else token
