"""Tokens from `ServerSettings.grant`, which the SDK requests without a user."""

from collections.abc import Mapping
from dataclasses import replace
from functools import partial
from typing import Any

import anyio
import pytest
from inline_snapshot import snapshot
from trio.testing import MockClock

from mcp.client.oauth import (
    AuthorizationRequiredError,
    Discovery,
    Grant,
    GrantContext,
    OAuthApp,
    OAuthError,
    OAuthSteps,
    OAuthUnavailableError,
    ServerSettings,
    StepContext,
    client_credentials,
    jwt_bearer,
)
from tests.client.oauth._harness import (
    ISSUER,
    OTHER_SERVER_URL,
    SERVER_URL,
    TOKEN_URL,
    AuthorizationServer,
    Network,
    ResourceServer,
    Store,
    authorize,
    call_server,
    step_up,
    user_auth,
)

pytestmark = pytest.mark.anyio


@pytest.fixture
def settings(auth_server: AuthorizationServer) -> ServerSettings:
    return ServerSettings(client=auth_server.pre_register(), grant=client_credentials, scopes=["read"])


async def token_exchange(context: GrantContext) -> Mapping[str, str]:
    return {"grant_type": "urn:ietf:params:oauth:grant-type:token-exchange", "subject_token": "subject"}


class AllowStepUp(OAuthSteps):
    async def select_scopes(self, ctx: StepContext, discovery: Discovery, /) -> list[str]:
        if ctx.tokens and ctx.challenge:
            return list(dict.fromkeys(ctx.tokens.requested_scopes + ctx.challenge.scopes))
        return await super().select_scopes(ctx, discovery)


def fails_once(error: Exception) -> Grant:
    errors = [error]

    async def grant(context: GrantContext) -> Mapping[str, str]:
        if errors:
            raise errors.pop()
        return await client_credentials(context)

    return grant


async def test_jwt_bearer_sends_the_assertion_that_the_application_made_for_the_request(
    settings: ServerSettings, network: Network
) -> None:
    """Spec-mandated (RFC 7523, section 2.1) for the token request. The function's argument is SDK-defined."""
    contexts: list[GrantContext] = []

    async def get_assertion(context: GrantContext) -> str:
        contexts.append(context)
        return "my-jwt"

    assert await call_server(user_auth(replace(settings, grant=jwt_bearer(get_assertion)))) == "access-1"

    assert contexts == snapshot(
        [
            GrantContext(
                server_url="https://mcp.example.com/mcp",
                user_id="alice",
                issuer="https://auth.example.com",
                resource="https://mcp.example.com/mcp",
                scopes=("read",),
                client_id="my-client",
            )
        ]
    )
    [request] = network.sent(TOKEN_URL)
    assert request.form == snapshot(
        {
            "resource": "https://mcp.example.com/mcp",
            "scope": "read",
            "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
            "assertion": "my-jwt",
            "client_id": "my-client",
            "client_secret": "my-secret",
        }
    )


async def test_a_grant_without_a_client_sends_no_client_id(network: Network) -> None:
    """SDK-defined: some grants identify the caller by themselves, so the SDK doesn't register a client."""
    network.respond(TOKEN_URL, json={"access_token": "access", "token_type": "bearer"})
    settings = ServerSettings(issuer=ISSUER, grant=token_exchange, scopes=["read"])

    assert await user_auth(settings).get_access_token() == "access"

    [request] = network.sent(TOKEN_URL)
    assert request.form == snapshot(
        {
            "resource": "https://mcp.example.com/mcp",
            "scope": "read",
            "grant_type": "urn:ietf:params:oauth:grant-type:token-exchange",
            "subject_token": "subject",
        }
    )


