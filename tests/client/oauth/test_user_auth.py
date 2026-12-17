"""Which tokens and settings a `UserAuth` uses, where it sends them, and its methods for managing them."""

import json
from collections.abc import AsyncIterator, Awaitable, Callable

import httpx2
import pytest
from inline_snapshot import snapshot
from starlette.requests import Request
from starlette.responses import Response
from starlette.types import Receive, Scope, Send
from trio.testing import MockClock

from mcp import Client
from mcp.client import CacheConfig
from mcp.client.oauth import (
    AuthContext,
    AuthorizationRequiredError,
    AuthorizationServerMetadata,
    AuthStatus,
    OAuthApp,
    OAuthError,
    OAuthUnavailableError,
    RegisteredClient,
    ServerSettings,
    Tokens,
    UserAuth,
    client_credentials,
)
from mcp.shared._httpx_utils import SERVER_URL_EXTENSION
from tests.client.oauth._harness import (
    ALICE,
    ISSUER,
    OTHER_ISSUER,
    OTHER_SERVER_URL,
    REDIRECT_URI,
    REVOKE_URL,
    SERVER_URL,
    TOKEN_URL,
    AuthorizationServer,
    Network,
    Store,
    authorize,
    call_server,
    echo_token,
    error_from,
    logged_warnings,
    step_up,
    user_auth,
)

pytestmark = pytest.mark.anyio

HTTP_URL = "http://mcp.example.com/mcp"


async def failing_lookup(context: AuthContext) -> ServerSettings:
    raise KeyError(context.server_url)


def external_tokens(
    issuer: str = ISSUER, resource: str | None = SERVER_URL, client: RegisteredClient | None = None
) -> Tokens:
    """Return the first tokens of `auth_server.issue_tokens`, as an application would load them from its old table."""
    return Tokens(
        access_token="access-1",
        refresh_token="refresh-1",
        scopes=("read",),
        authorization_server=AuthorizationServerMetadata(issuer=issuer, token_endpoint=f"{issuer}/old/token"),
        resource=resource,
        client=client,
    )


@pytest.mark.parametrize(
    ("url", "user_id", "account"),
    [(OTHER_SERVER_URL, "alice", None), (SERVER_URL, "bob", None), (SERVER_URL, "alice", "work")],
)
async def test_each_server_user_and_account_has_separate_tokens(url: str, user_id: str, account: str | None) -> None:
    """SDK-defined: the tokens belong to those three values, not to a `UserAuth` object."""
    app = OAuthApp("Test app", store=Store(), redirect_uri=REDIRECT_URI, authorization_handler=authorize)
    await app.auth(SERVER_URL, user_id="alice").authorize()

    assert await call_server(app.auth(url, user_id=user_id, account=account), url) == "access-2"
    assert await call_server(app.auth(SERVER_URL, user_id="alice")) == "access-1"


@pytest.mark.parametrize("url", [OTHER_SERVER_URL, HTTP_URL, f"{SERVER_URL}/admin", f"{SERVER_URL}?tenant=2"])
async def test_a_request_to_a_different_url_raises_and_is_not_sent(network: Network, url: str) -> None:
    """SDK-defined: a `UserAuth` is for one MCP server, and one host can have several."""
    with pytest.raises(OAuthError) as exc_info:
        await call_server(user_auth(), url)

    assert exc_info.value.reason == "wrong_server"
    assert network.requests == []


async def test_a_request_to_another_origin_is_not_sent_even_with_the_server_url_extension(
    auth: UserAuth, network: Network
) -> None:
    """SDK-defined: the test sets the private extension itself, because the transports never send such a request."""
    async with httpx2.AsyncClient(auth=auth) as http:
        error = await error_from(http.post(OTHER_SERVER_URL, extensions={SERVER_URL_EXTENSION: SERVER_URL}))

    assert (error.reason, network.requests) == ("wrong_server", [])


