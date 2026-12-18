"""The `OAuthStore` implementations that the SDK includes, and `StoreKey`."""

import sqlite3
import stat
import sys
import weakref
from collections.abc import Sequence
from contextlib import closing
from dataclasses import replace
from functools import partial
from pathlib import Path

import pytest
from inline_snapshot import snapshot
from trio.testing import MockClock

from mcp.client.oauth import (
    Discovery,
    FileOAuthStore,
    InMemoryOAuthStore,
    OAuthSteps,
    OAuthStore,
    PendingAuthorization,
    RegisteredClient,
    ServerSettings,
    StepContext,
    StoreKey,
    Tokens,
)
from tests.client.oauth._harness import (
    ALICE,
    CLIENT,
    OTHER_SERVER_URL,
    AuthorizationServer,
    authorize,
    call_server,
    error_from,
    logged_warnings,
    on_asyncio,
    user_auth,
)

pytestmark = [pytest.mark.anyio, on_asyncio]

KEY = StoreKey(kind="tokens", context=ALICE)
OTHER_KEY = StoreKey(kind="pending_authorization", id="1")
SECRET = "a" * 32
OTHER_SECRET = "b" * 32
ENCRYPTED_VALUE = bytes.fromhex("60e9e603f915edf29dec60d0e6fc75e9a46730c2691a26cdaabd9a13508b6df2fc")


@pytest.fixture(params=["memory", "file", "encrypted-file"])
def store(request: pytest.FixtureRequest, tmp_path: Path) -> OAuthStore:
    if request.param == "memory":
        return InMemoryOAuthStore()
    return FileOAuthStore(tmp_path, encryption_key=SECRET if request.param == "encrypted-file" else None)


async def test_compare_and_set_creates_replaces_and_deletes_a_value(store: OAuthStore) -> None:
    """SDK-defined: `None` means no value, both as `expected` and as `value`."""
    for expected, value in [(None, "first"), ("first", "second"), ("second", None)]:
        assert await store.compare_and_set(KEY, expected, value, None) is True
        assert await store.get(KEY) == value


@pytest.mark.parametrize(("expected", "value"), [(None, "new"), ("stale", "new"), ("stale", None)])
async def test_compare_and_set_changes_nothing_if_the_value_is_not_the_expected_one(
    store: OAuthStore, expected: str | None, value: str | None
) -> None:
    """SDK-defined: this is how a process finds out that another process wrote first."""
    await store.compare_and_set(KEY, None, "current", None)

    assert await store.compare_and_set(KEY, expected, value, None) is False
    assert await store.get(KEY) == "current"


async def test_a_value_counts_as_absent_after_its_ttl(store: OAuthStore, clock: MockClock) -> None:
    """SDK-defined: `get` and `compare_and_set` agree on this, and a value without a `ttl` stays."""
    await store.compare_and_set(KEY, None, "permanent", None)
    await store.compare_and_set(OTHER_KEY, None, "temporary", 60)

    clock.jump(59)
    assert await store.get(OTHER_KEY) == "temporary"

    clock.jump(1)
    assert await store.get(OTHER_KEY) is None
    assert await store.compare_and_set(OTHER_KEY, "temporary", "new", 60) is False
    assert await store.compare_and_set(OTHER_KEY, None, "new", 60) is True
    assert await store.get(KEY) == "permanent"


@pytest.mark.parametrize(("seconds", "freed"), [(59, False), (60, True)])
async def test_the_in_memory_store_frees_expired_values_once_a_minute(
    clock: MockClock, seconds: int, freed: bool
) -> None:
    """SDK-defined: authorizations that users never finish don't accumulate, or slow down every write."""
    store, key = InMemoryOAuthStore(), StoreKey(kind="pending_authorization", id="abandoned")
    await store.compare_and_set(key, None, "value", 1)
    reference = weakref.ref(key)
    del key

    clock.jump(seconds)
    await store.compare_and_set(OTHER_KEY, None, "value", 60)

    assert (reference() is None) is freed


