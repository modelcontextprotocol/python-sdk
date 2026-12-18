"""How the SDK gets a client ID, and where it keeps the client's credentials."""

from collections.abc import Awaitable, Callable, Sequence
from typing import Literal

import httpx2
import pytest
from inline_snapshot import snapshot
from trio.testing import MockClock

from mcp.client.oauth import (
    AssertionProvider,
    AuthorizationRequiredError,
    AuthorizationServerMetadata,
    Discovery,
    OAuthApp,
    OAuthError,
    OAuthSteps,
    OAuthUnavailableError,
    PreRegistrationRequiredError,
    RegisteredClient,
    ServerSettings,
    StepContext,
    StoreKey,
    Tokens,
    UserAuth,
    issuer_hash,
)
from tests.client.oauth._harness import (
    CLIENT,
    CLIENT_METADATA_URL,
    ISSUER,
    OTHER_ISSUER,
    REDIRECT_URI,
    REGISTER_URL,
    RESOURCE_METADATA_URL,
    SERVER_URL,
    START_TIME,
    TOKEN_URL,
    AuthorizationServer,
    Network,
    Store,
    authorize,
    call_server,
    error_from,
    sign,
    step_up,
    user_auth,
    visit,
)

pytestmark = pytest.mark.anyio

LOOPBACK_REDIRECT_URI = "http://127.0.0.1:8000/{issuer_hash}/callback"


@pytest.fixture(autouse=True)
def advertise_iss(auth_server: AuthorizationServer) -> None:
    auth_server.metadata["authorization_response_iss_parameter_supported"] = True


def auth_with_document(
    settings: ServerSettings, assertion_provider: AssertionProvider | None = None, store: Store | None = None
) -> UserAuth:
    app = OAuthApp(
        "Test app",
        store=store or Store(),
        redirect_uri=REDIRECT_URI,
        client_metadata_url=CLIENT_METADATA_URL,
        assertion_provider=assertion_provider,
        server_settings={SERVER_URL: settings},
    )
    return app.auth(SERVER_URL, user_id="alice")


async def next_client_id(auth: UserAuth) -> str:
    """Start an authorization, and return the client ID in its URL."""
    request = await auth.start_authorization(session_id="session")
    return httpx2.URL(request.url).params["client_id"]


async def new_tokens(auth: UserAuth) -> Tokens:
    await authorize(auth)
    tokens = await auth.get_tokens()
    assert tokens is not None
    return tokens


@pytest.mark.parametrize(
    ("settings", "supports_documents", "client_id"),
    [
        (ServerSettings(client=CLIENT), True, "my-client"),
        (ServerSettings(), True, CLIENT_METADATA_URL),
        (ServerSettings(), False, "client-1"),
        (ServerSettings(client_registration="dynamic"), True, "client-1"),
        (ServerSettings(client_registration="metadata_document"), False, CLIENT_METADATA_URL),
    ],
)
async def test_the_sdk_prefers_a_pre_registered_client_then_a_metadata_document_then_registration(
    auth_server: AuthorizationServer, settings: ServerSettings, supports_documents: bool, client_id: str
) -> None:
    """Spec-recommended for this order. Overriding it with `client_registration` is SDK-defined."""
    auth_server.metadata["client_id_metadata_document_supported"] = supports_documents
    auth_server.metadata["token_endpoint_auth_methods_supported"] = ["none"]

    assert await next_client_id(auth_with_document(settings)) == client_id


