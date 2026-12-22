"""`httpx2.Auth` classes for a single user or service."""

from collections.abc import AsyncGenerator, Awaitable, Callable, Mapping, Sequence
from functools import partial
from typing import Any

import httpx2

from mcp.client.oauth._app import OAuthApp
from mcp.client.oauth._browser import authorize_in_browser
from mcp.client.oauth._httpx_auth import AsyncAuth
from mcp.client.oauth._models import AssertionProvider, RegisteredClient
from mcp.client.oauth._settings import ServerSettings, ServerSettingsLookup, client_credentials
from mcp.client.oauth._steps import OAuthSteps
from mcp.client.oauth._stores import InMemoryOAuthStore, OAuthStore
from mcp.client.oauth._user_auth import UserAuth
from mcp.shared._httpx_utils import SERVER_URL_EXTENSION

_USER_ID = "local"


async def _unauthenticated(request: httpx2.Request) -> AsyncGenerator[httpx2.Request, httpx2.Response]:
    """Send the request without a token, because it did not come from an MCP transport."""
    yield request


class BrowserAuth(AsyncAuth):
    """Run the authorization code flow in this machine's browser. Each MCP server gets separate tokens.

    It gets the server URL from the MCP transport, and adds no token to other requests. See `OAuthApp` for more about
    the arguments that both classes have.

    Args:
        client_name: Your application's name, which the authorization server may show the user.
        store: Stores the tokens, under `user_id="local"`. By default they are kept in memory.
        redirect_uri: The loopback URI to listen on. The default is `/{issuer_hash}/callback` on a free port.
        client_metadata_url: The URL of your Client ID Metadata Document.
        registration_params: Additional client metadata to send in Dynamic Client Registration.
        server_settings: The `ServerSettings` for each MCP server URL.
        steps: An instance of your `OAuthSteps` subclass.
        http_client_factory: Returns a new HTTP client for each OAuth request.
        open_url: Opens a URL in the user's browser, without blocking. It receives a loopback URL that redirects to the
            authorization URL. By default, the SDK opens the system browser and prints the authorization URL.
    """

    def __init__(
        self,
        client_name: str,
        *,
        store: OAuthStore | None = None,
        redirect_uri: str | None = None,
        client_metadata_url: str | None = None,
        registration_params: Mapping[str, Any] | None = None,
        server_settings: Mapping[str, ServerSettings] | ServerSettingsLookup | None = None,
        steps: OAuthSteps | None = None,
        http_client_factory: Callable[[], httpx2.AsyncClient] | None = None,
        open_url: Callable[[str], Awaitable[object]] | None = None,
    ) -> None:
        self._app = OAuthApp(
            client_name,
            store=InMemoryOAuthStore() if store is None else store,
            redirect_uri=redirect_uri,
            authorization_handler=partial(authorize_in_browser, open_url=open_url),
            client_metadata_url=client_metadata_url,
            registration_params=registration_params,
            server_settings=server_settings,
            steps=steps,
            http_client_factory=http_client_factory,
        )

    def for_server(self, server_url: str) -> UserAuth:
        """Return the `UserAuth` for one MCP server, to authorize now or to read or delete its tokens."""
        return self._app.auth(server_url, user_id=_USER_ID)

    def async_auth_flow(self, request: httpx2.Request) -> AsyncGenerator[httpx2.Request, httpx2.Response]:
        if (url := request.extensions.get(SERVER_URL_EXTENSION)) is None:
            return _unauthenticated(request)
        return self.for_server(url).async_auth_flow(request)


class ClientCredentialsAuth(AsyncAuth):
    """Get access tokens for one MCP server with the client credentials grant.

    Args:
        server_url: The MCP server's URL. A request to any other URL raises `OAuthError`.
        issuer: The authorization server that your client is registered with. The MCP server doesn't have to list it.
        client_id: Your client's ID.
        client_secret: Your client's secret.
        assertion_provider: Signs client assertions for `private_key_jwt`. Pass this or `client_secret`.
        scopes: The scopes to request, or `[]` for the authorization server's default scopes.
        resource: The `resource` to request instead of `server_url`. The MCP server receives a token for this resource.
        allow_insecure_http: Allow an `http://` MCP server or `issuer` that is not on a loopback address.
        http_client_factory: Returns a new HTTP client for each OAuth request.
    """

    def __init__(
        self,
        server_url: str,
        *,
        issuer: str,
        client_id: str,
        client_secret: str | None = None,
        assertion_provider: AssertionProvider | None = None,
        scopes: Sequence[str],
        resource: str | None = None,
        allow_insecure_http: bool = False,
        http_client_factory: Callable[[], httpx2.AsyncClient] | None = None,
    ) -> None:
        if bool(client_secret) == bool(assertion_provider):
            raise ValueError("Pass either client_secret= or assertion_provider=")
        client = RegisteredClient(
            issuer=issuer, client_id=client_id, client_secret=client_secret, assertion_provider=assertion_provider
        )
        settings = ServerSettings(
            client=client,
            issuer=issuer,
            grant=client_credentials,
            scopes=scopes,
            resource=resource,
            allow_insecure_http=allow_insecure_http,
        )
        app = OAuthApp(
            client_id,
            store=InMemoryOAuthStore(),
            server_settings={server_url: settings},
            http_client_factory=http_client_factory,
        )
        self._auth = app.auth(server_url, user_id=_USER_ID)

    def async_auth_flow(self, request: httpx2.Request) -> AsyncGenerator[httpx2.Request, httpx2.Response]:
        return self._auth.async_auth_flow(request)
