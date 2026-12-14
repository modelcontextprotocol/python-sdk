"""Refreshing stored tokens after a restart, which here is a new `OAuthClientProvider` over the same storage."""

from urllib.parse import parse_qsl

import anyio
import httpx2
import pytest
from inline_snapshot import snapshot
from mcp_types import ListToolsResult, PaginatedRequestParams
from pydantic import AnyHttpUrl

from mcp.client.auth import OAuthClientProvider, OAuthFlowError
from mcp.client.auth.extensions.client_credentials import ClientCredentialsOAuthProvider
from mcp.client.auth.utils import handle_token_response_scopes
from mcp.server import Server, ServerRequestContext
from mcp.server.auth.handlers.token import TokenHandler
from mcp.server.auth.middleware.client_auth import ClientAuthenticator
from mcp.shared.auth import OAuthMetadata, OAuthToken, ProtectedResourceMetadata
from tests.interaction._connect import BASE_URL
from tests.interaction._requirements import requirement
from tests.interaction.auth._harness import (
    AppShim,
    InMemoryTokenStorage,
    RecordedRequest,
    auth_settings,
    connect_with_oauth,
    first_challenge_shim,
    m2m_token_shim,
    metadata_body,
    oauth_client_metadata,
    record_requests,
    shim,
    step_up_shim,
)
from tests.interaction.auth._provider import InMemoryAuthorizationServerProvider

pytestmark = pytest.mark.anyio

PRM_PATH = "/.well-known/oauth-protected-resource/mcp"
ASM_PATH = "/.well-known/oauth-authorization-server"
ISSUER = "https://auth.example/"


def as_metadata(issuer: str) -> OAuthMetadata:
    return OAuthMetadata(
        issuer=AnyHttpUrl(issuer),
        authorization_endpoint=AnyHttpUrl(f"{issuer}authorize"),
        token_endpoint=AnyHttpUrl(f"{issuer}token"),
        registration_endpoint=AnyHttpUrl(f"{issuer}register"),
    )


def advertise(issuer: str, *, metadata_status: int = 200) -> AppShim:
    """Name an authorization server on another origin. The bridge serves every origin from the one app."""
    prm = ProtectedResourceMetadata(resource=AnyHttpUrl(f"{BASE_URL}/mcp"), authorization_servers=[AnyHttpUrl(issuer)])
    return shim(serve={PRM_PATH: metadata_body(prm), ASM_PATH: (metadata_status, metadata_body(as_metadata(issuer)))})


def unattended(storage: InMemoryTokenStorage) -> OAuthClientProvider:
    """A provider with no login handlers, so it either refreshes or raises."""
    return OAuthClientProvider(f"{BASE_URL}/mcp", oauth_client_metadata(), storage)


def login_needed() -> pytest.RaisesExc[OAuthFlowError]:
    """What an unattended provider raises when it gets as far as a login."""
    message = snapshot("No redirect handler provided for authorization code grant")
    return pytest.RaisesExc(OAuthFlowError, check=lambda e: str(e) == message)


async def connect(
    provider: InMemoryAuthorizationServerProvider,
    storage: InMemoryTokenStorage,
    app_shim: AppShim | None = None,
    auth: OAuthClientProvider | None = None,
) -> list[RecordedRequest]:
    """Connect a client and disconnect it, returning the HTTP requests it made."""
    recorded, on_request = record_requests()
    with anyio.fail_after(5):
        async with connect_with_oauth(
            Server("guarded"),
            provider=provider,
            settings=auth_settings(valid_scopes=["mcp", "write"]),
            storage=storage,
            auth=auth,
            app_shim=app_shim,
            on_request=on_request,
            mode="auto",
        ):
            return recorded


async def expired_login(
    provider: InMemoryAuthorizationServerProvider, app_shim: AppShim | None = None
) -> InMemoryTokenStorage:
    """Log in, and return what a later run would read back once the server no longer accepts the access token."""
    storage = InMemoryTokenStorage()
    await connect(provider, storage, app_shim)
    assert storage.tokens is not None
    storage.tokens = OAuthToken.model_validate_json(storage.tokens.model_dump_json())
    provider.access_tokens.clear()
    return storage


def grants(recorded: list[RecordedRequest]) -> list[str]:
    return [dict(parse_qsl(r.content.decode()))["grant_type"] for r in recorded if r.path == "/token"]