@pytest.mark.parametrize(
    ("methods", "registration_endpoint", "client_id"),
    [
        (["none"], REGISTER_URL, "client-1"),
        (["none"], None, CLIENT_METADATA_URL),
        (["private_key_jwt"], REGISTER_URL, CLIENT_METADATA_URL),
        ([], REGISTER_URL, CLIENT_METADATA_URL),
    ],
)
async def test_the_sdk_prefers_registration_to_a_metadata_document_whose_auth_method_is_unsupported(
    auth_server: AuthorizationServer, methods: list[str], registration_endpoint: str | None, client_id: str
) -> None:
    """SDK-defined: otherwise the token request would fail after the user had consented."""
    auth_server.metadata["client_id_metadata_document_supported"] = True
    auth_server.metadata["token_endpoint_auth_methods_supported"] = methods
    auth_server.metadata["registration_endpoint"] = registration_endpoint

    assert await next_client_id(auth_with_document(ServerSettings(), sign)) == client_id


@pytest.mark.parametrize(("allowed", "client_id"), [(True, CLIENT_METADATA_URL), (False, "client-1")])
async def test_without_iss_the_sdk_uses_a_metadata_document_only_if_a_fixed_redirect_uri_is_allowed(
    auth_server: AuthorizationServer, allowed: bool, client_id: str
) -> None:
    """SDK-defined: the document lists one redirect URI for all issuers, so only `iss` can identify the issuer."""
    auth_server.metadata["client_id_metadata_document_supported"] = True
    auth_server.metadata["token_endpoint_auth_methods_supported"] = ["none"]
    auth_server.metadata["authorization_response_iss_parameter_supported"] = False

    assert await next_client_id(auth_with_document(ServerSettings(allow_fixed_redirect_uri=allowed))) == client_id


async def test_requiring_a_metadata_document_raises_without_iss_support(auth_server: AuthorizationServer) -> None:
    """SDK-defined: `client_registration` chooses the client, and doesn't turn off the check for `iss` support."""
    auth_server.metadata["authorization_response_iss_parameter_supported"] = False
    auth = auth_with_document(ServerSettings(client_registration="metadata_document"))

    error = await error_from(next_client_id(auth))

    assert error.reason == "iss_not_advertised"
    assert str(error) == snapshot(
        "The SDK can't use client_metadata_url, because the authorization server does not advertise iss (RFC 9207). "
        "If you trust the MCP server, you can set ServerSettings(allow_fixed_redirect_uri=True) to use it anyway"
    )


async def test_the_pre_registration_error_says_why_the_metadata_document_was_not_used(
    auth_server: AuthorizationServer,
) -> None:
    """SDK-defined: the server supports metadata documents, but neither `iss` nor Dynamic Client Registration."""
    auth_server.metadata["client_id_metadata_document_supported"] = True
    auth_server.metadata["authorization_response_iss_parameter_supported"] = False
    del auth_server.metadata["registration_endpoint"]

    with pytest.raises(PreRegistrationRequiredError) as exc_info:
        await next_client_id(auth_with_document(ServerSettings()))

    assert str(exc_info.value) == snapshot(
        "The authorization server does not allow Dynamic Client Registration. "
        "Pre-register a client and pass it as ServerSettings(client=...). "
        "The SDK can't use client_metadata_url, because the authorization server does not advertise iss (RFC 9207). "
        "If you trust the MCP server, you can set ServerSettings(allow_fixed_redirect_uri=True) to use it anyway"
    )


async def test_issuer_hash_is_cimd_for_a_metadata_document() -> None:
    """SDK-defined: the application can list this redirect URI in its document."""
    auth = auth_with_document(ServerSettings(client_registration="metadata_document"))

    request = await auth.start_authorization(session_id="session")

    assert httpx2.URL(request.url).params["redirect_uri"] == "https://app.example.com/cimd/callback"


@pytest.mark.parametrize(("provider", "assertion"), [(None, None), (sign, f"jwt-for-{ISSUER}")])
async def test_a_metadata_document_client_gets_and_refreshes_tokens(
    network: Network, auth_server: AuthorizationServer, provider: AssertionProvider | None, assertion: str | None
) -> None:
    """Spec-recommended: clients support these documents, and may use `private_key_jwt` with them."""
    auth_server.pre_register(CLIENT_METADATA_URL, "none")
    auth = auth_with_document(ServerSettings(client_registration="metadata_document"), provider)

    await authorize(auth)
    await auth.refresh()

    sent = [(request.form["client_id"], request.form.get("client_assertion")) for request in network.sent(TOKEN_URL)]
    assert sent == [(CLIENT_METADATA_URL, assertion)] * 2


