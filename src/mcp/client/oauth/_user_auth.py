"""The `httpx2.Auth` for one user and one MCP server."""

from collections.abc import AsyncGenerator, Awaitable, Callable, Generator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import replace
from functools import partial
from typing import Any

import httpx2
from mcp_types import INVALID_REQUEST

from mcp.client._message_kind import MESSAGE_KIND_EXTENSION, SSE_TRANSPORT_EXTENSION
from mcp.client.oauth import _code_flow, _http
from mcp.client.oauth._challenge import Challenge, step_up_scopes
from mcp.client.oauth._config import AppConfig
from mcp.client.oauth._errors import AuthorizationRequiredError, OAuthError
from mcp.client.oauth._httpx_auth import AsyncAuth, read_challenge, server_url_of, with_token
from mcp.client.oauth._models import (
    AuthContext,
    AuthorizationRequest,
    AuthorizationResult,
    AuthStatus,
    Discovery,
    Tokens,
)
from mcp.client.oauth._request_authorizer import Prompt, RequestAuthorizer
from mcp.client.oauth._settings import ServerSettings, check_https
from mcp.client.oauth._telemetry import log_fields, logger
from mcp.client.oauth._token_manager import TokenManager
from mcp.client.oauth._token_state import TokenState
from mcp.client.oauth._urls import origin, parse_url
from mcp.client.oauth._utils import check_id
from mcp.client.streamable_http import MCP_SESSION_ID
from mcp.shared._per_request_error import PerRequestError
from mcp.shared.exceptions import SessionNotFoundError

AuthorizationHandler = Callable[["UserAuth", Challenge | None], Awaitable[object]]
"""Calls `start_authorization`, sends the user to the authorization URL, and returns once the flow has finished."""


