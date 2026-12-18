"""What other tasks, threads and processes can do during a token request, and what cancelling it does."""

import asyncio
import time
from collections.abc import AsyncGenerator, Callable, Coroutine, Mapping
from contextlib import asynccontextmanager

import anyio
import pytest
from anyio.abc import TaskGroup
from anyio.from_thread import start_blocking_portal
from trio.testing import MockClock

from mcp.client.oauth import (
    AuthorizationRequiredError,
    GrantContext,
    OAuthApp,
    OAuthError,
    OAuthUnavailableError,
    ServerSettings,
    UserAuth,
    client_credentials,
)
from tests.client.oauth._harness import (
    ISSUER,
    REDIRECT_URI,
    REVOKE_URL,
    SERVER_URL,
    START_TIME,
    TOKEN_URL,
    AuthorizationServer,
    Network,
    Store,
    authorize,
    on_asyncio,
    user_auth,
)

pytestmark = pytest.mark.anyio

Task = Callable[[], Coroutine[None, None, object]]


@pytest.fixture(params=["same-process", "other-process"])
def other_auth(request: pytest.FixtureRequest, auth: UserAuth, store: Store) -> UserAuth:
    return auth if request.param == "same-process" else user_auth(store=store)


def gets(auth: UserAuth, token: str) -> Task:
    async def task() -> None:
        assert await auth.get_access_token() == token

    return task


def raises(error_type: type[OAuthError], func: Task) -> Task:
    async def task() -> None:
        with pytest.raises(error_type):
            await func()

    return task


@asynccontextmanager
async def during_token_request(network: Network, task: Task) -> AsyncGenerator[TaskGroup]:
    """Start `task`, and hold its token response until the block has ended and every task is blocked."""
    response = network.hold(TOKEN_URL)
    async with anyio.create_task_group() as tg:
        tg.start_soon(task)
        with anyio.fail_after(5):
            await response.ready.wait()
        yield tg
        await anyio.wait_all_tasks_blocked()
        response.release.set()


async def test_a_request_with_an_expired_token_waits_for_a_running_refresh(
    auth: UserAuth, other_auth: UserAuth, network: Network, clock: MockClock
) -> None:
    """SDK-defined: a refresh token may be valid only once, so only one caller sends it."""
    clock.jump(3600)

    async with during_token_request(network, gets(auth, "access-2")) as tg:
        tg.start_soon(gets(other_auth, "access-2"))

    assert len(network.sent(TOKEN_URL)) == 1


async def test_a_request_that_waited_refreshes_again_if_the_new_token_has_expired(
    auth: UserAuth, network: Network, auth_server: AuthorizationServer, clock: MockClock
) -> None:
    """SDK-defined: a token's lifetime counts from the token request, so a slow response can use all of it."""
    clock.jump(3600)
    auth_server.expires_in = 10

    async with during_token_request(network, auth.refresh) as tg:
        tg.start_soon(gets(auth, "access-3"))
        clock.jump(10)

    assert len(network.sent(TOKEN_URL)) == 2


async def test_a_request_with_a_valid_token_does_not_wait_for_a_running_refresh(
    auth: UserAuth, other_auth: UserAuth, network: Network, clock: MockClock
) -> None:
    """SDK-defined: a refresh shortly before expiry delays only the request that started it."""
    clock.jump(3590)

    async with during_token_request(network, gets(auth, "access-2")):
        assert await other_auth.get_access_token() == "access-1"


async def test_a_request_with_a_valid_token_does_not_wait_for_a_running_grant_function(
    auth_server: AuthorizationServer, clock: MockClock
) -> None:
    """SDK-defined: the function runs before the SDK takes the lock in the store, but other tasks still notice it."""

    async def slow_grant(context: GrantContext) -> Mapping[str, str]:
        await anyio.sleep(1)  # On the virtual clock.
        return await client_credentials(context)

    auth = user_auth(ServerSettings(client=auth_server.pre_register(), grant=slow_grant, scopes=["read"]))
    await auth.get_access_token()
    clock.jump(3590)

    async with anyio.create_task_group() as tg:
        tg.start_soon(gets(auth, "access-2"))
        await anyio.wait_all_tasks_blocked()
        assert await auth.get_access_token() == "access-1"


