"""The entry point for applications that have many users, or their own authorization UI."""

from collections.abc import Callable, Mapping
from typing import Any
from urllib.parse import urlsplit

import httpx2

from mcp.client.oauth import _code_flow
from mcp.client.oauth._config import AppConfig
from mcp.client.oauth._models import AssertionProvider, AuthContext, AuthorizationResult
from mcp.client.oauth._settings import ServerSettings, ServerSettingsLookup
from mcp.client.oauth._steps import OAuthSteps
from mcp.client.oauth._stores import OAuthStore
from mcp.client.oauth._urls import is_ambiguous
from mcp.client.oauth._user_auth import AuthorizationHandler, UserAuth
from mcp.client.oauth._utils import check_id


class OAuthApp:
    """An OAuth client that gets, stores and refreshes tokens. Create one and use it for all users and MCP servers.

    Args:
        client_name: The name sent in Dynamic Client Registration, which the authorization server may show the user.
        store: Stores tokens and pending authorizations.
        redirect_uri: The URI that the authorization server redirects the user's browser to. Its path needs
            `{issuer_hash}`, as in `/oauth/{issuer_hash}/callback`, so that each authorization server gets a
            different URI (RFC 9700, section 4.4.2.2). With a Client ID Metadata Document, the SDK replaces
            `{issuer_hash}` with `cimd`.
        authorization_handler: A function that runs the authorization flow when an MCP request needs it. The SDK
            then retries the request. Without a handler, the request raises `AuthorizationRequiredError`.
        client_metadata_url: The URL of your Client ID Metadata Document. The SDK uses it as the client ID if the
            authorization server supports Client ID Metadata Documents and the `iss` parameter (RFC 9207).
        assertion_provider: Signs client assertions, if your Client ID Metadata Document declares `private_key_jwt`.
        registration_params: Additional client metadata to send in Dynamic Client Registration.
        server_settings: A mapping from exact MCP server URL to `ServerSettings`, or an async function that returns
            the settings. The SDK calls the function on every request.
        steps: An instance of your `OAuthSteps` subclass.
        http_client_factory: Returns a new HTTP client, such as one with a proxy. The SDK calls it for each discovery,
            registration, token and revocation request, and closes the client and its transport afterwards. Servers
            choose where these requests go, so the SDK doesn't send the client's auth, cookies or headers, except
            `User-Agent`. It does send client certificates, and headers that event hooks add. If those are meant for
            one MCP server, give that server a separate `OAuthApp`.
    """

    def __init__(
        self,
        client_name: str,
        *,
        store: OAuthStore,
        redirect_uri: str | None = None,
        authorization_handler: AuthorizationHandler | None = None,
        client_metadata_url: str | None = None,
        assertion_provider: AssertionProvider | None = None,
        registration_params: Mapping[str, Any] | None = None,
        server_settings: Mapping[str, ServerSettings] | ServerSettingsLookup | None = None,
        steps: OAuthSteps | None = None,
        http_client_factory: Callable[[], httpx2.AsyncClient] | None = None,
    ) -> None:
        if client_metadata_url:
            _check_client_metadata_url(client_metadata_url)
        elif assertion_provider:
            raise ValueError("Pass client_metadata_url= too, or move assertion_provider= to a RegisteredClient")
        self._handler = authorization_handler
        self._config = AppConfig(
            client_name=client_name,
            client_metadata_url=client_metadata_url,
            assertion_provider=assertion_provider,
            http_client_factory=http_client_factory,
            default_settings=ServerSettings(redirect_uri=redirect_uri, registration_params=registration_params or {}),
            server_settings={} if server_settings is None else server_settings,
            steps=steps or OAuthSteps(),
            store=store,
        )

    def auth(self, server_url: str, *, user_id: str, account: str | None = None) -> UserAuth:
        """Return the `httpx2.Auth` for one user and one MCP server.

        The tokens are in the store, so you can call this again for each request.

        Args:
            server_url: The MCP server's URL. Tokens are stored under this exact string.
            user_id: Your ID for the person or team that owns the tokens.
            account: A label that you choose, such as `"work"`, if the user has several accounts on this MCP server.
                Each account has separate tokens.
        """
        check_id("user_id", user_id)
        if account is not None:
            check_id("account", account)
        context = AuthContext(server_url=server_url, user_id=user_id, account=account)
        return UserAuth(self._config, context, self._handler)

    async def finish_authorization(self, callback_url: str, *, user_id: str, session_id: str) -> AuthorizationResult:
        """Validate the authorization response, exchange the authorization code for tokens, and store them.

        You can call this in any process that uses the same store. If an earlier call finished the flow, this returns
        that result with `repeated=True`, or raises `AuthorizationFailedError` if the flow failed. It does so even if
        `callback_url` has a different authorization code.

        Args:
            callback_url: The URL that the browser requested, unchanged. Its path must match the redirect URI's path.
            user_id: The user who is signed in to your application in that browser. If the tokens belong to a team,
                pass the ID of that user's team. Never take it from the URL.
            session_id: The ID of that browser's session with your application. Never take it from the URL.

        Raises:
            AuthorizationFailedError: The user has to start again, or use the session that started the flow.
            OAuthUnavailableError: The store or your `server_settings` function failed. You can retry with the same URL.
        """
        check_id("user_id", user_id)
        check_id("session_id", session_id)
        return await _code_flow.finish(self._config, callback_url, user_id=user_id, session_id=session_id)


def _check_client_metadata_url(url: str) -> None:
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname or parts.path in ("", "/") or is_ambiguous(url):
        raise ValueError("client_metadata_url must be HTTPS with a path, and no credentials, fragment or dot segments")
