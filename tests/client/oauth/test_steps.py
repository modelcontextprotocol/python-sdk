"""Scope selection, and calling or overriding the methods of `OAuthSteps`."""

from collections.abc import Sequence
from dataclasses import replace

import pytest
from inline_snapshot import snapshot

from mcp.client.oauth import (
    AuthorizationFailedError,
    Challenge,
    Discovery,
    OAuthError,
    OAuthSteps,
    PendingAuthorization,
    RegisteredClient,
    ServerSettings,
    StepContext,
    Tokens,
    client_credentials,
)
from tests.client.oauth._harness import (
    AUTHORIZE_URL,
    ISSUER,
    METADATA,
    OTHER_ISSUER,
    REDIRECT_URI,
    REGISTER_URL,
    REVOKE_URL,
    SERVER_URL,
    TOKEN_URL,
    AuthorizationServer,
    Network,
    authorize,
    error_from,
    sign,
    step_up,
    user_auth,
    visit,
)

pytestmark = pytest.mark.anyio

CTX = StepContext(server_url=SERVER_URL, settings=ServerSettings(redirect_uri=REDIRECT_URI))
DISCOVERY = Discovery(authorization_server=METADATA, resource=SERVER_URL, scopes=("read",))

GRANT = ServerSettings(issuer=ISSUER, grant=client_credentials, scopes=[])
UNAUTHORIZED = Challenge(server_url=SERVER_URL, params={"scope": "write"})


@pytest.mark.parametrize(
    ("settings", "challenge", "scopes"),
    [
        (ServerSettings(), None, ["read"]),
        (ServerSettings(), Challenge(server_url=SERVER_URL), ["read"]),
        (ServerSettings(), UNAUTHORIZED, ["write"]),
        (ServerSettings(scopes=["admin"]), UNAUTHORIZED, ["admin"]),
        (ServerSettings(scopes=[]), UNAUTHORIZED, []),
    ],
)
async def test_scopes_come_from_the_settings_then_the_challenge_then_discovery(
    settings: ServerSettings, challenge: Challenge | None, scopes: list[str]
) -> None:
    """Spec-recommended: the challenge comes before the metadata. The setting is SDK-defined."""
    ctx = StepContext(server_url=SERVER_URL, settings=settings, challenge=challenge)

    assert await OAuthSteps().select_scopes(ctx, DISCOVERY) == scopes


@pytest.mark.parametrize(
    ("settings", "suggested", "scopes"),
    [
        (ServerSettings(), ("read",), ["read", "offline_access"]),
        (ServerSettings(), (), []),
        (ServerSettings(scopes=["admin"]), ("read",), ["admin"]),
    ],
)
async def test_offline_access_is_added_only_to_suggested_scopes(
    settings: ServerSettings, suggested: tuple[str, ...], scopes: list[str]
) -> None:
    """SDK-defined: the specification lets a client add it if the authorization server supports it."""
    metadata = METADATA.model_copy(update={"scopes_supported": ("offline_access",)})
    discovery = Discovery(authorization_server=metadata, resource=SERVER_URL, scopes=suggested)

    assert await OAuthSteps().select_scopes(replace(CTX, settings=settings), discovery) == scopes


@pytest.mark.parametrize(
    ("issuer", "requested", "scopes"),
    [
        (ISSUER, ("requested",), ["requested", "write"]),
        (ISSUER, (), ["granted", "write"]),
        (OTHER_ISSUER, ("requested",), ["write"]),
    ],
)
async def test_a_step_up_keeps_the_scopes_of_tokens_from_the_same_issuer(
    issuer: str, requested: tuple[str, ...], scopes: list[str]
) -> None:
    """Spec-recommended for the requested scopes. Falling back to the granted ones is SDK-defined."""
    metadata = METADATA.model_copy(update={"issuer": issuer})
    tokens = Tokens(
        access_token="token", authorization_server=metadata, requested_scopes=requested, scopes=("granted",)
    )
    ctx = replace(CTX, challenge=step_up("write"), tokens=tokens)

    assert await OAuthSteps().select_scopes(ctx, DISCOVERY) == scopes


@pytest.mark.parametrize(("settings", "scopes"), [(ServerSettings(), ["admin", "write"]), (GRANT, ["admin"])])
async def test_a_step_up_adds_to_configured_scopes_only_if_a_user_can_consent(
    settings: ServerSettings, scopes: list[str]
) -> None:
    """SDK-defined: with a grant, the configured scopes are the most that the SDK requests."""
    ctx = StepContext(server_url=SERVER_URL, settings=replace(settings, scopes=["admin"]), challenge=step_up("write"))

    assert await OAuthSteps().select_scopes(ctx, DISCOVERY) == scopes


