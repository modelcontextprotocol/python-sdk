"""Which scopes the SDK's OAuth client requests, with and without a `select_scopes` callback."""

import json
from collections.abc import Awaitable, Callable
from functools import partial
from urllib.parse import parse_qs

import anyio
import httpx2
import pytest
from inline_snapshot import snapshot
from mcp_types import INTERNAL_ERROR, ListToolsResult, PaginatedRequestParams
from pydantic import AnyHttpUrl, AnyUrl
from starlette.responses import Response
from starlette.types import ASGIApp, Receive, Scope, Send

from mcp import MCPDeprecationWarning, MCPError
from mcp.client.auth import OAuthClientProvider, OAuthFlowError
from mcp.client.auth.extensions.client_credentials import (
    ClientCredentialsOAuthProvider,
    PrivateKeyJWTOAuthProvider,
    static_assertion_provider,
)
from mcp.server import Server, ServerRequestContext
from mcp.server.auth.settings import AuthSettings, ClientRegistrationOptions
from mcp.shared.auth import OAuthClientInformationFull
from tests.interaction._connect import BASE_URL
from tests.interaction._requirements import requirement
from tests.interaction.auth._harness import (
    REDIRECT_URI,
    HeadlessOAuth,
    InMemoryTokenStorage,
    auth_settings,
    connect_with_oauth,
    first_challenge_shim,
    m2m_token_shim,
    oauth_client_metadata,
    record_requests,
    step_up_shim,
)
from tests.interaction.auth._provider import InMemoryAuthorizationServerProvider

pytestmark = pytest.mark.anyio

each_machine_to_machine_provider = pytest.mark.parametrize(
    "build_auth",
    [
        partial(ClientCredentialsOAuthProvider, client_secret="secret"),
        partial(PrivateKeyJWTOAuthProvider, assertion_provider=static_assertion_provider("a.prebuilt.jwt")),
    ],
    ids=["client-secret", "private-key-jwt"],
)


async def list_tools(ctx: ServerRequestContext, params: PaginatedRequestParams | None) -> ListToolsResult:
    return ListToolsResult(tools=[])


def browser_login(
    select_scopes: Callable[[list[str]], Awaitable[list[str]]], client_info: OAuthClientInformationFull | None = None
) -> tuple[OAuthClientProvider, HeadlessOAuth]:
    headless = HeadlessOAuth()
    auth = OAuthClientProvider(
        server_url=f"{BASE_URL}/mcp",
        client_metadata=oauth_client_metadata(),
        storage=InMemoryTokenStorage(client_info=client_info),
        redirect_handler=headless.redirect_handler,
        callback_handler=headless.callback_handler,
        select_scopes=select_scopes,
    )
    return auth, headless


def requested_scopes(headless: HeadlessOAuth) -> list[str | None]:
    """The `scope` parameter of each authorization request, in order."""
    return [httpx2.URL(url).params.get("scope") for url in headless.authorize_urls]


def naming_no_scopes(*, authorization_server_lists: list[str] | None) -> AuthSettings:
    """Settings for an MCP server whose resource metadata has no `scopes_supported`."""
    return AuthSettings(
        issuer_url=AnyHttpUrl(BASE_URL),
        resource_server_url=AnyHttpUrl(f"{BASE_URL}/mcp"),
        validate_token_resource=True,
        client_registration_options=ClientRegistrationOptions(enabled=True, valid_scopes=authorization_server_lists),
    )


@requirement("client-auth:scope-selection:callback")
async def test_the_client_registers_and_signs_in_with_only_the_selected_scopes() -> None:
    """SDK-defined: the callback has the last word, over the `offline_access` the SDK adds too."""
    recorded, on_request = record_requests()
    provider = InMemoryAuthorizationServerProvider()
    server = Server("guarded", on_list_tools=list_tools)
    settings = auth_settings(
        required_scopes=["read"], scopes_supported=["read", "admin"], valid_scopes=["read", "admin", "offline_access"]
    )
    offered: list[list[str]] = []

    async def select_scopes(scopes: list[str]) -> list[str]:
        offered.append(scopes)
        return ["read"]

    auth, headless = browser_login(select_scopes)

    with anyio.fail_after(5):
        async with connect_with_oauth(
            server, provider=provider, settings=settings, auth=auth, headless=headless, on_request=on_request
        ) as (client, _):
            await client.list_tools()

    assert offered == [["read", "admin", "offline_access"]]
    assert [json.loads(r.content)["scope"] for r in recorded if r.path == "/register"] == ["read"]
    assert requested_scopes(headless) == ["read"]