@pytest.mark.parametrize(
    "url",
    [
        "http://app.example.com/client.json",
        "https:/client.json",
        "https://app.example.com/",
        f"{CLIENT_METADATA_URL}#a",
    ],
)
def test_client_metadata_url_must_be_https_with_a_path_and_no_fragment(url: str) -> None:
    """Spec-mandated: the URL is the client ID."""
    with pytest.raises(ValueError) as exc_info:
        OAuthApp("Test app", store=Store(), client_metadata_url=url)

    assert str(exc_info.value) == snapshot(
        "client_metadata_url must be HTTPS with a path, and no credentials, fragment or dot segments"
    )


def test_an_assertion_provider_needs_a_client_metadata_url() -> None:
    """SDK-defined: the SDK would never call it."""
    with pytest.raises(ValueError) as exc_info:
        OAuthApp("Test app", store=Store(), assertion_provider=sign)

    assert str(exc_info.value) == snapshot(
        "Pass client_metadata_url= too, or move assertion_provider= to a RegisteredClient"
    )


async def test_choosing_a_metadata_document_needs_a_client_metadata_url() -> None:
    """SDK-defined: the SDK doesn't fall back to registration."""
    with pytest.raises(OAuthError) as exc_info:
        await next_client_id(user_auth(ServerSettings(client_registration="metadata_document")))

    assert exc_info.value.reason == "invalid_settings"


async def test_an_application_without_a_metadata_document_registers_a_client(
    network: Network, auth_server: AuthorizationServer
) -> None:
    """Spec-mandated for `application_type`, and spec-recommended for the `refresh_token` grant type."""
    auth_server.metadata["client_id_metadata_document_supported"] = True

    assert await next_client_id(user_auth()) == "client-1"

    assert network.sent(REGISTER_URL)[0].json == snapshot(
        {
            "client_name": "Test app",
            "redirect_uris": ["https://app.example.com/1ce18487e0b9bfefc8259d779bfe9874/callback"],
            "application_type": "web",
            "grant_types": ["authorization_code", "refresh_token"],
            "response_types": ["code"],
            "token_endpoint_auth_method": "client_secret_post",
            "scope": "read",
        }
    )


@pytest.mark.parametrize(
    ("redirect_uri", "supported", "application_type", "method"),
    [
        (REDIRECT_URI, ["none", "client_secret_basic"], "web", "client_secret_basic"),
        (REDIRECT_URI, ["none"], "web", "none"),
        (REDIRECT_URI, [], "web", None),
        ("HTTPS://app.example.com/{issuer_hash}/callback", [], "web", None),
        (LOOPBACK_REDIRECT_URI, ["client_secret_basic", "none"], "native", "none"),
        ("com.example.app:/{issuer_hash}/callback", ["client_secret_basic"], "native", "client_secret_basic"),
    ],
)
async def test_a_web_application_prefers_to_register_with_a_secret_and_a_native_one_without(
    network: Network,
    auth_server: AuthorizationServer,
    redirect_uri: str,
    supported: list[str],
    application_type: str,
    method: str | None,
) -> None:
    """Spec-recommended for the value of `application_type`. The choice of method is SDK-defined."""
    auth_server.metadata["token_endpoint_auth_methods_supported"] = supported

    await user_auth().start_authorization(session_id="session", redirect_uri=redirect_uri)

    body = network.sent(REGISTER_URL)[0].json
    assert (body["application_type"], body.get("token_endpoint_auth_method")) == (application_type, method)