@pytest.mark.parametrize(
    ("settings", "scopes"),
    [(ServerSettings(), ["read", "admin", "write"]), (ServerSettings(scopes=["write"]), ["write"])],
)
async def test_authorizing_again_keeps_the_requested_scopes_that_were_granted_and_are_still_supported(
    settings: ServerSettings, scopes: list[str]
) -> None:
    """SDK-defined: the user doesn't repeat earlier step-ups. This doesn't apply to configured scopes."""
    metadata = METADATA.model_copy(update={"scopes_supported": ("admin", "not-granted", "not-requested")})
    tokens = Tokens(
        access_token="token",
        authorization_server=metadata,
        requested_scopes=("read", "admin", "not-supported", "not-granted"),
        scopes=("read", "admin", "not-supported", "not-requested"),
    )
    ctx = StepContext(server_url=SERVER_URL, settings=settings, challenge=UNAUTHORIZED, tokens=tokens)
    discovery = Discovery(authorization_server=metadata, resource=SERVER_URL, scopes=("read",))

    assert await OAuthSteps().select_scopes(ctx, discovery) == scopes


@pytest.mark.parametrize(
    ("supported", "scopes"), [(("read", "offline_access"), ["read", "offline_access"]), (("offline_access",), [])]
)
async def test_authorizing_again_keeps_all_scopes_or_none_if_the_server_suggests_none(
    supported: tuple[str, ...], scopes: list[str]
) -> None:
    """SDK-defined: requesting only some of them would replace the authorization server's default scopes."""
    metadata = METADATA.model_copy(update={"scopes_supported": supported})
    granted = ("read", "offline_access")
    tokens = Tokens(access_token="token", authorization_server=metadata, requested_scopes=granted, scopes=granted)
    discovery = Discovery(authorization_server=metadata, resource=SERVER_URL)

    assert await OAuthSteps().select_scopes(replace(CTX, tokens=tokens), discovery) == scopes


async def test_additional_scopes_add_to_the_scopes_of_the_stored_tokens(network: Network) -> None:
    """SDK-defined: an application can request a scope before the MCP server asks for it."""
    auth = user_auth()

    for scope in ("write", "admin"):
        request = await auth.start_authorization(session_id="session", additional_scopes=[scope])
        await auth.finish_authorization(await visit(request.url), session_id="session")

    assert [request.query["scope"] for request in network.sent(AUTHORIZE_URL)] == ["read write", "read write admin"]


async def test_the_scope_parameter_is_omitted_if_there_are_no_scopes(network: Network) -> None:
    """Spec-recommended: the authorization server can then use its default scopes."""
    await authorize(user_auth(ServerSettings(scopes=[])))

    assert "scope" not in network.sent(REGISTER_URL)[0].json
    assert "scope" not in network.sent(AUTHORIZE_URL)[0].query


async def test_an_application_with_its_own_storage_can_call_each_step(auth_server: AuthorizationServer) -> None:
    """SDK-defined: the JSON of a step's result is all that later steps need."""
    discovery = await OAuthSteps().discover(CTX)
    scopes = await OAuthSteps().select_scopes(CTX, discovery)
    client = await OAuthSteps().get_client(CTX, discovery, scopes)
    pending = await OAuthSteps().start_authorization(CTX, discovery, client, scopes)

    pending = PendingAuthorization.model_validate_json(pending.model_dump_json())
    tokens = await OAuthSteps().finish_authorization(CTX, pending, await visit(pending.url))

    tokens = await OAuthSteps().refresh(CTX, Tokens.model_validate_json(tokens.model_dump_json()))
    assert list(auth_server.refresh_tokens) == [tokens.refresh_token]

    assert await OAuthSteps().revoke(CTX, tokens)
    assert auth_server.refresh_tokens == {}


@pytest.mark.parametrize("param", ["state=", "unused="])
async def test_the_finish_step_rejects_the_callback_of_another_authorization(
    auth_server: AuthorizationServer, param: str
) -> None:
    """Spec-recommended: a client discards a response with a different or missing `state`."""
    steps, client = OAuthSteps(), auth_server.pre_register()
    discovery = await steps.discover(CTX)
    first = await steps.start_authorization(CTX, discovery, client, [])
    second = await steps.start_authorization(CTX, discovery, client, [])

    with pytest.raises(AuthorizationFailedError) as exc_info:
        await steps.finish_authorization(CTX, first, (await visit(second.url)).replace("state=", param))

    assert exc_info.value.reason == "unknown_state"