@requirement("client-auth:refresh:on-401")
@pytest.mark.parametrize("restored_expiry", [None, 1.0], ids=["expiry-unknown", "expiry-restored"])
async def test_a_restarted_client_discovers_and_refreshes_without_a_login(restored_expiry: float | None) -> None:
    """SDK-defined: discovery comes first even for a client that restores the expiry, as some subclasses do."""
    provider = InMemoryAuthorizationServerProvider(issuer=ISSUER)
    storage = await expired_login(provider, advertise(ISSUER))
    auth = unattended(storage)
    auth.context.token_expiry_time = restored_expiry

    recorded = await connect(provider, storage, advertise(ISSUER), auth)

    assert [f"{r.method} {r.url}" for r in recorded] == snapshot(
        [
            "POST http://127.0.0.1:8000/mcp",
            "GET http://127.0.0.1:8000/.well-known/oauth-protected-resource/mcp",
            "GET https://auth.example/.well-known/oauth-authorization-server",
            "POST https://auth.example/token",
            "POST http://127.0.0.1:8000/mcp",
        ]
    )
    # A token known to have expired is not sent: some gateways answer it with a 403, which starts nothing.
    assert ("authorization" in recorded[0].headers) is (restored_expiry is None)
    assert storage.tokens is not None and storage.client_info is not None
    assert storage.tokens.refresh_token in provider.refresh_tokens
    assert (storage.tokens.bound_issuer, storage.tokens.bound_client_id) == (ISSUER, storage.client_info.client_id)


@requirement("client-auth:refresh:on-401")
async def test_a_server_without_metadata_is_refreshed_at_the_default_endpoint_that_issued_the_token() -> None:
    """SDK-defined: 2025-03-26 servers may publish no metadata at all."""
    provider = InMemoryAuthorizationServerProvider(issuer="")  # No `iss` on the redirect.
    no_metadata = shim(not_found=frozenset({PRM_PATH, ASM_PATH}))
    storage = await expired_login(provider, no_metadata)

    assert grants(await connect(provider, storage, no_metadata)) == ["refresh_token"]


@requirement("client-auth:refresh:on-401")
@pytest.mark.parametrize("failure", ["refresh-refused", "still-401"])
async def test_the_user_logs_in_when_refreshing_does_not_get_the_request_accepted(failure: str) -> None:
    """SDK-defined: one refresh, then one login, within the same request."""
    provider = InMemoryAuthorizationServerProvider(fail_next_refresh=failure == "refresh-refused")
    storage = await expired_login(provider)
    challenge = first_challenge_shim("Bearer")
    twice: AppShim | None = (lambda app: challenge(challenge(app))) if failure == "still-401" else None

    assert grants(await connect(provider, storage, twice)) == ["refresh_token", "authorization_code"]


@requirement("client-auth:refresh:on-401")
async def test_the_login_after_a_refused_refresh_lasts_when_storage_is_read_only() -> None:
    """SDK-defined: later requests use the token from that login, not the dead one still in storage."""

    async def list_tools(ctx: ServerRequestContext, params: PaginatedRequestParams | None) -> ListToolsResult:
        return ListToolsResult(tools=[])

    class ReadOnlyStorage(InMemoryTokenStorage):
        async def set_tokens(self, tokens: OAuthToken) -> None:
            pass

    provider = InMemoryAuthorizationServerProvider()
    stored = await expired_login(provider)
    provider.refresh_tokens.clear()
    storage = ReadOnlyStorage(client_info=stored.client_info)
    storage.tokens = stored.tokens
    recorded, on_request = record_requests()

    with anyio.fail_after(5):
        async with connect_with_oauth(
            Server("guarded", on_list_tools=list_tools),
            provider=provider,
            settings=auth_settings(valid_scopes=["mcp", "write"]),
            storage=storage,
            on_request=on_request,
        ) as (client, _):
            await client.list_tools()

    assert grants(recorded) == ["refresh_token", "authorization_code"]


@requirement("client-auth:refresh:on-401")
async def test_a_scope_challenge_to_the_refreshed_token_steps_up_keeping_the_granted_scope() -> None:
    """The SEP-2350 union applies when the first request after a restart also needs more scope."""
    provider = InMemoryAuthorizationServerProvider()
    storage = await expired_login(provider)
    (registration,) = provider.clients.values()
    registration.scope = "mcp write"

    recorded = await connect(provider, storage, step_up_shim('Bearer error="insufficient_scope", scope="write"'))

    assert grants(recorded) == ["refresh_token", "authorization_code"]
    assert [r.url.params["scope"] for r in recorded if r.path == "/authorize"] == ["mcp write"]