async def test_registration_params_replace_or_remove_fields_of_the_request(network: Network) -> None:
    """SDK-defined: `None` removes a field."""
    await next_client_id(user_auth(ServerSettings(registration_params={"client_name": "Other name", "scope": None})))

    body = network.sent(REGISTER_URL)[0].json
    assert body["client_name"] == "Other name"
    assert "scope" not in body


async def test_the_registration_response_is_stored_with_the_tokens(
    network: Network, auth_server: AuthorizationServer
) -> None:
    """Spec-mandated (RFC 7591, section 3.2.1): the server may replace a value, and an expiry of 0 means never."""
    auth_server.pre_register("my-client", "client_secret_basic")
    response = {
        "client_id": "my-client",
        "client_secret": "my-secret",
        "client_secret_expires_at": 0,
        "token_endpoint_auth_method": "client_secret_basic",
        "registration_access_token": "registration-token",
    }
    network.respond(REGISTER_URL, 201, json=response)

    tokens = await new_tokens(user_auth())

    assert tokens.client is not None
    assert tokens.client.model_dump() == snapshot(
        {
            "issuer": "https://auth.example.com",
            "client_id": "my-client",
            "client_secret": "my-secret",
            "client_secret_expires_at": None,
            "token_endpoint_auth_method": "client_secret_basic",
            "metadata": None,
            "kind": "dynamic",
            "extra": {"registration_access_token": "registration-token"},
        }
    )


async def test_a_client_has_the_requested_auth_method_if_the_registration_response_omits_it(network: Network) -> None:
    """SDK-defined: some servers respond with only the client ID and secret."""
    network.respond(REGISTER_URL, 201, json={"client_id": "my-client", "client_secret": "my-secret"})
    steps, ctx = OAuthSteps(), StepContext(server_url=SERVER_URL, settings=ServerSettings(redirect_uri=REDIRECT_URI))

    client = await steps.get_client(ctx, await steps.discover(ctx), [])

    assert client.token_endpoint_auth_method == network.sent(REGISTER_URL)[0].json["token_endpoint_auth_method"]


async def test_a_server_without_a_registration_endpoint_needs_pre_registration(
    auth_server: AuthorizationServer,
) -> None:
    """SDK-defined: the error has what a person needs to register the application."""
    del auth_server.metadata["registration_endpoint"]

    with pytest.raises(PreRegistrationRequiredError) as exc_info:
        await next_client_id(user_auth())

    error = exc_info.value
    assert (error.reason, error.issuer) == ("registration_not_supported", ISSUER)
    assert error.redirect_uri == REDIRECT_URI.format(issuer_hash=issuer_hash(ISSUER))


@pytest.mark.parametrize(
    ("status", "error_type", "reason"),
    [
        (401, PreRegistrationRequiredError, "registration_refused"),
        (403, PreRegistrationRequiredError, "registration_refused"),
        (404, PreRegistrationRequiredError, "registration_refused"),
        (400, OAuthError, "registration_refused"),
        (503, OAuthUnavailableError, "server_unavailable"),
        (201, OAuthError, "invalid_response"),
    ],
)
async def test_the_error_for_a_failed_registration_depends_on_the_status(
    network: Network, status: int, error_type: type[OAuthError], reason: str
) -> None:
    """SDK-defined: a 401, 403 or 404 means that the server allows only pre-registered clients."""
    network.respond(REGISTER_URL, status, json={})

    with pytest.raises(OAuthError) as exc_info:
        await next_client_id(user_auth())

    assert (exc_info.type, exc_info.value.reason) == (error_type, reason)


