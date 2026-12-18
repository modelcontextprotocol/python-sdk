"""What the SDK does when its `OAuthStore` fails, or has a value that the SDK didn't expect."""

import json
from collections.abc import Awaitable, Callable
from functools import partial
from typing import Any

import anyio
import pytest
from trio.testing import MockClock

from mcp.client.oauth import OAuthError, OAuthSteps, OAuthUnavailableError, StepContext, StoreKey, Tokens, UserAuth
from tests.client.oauth._harness import ALICE, REVOKE_URL, SERVER_URL, TOKEN_URL, Network, Store, authorize, user_auth

pytestmark = pytest.mark.anyio

KEY = StoreKey(kind="tokens", context=ALICE)

Write = Callable[[], Awaitable[bool]]
WriteHandler = Callable[[Write], Awaitable[bool]]


async def succeed(write: Write) -> bool:
    return await write()


async def fail(write: Write) -> bool:
    raise ConnectionError


async def apply_but_fail(write: Write) -> bool:
    await write()
    raise ConnectionError


async def hang(write: Write) -> bool:
    await anyio.sleep(3600)  # On the virtual clock.
    raise NotImplementedError


class ScriptedStore(Store):
    """Passes each write of `KEY` to the next of `next_writes`. A refresh writes twice: to lock, and to save."""

    def __init__(self) -> None:
        super().__init__()
        self.next_writes: list[WriteHandler] = []

    async def compare_and_set(self, key: StoreKey, expected: str | None, value: str | None, ttl: int | None) -> bool:
        handle = self.next_writes.pop(0) if key == KEY and self.next_writes else succeed
        return await handle(partial(super().compare_and_set, key, expected, value, ttl))


async def stored_fields(store: Store) -> dict[str, Any]:
    value = await store.get(KEY)
    assert value is not None
    return json.loads(value)


async def overwrite(store: Store, value: str) -> None:
    assert await store.compare_and_set(KEY, await store.get(KEY), value, None)


@pytest.fixture
def store() -> ScriptedStore:
    return ScriptedStore()


async def test_a_process_that_locks_too_late_uses_the_tokens_from_the_other_refresh(
    auth: UserAuth, store: ScriptedStore, network: Network
) -> None:
    """SDK-defined: both read the same refresh token, but `compare_and_set` lets only one of them send it."""

    async def after_another_refresh(write: Write) -> bool:
        await user_auth(store=store).refresh()
        return await write()

    store.next_writes = [after_another_refresh]

    assert (await auth.refresh()).access_token == "access-2"
    assert len(network.sent(TOKEN_URL)) == 1


@pytest.mark.parametrize("fault", [fail, apply_but_fail, hang])
async def test_the_refresh_token_is_not_sent_if_locking_fails(
    auth: UserAuth, store: ScriptedStore, network: Network, fault: WriteHandler
) -> None:
    """SDK-defined: the store might not accept the new tokens either. No lock remains to delay the next call."""
    store.next_writes = [fault]

    with pytest.raises(OAuthUnavailableError) as exc_info:
        await auth.refresh()

    assert exc_info.value.reason == "store_failed"
    assert network.requests == []
    with anyio.fail_after(5):
        assert (await auth.refresh()).access_token == "access-2"


async def test_a_lock_that_is_never_released_expires(auth: UserAuth, store: ScriptedStore, clock: MockClock) -> None:
    """SDK-defined: another process waits for as long as a refresh can take, and then takes the lock."""
    store.next_writes = [apply_but_fail, fail]
    with pytest.raises(OAuthUnavailableError):
        await auth.refresh()

    assert (await user_auth(store=store).refresh()).access_token == "access-2"
    assert int(clock.current_time()) == 75


async def test_a_valid_token_is_used_if_the_store_fails_during_its_refresh(
    auth: UserAuth, store: ScriptedStore, clock: MockClock
) -> None:
    """SDK-defined: the request has already read an access token that hasn't expired yet."""

    async def become_unavailable(write: Write) -> bool:
        store.available = False
        return await write()

    store.next_writes = [become_unavailable]
    clock.jump(3590)

    assert await auth.get_access_token() == "access-1"


@pytest.mark.parametrize("faults", [[fail], [apply_but_fail], [hang] * 6], ids=["failed", "applied", "for-a-minute"])
async def test_saving_new_tokens_is_retried(auth: UserAuth, store: ScriptedStore, faults: list[WriteHandler]) -> None:
    """SDK-defined: the old refresh token has been used, so the SDK retries for as long as it has the lock."""
    store.next_writes = [succeed, *faults]

    tokens = await auth.refresh()

    assert tokens.refresh_token == "refresh-2"
    assert await user_auth(store=store).get_tokens() == tokens


async def test_a_refresh_raises_and_logs_if_it_cannot_save_the_new_tokens(
    auth: UserAuth, store: ScriptedStore, caplog: pytest.LogCaptureFixture
) -> None:
    """SDK-defined: the log explains why the user may have to authorize again, even if the caller was cancelled."""
    store.next_writes = [succeed, *[hang] * 10]

    with pytest.raises(OAuthUnavailableError) as exc_info:
        await auth.refresh()

    assert exc_info.value.reason == "store_failed"
    assert f"Could not write {KEY} to the OAuth store" in caplog.messages


