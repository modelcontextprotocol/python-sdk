"""`BrowserAuth` and `ClientCredentialsAuth`, used through `Client`."""

import anyio
import httpx2
import pytest
from inline_snapshot import snapshot
from trio.testing import MockClock

from mcp import Client
from mcp.client.oauth import (
    AuthorizationFailedError,
    BrowserAuth,
    ClientCredentialsAuth,
    Discovery,
    OAuthApp,
    OAuthError,
    OAuthSteps,
    ServerSettings,
    StepContext,
)
from tests.client.oauth._harness import (
    AUTHORIZE_URL,
    CLIENT_METADATA_URL,
    ISSUER,
    OTHER_ISSUER,
    OTHER_SERVER_URL,
    REDIRECT_URI,
    RESOURCE_METADATA_URL,
    SERVER_URL,
    TOKEN_URL,
    AuthorizationServer,
    Network,
    Store,
    authorize,
    call_server,
    echo_token,
    never_called,
    on_asyncio,
    open_url,
    sign,
)

pytestmark = pytest.mark.anyio


@on_asyncio
async def test_browser_auth_authorizes_after_a_401_and_retries_the_request(network: Network) -> None:
    """Spec-mandated: discovery, registration, authorization and the token request follow the first 401."""
    auth = BrowserAuth("Test app", open_url=open_url)

    with anyio.fail_after(5):
        async with Client(SERVER_URL, auth=auth) as client:
            assert network.log == snapshot(
                [
                    "POST https://mcp.example.com/mcp",
                    "GET https://mcp.example.com/.well-known/oauth-protected-resource/mcp",
                    "GET https://auth.example.com/.well-known/oauth-authorization-server",
                    "POST https://auth.example.com/register",
                    "GET https://auth.example.com/authorize",
                    "POST https://auth.example.com/token",
                    "POST https://mcp.example.com/mcp",
                ]
            )
            assert await echo_token(client) == "access-1"


@on_asyncio
async def test_browser_auth_gets_separate_tokens_for_each_mcp_server(network: Network) -> None:
    """Spec-mandated: an access token is requested for one MCP server, and sent only to that server."""
    auth = BrowserAuth("Test app", open_url=open_url)

    with anyio.fail_after(5):
        assert await call_server(auth, SERVER_URL) == "access-1"
        assert await call_server(auth, OTHER_SERVER_URL) == "access-2"
        assert await call_server(auth, SERVER_URL) == "access-1"

    assert [request.query["resource"] for request in network.sent(AUTHORIZE_URL)] == [SERVER_URL, OTHER_SERVER_URL]
    assert "Authorization" not in network.sent(OTHER_SERVER_URL)[0].headers


@on_asyncio
async def test_browser_auth_refreshes_the_tokens_of_an_earlier_run_without_the_browser(
    store: Store, clock: MockClock
) -> None:
    """SDK-defined: the store holds everything that a new process needs to refresh an expired access token."""
    with anyio.fail_after(5):
        await BrowserAuth("Test app", store=store, open_url=open_url).for_server(SERVER_URL).authorize()

    clock.jump(3600)

    assert await call_server(BrowserAuth("Test app", store=store, open_url=never_called)) == "access-2"


@on_asyncio
async def test_browser_auth_raises_after_one_prompt_if_the_user_refuses(
    network: Network, auth_server: AuthorizationServer
) -> None:
    """SDK-defined: `Client` doesn't fall back to `initialize`, which would open the browser a second time."""
    auth_server.user_consents = False

    with anyio.fail_after(5), pytest.raises(AuthorizationFailedError) as exc_info:
        await call_server(BrowserAuth("Test app", open_url=open_url))

    assert exc_info.value.reason == "access_denied"
    assert len(network.sent(AUTHORIZE_URL)) == 1


async def test_the_arguments_of_browser_auth_reach_its_steps() -> None:
    """SDK-defined: they mean the same as those of `OAuthApp`."""
    params = {"software_id": "1"}
    contexts: list[StepContext] = []

    class Steps(OAuthSteps):
        async def discover(self, ctx: StepContext) -> Discovery:
            contexts.append(ctx)
            return await super().discover(ctx)

    auth = BrowserAuth(
        "Test app",
        redirect_uri=REDIRECT_URI,
        client_metadata_url=CLIENT_METADATA_URL,
        registration_params=params,
        server_settings={SERVER_URL: ServerSettings(issuer=ISSUER)},
        steps=Steps(),
        http_client_factory=httpx2.AsyncClient,
    )
    await auth.for_server(SERVER_URL).discover()

    [ctx] = contexts
    assert (ctx.client_name, ctx.client_metadata_url) == ("Test app", CLIENT_METADATA_URL)
    assert ctx.http_client_factory is httpx2.AsyncClient
    assert ctx.settings == ServerSettings(issuer=ISSUER, redirect_uri=REDIRECT_URI, registration_params=params)


async def test_browser_auth_ignores_a_request_that_is_not_from_an_mcp_transport(network: Network) -> None:
    """SDK-defined: an application can use the transport's HTTP client for its other requests."""
    async with httpx2.AsyncClient(auth=BrowserAuth("Test app", open_url=never_called)) as http_client:
        response = await http_client.get(SERVER_URL)

    assert response.status_code == 401
    assert network.log == [f"GET {SERVER_URL}"]