@pytest.mark.parametrize(("secret_expires_at", "seconds"), [(None, 600), (START_TIME + 60, 60)])
async def test_unfinished_authorizations_share_a_registration_for_10_minutes_or_until_its_secret_expires(
    store: Store, network: Network, clock: MockClock, secret_expires_at: int | None, seconds: int
) -> None:
    """SDK-defined: a user who starts again, in any process, doesn't create another client."""
    response = {"client_id": "first", "client_secret": "secret", "client_secret_expires_at": secret_expires_at}
    network.respond(REGISTER_URL, 201, json=response, times=1)
    await next_client_id(user_auth(store=store))

    clock.jump(seconds - 1)
    assert await next_client_id(user_auth(store=store)) == "first"
    clock.jump(1)
    assert await next_client_id(user_auth(store=store)) == "client-1"


async def test_a_user_keeps_their_client_id_each_time_that_they_authorize(
    auth: UserAuth, store: Store, clock: MockClock
) -> None:
    """SDK-defined: this also holds in another process, and after a refresh."""
    await authorize(auth)
    clock.jump(3600)
    await auth.refresh()

    assert await next_client_id(user_auth(store=store)) == "client-1"


async def test_the_sdk_registers_again_if_the_previous_authorization_did_not_finish(auth: UserAuth) -> None:
    """SDK-defined: the authorization server may have deleted the client and shown the user an error page."""
    assert await next_client_id(auth) == "client-1"

    assert await next_client_id(auth) == "client-2"


async def test_the_sdk_registers_again_if_a_refresh_shows_that_the_client_was_deleted(
    auth_server: AuthorizationServer, clock: MockClock
) -> None:
    """SDK-defined: the refresh fails with `invalid_client`, so the user sees no error page."""
    auth = user_auth(handler=authorize)
    await auth.authorize()
    auth_server.clients.clear()
    clock.jump(3600)

    assert await call_server(auth) == "access-2"


@pytest.mark.parametrize(("days", "client_id"), [(8, "my-client"), (7, "client-1")])
async def test_the_sdk_registers_again_if_the_client_secret_expires_within_a_week(
    network: Network, auth_server: AuthorizationServer, days: int, client_id: str
) -> None:
    """SDK-defined: otherwise the user would soon have to authorize once more."""
    auth_server.pre_register()
    expires_at = START_TIME + days * 24 * 3600
    response = {"client_id": "my-client", "client_secret": "my-secret", "client_secret_expires_at": expires_at}
    network.respond(REGISTER_URL, 201, json=response, times=1)
    auth = user_auth()
    await authorize(auth)

    assert await next_client_id(auth) == client_id


@pytest.mark.parametrize(
    ("registered", "scopes", "client_id"),
    [
        pytest.param("read write", ["read"], "my-client", id="scope_is_registered"),
        pytest.param("read", ["read"], "client-1", id="scope_is_not_registered"),
        pytest.param("read", ["read", "write"], "client-1", id="server_removed_the_scope_from_the_registration"),
        pytest.param(None, ["read"], "my-client", id="server_does_not_register_scopes"),
        pytest.param(None, [], "client-1", id="client_has_never_had_a_scope"),
    ],
)
async def test_a_step_up_reuses_a_client_only_if_it_is_likely_to_get_the_new_scope(
    network: Network, auth_server: AuthorizationServer, registered: str | None, scopes: list[str], client_id: str
) -> None:
    """SDK-defined: a server may limit a client to the `scope` of its registration (RFC 7591, section 2)."""
    auth_server.pre_register()
    response = {"client_id": "my-client", "client_secret": "my-secret", "scope": registered}
    network.respond(REGISTER_URL, 201, json=response, times=1)
    auth = user_auth(ServerSettings(scopes=scopes))
    await authorize(auth)

    request = await auth.start_authorization(step_up("write"), session_id="session")

    assert httpx2.URL(request.url).params["client_id"] == client_id