@pytest.mark.parametrize(
    ("scope", "partition", "requests"), [("private", "", 2), ("private", "alice", 1), ("public", "", 1)]
)
async def test_a_client_with_auth_caches_private_results_only_with_a_partition(
    auth: UserAuth, network: Network, scope: str, partition: str, requests: int
) -> None:
    """Spec-mandated: private results are not shared across authorization contexts, and the account can change."""

    async def add_cache_hints(request: httpx2.Request) -> httpx2.Response:
        body = json.loads(await (await network.forward(request)).aread())
        body["result"] |= {"ttlMs": 60_000, "cacheScope": scope}
        return httpx2.Response(200, json=body)

    network.override(SERVER_URL, add_cache_hints)

    async with Client(SERVER_URL, auth=auth, cache=CacheConfig(partition=partition, clock=lambda: 0)) as client:
        await client.list_tools()
        await client.list_tools()

    assert [request.json["method"] for request in network.requests].count("tools/list") == requests


async def test_stored_tokens_are_sent_over_http_only_while_that_is_allowed() -> None:
    """Spec-mandated (RFC 6750, section 5.3): bearer tokens need TLS. The opt-out is SDK-defined."""
    settings = {HTTP_URL: ServerSettings(allow_insecure_http=True, resource=SERVER_URL)}
    app = OAuthApp("Test app", store=Store(), redirect_uri=REDIRECT_URI, server_settings=settings)
    auth = app.auth(HTTP_URL, user_id="alice")
    await authorize(auth)
    assert await call_server(auth, HTTP_URL) == "access-1"

    settings.clear()
    with pytest.raises(OAuthError) as request_error:
        await call_server(auth, HTTP_URL)
    with pytest.raises(OAuthError) as token_error:
        await auth.get_access_token()

    assert request_error.value.reason == token_error.value.reason == "insecure_server_url"
    assert str(request_error.value) == snapshot(
        "Refusing to send credentials to http://mcp.example.com. "
        "Use HTTPS, or set allow_insecure_http=True in ServerSettings, ClientCredentialsAuth or BearerAuth"
    )


async def test_an_http_server_can_redirect_a_request_to_https(network: Network) -> None:
    """SDK-defined: the transport follows this redirect, so it doesn't count as a different MCP server."""
    auth = OAuthApp("Test app", store=Store()).auth(HTTP_URL, user_id="alice")
    network.respond(HTTP_URL, 308, headers={"Location": SERVER_URL})

    with pytest.raises(AuthorizationRequiredError):
        await call_server(auth, HTTP_URL)

    assert network.log == [f"POST {HTTP_URL}", f"POST {SERVER_URL}"]


async def test_a_user_without_tokens_sends_no_authorization_header(network: Network) -> None:
    """SDK-defined: the MCP server may not need one. A header that a proxy copied from its caller is removed."""
    network.respond(SERVER_URL, 202)

    async with httpx2.AsyncClient(auth=user_auth(handler=authorize)) as http:
        await http.post(SERVER_URL, headers={"Authorization": "Bearer from-caller"})

    [request] = network.requests
    assert "Authorization" not in request.headers


async def test_a_streamed_request_body_is_sent_again_after_a_401() -> None:
    """SDK-defined: a proxy may stream the body from its own caller, and can read it only once."""
    bodies: list[bytes] = []

    async def server(scope: Scope, receive: Receive, send: Send) -> None:
        bodies.append(await Request(scope, receive).body())
        await Response(status_code=401 if len(bodies) == 1 else 202)(scope, receive, send)

    async def stream() -> AsyncIterator[bytes]:
        yield b"{}"

    # `Network` would hide the problem, because it buffers each body to record it.
    async with httpx2.AsyncClient(auth=user_auth(handler=authorize), transport=httpx2.ASGITransport(server)) as http:
        await http.post(SERVER_URL, content=stream())

    assert bodies == [b"{}", b"{}"]


async def test_a_rejected_response_is_closed_before_the_tokens_are_refreshed(auth: UserAuth, network: Network) -> None:
    """SDK-defined: the token request may need a connection from the same pool."""
    rejection = httpx2.Response(401, stream=httpx2.ByteStream(b"Unauthorized"))

    async def reject(request: httpx2.Request) -> httpx2.Response:
        return rejection

    async def token_endpoint(request: httpx2.Request) -> httpx2.Response:
        assert rejection.is_closed
        return await network.forward(request)

    network.override(SERVER_URL, reject, times=1)
    network.override(TOKEN_URL, token_endpoint)

    assert await call_server(auth) == "access-2"