@requirement("client-auth:refresh:on-401")
async def test_an_unattended_client_recovers_after_a_token_endpoint_outage() -> None:
    """SDK-defined: a failed refresh does not cost a provider its stored refresh token."""
    provider = InMemoryAuthorizationServerProvider()
    storage = await expired_login(provider)
    auth = unattended(storage)

    with pytest.RaisesGroup(login_needed(), flatten_subgroups=True):
        await connect(provider, storage, shim(serve={"/token": (503, b"")}), auth)

    assert grants(await connect(provider, storage, auth=auth)) == ["refresh_token"]


@requirement("client-auth:refresh:on-401")
async def test_a_client_credentials_provider_answers_a_401_with_its_own_grant() -> None:
    """SDK-defined: it has no login to avoid, and its own grant is where `issuer=` is enforced."""
    provider = InMemoryAuthorizationServerProvider()
    storage = await expired_login(provider)
    (client_id,) = provider.clients
    auth = ClientCredentialsOAuthProvider(f"{BASE_URL}/mcp", storage, client_id, "secret", issuer=BASE_URL)

    recorded = await connect(provider, storage, m2m_token_shim(provider, scopes=["mcp"]), auth)

    assert grants(recorded) == ["client_credentials"]


@requirement("client-auth:refresh:bound-to-issuer")
@pytest.mark.parametrize(
    ("binding", "metadata_status"),
    [
        pytest.param({"bound_issuer": "https://previous.example/"}, 200, id="other-issuer"),
        pytest.param({"bound_client_id": "previous-client"}, 200, id="other-client"),
        pytest.param({"bound_issuer": None, "bound_client_id": None}, 200, id="unbound"),
        pytest.param({}, 503, id="metadata-unavailable"),
    ],
)
async def test_the_refresh_token_is_withheld_unless_its_issuer_and_client_are_confirmed(
    binding: dict[str, str | None], metadata_status: int
) -> None:
    """SDK-defined: this is how the client keeps tokens apart per authorization server, which SEP-2352 requires."""
    provider = InMemoryAuthorizationServerProvider(issuer=ISSUER)
    storage = await expired_login(provider, advertise(ISSUER))
    assert storage.tokens is not None
    storage.tokens = storage.tokens.model_copy(update=binding)
    auth = unattended(storage)
    auth.context.token_expiry_time = 1.0
    recorded, on_request = record_requests()
    app_shim = advertise(ISSUER, metadata_status=metadata_status)

    # The second attempt starts with whatever the first one discovered.
    for _ in range(2):
        with anyio.fail_after(5), pytest.RaisesGroup(login_needed(), flatten_subgroups=True):
            await connect_with_oauth(
                Server("guarded"), provider=provider, auth=auth, app_shim=app_shim, on_request=on_request
            ).__aenter__()

    assert [r.path for r in recorded] == ["/mcp", PRM_PATH, ASM_PATH] * 2


@requirement("client-auth:refresh:transparent")
async def test_an_unbound_token_is_refreshed_when_the_application_restores_the_metadata_and_expiry() -> None:
    """SDK-defined: the endpoint is the application's choice here, not the MCP server's."""
    provider = InMemoryAuthorizationServerProvider(issuer=ISSUER)
    storage = await expired_login(provider, advertise(ISSUER))
    assert storage.tokens is not None
    storage.tokens = OAuthToken(access_token=storage.tokens.access_token, refresh_token=storage.tokens.refresh_token)
    auth = unattended(storage)
    auth.context.oauth_metadata = as_metadata(ISSUER)
    auth.context.token_expiry_time = 1.0

    recorded = await connect(provider, storage, advertise(ISSUER), auth)

    assert [str(r.url) for r in recorded] == [f"{ISSUER}token", f"{BASE_URL}/mcp"]


@requirement("client-auth:refresh:bound-to-issuer")
async def test_the_binding_is_neither_written_to_nor_read_from_a_token_response() -> None:
    """SDK-defined. Each side is called directly, because end to end either one would hide a fault in the other."""
    provider = InMemoryAuthorizationServerProvider()
    tokens = OAuthToken(access_token="a", bound_issuer=ISSUER, bound_client_id="c")

    sent = TokenHandler(provider, ClientAuthenticator(provider)).response(tokens)
    received = await handle_token_response_scopes(httpx2.Response(200, content=tokens.model_dump_json()))

    assert sent.body == snapshot(b'{"access_token":"a","token_type":"Bearer"}')
    assert received.model_dump() == snapshot(
        {"access_token": "a", "token_type": "Bearer", "expires_in": None, "scope": None, "refresh_token": None}
    )
