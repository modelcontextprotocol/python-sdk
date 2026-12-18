"""Typed, atomic access to one key of an `OAuthStore`.

Each value contains its own lock. Taking the lock is a write, so the SDK knows that the store accepts writes before it
sends a single-use token. One more write then saves the result and releases the lock.
"""

import secrets
import time
from collections.abc import Callable, Generator
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from typing import Generic, TypeVar

import anyio
from pydantic import ValidationError

from mcp.client.oauth._concurrency import Retry
from mcp.client.oauth._errors import OAuthError, OAuthUnavailableError, wrap_errors
from mcp.client.oauth._models import AuthContext, Model
from mcp.client.oauth._stores import OAuthStore, StoreKey
from mcp.client.oauth._telemetry import log_fields, logger

SAVE_TIMEOUT_SECONDS = 30
_STORE_TIMEOUT_SECONDS = 10
_MAX_VALUE_BYTES = 64_000
_FORMAT_VERSION = 1


class StoredLock(Model):
    id: str
    expires_at: float


class _Versioned(Model):
    version: int = _FORMAT_VERSION


class StoredValue(_Versioned):
    context: AuthContext
    lock: StoredLock | None = None

    @property
    def locked(self) -> bool:
        return self.lock is not None and time.time() < self.lock.expires_at


_ValueT = TypeVar("_ValueT", bound=StoredValue)


@dataclass(frozen=True)
class Record(Generic[_ValueT]):
    store: OAuthStore
    key: StoreKey
    model: type[_ValueT]
    ttl: int | None = None

    async def get(self) -> _ValueT | None:
        with _store_access():
            return self._parse(await self.store.get(self.key))

    async def update(self, change: Callable[[_ValueT | None], _ValueT | None]) -> _ValueT | None:
        """Atomically replace the value with `change(value)`, and return the result. `None` means no value."""
        retry = Retry()
        with _store_access():
            while True:
                old_json = await self.store.get(self.key)
                new = change(self._parse(old_json))
                new_json = None if new is None else serialize(new)
                if new_json == old_json or await self.store.compare_and_set(self.key, old_json, new_json, self.ttl):
                    return new
                await retry.wait()

    async def update_with_retries(
        self, change: Callable[[_ValueT | None], _ValueT | None], timeout: float = SAVE_TIMEOUT_SECONDS
    ) -> _ValueT | None:
        """Retry `update` during a store outage. `change` must be idempotent, as a write can apply and still raise."""
        retry = Retry(timeout)
        while True:
            try:
                return await self.update(change)
            except OAuthUnavailableError:
                if not await retry.wait():
                    self._warn("Could not write %s to the OAuth store")
                    raise

    async def delete(self) -> _ValueT | None:
        """Delete the value and return it."""
        deleted: _ValueT | None = None

        def remove(value: _ValueT | None) -> None:
            nonlocal deleted
            deleted = value or deleted  # An earlier attempt may have deleted the value and then raised.

        await self.update_with_retries(remove)
        return deleted

    async def try_lock(
        self, expected: _ValueT, work_seconds: float, *, default: _ValueT | None = None
    ) -> StoredLock | None:
        """Lock the value if it is unlocked and still equals `expected`. A missing value counts as `default`."""
        lock = StoredLock(id=secrets.token_hex(16), expires_at=time.time() + _lock_seconds(work_seconds))

        def acquire(value: _ValueT | None) -> _ValueT | None:
            available = (value or default) == expected and not expected.locked
            return expected.model_copy(update={"lock": lock}) if available else value

        try:
            value = await self.update(acquire)
        except OAuthUnavailableError:
            with suppress(OAuthUnavailableError):  # The write may have applied. If this fails too, the lock expires.
                await self.update(lambda value: _without_lock(value, lock) if value else None)
            raise
        return lock if value and value.lock == lock else None

    async def unlock(self, lock: StoredLock, change: Callable[[_ValueT], _ValueT]) -> _ValueT | None:
        """Apply `change` and release `lock` in one write, unless the value has been deleted."""

        def release(value: _ValueT | None) -> _ValueT | None:
            return _without_lock(change(value), lock) if value else None

        timeout = max(lock.expires_at - time.time(), SAVE_TIMEOUT_SECONDS)
        return await self.update_with_retries(release, timeout)

    def _parse(self, json: str | None) -> _ValueT | None:
        if json is None:
            return None
        try:
            if _Versioned.model_validate_json(json).version != _FORMAT_VERSION:
                raise OAuthError("A newer SDK wrote this value in the OAuth store", reason="unsupported_version")
            value = self.model.model_validate_json(json)
        except ValidationError:
            self._warn("Ignoring an invalid value for %s in the OAuth store")
            return None
        if self.key.context and self.key.context != value.context:
            raise OAuthError("The OAuth store returned the value of a different key", reason="store_key_collision")
        return value

    def _warn(self, message: str) -> None:
        logger.warning(message, str(self.key), extra=log_fields(self.key.context) if self.key.context else None)


class LockWaiter:
    """Sleeps between attempts to take a lock. It gives up only after an abandoned lock would have expired."""

    def __init__(self, work_seconds: float) -> None:
        self._retry = Retry(2 * _lock_seconds(work_seconds))

    async def wait(self) -> None:
        if not await self._retry.wait():
            raise OAuthUnavailableError("Timed out waiting for another process's token request", reason="lock_timeout")


def serialize(value: Model, max_bytes: int = _MAX_VALUE_BYTES) -> str:
    try:
        json = value.model_dump_json(warnings=False)
        value.model_validate_json(json)  # `model_copy` doesn't validate.
    except ValueError:
        raise OAuthError("Refusing to store a value that can't be read back", reason="invalid_value") from None
    if len(json.encode()) > max_bytes:
        raise OAuthError(f"Refusing to store a value larger than {max_bytes} bytes", reason="too_large")
    return json


def _lock_seconds(work_seconds: float) -> float:
    return _STORE_TIMEOUT_SECONDS + work_seconds + SAVE_TIMEOUT_SECONDS


def _without_lock(value: _ValueT, lock: StoredLock) -> _ValueT:
    return value.model_copy(update={"lock": None}) if value.lock == lock else value


@contextmanager
def _store_access() -> Generator[None]:
    with (
        wrap_errors("The OAuth store", OAuthUnavailableError, "store_failed"),
        anyio.fail_after(_STORE_TIMEOUT_SECONDS),
    ):
        yield
