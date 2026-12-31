"""When the SDK refreshes a user's tokens, and what it does after a refresh fails."""

import random
import traceback

import anyio
import httpx2
import pytest
from inline_snapshot import snapshot
from trio.testing import MockClock

from mcp import Client
from mcp.client.oauth import (
    AuthorizationFailedError,
    AuthorizationRequiredError,
    AuthStatus,
    OAuthApp,
    OAuthError,
    OAuthSteps,
    OAuthUnavailableError,
    RefreshFailure,
    ServerSettings,
    StepContext,
    StoreKey,
    Tokens,
    UserAuth,
)
from mcp.client.oauth._backoff import _retry_delay
from tests.client.oauth._harness import (
    CLIENT_METADATA_URL,
    ISSUER,
    ISSUER_METADATA_URL,
    METADATA,
    REDIRECT_URI,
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
    never_called,
    user_auth,
)

pytestmark = pytest.mark.anyio


@pytest.fixture
def expired_auth(auth: UserAuth, clock: MockClock) -> UserAuth:
    """A user whose `access-1` has just expired."""
    clock.jump(3600)
    return auth


async def test_an_open_client_refreshes_with_the_newest_refresh_token(network: Network, clock: MockClock) -> None:
    """Spec-mandated (RFC 6749, section 6): a new refresh token replaces the old one. The request has `resource`."""
    async with Client(SERVER_URL, auth=user_auth(handler=authorize)) as client:
        clock.jump(3600)
        assert await echo_token(client) == "access-2"
        clock.jump(3600)
        assert await echo_token(client) == "access-3"

    assert network.sent(TOKEN_URL)[-1].form == snapshot(
        {
            "resource": "https://mcp.example.com/mcp",
            "grant_type": "refresh_token",
            "refresh_token": "refresh-2",
            "client_id": "client-1",
            "client_secret": "secret-1",
        }
    )


@pytest.mark.parametrize(
    ("expires_in", "age", "token"),
    [
        (3600, 3569, "access-1"),
        (3600, 3570, "access-2"),
        (20, 9, "access-1"),
        (20, 10, "access-2"),
        (None, 1_000_000, "access-1"),
    ],
)
async def test_an_access_token_is_refreshed_shortly_before_it_expires(
    auth_server: AuthorizationServer, clock: MockClock, expires_in: int | None, age: int, token: str
) -> None:
    """SDK-defined: the margin is 30 seconds, or half of the token's lifetime if that is shorter."""
    auth_server.expires_in = expires_in
    auth = user_auth()
    await authorize(auth)

    clock.jump(age)

    assert await call_server(auth) == token


async def test_an_access_token_is_used_until_it_expires_if_the_refresh_fails(
    auth: UserAuth, network: Network, clock: MockClock, caplog: pytest.LogCaptureFixture
) -> None:
    """SDK-defined: until then, the failure is only logged."""
    network.respond(TOKEN_URL, 503)

    clock.jump(3599)
    assert await auth.get_access_token() == "access-1"
    assert logged_warnings(caplog) == snapshot(
        ["Could not renew an access token before it expires: The token request failed with HTTP 503"]
    )

    clock.jump(1)
    assert isinstance(await error_from(auth.get_access_token()), OAuthUnavailableError)


async def test_a_refresh_keeps_the_values_that_the_response_omits(network: Network) -> None:
    """Spec-mandated (RFC 6749, sections 5.1 and 6) for the scopes. Keeping the rest is SDK-defined."""
    old = Tokens(
        access_token="old",
        refresh_token="refresh",
        scopes=("read",),
        requested_scopes=("read", "write"),
        authorization_server=METADATA,
        extra={"id_token": "old", "team": "old"},
    )
    network.respond(TOKEN_URL, json={"access_token": "new", "team": "new"})

    new = await OAuthSteps().refresh(StepContext(server_url=SERVER_URL), old)

    assert new == old.model_copy(update={"access_token": "new", "extra": {"id_token": "old", "team": "new"}})


async def test_the_refresh_step_raises_without_a_refresh_token(network: Network) -> None:
    """SDK-defined: an application that calls the step directly doesn't have to check first."""
    tokens = Tokens(access_token="access", authorization_server=METADATA)

    with pytest.raises(AuthorizationRequiredError) as exc_info:
        await OAuthSteps().refresh(StepContext(server_url=SERVER_URL), tokens)

    assert exc_info.value.reason == "no_refresh_token"
    assert network.requests == []


async def test_calling_refresh_without_a_refresh_token_leaves_the_user_authorized(
    auth_server: AuthorizationServer,
) -> None:
    """SDK-defined: the call raises, but the access token is still valid."""
    auth_server.issues_refresh_tokens = False
    auth = user_auth()
    await authorize(auth)

    with pytest.raises(AuthorizationRequiredError) as exc_info:
        await auth.refresh()

    assert exc_info.value.reason == "no_refresh_token"
    assert (await auth.status()).state == "authorized"