async def test_retrying_to_save_an_authorization_does_not_undo_a_later_refresh(store: ScriptedStore) -> None:
    """SDK-defined: the first write may have applied, so another process may have used its refresh token."""

    async def fail_after_another_refresh(write: Write) -> bool:
        await write()
        await user_auth(store=store).refresh()
        raise ConnectionError

    store.next_writes = [fail_after_another_refresh]
    auth = user_auth(store=store)

    await authorize(auth)

    assert await auth.get_access_token() == "access-2"


async def test_tokens_are_revoked_even_if_the_write_that_deleted_them_raised(
    auth: UserAuth, store: ScriptedStore, network: Network
) -> None:
    """SDK-defined: the retry finds no tokens, so the SDK revokes those that the first attempt read."""
    store.next_writes = [apply_but_fail]

    assert await auth.delete_tokens() is True

    assert [request.form["token"] for request in network.sent(REVOKE_URL)] == ["refresh-1"]


@pytest.mark.parametrize("value", ["not json", "{}"])
async def test_an_invalid_value_is_ignored_and_can_be_replaced(
    auth: UserAuth, store: ScriptedStore, caplog: pytest.LogCaptureFixture, value: str
) -> None:
    """SDK-defined: the user can recover by authorizing again."""
    await overwrite(store, value)

    assert await auth.get_tokens() is None
    assert f"Ignoring an invalid value for {KEY} in the OAuth store" in caplog.messages
    assert SERVER_URL not in repr(caplog.records[-1].args)

    await authorize(auth)
    assert await auth.get_access_token() == "access-2"


@pytest.mark.parametrize(
    ("fields", "reason"),
    [
        ({"version": 2}, "unsupported_version"),
        ({"context": {"server_url": SERVER_URL, "user_id": "bob"}}, "store_key_collision"),
    ],
)
async def test_a_value_in_a_newer_format_or_for_another_key_is_not_used_or_deleted(
    auth: UserAuth, store: ScriptedStore, fields: dict[str, Any], reason: str
) -> None:
    """SDK-defined: unlike an invalid value, it may still be in use."""
    await overwrite(store, json.dumps(fields))

    for call in (auth.get_access_token, auth.delete_tokens):
        with pytest.raises(OAuthError) as exc_info:
            await call()
        assert exc_info.value.reason == reason

    assert await stored_fields(store) == fields


async def test_tokens_stored_in_the_first_format_are_used_and_refreshed(auth: UserAuth, store: ScriptedStore) -> None:
    """SDK-defined: upgrading the SDK doesn't sign users out. Don't update this value to match a new format."""
    fields = {
        "version": 1,
        "context": {"server_url": SERVER_URL, "user_id": "alice", "account": None},
        "tokens": {
            "access_token": "stored",
            "refresh_token": "refresh-1",
            "issued_at": 1_800_000_000.0,
            "expires_at": 1_800_003_600.0,
            "authorization_server": {"issuer": "https://auth.example.com", "token_endpoint": TOKEN_URL},
            "resource": SERVER_URL,
            "client": {
                "issuer": "https://auth.example.com",
                "client_id": "client-1",
                "client_secret": "secret-1",
                "token_endpoint_auth_method": "client_secret_post",
                "kind": "dynamic",
            },
        },
        "token_params_digest": "e10808d43975dc400731053386849f864f297e6c4f7519c380f3dbaf7067a840",
    }
    await overwrite(store, json.dumps(fields))

    assert await auth.get_access_token() == "stored"
    assert (await auth.refresh()).access_token == "access-2"


async def test_a_refresh_keeps_fields_that_a_newer_sdk_added(auth: UserAuth, store: ScriptedStore) -> None:
    """SDK-defined: processes with different SDK versions can share a store."""
    fields = await stored_fields(store)
    fields["added"] = fields["tokens"]["added"] = "value"
    await overwrite(store, json.dumps(fields))

    await auth.refresh()

    fields = await stored_fields(store)
    assert fields["tokens"]["access_token"] == "access-2"
    assert fields["added"] == fields["tokens"]["added"] == "value"


@pytest.mark.parametrize(
    ("change", "reason"), [({"access_token": None}, "invalid_value"), ({"access_token": "x" * 48_000}, "too_large")]
)
async def test_tokens_that_cannot_be_stored_do_not_replace_the_stored_ones(
    auth: UserAuth, store: ScriptedStore, change: dict[str, str | None], reason: str
) -> None:
    """SDK-defined: the SDK stores only values that it can read back, and that fit the limit in `OAuthStore`."""

    class Steps(OAuthSteps):
        async def refresh(self, ctx: StepContext, tokens: Tokens, /, **params: str | None) -> Tokens:
            return tokens.model_copy(update=change)

    with pytest.raises(OAuthError) as exc_info:
        await user_auth(store=store, steps=Steps()).refresh()

    assert exc_info.value.reason == reason
    assert await auth.get_access_token() == "access-1"