async def test_a_request_on_another_thread_waits_for_a_running_refresh(
    auth: UserAuth, network: Network, clock: MockClock
) -> None:
    """SDK-defined: threads that each have their own event loop can share an `OAuthApp`."""
    clock.jump(3600)

    with start_blocking_portal() as other_thread:
        async with during_token_request(network, gets(auth, "access-2")):
            token = other_thread.start_task_soon(auth.get_access_token)
            other_thread.call(anyio.wait_all_tasks_blocked)

        assert token.result(timeout=5) == "access-2"


async def test_users_do_not_wait_for_each_others_refreshes(store: Store, network: Network, clock: MockClock) -> None:
    """SDK-defined: a lock covers one user's tokens, not the whole `OAuthApp`."""
    app = OAuthApp("Test app", store=store, redirect_uri=REDIRECT_URI)
    alice, bob = app.auth(SERVER_URL, user_id="alice"), app.auth(SERVER_URL, user_id="bob")
    await authorize(alice)
    await authorize(bob)
    clock.jump(3600)

    async with during_token_request(network, gets(alice, "access-3")):
        assert await bob.get_access_token() == "access-4"


async def test_a_process_that_waits_for_another_does_not_call_its_grant_function(
    store: Store, network: Network, auth_server: AuthorizationServer
) -> None:
    """SDK-defined: the function may send requests of its own, for example to get an assertion."""
    calls: list[GrantContext] = []

    async def grant(context: GrantContext) -> Mapping[str, str]:
        calls.append(context)
        return await client_credentials(context)

    settings = ServerSettings(client=auth_server.pre_register(), grant=grant, scopes=["read"])

    async with during_token_request(network, gets(user_auth(settings, store=store), "access-1")) as tg:
        tg.start_soon(gets(user_auth(settings, store=store), "access-1"))

    assert len(calls) == 1


async def test_an_outage_fails_only_the_calls_that_were_waiting(auth: UserAuth, network: Network) -> None:
    """SDK-defined: they share one attempt instead of each waiting for its own. A later call tries again."""
    network.respond(TOKEN_URL, 503, times=1)

    async with during_token_request(network, raises(OAuthUnavailableError, auth.refresh)) as tg:
        tg.start_soon(raises(OAuthUnavailableError, auth.refresh))

    assert (await auth.refresh()).access_token == "access-2"


async def test_waiting_for_another_process_times_out(auth: UserAuth, store: Store, network: Network) -> None:
    """SDK-defined: how long a process waits depends on its own `token_timeout`."""
    slow_process = user_auth(ServerSettings(token_timeout=600), store=store)

    async with during_token_request(network, slow_process.refresh):
        with pytest.raises(OAuthUnavailableError) as exc_info:
            await auth.refresh()
        assert exc_info.value.reason == "lock_timeout"


async def test_a_refresh_that_outlasts_its_lock_still_stores_its_tokens(
    auth: UserAuth, store: Store, network: Network, monkeypatch: pytest.MonkeyPatch
) -> None:
    """SDK-defined: they replace the `invalid_grant` that another process got by sending the same refresh token."""
    other_process = user_auth(store=store)

    async with during_token_request(network, auth.refresh):
        monkeypatch.setattr(time, "time", lambda: START_TIME + 600)  # As if the first process had been suspended.
        with pytest.raises(AuthorizationRequiredError):
            await other_process.refresh()
        assert (await other_process.status()).state == "expired"

    assert (await other_process.status()).state == "authorized"
    assert await other_process.get_access_token() == "access-2"


async def test_a_refresh_that_outlasts_its_lock_does_not_release_the_next_lock(
    auth: UserAuth, store: Store, network: Network, monkeypatch: pytest.MonkeyPatch
) -> None:
    """SDK-defined: after the first process fails, a third still waits for the second."""
    network.respond(TOKEN_URL, 503, times=1)
    first_response = network.hold(TOKEN_URL)

    async with anyio.create_task_group() as tg:
        tg.start_soon(raises(OAuthUnavailableError, auth.refresh))
        await anyio.wait_all_tasks_blocked()
        monkeypatch.setattr(time, "time", lambda: START_TIME + 600)  # As if the first process had been suspended.

        async with during_token_request(network, user_auth(store=store).refresh):
            first_response.release.set()
            await anyio.wait_all_tasks_blocked()
            tg.start_soon(user_auth(store=store).refresh)

    assert len(network.sent(TOKEN_URL)) == 2