@pytest.mark.parametrize(
    ("status", "error_code", "error_type", "reason", "state"),
    [
        (503, "temporarily_unavailable", OAuthUnavailableError, "server_unavailable", "authorized"),
        (400, "invalid_scope", AuthorizationRequiredError, "token_request_refused", "expired"),
        (401, "invalid_client", OAuthError, "client_rejected", "authorized"),
    ],
)
async def test_every_process_raises_the_error_of_a_failed_refresh_until_it_may_retry(
    network: Network,
    auth_server: AuthorizationServer,
    clock: MockClock,
    status: int,
    error_code: str,
    error_type: type[OAuthError],
    reason: str,
    state: str,
) -> None:
    """SDK-defined: the type says whether to wait, authorize again or fix the settings. The refresh token is kept."""
    settings, store = ServerSettings(client=auth_server.pre_register()), Store()
    auth, other_process = user_auth(settings, store=store), user_auth(settings, store=store)
    await authorize(auth)
    clock.jump(3600)

    network.respond(TOKEN_URL, status, json={"error": error_code}, times=1)
    error = await error_from(auth.get_access_token())
    assert (type(error), error.reason, error.error_code, error.retry_after) == (error_type, reason, error_code, 5)

    clock.jump(4)
    error = await error_from(other_process.get_access_token())
    assert (type(error), error.reason, error.error_code, error.retry_after) == (error_type, reason, error_code, 1)
    assert (await other_process.status()).state == state

    clock.jump(1)
    assert await other_process.get_access_token() == "access-2"


async def test_the_retry_delay_grows_until_a_refresh_succeeds(
    expired_auth: UserAuth, network: Network, clock: MockClock
) -> None:
    """SDK-defined: it doubles after each failure, up to a minute."""
    network.respond(TOKEN_URL, 503, times=6)
    for delay in [5, 10, 20, 40, 60, 60]:
        assert (await error_from(expired_auth.get_access_token())).retry_after == delay
        clock.jump(delay)
    assert await expired_auth.get_access_token() == "access-2"

    clock.jump(3600)
    network.respond(TOKEN_URL, 503)
    assert (await error_from(expired_auth.get_access_token())).retry_after == 5


async def test_the_retry_delay_has_jitter(
    expired_auth: UserAuth, network: Network, monkeypatch: pytest.MonkeyPatch
) -> None:
    """SDK-defined: it can be up to 20% shorter, so that users who failed together don't retry together."""
    monkeypatch.setattr(random, "uniform", min)
    network.respond(TOKEN_URL, 503)

    assert (await error_from(expired_auth.get_access_token())).retry_after == 4


@pytest.mark.parametrize("count", [0, -5])
async def test_retry_delay_clamps_non_positive_count(count: int) -> None:
    """Non-positive failure counts clamp to the minimum backoff instead of wrapping around or raising."""
    delay = _retry_delay(OAuthUnavailableError("unavailable"), count)
    assert delay is not None
    assert 4.0 <= delay <= 5.0


@pytest.mark.parametrize(("header", "delay"), [("120", 120), ("1", 5)])
async def test_a_retry_after_header_can_only_lengthen_the_retry_delay(
    expired_auth: UserAuth, network: Network, header: str, delay: int
) -> None:
    """SDK-defined: the delay is the longer of the header and the SDK's own backoff."""
    network.respond(TOKEN_URL, 429, headers={"Retry-After": header})

    assert (await error_from(expired_auth.get_access_token())).retry_after == delay


async def test_only_calling_refresh_retries_after_invalid_grant(
    expired_auth: UserAuth, network: Network, clock: MockClock
) -> None:
    """SDK-defined: the refusal should be permanent, but the refresh token is kept in case the server was wrong."""
    network.respond(TOKEN_URL, 400, json={"error": "invalid_grant"}, times=1)
    assert (await error_from(expired_auth.get_access_token())).retry_after is None

    clock.jump(1_000_000)
    assert isinstance(await error_from(expired_auth.get_access_token()), AuthorizationRequiredError)

    await expired_auth.refresh()
    assert await call_server(expired_auth) == "access-2"