@pytest.mark.parametrize("token_type", ["N_A", "DPoP", "PoP"])
async def test_a_token_that_is_not_a_bearer_token_is_not_used(
    settings: ServerSettings, network: Network, token_type: str
) -> None:
    """Spec-mandated (RFC 6749, section 7.1): the SDK doesn't implement these registered types."""
    network.respond(TOKEN_URL, json={"access_token": "access", "token_type": token_type})

    with pytest.raises(OAuthError) as exc_info:
        await call_server(user_auth(replace(settings, grant=token_exchange)))

    assert exc_info.value.reason == "unsupported_token_type"


@pytest.mark.parametrize("token_type", ["user", "BearerToken"])
async def test_a_token_with_an_unregistered_type_is_sent_as_a_bearer_token(
    settings: ServerSettings, network: Network, auth_server: AuthorizationServer, token_type: str
) -> None:
    """SDK-defined: RFC 6749, section 7.1 forbids this, but some servers use their own name for Bearer tokens."""
    access_token = auth_server.issue_tokens().access_token
    network.respond(TOKEN_URL, json={"access_token": access_token, "token_type": token_type})

    assert await call_server(user_auth(settings)) == access_token


@pytest.mark.parametrize(("expires_in", "cached_for"), [(3600, 3570), (None, 24 * 3600)])
async def test_every_process_uses_the_same_token_until_it_is_too_old(
    store: Store,
    settings: ServerSettings,
    auth_server: AuthorizationServer,
    clock: MockClock,
    expires_in: int | None,
    cached_for: int,
) -> None:
    """SDK-defined: the store caches a token until shortly before it expires, and for at most a day."""
    auth_server.expires_in = expires_in
    await call_server(user_auth(settings, store=store))

    clock.jump(cached_for - 1)
    assert await call_server(user_auth(settings, store=store)) == "access-1"
    clock.jump(1)
    assert await call_server(user_auth(settings, store=store)) == "access-2"


@pytest.mark.parametrize(
    ("change", "token"),
    [
        ({"scopes": ["write"]}, "access-2"),
        ({"resource": OTHER_SERVER_URL}, "access-2"),
        ({"token_params": {"tenant": "other"}}, "access-2"),
        ({"grant": token_exchange}, "access-2"),
        ({"token_timeout": 10}, "access-1"),
    ],
)
async def test_settings_that_change_the_token_request_get_a_separate_token(
    store: Store, settings: ServerSettings, change: dict[str, Any], token: str
) -> None:
    """SDK-defined: processes with different settings neither use nor replace each other's tokens."""
    auth, other_process = user_auth(settings, store=store), user_auth(replace(settings, **change), store=store)

    assert await auth.get_access_token() == "access-1"
    assert await other_process.get_access_token() == token
    assert await auth.get_access_token() == "access-1"


@pytest.mark.parametrize(
    ("url", "user_id", "account", "client_id"),
    [
        (OTHER_SERVER_URL, "alice", None, "my-client"),
        (SERVER_URL, "bob", None, "my-client"),
        (SERVER_URL, "alice", "work", "my-client"),
        (SERVER_URL, "alice", None, "other-client"),
    ],
)
async def test_each_server_user_account_and_client_gets_a_separate_token(
    store: Store,
    settings: ServerSettings,
    auth_server: AuthorizationServer,
    url: str,
    user_id: str,
    account: str | None,
    client_id: str,
) -> None:
    """SDK-defined: this applies even if all other settings are the same."""
    other_settings = replace(settings, client=auth_server.pre_register(client_id))
    app = OAuthApp("Test app", store=store, server_settings={url: other_settings})

    assert await user_auth(settings, store=store).get_access_token() == "access-1"
    assert await app.auth(url, user_id=user_id, account=account).get_access_token() == "access-2"


async def test_the_status_stays_authorized_after_the_token_expires(settings: ServerSettings, clock: MockClock) -> None:
    """SDK-defined: `"expired"` means that the user has to authorize, and a grant can get a token without them."""
    auth = user_auth(settings)
    assert (await auth.status()).state == "not_authorized"
    await call_server(auth)

    clock.jump(3600)

    assert (await auth.status()).state == "authorized"