@pytest.mark.parametrize(("status", "body"), [(200, {"access_token": "refreshed"}), (400, {"error": "invalid_grant"})])
async def test_a_refresh_does_not_overwrite_a_newer_authorization(
    auth: UserAuth, network: Network, clock: MockClock, status: int, body: dict[str, str]
) -> None:
    """SDK-defined: the SDK discards the result of the refresh, and its caller gets the new authorization's token."""
    clock.jump(3600)
    network.respond(TOKEN_URL, status, json=body, times=1)

    async with during_token_request(network, gets(auth, "access-2")):
        await authorize(auth)

    assert (await auth.status()).failure is None
    assert await auth.get_access_token() == "access-2"


async def test_a_refresh_does_not_restore_deleted_tokens(auth: UserAuth, network: Network, clock: MockClock) -> None:
    """SDK-defined: its caller gets neither the new access token nor the old one, although that hasn't expired."""
    clock.jump(3590)

    async with during_token_request(network, raises(AuthorizationRequiredError, auth.get_access_token)):
        await auth.delete_tokens(revoke=False)

    assert await auth.get_tokens() is None


async def test_deleting_tokens_waits_for_a_running_refresh(auth: UserAuth, network: Network) -> None:
    """SDK-defined: the new refresh token is the one that has to be revoked."""
    async with during_token_request(network, auth.refresh) as tg:
        tg.start_soon(auth.delete_tokens)

    assert [request.form["token"] for request in network.sent(REVOKE_URL)] == ["refresh-2"]


async def test_deleting_tokens_stops_waiting_for_a_slow_refresh(auth: UserAuth, network: Network) -> None:
    """SDK-defined: it returns `False`, because it can revoke only the old refresh token."""
    async with during_token_request(network, raises(AuthorizationRequiredError, auth.refresh)):
        assert await auth.delete_tokens() is False

    assert [request.form["token"] for request in network.sent(REVOKE_URL)] == ["refresh-1"]


async def test_deleting_tokens_returns_false_during_a_refresh_that_outlasts_its_lock(
    auth: UserAuth, network: Network, monkeypatch: pytest.MonkeyPatch
) -> None:
    """SDK-defined: it can revoke only the old refresh token."""
    async with during_token_request(network, raises(AuthorizationRequiredError, auth.refresh)):
        monkeypatch.setattr(time, "time", lambda: START_TIME + 600)  # As if the refresh had been suspended.
        assert await auth.delete_tokens() is False

    assert [request.form["token"] for request in network.sent(REVOKE_URL)] == ["refresh-1"]


async def test_a_cancel_scope_takes_effect_after_the_new_tokens_are_stored(auth: UserAuth, network: Network) -> None:
    """SDK-defined: the old refresh token has been used, so losing the response would end the authorization."""
    scope = anyio.CancelScope()

    async def refresh() -> None:
        with scope:
            await auth.refresh()

    async with during_token_request(network, refresh):
        scope.cancel()

    assert scope.cancelled_caught
    assert await auth.get_access_token() == "access-2"


@on_asyncio
async def test_asyncio_cancellation_takes_effect_after_the_new_tokens_are_stored(
    auth: UserAuth, network: Network
) -> None:
    """SDK-defined: this uses asyncio directly, because its own cancellation ignores anyio's shields."""
    timeout = asyncio.timeout(None)

    async def refresh() -> None:
        with pytest.raises(TimeoutError):
            async with timeout:
                await auth.refresh()

    async with during_token_request(network, refresh):
        timeout.reschedule(0)

    assert await auth.get_access_token() == "access-2"


async def test_a_call_that_is_cancelled_during_its_grant_function_sends_no_token_request(network: Network) -> None:
    """SDK-defined: cancellation is delayed only once there could be tokens to lose."""
    scope = anyio.CancelScope()

    async def grant(context: GrantContext) -> Mapping[str, str]:
        scope.cancel()
        return await client_credentials(context)

    with scope:
        await user_auth(ServerSettings(issuer=ISSUER, grant=grant, scopes=["read"])).get_access_token()

    assert scope.cancelled_caught
    assert network.sent(TOKEN_URL) == []
