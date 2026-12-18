"""Where `OAuthApp` keeps tokens and pending authorizations."""

import math
import sqlite3
import threading
import time
from collections.abc import Generator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import anyio.to_thread

from mcp.client.oauth._encryption import EncryptedCodec, PlaintextCodec
from mcp.client.oauth._models import AuthContext
from mcp.client.oauth._telemetry import logger
from mcp.client.oauth._utils import digest

# Creating a file closes a descriptor for it. On POSIX systems, that releases the SQLite locks of other threads.
_CREATE_FILE_LOCK = threading.Lock()

_CLEANUP_INTERVAL_SECONDS = 60


@dataclass(frozen=True, kw_only=True)
class StoreKey:
    """Identifies a value in an `OAuthStore`. `str(key)` is unique, lowercase ASCII and under 128 characters."""

    kind: str
    """`"tokens"`, `"grant_tokens"`, `"registration"` or `"pending_authorization"`. Later releases may add kinds.

    A `"tokens"` value is a `StoredTokens`, has no `ttl`, and is identified by `context` alone, so you can keep it
    in your own table. Store every other kind under `str(key)`.
    """
    context: AuthContext | None = None
    """Set for every kind except `"pending_authorization"`."""
    id: str = ""

    @staticmethod
    def user_prefix(user_id: str) -> str:
        """Return the prefix of `str(key)` for every key whose `context` has this `user_id`."""
        return f"{digest(user_id)[:32]}/"

    def __str__(self) -> str:
        if self.context is None:
            return f"{self.kind}/{digest(self.id)}"
        name = digest(self.id, self.context.user_id, self.context.server_url, self.context.account)
        return f"{self.user_prefix(self.context.user_id)}{self.kind}/{name}"


class OAuthStore(Protocol):
    """Stores the tokens and pending authorizations of one `OAuthApp`. All of your processes must share its data.

    Values are strings of at most 64 KB, and contain secrets. If the store loses a write that it acknowledged, for
    example in a failover, a user may have to authorize again.
    """

    async def get(self, key: StoreKey, /) -> str | None:
        """Return the latest value, or `None` if it is absent or expired. Don't read from a cache or a replica."""
        ...

    async def compare_and_set(self, key: StoreKey, expected: str | None, value: str | None, ttl: int | None, /) -> bool:
        """Atomically store `value` if `get` would return `expected`, and return whether it was stored.

        A `value` of `None` deletes the key. Otherwise the value expires after `ttl` seconds, if that is set.
        `expected` and `value` are never both `None`.
        """
        ...


class InMemoryOAuthStore:
    """An `OAuthStore` that keeps values until the process exits."""

    def __init__(self) -> None:
        self._values: dict[StoreKey, tuple[str, float]] = {}
        self._lock = threading.Lock()
        self._next_cleanup_at = 0.0

    async def get(self, key: StoreKey) -> str | None:
        """See `OAuthStore.get`."""
        return self._get(key)

    async def compare_and_set(self, key: StoreKey, expected: str | None, value: str | None, ttl: int | None) -> bool:
        """See `OAuthStore.compare_and_set`."""
        with self._lock:
            if self._get(key) != expected:
                return False
            if time.time() >= self._next_cleanup_at:
                self._remove_expired()
            if value is None:
                self._values.pop(key, None)
            else:
                self._values[key] = (value, _expires_at(ttl))
            return True

    def _get(self, key: StoreKey) -> str | None:
        value, expires_at = self._values.get(key, (None, 0))
        return value if time.time() < expires_at else None

    def _remove_expired(self) -> None:
        self._values = {key: entry for key, entry in self._values.items() if self._get(key) is not None}
        self._next_cleanup_at = time.time() + _CLEANUP_INTERVAL_SECONDS


class FileOAuthStore:
    """An `OAuthStore` that keeps values in an SQLite file. Processes can share it.

    On POSIX systems, only the current user can read the file. On Windows, it has the directory's permissions.

    Args:
        directory: A directory that other users can't write to. The store creates it if it is missing.
        encryption_key: A random secret of at least 32 bytes, such as `secrets.token_hex(32)`, or `None` to store
            values unencrypted. Use the same key on every run. The store ignores values that were written with a
            different key, so their users have to authorize again.
    """

    def __init__(self, directory: str | Path, *, encryption_key: str | bytes | None) -> None:
        self._path = Path(directory).expanduser() / "oauth.sqlite3"
        self._codec = PlaintextCodec() if encryption_key is None else EncryptedCodec(encryption_key)
        self._warned = False

    async def get(self, key: StoreKey) -> str | None:
        """See `OAuthStore.get`."""
        return await anyio.to_thread.run_sync(self._get, str(key))

    async def compare_and_set(self, key: StoreKey, expected: str | None, value: str | None, ttl: int | None) -> bool:
        """See `OAuthStore.compare_and_set`."""
        return await anyio.to_thread.run_sync(self._compare_and_set, str(key), expected, value, ttl)

    def _get(self, key: str) -> str | None:
        with self._connect() as db:
            return self._select(db, key)

    def _compare_and_set(self, key: str, expected: str | None, value: str | None, ttl: int | None) -> bool:
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if self._select(db, key) != expected:
                return False
            db.execute("DELETE FROM entries WHERE key = ? OR expires_at <= ?", (key, time.time()))
            if value is not None:
                stored = self._codec.encode(key, value)
                db.execute("INSERT INTO entries VALUES (?, ?, ?)", (key, stored, _expires_at(ttl)))
            return True

    def _select(self, db: sqlite3.Connection, key: str) -> str | None:
        row = db.execute("SELECT value FROM entries WHERE key = ? AND expires_at > ?", (key, time.time())).fetchone()
        if row is None:
            return None
        value = self._codec.decode(key, row[0])
        if value is None and not self._warned:
            self._warned = True
            logger.warning("Ignoring values in the OAuth store that can't be read with this encryption_key")
        return value

    @contextmanager
    def _connect(self) -> Generator[sqlite3.Connection]:
        with _CREATE_FILE_LOCK:
            if not self._path.exists():
                self._path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                self._path.touch(mode=0o600)
        with closing(sqlite3.connect(self._path)) as db, db:
            db.execute("PRAGMA secure_delete = ON")
            db.execute("CREATE TABLE IF NOT EXISTS entries (key TEXT PRIMARY KEY, value BLOB, expires_at REAL)")
            db.execute("CREATE INDEX IF NOT EXISTS entries_by_expiry ON entries (expires_at)")
            yield db


def _expires_at(ttl: int | None) -> float:
    return math.inf if ttl is None else time.time() + ttl