async def test_a_grant_with_empty_scopes_requests_none(settings: ServerSettings, network: Network) -> None:
    """SDK-defined: the MCP server suggests `read`, but `[]` means the authorization server's default scopes."""
    await user_auth(replace(settings, scopes=[])).get_access_token()

    assert "scope" not in network.sent(TOKEN_URL)[0].form


async def test_an_override_can_add_the_scopes_of_each_step_up(
    settings: ServerSettings, network: Network, mcp_server: ResourceServer
) -> None:
    """SDK-defined: the specification makes step-up authorization optional for a client without a user."""
    auth = user_auth(settings, steps=AllowStepUp())

    for scope in ["a", "b", "c", "d"]:
        mcp_server.require_scope(scope)
        await call_server(auth)

    assert [request.form["scope"] for request in network.sent(TOKEN_URL)] == snapshot(
        ["read", "read a", "read a b", "read a b c", "read a b c d"]
    )


@pytest.mark.parametrize(("scopes", "reason"), [(["read"], "scope_excluded"), (["read", "write"], "scope_not_granted")])
async def test_a_step_up_that_would_repeat_the_last_token_request_raises(
    settings: ServerSettings,
    network: Network,
    mcp_server: ResourceServer,
    auth_server: AuthorizationServer,
    scopes: list[str],
    reason: str,
) -> None:
    """SDK-defined: the reason says whether the settings or the authorization server left out the scope."""
    network.respond(TOKEN_URL, json=auth_server.issue_tokens(scopes=["read"]).model_dump())
    mcp_server.require_scope("write")

    with pytest.raises(OAuthError) as exc_info:
        await call_server(user_auth(replace(settings, scopes=scopes)))

    assert exc_info.value.reason == reason
    assert len(network.sent(TOKEN_URL)) == 1


async def test_a_step_up_can_request_a_different_scope_than_the_challenge(
    settings: ServerSettings, network: Network
) -> None:
    """SDK-defined: an override of `select_scopes` may know that a broader scope includes the required one."""

    class Steps(OAuthSteps):
        async def select_scopes(self, ctx: StepContext, discovery: Discovery, /) -> list[str]:
            return ["admin"] if ctx.challenge else ["read"]

    await user_auth(settings, steps=Steps()).get_access_token(challenge=step_up("write"))

    assert [request.form["scope"] for request in network.sent(TOKEN_URL)] == ["read", "admin"]


async def test_a_step_up_that_waited_for_another_requests_the_scopes_of_both(
    settings: ServerSettings, network: Network
) -> None:
    """SDK-defined: the token from the first step-up is new, but doesn't have the scope that the second needs."""
    auth = user_auth(settings, steps=AllowStepUp())
    await auth.get_access_token()
    first_response = network.hold(TOKEN_URL)

    async with anyio.create_task_group() as tg:
        for scope in ["write", "admin"]:
            tg.start_soon(partial(auth.get_access_token, challenge=step_up(scope)))
            await anyio.wait_all_tasks_blocked()
        first_response.release.set()

    assert (await auth.status()).scopes == ("read", "write", "admin")


async def test_a_refused_step_up_does_not_delay_a_step_up_for_other_scopes(
    settings: ServerSettings, network: Network
) -> None:
    """SDK-defined: the refusal applies only to the scopes that were requested."""
    auth = user_auth(settings, steps=AllowStepUp())
    await auth.get_access_token()

    network.respond(TOKEN_URL, 400, json={"error": "invalid_scope"}, times=1)
    with pytest.raises(OAuthError):
        await auth.get_access_token(challenge=step_up("admin"))

    assert await auth.get_access_token(challenge=step_up("write")) == "access-2"


async def test_an_outage_during_a_step_up_delays_a_step_up_for_other_scopes(
    settings: ServerSettings, network: Network
) -> None:
    """SDK-defined: unlike a refusal, an outage affects every token request."""
    auth = user_auth(settings, steps=AllowStepUp())
    await auth.get_access_token()

    network.respond(TOKEN_URL, 503, times=1)
    with pytest.raises(OAuthUnavailableError):
        await auth.get_access_token(challenge=step_up("admin"))

    with pytest.raises(OAuthUnavailableError):
        await auth.get_access_token(challenge=step_up("write"))