@requirement("client-auth:scope-selection:callback")
async def test_selecting_no_scopes_omits_the_scope_parameter() -> None:
    """SDK-defined: an empty selection sends no `scope`, so the authorization server grants its defaults."""
    recorded, on_request = record_requests()
    provider = InMemoryAuthorizationServerProvider(default_scopes=["mcp"])
    server = Server("guarded", on_list_tools=list_tools)

    async def select_scopes(scopes: list[str]) -> list[str]:
        return []

    auth, headless = browser_login(select_scopes)

    with anyio.fail_after(5):
        async with connect_with_oauth(
            server, provider=provider, auth=auth, headless=headless, on_request=on_request
        ) as (client, _):
            await client.list_tools()

    [registration] = [json.loads(r.content) for r in recorded if r.path == "/register"]
    assert "scope" not in registration
    assert requested_scopes(headless) == [None]
    assert [token.scopes for token in provider.access_tokens.values()] == [["mcp"]]


@requirement("client-auth:scope-selection:callback")
async def test_a_step_up_selects_from_the_earlier_scopes_and_the_challenged_ones() -> None:
    """SDK-defined: a 403 cannot get a scope past the callback, and one the callback adds each time is sent once."""
    provider = InMemoryAuthorizationServerProvider()
    # Pre-registered, because the SDK's authorization server refuses scopes a client didn't register with.
    client_info = OAuthClientInformationFull(
        client_id="preregistered",
        token_endpoint_auth_method="none",
        redirect_uris=[AnyUrl(REDIRECT_URI)],
        scope="mcp profile write admin",
    )
    await provider.register_client(client_info)
    server = Server("guarded", on_list_tools=list_tools)
    step_up = step_up_shim('Bearer error="insufficient_scope", scope="write admin"')
    offered: list[list[str]] = []

    async def select_scopes(scopes: list[str]) -> list[str]:
        offered.append(scopes)
        return [scope for scope in scopes if scope != "admin"] + ["profile"]

    auth, headless = browser_login(select_scopes, client_info)

    with anyio.fail_after(5):
        async with connect_with_oauth(
            server,
            provider=provider,
            auth=auth,
            headless=headless,
            app_shim=step_up,
        ) as (client, _):
            await client.list_tools()

    assert offered == [["mcp"], ["mcp", "profile", "write", "admin"]]
    assert requested_scopes(headless) == ["mcp profile", "mcp profile write"]


@requirement("client-auth:scope-selection:callback")
@pytest.mark.parametrize("at_step_up", [["read"], ["read", "offline_access"]])
async def test_a_request_that_needs_a_scope_the_callback_leaves_out_fails_without_another_sign_in(
    at_step_up: list[str],
) -> None:
    """SDK-defined: a new token would give no more access, so the client keeps using the one it has."""
    provider = InMemoryAuthorizationServerProvider()
    server = Server("guarded", on_list_tools=list_tools)
    settings = auth_settings(required_scopes=["read"])
    step_up = step_up_shim('Bearer error="insufficient_scope", scope="write"')
    selections = iter([["read"], at_step_up])

    async def select_scopes(scopes: list[str]) -> list[str]:
        return next(selections)

    auth, headless = browser_login(select_scopes)

    with anyio.fail_after(5):
        # A pinned version connects without a request, so the first call meets the 401 and the second the 403.
        async with connect_with_oauth(
            server,
            provider=provider,
            settings=settings,
            auth=auth,
            headless=headless,
            app_shim=step_up,
            mode="2026-07-28",
        ) as (client, _):
            await client.list_tools(cache_mode="bypass")
            with pytest.raises(MCPError) as exc_info:
                await client.list_tools(cache_mode="bypass")
            await client.list_tools(cache_mode="bypass")

    assert exc_info.value.code == INTERNAL_ERROR
    assert requested_scopes(headless) == ["read"]


@requirement("client-auth:scope-selection:callback")
async def test_a_step_up_for_a_scope_already_granted_signs_in_again_when_the_callback_leaves_nothing_out() -> None:
    """SDK-defined: only the callback's refusal skips a step-up, since the token's recorded scope may be stale."""
    provider = InMemoryAuthorizationServerProvider()
    server = Server("guarded", on_list_tools=list_tools)

    async def select_scopes(scopes: list[str]) -> list[str]:
        return scopes

    auth, headless = browser_login(select_scopes)

    with anyio.fail_after(5):
        async with connect_with_oauth(
            server,
            provider=provider,
            auth=auth,
            headless=headless,
            app_shim=step_up_shim('Bearer error="insufficient_scope", scope="mcp"'),
        ) as (client, _):
            await client.list_tools()

    assert requested_scopes(headless) == ["mcp", "mcp"]