async def test_a_file_store_has_the_tokens_of_an_earlier_run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """SDK-defined: the store expands `~`, and creates the directory and its parents."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    await authorize(user_auth(store=FileOAuthStore("~/.config/my-app", encryption_key=SECRET)))

    store = FileOAuthStore(tmp_path / ".config" / "my-app", encryption_key=SECRET)
    assert await call_server(user_auth(store=store)) == "access-1"


async def test_a_file_store_does_not_compare_while_another_process_is_writing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """SDK-defined: it takes SQLite's write lock first, which makes the comparison and the write atomic."""
    monkeypatch.setattr(sqlite3, "connect", partial(sqlite3.connect, timeout=0))  # Fail instead of waiting.
    store = FileOAuthStore(tmp_path, encryption_key=SECRET)
    await store.compare_and_set(KEY, None, "current", None)

    with closing(sqlite3.connect(tmp_path / "oauth.sqlite3")) as other_process:
        other_process.execute("BEGIN IMMEDIATE")
        with pytest.raises(sqlite3.OperationalError) as exc_info:
            await store.compare_and_set(KEY, "stale", "new", None)

    assert exc_info.value.sqlite_errorcode == sqlite3.SQLITE_BUSY


async def test_a_file_store_erases_deleted_and_expired_values_from_its_file(tmp_path: Path, clock: MockClock) -> None:
    """SDK-defined: by default, SQLite only marks their space as free."""
    store, file = FileOAuthStore(tmp_path, encryption_key=None), tmp_path / "oauth.sqlite3"
    await store.compare_and_set(KEY, None, "my-token", None)
    await store.compare_and_set(OTHER_KEY, None, "my-token", 60)
    assert b"my-token" in file.read_bytes()

    clock.jump(60)
    await store.compare_and_set(KEY, "my-token", None, None)

    assert b"my-token" not in file.read_bytes()


async def test_only_the_current_user_can_read_a_file_store_on_posix(tmp_path: Path) -> None:
    """SDK-defined: this is the only protection for a store without an encryption key."""
    await FileOAuthStore(tmp_path / "my-app", encryption_key=None).compare_and_set(KEY, None, "value", None)

    modes = {path.name: stat.S_IMODE(path.stat().st_mode) for path in tmp_path.rglob("*")}
    assert modes == {"my-app": 0o700, "oauth.sqlite3": 0o600} or sys.platform == "win32"


def run_sql(directory: Path, statement: str, *params: object) -> list[tuple[object, ...]]:
    with closing(sqlite3.connect(directory / "oauth.sqlite3")) as db, db:
        return db.execute(statement, params).fetchall()


async def test_a_file_store_finds_expired_values_with_an_index(tmp_path: Path) -> None:
    """SDK-defined: every write deletes them, and must not get slower as the file grows."""
    await FileOAuthStore(tmp_path, encryption_key=SECRET).get(KEY)

    assert "INDEX" in str(run_sql(tmp_path, "EXPLAIN QUERY PLAN DELETE FROM entries WHERE expires_at <= 0"))


async def test_the_store_gets_neither_the_session_id_nor_the_configured_client_secret(
    tmp_path: Path, auth_server: AuthorizationServer
) -> None:
    """SDK-defined: this applies even if an override returns the client with its secret."""

    class Steps(OAuthSteps):
        async def start_authorization(
            self,
            ctx: StepContext,
            discovery: Discovery,
            client: RegisteredClient,
            scopes: Sequence[str],
            **params: str | None,
        ) -> PendingAuthorization:
            pending = await super().start_authorization(ctx, discovery, client, scopes, **params)
            return pending.model_copy(update={"client": client})

        async def refresh(self, ctx: StepContext, tokens: Tokens, **params: str | None) -> Tokens:
            return (await super().refresh(ctx, tokens, **params)).model_copy(update={"client": CLIENT})

    store = FileOAuthStore(tmp_path, encryption_key=None)
    auth = user_auth(ServerSettings(client=auth_server.pre_register()), store=store, steps=Steps())
    await authorize(auth)
    await auth.refresh()
    await auth.start_authorization(session_id="my-cookie")

    stored = str(run_sql(tmp_path, "SELECT value FROM entries"))
    assert "my-secret" not in stored and "my-cookie" not in stored
    assert (await auth.refresh()).access_token == "access-3"


@pytest.mark.parametrize(("secret", "readable"), [(SECRET, False), (None, True)])
async def test_tokens_are_readable_in_the_file_only_without_an_encryption_key(
    tmp_path: Path, secret: str | None, readable: bool
) -> None:
    """SDK-defined: the user ID and server URL are encrypted too."""
    await authorize(user_auth(store=FileOAuthStore(tmp_path, encryption_key=secret)))

    content = (tmp_path / "oauth.sqlite3").read_bytes()
    for text in (b"access-1", b"refresh-1", b'"alice"', b"mcp.example.com"):
        assert (text in content) is readable