@pytest.mark.parametrize(("client_issuer", "settings_issuer"), [(OTHER_ISSUER, None), (ISSUER, OTHER_ISSUER)])
async def test_a_step_rejects_a_client_or_settings_for_a_different_issuer(
    network: Network, client_issuer: str, settings_issuer: str | None
) -> None:
    """Spec-mandated: a client must not use its credentials with a different authorization server."""
    client = RegisteredClient(issuer=client_issuer, client_id="my-client")
    ctx = StepContext(server_url=SERVER_URL, settings=ServerSettings(issuer=settings_issuer))

    with pytest.raises(OAuthError) as start_error:
        await OAuthSteps().start_authorization(ctx, DISCOVERY, client, [])
    with pytest.raises(OAuthError) as token_error:
        await OAuthSteps().request_tokens(ctx, DISCOVERY, client, [], grant_type="client_credentials")

    assert start_error.value.reason == token_error.value.reason == "client_issuer_mismatch"
    assert network.requests == []


async def test_the_revoke_step_returns_false_without_a_revocation_endpoint() -> None:
    """SDK-defined: the endpoint is optional, so this is not an error."""
    assert await OAuthSteps().revoke(CTX, Tokens(access_token="token", authorization_server=METADATA)) is False


async def test_the_revoke_step_raises_if_the_authorization_server_refuses(network: Network) -> None:
    """SDK-defined: the error has the code from the response (RFC 7009, section 2.2.1)."""
    metadata = METADATA.model_copy(update={"revocation_endpoint": REVOKE_URL})
    network.respond(REVOKE_URL, 400, json={"error": "unsupported_token_type"})

    with pytest.raises(OAuthError) as exc_info:
        await OAuthSteps().revoke(CTX, Tokens(access_token="token", authorization_server=metadata))

    assert (exc_info.value.reason, exc_info.value.error_code) == ("revocation_refused", "unsupported_token_type")


async def test_an_override_can_choose_a_pre_registered_client_for_each_authorization(
    network: Network, auth_server: AuthorizationServer
) -> None:
    """SDK-defined: the client doesn't have to be in the settings, and only dynamic registrations are reused."""
    clients = [auth_server.pre_register("first", "none"), auth_server.pre_register("second", "none")]

    class Steps(OAuthSteps):
        async def get_client(self, ctx: StepContext, discovery: Discovery, scopes: Sequence[str]) -> RegisteredClient:
            return clients.pop(0)

    auth = user_auth(steps=Steps())
    await auth.start_authorization(session_id="session")

    await authorize(auth)

    assert [request.form["client_id"] for request in network.sent(TOKEN_URL)] == ["second"]


async def test_the_flow_does_not_start_with_an_assertion_provider_that_is_not_in_the_settings() -> None:
    """SDK-defined: otherwise the token request would fail after the user had consented."""

    class Steps(OAuthSteps):
        async def get_client(self, ctx: StepContext, discovery: Discovery, scopes: Sequence[str]) -> RegisteredClient:
            client = await super().get_client(ctx, discovery, scopes)
            return client.model_copy(update={"assertion_provider": sign})

    auth = user_auth(steps=Steps())

    for _ in range(2):  # The second attempt must not reuse the registration without its provider.
        error = await error_from(auth.start_authorization(session_id="session"))
        assert error.reason == "invalid_settings"
        assert str(error) == snapshot(
            "An assertion_provider can't be stored, so pass its client as ServerSettings(client=...)"
        )


async def test_an_override_can_change_the_token_request_and_the_tokens(network: Network) -> None:
    """SDK-defined: `OAuthApp` stores what the override returns."""

    class Steps(OAuthSteps):
        async def finish_authorization(
            self, ctx: StepContext, pending: PendingAuthorization, callback_url: str, /, **params: str | None
        ) -> Tokens:
            tokens = await super().finish_authorization(ctx, pending, callback_url, user=ctx.user_id, **params)
            return tokens.model_copy(update={"access_token": "changed"})

    auth = user_auth(steps=Steps())

    await authorize(auth)

    assert network.sent(TOKEN_URL)[0].form["user"] == "alice"
    assert await auth.get_access_token() == "changed"


class WrongAccountError(AuthorizationFailedError):
    pass


@pytest.mark.parametrize(
    ("error", "error_type"), [(WrongAccountError, WrongAccountError), (KeyError, AuthorizationFailedError)]
)
async def test_the_tokens_are_not_stored_if_an_override_raises(
    error: type[Exception], error_type: type[OAuthError]
) -> None:
    """SDK-defined: an application can check who authorized, and catch its own `AuthorizationFailedError` subclass."""

    class Steps(OAuthSteps):
        async def finish_authorization(
            self, ctx: StepContext, pending: PendingAuthorization, callback_url: str, /, **params: str | None
        ) -> Tokens:
            await super().finish_authorization(ctx, pending, callback_url, **params)
            raise error

    auth = user_auth(steps=Steps())

    with pytest.raises(error_type):
        await authorize(auth)

    assert await auth.get_tokens() is None