@pytest.mark.parametrize(
    ("registered", "scope", "client_id"),
    [(None, "write", "client-1"), (None, "read", "my-client"), ("read write", "write", "my-client")],
)
async def test_a_client_is_reused_only_once_for_a_scope_that_it_has_not_registered_or_been_granted(
    network: Network, auth_server: AuthorizationServer, registered: str | None, scope: str, client_id: str
) -> None:
    """SDK-defined: if the server silently dropped the scope, the user could never get it with this client."""
    auth_server.pre_register()
    response = {"client_id": "my-client", "client_secret": "my-secret", "scope": registered}
    network.respond(REGISTER_URL, 201, json=response, times=1)
    auth = user_auth()
    await authorize(auth)
    first = await auth.start_authorization(session_id="session", additional_scopes=[scope])
    await auth.finish_authorization(await visit(first.url), session_id="session")

    second = await auth.start_authorization(session_id="session", additional_scopes=[scope])

    assert [httpx2.URL(request.url).params["client_id"] for request in (first, second)] == ["my-client", client_id]


@pytest.mark.parametrize("registered", ["read", None])
@pytest.mark.parametrize(("additional_scopes", "client_id"), [([], "my-client"), (["write"], "client-1")])
async def test_a_scope_that_the_server_dropped_prevents_reuse_only_if_it_is_required(
    network: Network,
    auth_server: AuthorizationServer,
    registered: str | None,
    additional_scopes: list[str],
    client_id: str,
) -> None:
    """SDK-defined: the server would probably drop the scope from a new registration too."""
    auth_server.pre_register()
    response = {"client_id": "my-client", "client_secret": "my-secret", "scope": registered}
    network.respond(REGISTER_URL, 201, json=response, times=1)
    network.respond(TOKEN_URL, json={"access_token": "access", "token_type": "Bearer", "scope": "read"})
    auth = user_auth(ServerSettings(scopes=["read", "write"]))
    await authorize(auth)
    request = await auth.start_authorization(session_id="session", additional_scopes=additional_scopes)
    await auth.finish_authorization(await visit(request.url), session_id="session")

    assert await next_client_id(auth) == client_id


async def test_a_client_is_still_reused_after_the_token_endpoint_was_unavailable(
    auth: UserAuth, network: Network
) -> None:
    """SDK-defined: an outage doesn't show that the client was deleted."""
    network.respond(TOKEN_URL, 503, times=1)
    await error_from(auth.refresh())

    assert await next_client_id(auth) == "client-1"


async def test_the_client_of_an_authorization_that_finishes_during_discovery_is_reused(store: Store) -> None:
    """SDK-defined: the user may already have a session with that client ID."""

    class Steps(OAuthSteps):
        async def discover(self, ctx: StepContext) -> Discovery:
            await authorize(user_auth(store=store))
            return await super().discover(ctx)

    assert await next_client_id(user_auth(store=store, steps=Steps())) == "client-1"


async def test_a_client_is_still_reused_after_an_authorization_finishes_while_another_is_starting(
    auth: UserAuth, store: Store
) -> None:
    """SDK-defined: the authorization that finished shows that the client works."""

    class Steps(OAuthSteps):
        async def get_client(self, ctx: StepContext, discovery: Discovery, scopes: Sequence[str]) -> RegisteredClient:
            await authorize(auth)
            return await super().get_client(ctx, discovery, scopes)

    await next_client_id(user_auth(store=store, steps=Steps()))

    assert await next_client_id(auth) == "client-1"


async def test_a_registration_is_not_reused_once_the_server_supports_metadata_documents(
    auth_server: AuthorizationServer,
) -> None:
    """Spec-recommended: a Client ID Metadata Document has priority over Dynamic Client Registration."""
    auth = auth_with_document(ServerSettings())
    await authorize(auth)

    auth_server.metadata["client_id_metadata_document_supported"] = True
    auth_server.metadata["token_endpoint_auth_methods_supported"] = ["none"]

    assert await next_client_id(auth) == CLIENT_METADATA_URL