async def test_an_outage_does_not_replace_an_earlier_invalid_grant(expired_auth: UserAuth, network: Network) -> None:
    """SDK-defined: an outage says nothing about the refresh token, so the user still has to authorize."""
    network.respond(TOKEN_URL, 400, json={"error": "invalid_grant"})
    await error_from(expired_auth.get_access_token())

    network.respond(TOKEN_URL, 503)
    with pytest.raises(OAuthUnavailableError):
        await expired_auth.refresh()
    with pytest.raises(AuthorizationFailedError):
        await authorize(expired_auth)

    assert await expired_auth.status() == snapshot(
        AuthStatus(
            state="expired",
            scopes=("read",),
            failure=RefreshFailure(
                kind="authorization_required",
                message="The token request failed with HTTP 400: 'invalid_grant'",
                reason="token_request_refused",
                error_code="invalid_grant",
                first_failed_at=1800003600.0,
            ),
        )
    )


async def test_a_rejected_metadata_document_is_an_outage_for_the_first_hour(
    network: Network, auth_server: AuthorizationServer, clock: MockClock
) -> None:
    """SDK-defined: the authorization server may be unable to fetch it. Earlier failures of other kinds don't count."""
    auth_server.pre_register(CLIENT_METADATA_URL, "none")
    auth_server.metadata |= {
        "authorization_response_iss_parameter_supported": True,
        "client_id_metadata_document_supported": True,
        "token_endpoint_auth_methods_supported": ["none"],
    }
    app = OAuthApp("Test app", store=Store(), redirect_uri=REDIRECT_URI, client_metadata_url=CLIENT_METADATA_URL)
    auth = app.auth(SERVER_URL, user_id="alice")
    await authorize(auth)
    clock.jump(3600)
    network.respond(TOKEN_URL, 503)
    await error_from(auth.get_access_token())
    clock.jump(3600)

    network.respond(TOKEN_URL, 401, json={"error": "invalid_client"})
    assert isinstance(await error_from(auth.get_access_token()), OAuthUnavailableError)
    clock.jump(3540)
    assert isinstance(await error_from(auth.get_access_token()), OAuthUnavailableError)
    clock.jump(60)
    assert isinstance(await error_from(auth.get_access_token()), AuthorizationRequiredError)


async def test_a_long_outage_requires_authorization_if_the_token_endpoint_has_moved(
    expired_auth: UserAuth, network: Network, auth_server: AuthorizationServer, clock: MockClock
) -> None:
    """SDK-defined: after five minutes of failures, the SDK runs discovery to see whether the outage is permanent."""
    auth_server.metadata["token_endpoint"] = f"{ISSUER}/v2/token"
    network.respond(TOKEN_URL, 503, json={"error": "temporarily_unavailable"})
    await error_from(expired_auth.get_access_token())

    clock.jump(290)
    assert isinstance(await error_from(expired_auth.get_access_token()), OAuthUnavailableError)

    clock.jump(10)
    error = await error_from(expired_auth.get_access_token())
    assert (type(error), error.reason) == (AuthorizationRequiredError, "refresh_keeps_failing")

    clock.jump(60)
    assert isinstance(await error_from(expired_auth.get_access_token()), AuthorizationRequiredError)


@pytest.mark.parametrize("status", [403, 404, 500])
async def test_a_refresh_that_keeps_failing_leads_to_a_new_authorization(
    expired_auth: UserAuth, store: Store, network: Network, clock: MockClock, status: int
) -> None:
    """SDK-defined: some servers refuse a refresh token this way, so it counts as an outage for only five minutes."""
    network.respond(TOKEN_URL, status, times=2)
    assert isinstance(await error_from(expired_auth.get_access_token()), OAuthUnavailableError)

    clock.jump(300)

    error = await error_from(expired_auth.get_access_token())
    assert (type(error), error.reason) == (AuthorizationRequiredError, "refresh_keeps_failing")
    assert (await expired_auth.status()).state == "expired"
    assert await call_server(user_auth(store=store, handler=authorize)) == "access-2"


async def test_a_refresh_that_keeps_failing_is_an_outage_again_if_the_code_exchange_fails_too(
    expired_auth: UserAuth, store: Store, network: Network, clock: MockClock
) -> None:
    """SDK-defined: the next request doesn't prompt the user, and the refresh token works once the outage ends."""
    auth = user_auth(store=store, handler=authorize)
    network.respond(TOKEN_URL, 500, times=4)
    await error_from(expired_auth.get_access_token())
    clock.jump(300)
    assert isinstance(await error_from(call_server(auth)), AuthorizationFailedError)

    assert isinstance(await error_from(call_server(auth)), OAuthUnavailableError)

    clock.jump(5)
    assert await expired_auth.get_access_token() == "access-2"