@pytest.mark.parametrize("redirect_uri", [None, "https://app.example.com/{issuer_hash}/other"])
async def test_server_settings_are_merged_with_the_defaults_of_the_app(redirect_uri: str | None) -> None:
    """SDK-defined: where both have a value, the server's is used."""
    settings = ServerSettings(redirect_uri=redirect_uri, registration_params={"software_version": "2"})
    app = OAuthApp(
        "Test app",
        store=Store(),
        redirect_uri=REDIRECT_URI,
        registration_params={"software_id": "app", "software_version": "1"},
        server_settings={SERVER_URL: settings},
    )

    assert await app.auth(SERVER_URL, user_id="alice").get_settings() == ServerSettings(
        redirect_uri=redirect_uri or REDIRECT_URI, registration_params={"software_id": "app", "software_version": "2"}
    )


async def test_a_change_of_settings_applies_to_the_next_request_of_an_open_client() -> None:
    """SDK-defined: the lookup runs for each request. Tokens from another issuer then fail it before it is sent."""
    settings = None

    async def lookup(context: AuthContext) -> ServerSettings | None:
        assert context == AuthContext(server_url=SERVER_URL, user_id="alice", account="work")
        return settings

    app = OAuthApp("Test app", store=Store(), redirect_uri=REDIRECT_URI, server_settings=lookup)
    auth = app.auth(SERVER_URL, user_id="alice", account="work")
    await authorize(auth)

    async with Client(SERVER_URL, auth=auth) as client:
        settings = ServerSettings(issuer=OTHER_ISSUER)
        with pytest.raises(AuthorizationRequiredError) as exc_info:
            await echo_token(client)

    assert (exc_info.value.reason, exc_info.value.challenge) == ("settings_changed", None)


async def test_tokens_are_not_used_after_a_value_in_token_params_changes(store: Store) -> None:
    """SDK-defined: the value may select whose data the tokens are for."""
    await authorize(user_auth(ServerSettings(issuer=ISSUER, token_params={"tenant": "a"}), store=store))
    auth = user_auth(ServerSettings(issuer=ISSUER, token_params={"tenant": "b"}), store=store)

    assert (await error_from(auth.get_access_token())).reason == "settings_changed"


async def test_a_settings_lookup_that_raises_is_an_outage(network: Network) -> None:
    """SDK-defined: the request doesn't fall back to the default settings."""
    app = OAuthApp("Test app", store=Store(), server_settings=failing_lookup)

    with pytest.raises(OAuthUnavailableError) as exc_info:
        await call_server(app.auth(SERVER_URL, user_id="alice"))

    assert exc_info.value.reason == "server_settings_failed"
    assert network.requests == []


@pytest.mark.parametrize(
    "method",
    [
        UserAuth.start_authorization,
        UserAuth.get_access_token,
        UserAuth.refresh,
        UserAuth.status,
        UserAuth.discover,
        UserAuth.get_tokens,
        UserAuth.delete_tokens,
    ],
)
async def test_an_error_identifies_its_user_and_mcp_server(
    store: Store, method: Callable[[UserAuth], Awaitable[object]]
) -> None:
    """SDK-defined: one exception handler can serve the whole application."""
    store.available = False

    with pytest.raises(OAuthUnavailableError) as exc_info:
        await method(user_auth(store=store, handler=authorize))

    assert exc_info.value.context == ALICE


async def test_authorize_needs_an_authorization_handler() -> None:
    """SDK-defined: the message names the method for applications that have none."""
    with pytest.raises(RuntimeError) as exc_info:
        await user_auth().authorize()

    assert str(exc_info.value) == snapshot(
        "authorize() needs authorization_handler=. Otherwise call start_authorization()"
    )


async def test_start_authorization_raises_if_the_settings_have_a_grant() -> None:
    """SDK-defined: requests would never use the tokens from that authorization."""
    auth = user_auth(ServerSettings(issuer=ISSUER, grant=client_credentials, scopes=["read"]))

    with pytest.raises(RuntimeError) as exc_info:
        await auth.start_authorization(session_id="session")

    assert str(exc_info.value) == snapshot(
        "Can't start the authorization code flow because ServerSettings.grant is set"
    )


async def test_start_authorization_needs_a_session_id_if_there_is_no_authorization_handler() -> None:
    """SDK-defined: a web application has to bind the flow to the browser that started it."""
    with pytest.raises(ValueError) as exc_info:
        await user_auth().start_authorization()

    assert str(exc_info.value) == snapshot("session_id= must be a non-empty string")