async def test_an_override_can_replace_a_users_dynamically_registered_client(auth: UserAuth, store: Store) -> None:
    """SDK-defined: `get_client` decides whether to use `ctx.reusable_client`."""

    class Steps(OAuthSteps):
        async def get_client(self, ctx: StepContext, discovery: Discovery, scopes: Sequence[str]) -> RegisteredClient:
            assert ctx.reusable_client is not None and ctx.reusable_client.client_id == "client-1"
            return CLIENT

    assert await next_client_id(user_auth(store=store, steps=Steps())) == CLIENT.client_id


async def test_a_pre_registered_client_is_not_reused_after_it_is_removed_from_the_settings(
    store: Store, auth_server: AuthorizationServer
) -> None:
    """SDK-defined: the SDK no longer has its secret."""
    await authorize(user_auth(ServerSettings(client=auth_server.pre_register()), store=store))

    assert await next_client_id(user_auth(store=store)) == "client-1"


async def test_a_registration_is_not_reused_after_the_application_is_renamed(auth: UserAuth, store: Store) -> None:
    """SDK-defined: the authorization server would show the user the old name."""
    app = OAuthApp("New name", store=store, redirect_uri=REDIRECT_URI)

    assert await next_client_id(app.auth(SERVER_URL, user_id="alice")) == "client-2"


async def test_a_registration_is_not_reused_with_a_different_token_endpoint(
    auth: UserAuth, auth_server: AuthorizationServer
) -> None:
    """SDK-defined: the new endpoint would receive the client's secret."""
    auth_server.metadata["token_endpoint"] = f"{ISSUER}/v2/token"

    assert await next_client_id(auth) == "client-2"


async def test_users_do_not_share_a_registration() -> None:
    """SDK-defined: if the authorization server deletes one user's client, other users are not affected."""
    app = OAuthApp("Test app", store=Store(), redirect_uri=REDIRECT_URI)

    assert await next_client_id(app.auth(SERVER_URL, user_id="alice")) == "client-1"
    assert await next_client_id(app.auth(SERVER_URL, user_id="bob")) == "client-2"


@pytest.mark.parametrize(
    ("changed", "client_id"),
    [
        (ServerSettings(scopes=["write"]), "client-2"),
        (ServerSettings(redirect_uri=LOOPBACK_REDIRECT_URI), "client-2"),
        (ServerSettings(registration_params={"software_id": "app"}), "client-2"),
        (ServerSettings(client_registration="metadata_document"), CLIENT_METADATA_URL),
        (ServerSettings(client=CLIENT), "my-client"),
    ],
)
@pytest.mark.parametrize("first_use", [next_client_id, authorize], ids=["unfinished", "finished"])
async def test_a_registration_is_not_reused_after_the_settings_change(
    store: Store, first_use: Callable[[UserAuth], Awaitable[object]], changed: ServerSettings, client_id: str
) -> None:
    """SDK-defined: the client was registered for the old settings."""
    await first_use(auth_with_document(ServerSettings(), store=store))

    assert await next_client_id(auth_with_document(changed, store=store)) == client_id


@pytest.mark.parametrize("first_use", [next_client_id, authorize], ids=["unfinished", "finished"])
async def test_a_registration_is_not_reused_with_a_different_authorization_server(
    network: Network, other_auth_server: AuthorizationServer, first_use: Callable[[UserAuth], Awaitable[object]]
) -> None:
    """Spec-mandated: the client must register again, even if both servers list the same token endpoint."""
    other_auth_server.metadata["token_endpoint"] = TOKEN_URL
    auth = user_auth()
    await first_use(auth)

    network.respond(
        RESOURCE_METADATA_URL,
        json={"resource": SERVER_URL, "authorization_servers": [OTHER_ISSUER], "scopes_supported": ["read"]},
    )

    assert await next_client_id(auth) in other_auth_server.clients