async def test_a_grant_is_retried_after_invalid_grant(
    settings: ServerSettings, network: Network, clock: MockClock
) -> None:
    """SDK-defined: unlike a refresh token, the parameters of a grant can be different next time."""
    auth = user_auth(settings)
    network.respond(TOKEN_URL, 400, json={"error": "invalid_grant"}, times=1)
    with pytest.raises(OAuthError) as exc_info:
        await call_server(auth)
    assert (type(exc_info.value), exc_info.value.retry_after) == (OAuthError, 5)

    clock.jump(5)

    assert await call_server(auth) == "access-1"


@pytest.mark.parametrize(
    ("error", "reason", "delay"),
    [(KeyError(), "application_error", 5), (OAuthUnavailableError(reason="busy", retry_after=2), "busy", 2)],
)
async def test_a_grant_function_that_raised_is_called_again_after_a_delay(
    settings: ServerSettings, clock: MockClock, error: Exception, reason: str, delay: int
) -> None:
    """SDK-defined: the function can choose the delay by raising an `OAuthError` with `retry_after`."""
    auth = user_auth(replace(settings, grant=fails_once(error)))
    for _ in range(2):
        with pytest.raises(OAuthError) as exc_info:
            await call_server(auth)
        assert (exc_info.value.reason, exc_info.value.retry_after) == (reason, delay)

    clock.jump(delay)

    assert await call_server(auth) == "access-1"


async def test_a_grant_function_that_requires_authorization_is_called_again_without_a_delay(
    settings: ServerSettings,
) -> None:
    """SDK-defined: the caller gets the error instead of a prompt, and can retry as soon as the user has signed in."""
    error = AuthorizationRequiredError("Sign in to your identity provider")
    auth = user_auth(replace(settings, grant=fails_once(error)), handler=authorize)

    with pytest.raises(AuthorizationRequiredError) as exc_info:
        await call_server(auth)

    assert exc_info.value is error
    assert await call_server(auth) == "access-1"


async def test_a_grant_function_times_out_after_a_minute(settings: ServerSettings, clock: MockClock) -> None:
    """SDK-defined: other requests wait for it, so it can't run forever."""

    async def grant(context: GrantContext) -> Mapping[str, str]:
        await anyio.sleep(3600)  # On the virtual clock.
        raise NotImplementedError

    with pytest.raises(OAuthUnavailableError) as exc_info:
        await user_auth(replace(settings, grant=grant)).get_access_token()

    assert exc_info.value.reason == "timeout"
    assert clock.current_time() == 60


async def test_a_failed_grant_function_does_not_replace_a_token_from_another_process(
    store: Store, settings: ServerSettings
) -> None:
    """SDK-defined: the function runs without the lock in the store, so another process can succeed meanwhile."""
    other_process = user_auth(replace(settings, grant=token_exchange), store=store)

    async def grant(context: GrantContext) -> Mapping[str, str]:
        await other_process.get_access_token()
        raise OAuthUnavailableError

    auth = user_auth(replace(settings, grant=grant), store=store)
    with pytest.raises(OAuthUnavailableError):
        await auth.get_access_token()

    assert await auth.get_access_token() == "access-1"


async def test_an_exception_from_a_grant_function_is_the_cause_of_an_oauth_error(settings: ServerSettings) -> None:
    """SDK-defined: the caller gets this failure even if the SDK can't store it."""
    store, error = Store(), KeyError()

    async def grant(context: GrantContext) -> Mapping[str, str]:
        store.available = False
        raise error

    with pytest.raises(OAuthError) as exc_info:
        await user_auth(replace(settings, grant=grant), store=store).get_access_token()

    assert str(exc_info.value) == snapshot("Your grant function failed with KeyError")
    assert exc_info.value.__cause__ is error
