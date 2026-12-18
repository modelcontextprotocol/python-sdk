"""Exceptions that fail one request without closing its transport."""

from typing import cast


class PerRequestError(Exception):
    """A transport that catches this while sending a request passes it unchanged to the caller, and stays open."""


# This is a class because `contextmanager` sets `__traceback__`, which fails if the exception is a frozen dataclass.
class ungroup_per_request_error:
    """Unwrap an `ExceptionGroup` that holds only one `PerRequestError`, so that a plain `except` catches it."""

    def __enter__(self) -> None:
        pass

    def __exit__(self, exc_type: object, exc: BaseException | None, traceback: object) -> None:
        error = _unwrap(exc)
        if isinstance(error, PerRequestError) and error is not exc:
            try:
                raise error
            finally:
                # The group's `__context__` chain can include `error`, and `ExitStack` hangs if the chain has a cycle.
                error.__context__ = None


def _unwrap(error: BaseException | None) -> BaseException | None:
    if not isinstance(error, ExceptionGroup):
        return error
    group = cast(ExceptionGroup[Exception], error)
    return _unwrap(group.exceptions[0]) if len(group.exceptions) == 1 else group