class UserAuth(AsyncAuth):
    """An `httpx2.Auth` that sends one user's access token to one MCP server. Get it from `OAuthApp.auth`.

    It replaces any `Authorization` header on the request, and sends a request without a token only if no tokens are
    stored. If you cancel a call during a token request, the cancellation waits until the new tokens are stored.
    """

    # Keeps the settings and store out of `vars()`, which some JSON encoders call on `AuthorizationRequiredError.auth`.
    __slots__ = ("_config", "_context", "_handler", "_url")

    def __init__(self, config: AppConfig, context: AuthContext, handler: AuthorizationHandler | None) -> None:
        self._config = config
        self._context = context
        self._handler = handler
        self._url = parse_url(context.server_url)

    @property
    def server_url(self) -> str:
        """The `server_url` passed to `OAuthApp.auth`."""
        return self._context.server_url

    @property
    def user_id(self) -> str:
        """The `user_id` passed to `OAuthApp.auth`."""
        return self._context.user_id

    @property
    def account(self) -> str | None:
        """The `account` passed to `OAuthApp.auth`."""
        return self._context.account

    async def authorize(self) -> None:
        """Call `authorization_handler` now, instead of when an MCP request gets a 401.

        Raises:
            AuthorizationFailedError: The user has to start again.
            OAuthUnavailableError: A server or the store is unavailable.
        """
        if self._handler is None:
            raise RuntimeError("authorize() needs authorization_handler=. Otherwise call start_authorization()")
        with self._annotate_errors():
            await self._handler(self, None)

    async def start_authorization(
        self,
        challenge: Challenge | None = None,
        *,
        session_id: str | None = None,
        data: Mapping[str, Any] | None = None,
        additional_scopes: Sequence[str] = (),
        params: Mapping[str, str | None] | None = None,
        redirect_uri: str | None = None,
    ) -> AuthorizationRequest:
        """Start the authorization code flow, and return the authorization URL to send the user to.

        Args:
            challenge: The `challenge` of an `AuthorizationRequiredError`. Never accept one from a browser.
            session_id: The ID of the browser's session with your application. Only that session can finish the flow.
                It is required unless the application has an `authorization_handler`.
            data: JSON values that `finish_authorization` returns. They are stored, not sent to the browser.
            additional_scopes: Scopes to request in addition to those that the SDK selects.
            params: Parameters to add to the authorization URL. A value of `None` removes that parameter.
            redirect_uri: The redirect URI to use instead of the configured one.

        Raises:
            PreRegistrationRequiredError: The SDK can't get a client ID for the authorization server.
            OAuthUnavailableError: A server or the store is unavailable.
        """
        if session_id is not None or self._handler is None:
            check_id("session_id", session_id)
        settings = await self.get_settings()
        if settings.grant:
            raise RuntimeError("Can't start the authorization code flow because ServerSettings.grant is set")
        if redirect_uri:
            settings = replace(settings, redirect_uri=redirect_uri)
        with self._annotate_errors():
            return await _code_flow.start(
                self._config.manager(self._context, settings),
                challenge,
                session_id=session_id,
                data=data or {},
                additional_scopes=additional_scopes,
                params=params or {},
            )

    async def finish_authorization(self, callback_url: str, *, session_id: str | None = None) -> AuthorizationResult:
        """Finish the flow from an `authorization_handler`. A web application calls `OAuthApp.finish_authorization`.

        Raises:
            AuthorizationFailedError: The user has to start again.
        """
        return await _code_flow.finish(
            self._config, callback_url, user_id=self.user_id, session_id=session_id, context=self._context
        )

    async def get_access_token(self, *, rejected_token: str | None = None, challenge: Challenge | None = None) -> str:
        """Return the access token, for requests that you send yourself. The SDK refreshes it if it expires soon.

        Args:
            rejected_token: The access token that the MCP server just rejected. The SDK tries to replace it.
            challenge: The result of `Challenge.from_response` for that rejection.

        Raises:
            AuthorizationRequiredError: The user has to authorize. This method never calls `authorization_handler`.
            OAuthUnavailableError: A server or the store is unavailable.
        """
        with self._annotate_errors(challenge):
            manager = await self._manager()
            check_https(manager.settings, self.server_url)
            authorizer = RequestAuthorizer(manager)
            state = await authorizer.before_request()
            was_rejected = state.require_tokens().access_token == rejected_token
            if was_rejected or not state.has_requested(step_up_scopes(challenge)):
                state = await authorizer.after_rejection(state, challenge or Challenge(server_url=self.server_url))
            return state.require_tokens().access_token

    async def refresh(self) -> Tokens:
        """Get new tokens now, even if the access token is valid or an earlier refresh failed.

        Raises:
            AuthorizationRequiredError: The user has to authorize.
            OAuthUnavailableError: A server or the store is unavailable.
        """
        with self._annotate_errors():
            manager = await self._manager()
            state = await manager.renew(await manager.load(), force=True)
            return state.require_tokens()

    async def status(self) -> AuthStatus:
        """Return the status of the stored tokens. This contacts no server, so it can't detect revoked tokens.

        Raises:
            OAuthUnavailableError: The store is unavailable.
        """
        with self._annotate_errors():
            manager = await self._manager()
            return await manager.status()

    async def discover(self) -> Discovery:
        """Run discovery. Have a person confirm the issuer before you use it in a `RegisteredClient` with a secret.

        Raises:
            OAuthError: The metadata is missing or invalid.
            OAuthUnavailableError: A server or the store is unavailable.
        """
        with self._annotate_errors():
            manager = await self._manager()
            return await manager.runner_for(await manager.load()).discover()

    async def get_settings(self) -> ServerSettings:
        """Return the settings for this user and MCP server, including the defaults from `OAuthApp`.

        Raises:
            OAuthUnavailableError: Your `server_settings` function failed.
        """
        with self._annotate_errors():
            return await self._config.settings(self._context)

    async def get_tokens(self) -> Tokens | None:
        """Return the stored tokens without refreshing them.

        Raises:
            OAuthUnavailableError: The store is unavailable.
        """
        return (await self._load()).tokens

    async def set_tokens(self, tokens: Tokens, *, overwrite: bool = True) -> bool:
        """Store tokens that you got elsewhere, and return whether they were stored.

        The SDK runs discovery, and uses the discovered endpoints instead of those in `tokens`. `tokens.client`
        defaults to `ServerSettings.client`. With `overwrite=False`, the SDK keeps any tokens that are already stored.

        Raises:
            OAuthError: The tokens are for a different issuer or resource, or discovery failed.
        """
        with self._annotate_errors():
            manager = await self._manager()
            return await manager.import_tokens(tokens, overwrite=overwrite)

    async def delete_tokens(self, *, revoke: bool = True) -> bool:
        """Delete the stored tokens, and return whether the authorization server also revoked them.

        Raises:
            OAuthUnavailableError: The store is unavailable.
        """
        try:
            settings = await self.get_settings()
        except OAuthError as exc:  # The application may have deleted this server's settings already.
            logger.warning("Deleting tokens with the default settings: %s", exc, extra=log_fields(self._context))
            settings = self._config.default_settings
        with self._annotate_errors():
            if settings.grant:  # The user may also have authorized before `grant` was set.
                await self._config.manager(self._context, replace(settings, grant=None)).delete(revoke=revoke)
            return await self._config.manager(self._context, settings).delete(revoke=revoke)

    async def async_auth_flow(self, request: httpx2.Request) -> AsyncGenerator[httpx2.Request, httpx2.Response]:
        await request.aread()
        with self._annotate_errors():
            self._check_destination(request)
            manager = await self._manager()
            authorizer = RequestAuthorizer(manager, self._prompt_for(request))
            state = await authorizer.before_request()
            while True:
                if state.tokens:
                    check_https(manager.settings, str(request.url))
                response = yield with_token(request, state.tokens.access_token if state.tokens else None)
                challenge = await read_challenge(response, self.server_url)
                if challenge is None:
                    _check_session(request, response)
                    return
                with self._annotate_errors(challenge, _http.without_request(response)):
                    state = await authorizer.after_rejection(state, challenge)

    def _check_destination(self, request: httpx2.Request) -> None:
        expected = origin(self.server_url)
        on_origin = origin(str(request.url)) in (expected, expected.replace("http://", "https://"))
        if not on_origin or parse_url(server_url_of(request)) != self._url:
            message = "This auth object is for a different server URL. Create one for each MCP server"
            raise OAuthError(message, reason="wrong_server")

    def _prompt_for(self, request: httpx2.Request) -> Prompt | None:
        # No user expects a prompt for a session's GET and DELETE requests, a cancellation or the answer to a ping.
        kind = request.extensions.get(MESSAGE_KIND_EXTENSION)
        in_background = kind == "background" or (request.method != "POST" and MCP_SESSION_ID in request.headers)
        return partial(self._handler, self) if self._handler and not in_background else None

    async def _load(self) -> TokenState:
        with self._annotate_errors():
            manager = await self._manager()
            return await manager.load()

    async def _manager(self) -> TokenManager:
        return self._config.manager(self._context, await self.get_settings())

    @contextmanager
    def _annotate_errors(
        self, challenge: Challenge | None = None, response: httpx2.Response | None = None
    ) -> Generator[None]:
        try:
            yield
        except OAuthError as exc:
            if exc.context is None:  # Don't change an error from another `UserAuth` that the application called.
                exc.context = self._context
                if isinstance(exc, AuthorizationRequiredError):
                    exc.auth = self
                    exc.challenge = challenge
                    exc.response = exc.response or response
            raise


class _SessionNotFoundError(SessionNotFoundError, PerRequestError):
    pass


def _check_session(request: httpx2.Request, response: httpx2.Response) -> None:
    """Raise for a 404 that the transport wouldn't report (#2110).

    Authorizing again can change the client ID, and the server may have bound the session to the old one.
    """
    is_response = request.extensions.get(MESSAGE_KIND_EXTENSION) == "response"
    if response.status_code == 404 and (is_response or SSE_TRANSPORT_EXTENSION in request.extensions):
        raise _SessionNotFoundError(INVALID_REQUEST, "Session not found")