@requirement("client-auth:scope-selection:callback")
async def test_another_provider_sharing_the_client_metadata_cannot_widen_the_selection() -> None:
    """SDK-defined: the selection holds when another sign-in runs between registration and authorization."""
    provider = InMemoryAuthorizationServerProvider()
    server = Server("guarded", on_list_tools=list_tools)
    settings = auth_settings(
        required_scopes=["read"], scopes_supported=["read", "admin"], valid_scopes=["read", "admin"]
    )
    shared_metadata = oauth_client_metadata()
    connect = partial(connect_with_oauth, server, provider=provider, settings=settings)

    class InterruptedStorage(InMemoryTokenStorage):
        async def set_client_info(self, client_info: OAuthClientInformationFull) -> None:
            async with connect(client_metadata=shared_metadata) as (other_client, _):
                await other_client.list_tools()

    async def select_scopes(scopes: list[str]) -> list[str]:
        return ["read"]

    headless = HeadlessOAuth()
    auth = OAuthClientProvider(
        server_url=f"{BASE_URL}/mcp",
        client_metadata=shared_metadata,
        storage=InterruptedStorage(),
        redirect_handler=headless.redirect_handler,
        callback_handler=headless.callback_handler,
        select_scopes=select_scopes,
    )

    with anyio.fail_after(5):
        async with connect(auth=auth, headless=headless) as (client, _):
            await client.list_tools()

    assert [token.scopes for token in provider.access_tokens.values()] == [["read", "admin"], ["read"]]
    assert requested_scopes(headless) == ["read"]
    assert shared_metadata.scope is None


@requirement("client-auth:403-scope-union")
async def test_sharing_client_metadata_without_select_scopes_isolates_provider_scopes() -> None:
    """SDK-defined: two providers sharing one `OAuthClientMetadata` without `select_scopes` do not share scopes."""
    shared_metadata = oauth_client_metadata()
    first_provider = InMemoryAuthorizationServerProvider()
    second_provider = InMemoryAuthorizationServerProvider()
    server = Server("guarded", on_list_tools=list_tools)

    first_settings = auth_settings(
        required_scopes=["payroll:read"],
        scopes_supported=["payroll:read"],
        valid_scopes=["payroll:read"],
    )
    second_settings = auth_settings(
        required_scopes=["notes:read"],
        scopes_supported=["notes:read"],
        valid_scopes=["notes:read", "payroll:read"],
    )
    recorded_second, on_second_request = record_requests()

    def first_post_403_shim(app: ASGIApp) -> ASGIApp:
        fired = False

        async def wrapped(scope: Scope, receive: Receive, send: Send) -> None:
            nonlocal fired
            if not fired and scope["type"] == "http" and scope["method"] == "POST" and scope["path"] == "/mcp":
                fired = True
                response = Response(
                    status_code=403,
                    headers={"WWW-Authenticate": 'Bearer error="insufficient_scope", scope="notes:read"'},
                )
                await response(scope, receive, send)
                return
            await app(scope, receive, send)

        return wrapped

    with anyio.fail_after(5):
        async with connect_with_oauth(
            server, provider=first_provider, settings=first_settings, client_metadata=shared_metadata
        ) as (first_client, _):
            await first_client.list_tools()

        async with connect_with_oauth(
            server,
            provider=second_provider,
            settings=second_settings,
            client_metadata=shared_metadata,
            app_shim=first_post_403_shim,
            on_request=on_second_request,
        ) as (second_client, _):
            await second_client.list_tools()

    assert shared_metadata.scope is None
    registrations = [json.loads(r.content) for r in recorded_second if r.path == "/register"]
    assert [reg.get("scope") for reg in registrations] == ["notes:read"]
    assert [token.scopes for token in second_provider.access_tokens.values()] == [["notes:read"]]


@requirement("client-auth:scope-selection:callback")
@each_machine_to_machine_provider
async def test_a_machine_to_machine_provider_requests_a_token_for_the_selected_scopes(
    build_auth: Callable[..., OAuthClientProvider],
) -> None:
    """SDK-defined: with no authorization request to carry it, the selection goes on the token request."""
    recorded, on_request = record_requests()
    provider = InMemoryAuthorizationServerProvider()
    server = Server("guarded", on_list_tools=list_tools)

    async def select_scopes(scopes: list[str]) -> list[str]:
        return [scope for scope in scopes if scope != "admin"]

    auth = build_auth(
        server_url=f"{BASE_URL}/mcp",
        storage=InMemoryTokenStorage(),
        client_id="m2m",
        issuer=BASE_URL,
        select_scopes=select_scopes,
    )

    with anyio.fail_after(5):
        async with connect_with_oauth(
            server,
            provider=provider,
            settings=auth_settings(required_scopes=["read"], scopes_supported=["read", "admin"]),
            auth=auth,
            app_shim=m2m_token_shim(provider, scopes=["read"]),
            on_request=on_request,
        ) as (client, _):
            await client.list_tools()

    assert [parse_qs(r.content.decode())["scope"] for r in recorded if r.path == "/token"] == [["read"]]