async def test_start_authorization_rejects_an_empty_session_id_even_with_an_authorization_handler() -> None:
    """SDK-defined: it usually means that the session cookie is missing."""
    with pytest.raises(ValueError):
        await user_auth(handler=authorize).start_authorization(session_id="")


@pytest.mark.parametrize(
    ("has_refresh_token", "age", "state"),
    [(False, 3599, "authorized"), (False, 3600, "expired"), (True, 3600, "authorized")],
)
async def test_status_is_expired_only_if_the_access_token_cannot_be_refreshed(
    network: Network, auth_server: AuthorizationServer, clock: MockClock, has_refresh_token: bool, age: int, state: str
) -> None:
    """SDK-defined: it says whether the user has to act, and contacts no server."""
    auth_server.issues_refresh_tokens = has_refresh_token
    auth = user_auth()
    await authorize(auth)
    clock.jump(age)
    network.requests.clear()

    status = await auth.status()

    assert (status.state, status.scopes, status.failure) == (state, ("read",), None)
    assert network.requests == []


async def test_get_access_token_refreshes_an_expired_token_but_get_tokens_does_not(
    auth: UserAuth, clock: MockClock
) -> None:
    """SDK-defined: `get_tokens` only reads the store."""
    clock.jump(3600)

    tokens = await auth.get_tokens()

    assert tokens is not None and tokens.access_token == "access-1"
    assert await auth.get_access_token() == "access-2"


async def test_get_access_token_replaces_a_rejected_token_only_once(auth: UserAuth) -> None:
    """SDK-defined: several of the application's requests may report the same token."""
    assert await auth.get_access_token(rejected_token="access-1") == "access-2"
    assert await auth.get_access_token(rejected_token="access-1") == "access-2"


async def test_get_access_token_raises_instead_of_prompting_for_more_scopes() -> None:
    """SDK-defined: a token that was refreshed after the rejection doesn't have the scopes either."""
    auth = user_auth(handler=authorize)
    await authorize(auth)
    await auth.refresh()
    challenge = step_up("write")

    with pytest.raises(AuthorizationRequiredError) as exc_info:
        await auth.get_access_token(rejected_token="access-1", challenge=challenge)

    assert (exc_info.value.reason, exc_info.value.challenge) == ("insufficient_scope", challenge)


@pytest.mark.parametrize("client_in_settings", [True, False])
async def test_tokens_from_set_tokens_are_sent_and_then_refreshed_at_the_discovered_endpoint(
    auth_server: AuthorizationServer, client_in_settings: bool
) -> None:
    """SDK-defined: an application can move its users to the SDK without asking them to authorize again."""
    client = auth_server.pre_register()
    auth_server.issue_tokens()
    auth = user_auth(ServerSettings(client=client if client_in_settings else None))

    await auth.set_tokens(external_tokens(client=None if client_in_settings else client))

    assert await call_server(auth) == "access-1"
    assert (await auth.refresh()).access_token == "access-2"


@pytest.mark.parametrize("kind", ["pre_registered", "dynamic"])
async def test_set_tokens_does_not_store_the_secret_of_the_configured_client(
    auth_server: AuthorizationServer, kind: str
) -> None:
    """SDK-defined: the secret stays in the settings, where the application can rotate it."""
    client = auth_server.pre_register()
    auth = user_auth(ServerSettings(client=client))

    await auth.set_tokens(external_tokens(client=client.model_copy(update={"kind": kind})))

    tokens = await auth.get_tokens()
    assert tokens is not None and tokens.client == RegisteredClient(issuer=ISSUER, client_id=client.client_id)


async def test_authorizing_again_keeps_the_scopes_from_set_tokens(auth_server: AuthorizationServer) -> None:
    """SDK-defined: the granted scopes count as requested if the application doesn't say which ones it requested."""
    auth_server.metadata["scopes_supported"] = ["read", "write"]
    auth = user_auth()
    await auth.set_tokens(external_tokens().model_copy(update={"scopes": ("read", "write")}))

    await authorize(auth)

    assert (await auth.status()).scopes == ("read", "write")


@pytest.mark.parametrize(("overwrite", "token"), [(True, "second"), (False, "access-1")])
async def test_set_tokens_replaces_stored_tokens_only_with_overwrite(overwrite: bool, token: str) -> None:
    """SDK-defined: with `overwrite=False`, running a migration again doesn't undo a refresh."""
    auth, first = user_auth(), external_tokens()
    second = first.model_copy(update={"access_token": "second"})

    assert await auth.set_tokens(first, overwrite=overwrite) is True
    assert await auth.set_tokens(second, overwrite=overwrite) is overwrite
    assert await auth.get_access_token() == token