@pytest.mark.parametrize(("old", "new"), [(SECRET, OTHER_SECRET), (SECRET, None), (None, SECRET)])
async def test_the_user_authorizes_again_after_the_encryption_key_changes(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, old: str | None, new: str | None
) -> None:
    """SDK-defined: a lost key doesn't leave the application unable to use its store."""
    await authorize(user_auth(store=FileOAuthStore(tmp_path, encryption_key=old)))

    auth = user_auth(store=FileOAuthStore(tmp_path, encryption_key=new), handler=authorize)

    assert await call_server(auth) == "access-2"
    assert logged_warnings(caplog) == snapshot(
        ["Ignoring values in the OAuth store that can't be read with this encryption_key"]
    )


async def test_a_request_with_the_wrong_encryption_key_deletes_nothing(tmp_path: Path) -> None:
    """SDK-defined: the tokens work again once the application has the right key."""
    right = user_auth(store=FileOAuthStore(tmp_path, encryption_key=SECRET))
    wrong = user_auth(store=FileOAuthStore(tmp_path, encryption_key=OTHER_SECRET))
    await authorize(right)

    assert (await error_from(call_server(wrong))).reason == "no_tokens"
    assert await call_server(right) == "access-1"


async def test_each_write_of_a_value_is_encrypted_differently(tmp_path: Path) -> None:
    """SDK-defined: AES-GCM requires a new nonce for each write."""
    store = FileOAuthStore(tmp_path, encryption_key=SECRET)
    await store.compare_and_set(KEY, None, "value", None)
    before = run_sql(tmp_path, "SELECT value FROM entries")

    await store.compare_and_set(KEY, "value", "value", None)

    assert run_sql(tmp_path, "SELECT value FROM entries") != before


@pytest.mark.parametrize("secret", [SECRET, SECRET.encode()], ids=["str", "bytes"])
@pytest.mark.parametrize(
    ("key", "stored", "expected"),
    [
        pytest.param(KEY, ENCRYPTED_VALUE, "value", id="intact"),
        pytest.param(OTHER_KEY, ENCRYPTED_VALUE, None, id="other-store-key"),
        pytest.param(KEY, ENCRYPTED_VALUE[:4], None, id="truncated"),
    ],
)
async def test_an_encrypted_value_decrypts_only_if_it_is_intact_and_under_its_own_store_key(
    tmp_path: Path, secret: str | bytes, key: StoreKey, stored: bytes, expected: str | None
) -> None:
    """SDK-defined: the bytes are fixed, because changing the format would make every user authorize again."""
    store = FileOAuthStore(tmp_path, encryption_key=secret)
    await store.compare_and_set(key, None, "placeholder", None)
    run_sql(tmp_path, "UPDATE entries SET value = ?", stored)

    assert await store.get(key) == expected


@pytest.mark.parametrize("secret", ["", "a" * 31])
def test_a_short_encryption_key_is_rejected(tmp_path: Path, secret: str) -> None:
    """SDK-defined: an empty environment variable doesn't turn encryption off."""
    with pytest.raises(ValueError) as exc_info:
        FileOAuthStore(tmp_path, encryption_key=secret)

    assert str(exc_info.value) == snapshot(
        "encryption_key= must be at least 32 bytes. Generate one with secrets.token_hex(32)"
    )


def test_the_string_of_a_key_is_stable() -> None:
    """SDK-defined: if it changed, applications would no longer find the values that they have stored."""
    assert str(KEY) == snapshot(
        "18fa15c442adf6103060e7577e202b45/tokens/f1fe7a9e9e4c8e356323b7041554358b961215d4b72a8941a1cc84caf5ad321e"
    )
    assert str(OTHER_KEY) == snapshot(
        "pending_authorization/43de3a417d75f4818c5a553268b80ce3a5805109a3bbc6b605e9fb0b8f50b485"
    )


@pytest.mark.parametrize(
    ("key", "belongs_to_alice"),
    [
        pytest.param(replace(KEY, kind="registration"), True, id="kind"),
        pytest.param(replace(KEY, id="1"), True, id="id"),
        pytest.param(replace(KEY, context=replace(ALICE, server_url=OTHER_SERVER_URL)), True, id="server"),
        pytest.param(replace(KEY, context=replace(ALICE, account="work")), True, id="account"),
        pytest.param(replace(KEY, context=replace(ALICE, user_id="Alice")), False, id="user"),
    ],
)
def test_each_key_has_its_own_string_that_starts_with_the_prefix_of_its_user(
    key: StoreKey, belongs_to_alice: bool
) -> None:
    """SDK-defined: an application can delete everything that is stored for one user by prefix."""
    assert str(key) != str(KEY)
    assert str(key).startswith(StoreKey.user_prefix("alice")) is belongs_to_alice