@requirement("client-auth:scope-selection:callback")
@pytest.mark.filterwarnings("error::mcp.MCPDeprecationWarning")
@each_machine_to_machine_provider
@pytest.mark.parametrize("with_callback", [True, False])
async def test_a_machine_to_machine_provider_refuses_another_issuer_before_it_selects_scopes(
    build_auth: Callable[..., OAuthClientProvider], with_callback: bool
) -> None:
    """SDK-defined: neither a callback that raises nor the fallback warning can end the flow before the issuer check."""
    provider = InMemoryAuthorizationServerProvider()
    settings = naming_no_scopes(authorization_server_lists=["read"])

    async def select_scopes(scopes: list[str]) -> list[str]:
        raise NotImplementedError

    auth = build_auth(
        server_url=f"{BASE_URL}/mcp",
        storage=InMemoryTokenStorage(),
        client_id="m2m",
        issuer="https://auth.example.com",
        select_scopes=select_scopes if with_callback else None,
    )

    with anyio.fail_after(5):
        with pytest.RaisesGroup(OAuthFlowError, flatten_subgroups=True):
            await connect_with_oauth(Server("guarded"), provider=provider, settings=settings, auth=auth).__aenter__()


@requirement("client-auth:scope-selection:priority")
async def test_falling_back_to_the_authorization_servers_scopes_warns_and_still_requests_them_all() -> None:
    """Pins a known gap (#3781): the spec omits `scope` when the MCP server names none."""
    provider = InMemoryAuthorizationServerProvider()
    server = Server("guarded", on_list_tools=list_tools)
    settings = naming_no_scopes(authorization_server_lists=["read", "admin"])

    with anyio.fail_after(5), pytest.warns(MCPDeprecationWarning) as caught:
        async with connect_with_oauth(server, provider=provider, settings=settings) as (client, headless):
            await client.list_tools()

    assert [str(warning.message) for warning in caught] == snapshot(
        [
            "The MCP server at 127.0.0.1 lists no scopes, so the OAuth client is falling back to every scope the "
            "authorization server lists. This fallback is deprecated and will be removed in 3.0; pass a "
            "`select_scopes` callback that returns the scopes you need."
        ]
    )
    assert requested_scopes(headless) == ["read admin"]


@requirement("client-auth:scope-selection:priority")
@pytest.mark.filterwarnings("error::mcp.MCPDeprecationWarning")
@pytest.mark.parametrize(
    ("challenge", "resource_lists", "authorization_server_lists", "expected"),
    [
        pytest.param('Bearer scope="read"', None, ["read", "admin"], "read", id="challenge"),
        pytest.param("Bearer", ["read"], ["read", "admin"], "read", id="resource-metadata"),
        pytest.param("Bearer", [], ["read", "admin"], None, id="empty-resource-metadata"),
        pytest.param("Bearer", None, [], None, id="nothing-to-fall-back-to"),
    ],
)
async def test_without_the_fallback_the_servers_choice_replaces_the_configured_scope_and_nothing_warns(
    challenge: str, resource_lists: list[str] | None, authorization_server_lists: list[str], expected: str | None
) -> None:
    """Spec-recommended order: the challenge, then the resource metadata, then no `scope`."""
    provider = InMemoryAuthorizationServerProvider()
    server = Server("guarded", on_list_tools=list_tools)
    settings = naming_no_scopes(authorization_server_lists=authorization_server_lists)
    settings.scopes_supported = resource_lists
    client_metadata = oauth_client_metadata()
    client_metadata.scope = "configured"

    with anyio.fail_after(5):
        async with connect_with_oauth(
            server,
            provider=provider,
            settings=settings,
            client_metadata=client_metadata,
            app_shim=first_challenge_shim(challenge),
        ) as (client, headless):
            await client.list_tools()

    assert requested_scopes(headless) == [expected]


@requirement("client-auth:scope-selection:callback")
@pytest.mark.filterwarnings("error::mcp.MCPDeprecationWarning")
@pytest.mark.parametrize("listed", [["read", "admin"], None])
async def test_a_callback_chooses_without_a_warning_when_the_mcp_server_names_no_scopes(
    listed: list[str] | None,
) -> None:
    """SDK-defined: the callback is offered the authorization server's list, or an empty one if it has none."""
    provider = InMemoryAuthorizationServerProvider()
    server = Server("guarded", on_list_tools=list_tools)
    settings = naming_no_scopes(authorization_server_lists=listed)
    offered: list[list[str]] = []

    async def select_scopes(scopes: list[str]) -> list[str]:
        offered.append(scopes)
        return ["read"]

    auth, headless = browser_login(select_scopes)

    with anyio.fail_after(5):
        async with connect_with_oauth(
            server,
            provider=provider,
            settings=settings,
            auth=auth,
            headless=headless,
        ) as (client, _):
            await client.list_tools()

    assert offered == [listed or []]
    assert requested_scopes(headless) == ["read"]