async def test_the_secret_of_a_pre_registered_client_is_never_stored(auth_server: AuthorizationServer) -> None:
    """SDK-defined: the store holds only the client ID."""
    written: list[str] = []

    class RecordingStore(Store):
        async def compare_and_set(
            self, key: StoreKey, expected: str | None, value: str | None, ttl: int | None
        ) -> bool:
            written.append(value or "")
            return await super().compare_and_set(key, expected, value, ttl)

    auth = user_auth(ServerSettings(client=auth_server.pre_register()), store=RecordingStore())

    await authorize(auth)
    await auth.refresh()

    assert "my-client" in "".join(written)
    assert "my-secret" not in "".join(written)


@pytest.mark.parametrize("method", ["client_secret_post", "none"])
async def test_a_refresh_uses_the_secret_that_is_in_the_settings_now(
    store: Store, network: Network, auth_server: AuthorizationServer, method: Literal["client_secret_post", "none"]
) -> None:
    """SDK-defined: replacing or adding a secret doesn't make users authorize again."""
    await authorize(user_auth(ServerSettings(client=auth_server.pre_register(method=method)), store=store))
    network.respond(TOKEN_URL, json={"access_token": "refreshed"})

    client = RegisteredClient(issuer=ISSUER, client_id="my-client", client_secret="new-secret")
    await user_auth(ServerSettings(client=client), store=store).refresh()

    assert network.sent(TOKEN_URL)[-1].form["client_secret"] == client.client_secret


@pytest.mark.parametrize(
    "changes",
    [
        {"client_id": "other-client"},
        {"kind": "dynamic"},
        {"issuer": f"{ISSUER}/tenant"},
        {"metadata": AuthorizationServerMetadata(issuer=ISSUER, token_endpoint=f"{ISSUER}/v2/token")},
    ],
)
async def test_a_refresh_needs_authorization_after_a_confidential_client_is_replaced(
    auth_server: AuthorizationServer, changes: dict[str, str | AuthorizationServerMetadata]
) -> None:
    """SDK-defined: the old client's secret is gone, and the SDK doesn't send the new client's instead."""
    metadata = AuthorizationServerMetadata.model_validate(auth_server.metadata)
    client = auth_server.pre_register().model_copy(update={"metadata": metadata})
    tokens = await new_tokens(user_auth(ServerSettings(client=client)))
    ctx = StepContext(server_url=SERVER_URL, settings=ServerSettings(client=client.model_copy(update=changes)))

    with pytest.raises(AuthorizationRequiredError) as exc_info:
        await OAuthSteps().refresh(ctx, tokens)

    assert exc_info.value.reason == "settings_changed"


async def test_a_refresh_keeps_using_a_metadata_document_after_client_metadata_url_changes(
    network: Network, auth_server: AuthorizationServer
) -> None:
    """Spec-mandated (RFC 6749, section 6): a refresh token is bound to the client that it was issued to."""
    auth_server.pre_register(CLIENT_METADATA_URL, "none")
    tokens = await new_tokens(auth_with_document(ServerSettings(client_registration="metadata_document")))
    ctx = StepContext(server_url=SERVER_URL, client_metadata_url="https://app.example.com/v2/client.json")

    await OAuthSteps().refresh(ctx, tokens)

    assert [request.form["client_id"] for request in network.sent(TOKEN_URL)] == [
        CLIENT_METADATA_URL,
        CLIENT_METADATA_URL,
    ]


@pytest.mark.parametrize("method", ["client_secret_post", "none"])
async def test_a_refresh_keeps_using_a_dynamic_client_after_a_client_is_pre_registered(
    store: Store, network: Network, auth_server: AuthorizationServer, method: str
) -> None:
    """Spec-mandated (RFC 6749, section 6): a refresh token is bound to the client that it was issued to."""
    auth_server.metadata["token_endpoint_auth_methods_supported"] = [method]
    await authorize(user_auth(store=store))

    await user_auth(ServerSettings(client=auth_server.pre_register()), store=store).refresh()

    assert [request.form["client_id"] for request in network.sent(TOKEN_URL)] == ["client-1", "client-1"]