@pytest.mark.parametrize(
    ("status", "metadata_status"), [(408, 200), (429, 200), (502, 200), (503, 200), (522, 200), (500, 500)]
)
async def test_a_long_outage_is_still_an_outage_if_the_status_is_temporary_or_discovery_fails(
    expired_auth: UserAuth,
    network: Network,
    auth_server: AuthorizationServer,
    clock: MockClock,
    status: int,
    metadata_status: int,
) -> None:
    """SDK-defined: authorizing again would fail too."""
    network.respond(ISSUER_METADATA_URL, metadata_status, json=auth_server.metadata)
    network.respond(TOKEN_URL, status)
    await error_from(expired_auth.get_access_token())

    clock.jump(1_000_000)

    assert isinstance(await error_from(expired_auth.get_access_token()), OAuthUnavailableError)


async def test_a_long_outage_is_still_an_outage_if_the_token_endpoint_is_unreachable(
    expired_auth: UserAuth, network: Network, clock: MockClock
) -> None:
    """SDK-defined: authorizing again would use the same endpoint."""
    for _ in range(2):
        network.fail(TOKEN_URL, httpx2.ConnectError("refused"))
        assert isinstance(await error_from(expired_auth.get_access_token()), OAuthUnavailableError)
        clock.jump(1_000_000)


@pytest.mark.parametrize("failure", [httpx2.ConnectError, httpx2.ReadTimeout])
async def test_the_variables_in_the_traceback_of_a_failed_refresh_contain_no_refresh_token(
    expired_auth: UserAuth, network: Network, failure: type[Exception]
) -> None:
    """SDK-defined: some loggers print them."""
    network.fail(TOKEN_URL, failure("Failed"))

    error = await error_from(expired_auth.get_access_token())

    assert b"refresh-1" in network.requests[-1].content
    assert "refresh-1" not in "".join(traceback.TracebackException.from_exception(error, capture_locals=True).format())


async def test_a_user_who_authorizes_just_after_a_refresh_is_refused_is_not_prompted(
    auth_server: AuthorizationServer, clock: MockClock
) -> None:
    """SDK-defined: the request uses the tokens that the other process stored."""

    class AuthorizesAfterRefusal(Store):
        async def compare_and_set(
            self, key: StoreKey, expected: str | None, value: str | None, ttl: int | None
        ) -> bool:
            stored = await super().compare_and_set(key, expected, value, ttl)
            if value and expected and "invalid_grant" in value and "invalid_grant" not in expected:
                await authorize(user_auth(store=self))
            return stored

    auth = user_auth(store=AuthorizesAfterRefusal(), handler=never_called)
    await authorize(auth)
    auth_server.refresh_tokens.clear()
    clock.jump(3600)

    assert await call_server(auth) == "access-2"


@pytest.mark.parametrize("status", [200, 503], ids=["endpoint-moved", "discovery-failed"])
async def test_a_refresh_after_a_long_outage_uses_the_token_endpoint_that_issued_the_tokens(
    expired_auth: UserAuth, network: Network, auth_server: AuthorizationServer, clock: MockClock, status: int
) -> None:
    """SDK-defined: discovery only chooses the error, so the user stays authorized if that endpoint recovers."""
    network.respond(ISSUER_METADATA_URL, status, json={**auth_server.metadata, "token_endpoint": f"{ISSUER}/v2/token"})
    network.respond(TOKEN_URL, 503, times=1)
    await error_from(expired_auth.get_access_token())

    clock.jump(300)

    assert await expired_auth.get_access_token() == "access-2"
    assert network.requests[-1].url == TOKEN_URL


async def test_refreshing_pauses_for_a_minute_if_the_mcp_server_rejects_every_new_token(
    auth: UserAuth, clock: MockClock
) -> None:
    """SDK-defined: after three such refreshes, further requests don't each cause another."""
    for token in ["access-1", "access-2", "access-3"]:
        await auth.get_access_token(rejected_token=token)

    clock.jump(59)
    with pytest.raises(AuthorizationRequiredError) as exc_info:
        await auth.get_access_token(rejected_token="access-4")
    assert exc_info.value.reason == "token_rejected"

    clock.jump(1)
    assert await auth.get_access_token(rejected_token="access-4") == "access-5"
    assert await auth.get_access_token(rejected_token="access-5") == "access-6"


async def test_an_override_of_the_refresh_step_times_out(clock: MockClock) -> None:
    """SDK-defined: other requests wait for it, so it gets only five seconds more than `token_timeout`."""

    class Steps(OAuthSteps):
        async def refresh(self, ctx: StepContext, tokens: Tokens, /, **params: str | None) -> Tokens:
            await anyio.sleep(3600)  # On the virtual clock.
            raise NotImplementedError

    auth = user_auth(ServerSettings(token_timeout=10), steps=Steps())
    await authorize(auth)

    with pytest.raises(OAuthUnavailableError) as exc_info:
        await auth.refresh()

    assert exc_info.value.reason == "timeout"
    assert clock.current_time() == 15
