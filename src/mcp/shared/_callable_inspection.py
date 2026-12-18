"""Callable inspection utilities.

Adapted from Starlette's `is_async_callable` implementation.
https://github.com/encode/starlette/blob/main/starlette/_utils.py
"""

from __future__ import annotations

import functools
import inspect
from collections.abc import Awaitable, Callable
from typing import Any, TypeGuard, TypeVar, overload

T = TypeVar("T")

AwaitableCallable = Callable[..., Awaitable[T]]


@overload
def is_async_callable(obj: AwaitableCallable[T]) -> TypeGuard[AwaitableCallable[T]]: ...


@overload
def is_async_callable(obj: Any) -> TypeGuard[AwaitableCallable[Any]]: ...


def is_async_callable(obj: Any) -> Any:
    while isinstance(obj, functools.partial):  # pragma: lax no cover
        obj = obj.func

    return inspect.iscoroutinefunction(obj) or (
        callable(obj) and inspect.iscoroutinefunction(getattr(obj, "__call__", None))
    )


def accepted_keywords(obj: Any) -> set[str] | None:
    """The keywords `obj` itself can be called with, or `None` if it takes `**kwargs` or is not Python code."""
    while isinstance(obj, functools.partial):
        obj = obj.func

    # Not `inspect.signature`: that reports what `__wrapped__` or `__signature__` claims, not what a call accepts.
    code = getattr(obj if inspect.isroutine(obj) else type(obj).__call__, "__code__", None)
    if not inspect.iscode(code) or code.co_flags & inspect.CO_VARKEYWORDS:
        return None
    return set(code.co_varnames[code.co_posonlyargcount : code.co_argcount + code.co_kwonlyargcount])