async def test_client_credentials_auth_gets_a_token_with_its_secret(
    network: Network, auth_server: AuthorizationServer
) -> None:
    """Spec-mandated (RFC 6749, section 4.4): the client authenticates itself. MCP also requires `resource`."""
    auth_server.pre_register("my-client")
    auth = ClientCredentialsAuth(
        SERVER_URL, issuer=ISSUER, client_id="my-client", client_secret="my-secret", scopes=["read"]
    )

    assert await call_server(auth) == "access-1"

    [request] = network.sent(TOKEN_URL)
    assert request.form == snapshot(
        {
            "resource": "https://mcp.example.com/mcp",
            "scope": "read",
            "grant_type": "client_credentials",
            "client_id": "my-client",
            "client_secret": "my-secret",
        }
    )


async def test_client_credentials_auth_gets_a_token_with_a_client_assertion(
    network: Network, auth_server: AuthorizationServer
) -> None:
    """Spec-mandated (RFC 7523, section 2.2) for the parameters. Using the issuer as audience is SDK-defined."""
    auth_server.pre_register("my-client", "none")
    auth = ClientCredentialsAuth(
        SERVER_URL, issuer=ISSUER, client_id="my-client", assertion_provider=sign, scopes=["read", "write"]
    )

    assert await call_server(auth) == "access-1"

    [request] = network.sent(TOKEN_URL)
    assert request.form == snapshot(
        {
            "resource": "https://mcp.example.com/mcp",
            "scope": "read write",
            "grant_type": "client_credentials",
            "client_id": "my-client",
            "client_assertion_type": "urn:ietf:params:oauth:client-assertion-type:jwt-bearer",
            "client_assertion": "jwt-for-https://auth.example.com",
        }
    )


async def test_client_credentials_auth_uses_its_issuer_and_resource_even_if_the_mcp_server_lists_others(
    network: Network, auth_server: AuthorizationServer
) -> None:
    """SDK-defined: an MCP server may list only the authorization server that it uses for people."""
    auth_server.pre_register("my-client")
    metadata = {"resource": "https://mcp.example.com", "authorization_servers": [OTHER_ISSUER]}
    network.respond(RESOURCE_METADATA_URL, json=metadata)
    auth = ClientCredentialsAuth(
        SERVER_URL,
        issuer=ISSUER,
        client_id="my-client",
        client_secret="my-secret",
        scopes=["read"],
        resource=SERVER_URL,
    )

    assert await call_server(auth) == "access-1"


async def test_client_credentials_auth_raises_for_a_different_mcp_server(network: Network) -> None:
    """SDK-defined: an instance belongs to its `server_url`."""
    auth = ClientCredentialsAuth(
        SERVER_URL, issuer=ISSUER, client_id="my-client", client_secret="my-secret", scopes=["read"]
    )

    with pytest.raises(OAuthError) as exc_info:
        await call_server(auth, OTHER_SERVER_URL)

    assert exc_info.value.reason == "wrong_server"
    assert network.requests == []


@pytest.mark.parametrize("url", ["http://mcp.example.com/mcp", "http://localhost.example.com/mcp"])
async def test_client_credentials_auth_refuses_http_unless_the_host_is_loopback(network: Network, url: str) -> None:
    """Spec-mandated (RFC 6750, section 5.3): bearer tokens need TLS."""
    auth = ClientCredentialsAuth(url, issuer=ISSUER, client_id="my-client", client_secret="my-secret", scopes=["read"])

    with pytest.raises(OAuthError) as exc_info:
        await call_server(auth, url)

    assert (exc_info.value.reason, network.requests) == ("insecure_server_url", [])


async def test_client_credentials_auth_uses_its_http_client(network: Network, auth_server: AuthorizationServer) -> None:
    """SDK-defined: it has the application's proxy and TLS settings."""
    auth_server.pre_register("my-client")

    auth = ClientCredentialsAuth(
        SERVER_URL,
        issuer=ISSUER,
        client_id="my-client",
        client_secret="my-secret",
        scopes=["read"],
        http_client_factory=lambda: httpx2.AsyncClient(headers={"User-Agent": "my-app"}),
    )
    await call_server(auth)

    assert network.sent(TOKEN_URL)[0].headers["User-Agent"] == "my-app"


def test_client_credentials_auth_needs_exactly_one_credential() -> None:
    """SDK-defined: the constructor raises, instead of the first request."""
    with pytest.raises(ValueError) as neither:
        ClientCredentialsAuth(SERVER_URL, issuer=ISSUER, client_id="id", scopes=[])
    with pytest.raises(ValueError) as both:
        ClientCredentialsAuth(
            SERVER_URL,
            issuer=ISSUER,
            client_id="id",
            client_secret="secret",
            assertion_provider=never_called,
            scopes=[],
        )

    assert str(neither.value) == str(both.value) == snapshot("Pass either client_secret= or assertion_provider=")


async def test_browser_auth_shares_tokens_with_the_local_user_of_an_oauth_app() -> None:
    """SDK-defined: an application can use both classes with one store, and the user signs in once."""
    store = Store()
    await authorize(OAuthApp("Test app", store=store, redirect_uri=REDIRECT_URI).auth(SERVER_URL, user_id="local"))

    assert await BrowserAuth("Test app", store=store).for_server(SERVER_URL).get_access_token() == "access-1"