@pytest.mark.parametrize(
    ("configured", "resource"), [("api://mcp", None), (None, "https://mcp.example.com"), ("api://mcp", "api://mcp")]
)
async def test_set_tokens_accepts_no_resource_the_origin_or_the_configured_resource(
    configured: str | None, resource: str | None
) -> None:
    """SDK-defined: the application may have requested its tokens with any of these."""
    auth = user_auth(ServerSettings(resource=configured))

    assert await auth.set_tokens(external_tokens(resource=resource)) is True


async def test_tokens_are_neither_used_nor_imported_if_a_different_resource_is_configured(store: Store) -> None:
    """SDK-defined: a refresh keeps the resource, so the setting would otherwise never apply to this user."""
    tokens = external_tokens(resource="https://mcp.example.com")
    await user_auth(store=store).set_tokens(tokens)
    auth = user_auth(ServerSettings(resource=SERVER_URL), store=store)

    with pytest.raises(AuthorizationRequiredError) as use:
        await auth.get_access_token()
    with pytest.raises(OAuthError) as imported:
        await auth.set_tokens(tokens)

    assert (use.value.reason, imported.value.reason) == ("settings_changed", "resource_mismatch")


@pytest.mark.parametrize(
    ("tokens", "reason"),
    [
        (external_tokens(issuer=OTHER_ISSUER), "issuer_mismatch"),
        (external_tokens(resource=OTHER_SERVER_URL), "resource_mismatch"),
        (external_tokens(client=RegisteredClient(issuer=OTHER_ISSUER, client_id="id")), "client_issuer_mismatch"),
    ],
)
async def test_set_tokens_refuses_tokens_for_a_different_server(tokens: Tokens, reason: str) -> None:
    """Spec-mandated for the issuer of the tokens and of their client. The `resource` check is SDK-defined."""
    auth = user_auth()

    with pytest.raises(OAuthError) as exc_info:
        await auth.set_tokens(tokens)

    assert exc_info.value.reason == reason
    assert await auth.get_tokens() is None


@pytest.mark.parametrize("revoke", [True, False])
async def test_delete_tokens_returns_whether_it_revoked_them(
    auth: UserAuth, auth_server: AuthorizationServer, revoke: bool
) -> None:
    """SDK-defined: deleting them a second time is not an error."""
    assert await auth.delete_tokens(revoke=revoke) is revoke

    assert ("refresh-1" not in auth_server.refresh_tokens) is revoke
    assert await auth.status() == AuthStatus(state="not_authorized")
    assert await auth.delete_tokens(revoke=revoke) is False


async def test_delete_tokens_deletes_them_if_revocation_fails(
    auth: UserAuth, network: Network, caplog: pytest.LogCaptureFixture
) -> None:
    """SDK-defined: a user can disconnect while the authorization server is unavailable."""
    network.respond(REVOKE_URL, 503)

    assert await auth.delete_tokens() is False

    assert await auth.get_tokens() is None
    assert logged_warnings(caplog) == snapshot(
        ["Deleted tokens but could not revoke them: Revocation failed with HTTP 503"]
    )


async def test_delete_tokens_deletes_them_if_the_settings_lookup_fails(store: Store) -> None:
    """SDK-defined: the application may have removed the MCP server from its own database first."""
    await authorize(user_auth(store=store))
    app = OAuthApp("Test app", store=store, server_settings=failing_lookup)

    assert await app.auth(SERVER_URL, user_id="alice").delete_tokens() is True

    assert await user_auth(store=store).get_tokens() is None


async def test_delete_tokens_with_a_grant_also_deletes_an_earlier_authorization(
    store: Store, auth_server: AuthorizationServer
) -> None:
    """SDK-defined: otherwise those tokens would be used again if the grant were removed."""
    without_grant = user_auth(store=store)
    with_grant = user_auth(
        ServerSettings(client=auth_server.pre_register(), grant=client_credentials, scopes=["read"]), store=store
    )
    await authorize(without_grant)
    assert await call_server(with_grant) == "access-2"

    await with_grant.delete_tokens()

    assert await with_grant.get_tokens() is None
    assert await without_grant.get_tokens() is None
