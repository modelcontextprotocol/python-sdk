"""Retries, cancellation and locks within one process."""

import math
import random
import threading
from collections.abc import AsyncGenerator, Awaitable, Callable, Hashable
from concurrent.futures import Future
from contextlib import asynccontextmanager
from typing import TypeVar
from weakref import WeakValueDictionary

import anyio
import anyio.lowlevel

from mcp.client.oauth._errors import OAuthError, copy_error

_T = TypeVar("_T")


class Retry:
    """Sleeps between the attempts of a retry loop, until `timeout` seconds have passed."""

    def __init__(self, timeout: float = math.inf) -> None:
        self._deadline = anyio.current_time() + timeout
        self._delay = 0.05

    async def wait(self) -> bool:
        """Sleep until the next attempt, or return `False` if there is no time left."""
        if anyio.current_time() >= self._deadline:
            return False
        await anyio.sleep(self._delay * random.uniform(0.5, 1))
        self._delay = min(self._delay * 1.5, 1)
        return True


async def run_to_completion(func: Callable[[], Awaitable[_T]]) -> _T:
    """Run `func`, and delay any cancellation until it has finished."""
    outcome: Future[_T] = Future()

    async def run() -> None:
        with anyio.CancelScope(shield=True):
            try:
                outcome.set_result(await func())
            except OAuthError as exc:
                outcome.set_exception(exc)

    await anyio.lowlevel.checkpoint_if_cancelled()
    async with anyio.create_task_group() as tg:  # A shield alone doesn't stop `asyncio.Task.cancel()`.
        tg.start_soon(run)
    await anyio.lowlevel.checkpoint_if_cancelled()
    return outcome.result(timeout=0)


class TaskLock:
    """A lock whose waiting tasks raise the holder's error, so that they don't each repeat the call that failed."""

    def __init__(self) -> None:
        self._lock = anyio.Lock()
        self._last_error: OAuthError | None = None

    @property
    def locked(self) -> bool:
        return self._lock.locked()

    @asynccontextmanager
    async def hold(self, *, share_errors: type[OAuthError]) -> AsyncGenerator[None]:
        error_before_waiting = self._last_error
        async with self._lock:
            if self._last_error and self._last_error is not error_before_waiting:
                raise copy_error(self._last_error)
            try:
                yield
            except share_errors as exc:
                self._last_error = exc
                raise


class TaskLocks:
    """One `TaskLock` for each key that is in use."""

    def __init__(self) -> None:
        self._locks: WeakValueDictionary[Hashable, TaskLock] = WeakValueDictionary()

    def get(self, *key: Hashable) -> TaskLock:
        # A lock can't wake a task on another thread's event loop.
        return self._locks.setdefault((threading.get_ident(), key), TaskLock())
