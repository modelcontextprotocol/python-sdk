"""Passing messages through middleware, on clients and servers."""

import logging
from collections.abc import Awaitable, Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any, Generic, Protocol, Self, cast, runtime_checkable

from mcp_types import ErrorData, JSONRPCNotification, ProgressToken
from pydantic import BaseModel
from pydantic_core import to_jsonable_python
from typing_extensions import TypeVar

from mcp.shared.dispatcher import DispatchContext
from mcp.shared.exceptions import MCPError

logger = logging.getLogger(__name__)

_ContextT_co = TypeVar("_ContextT_co", default=Any, covariant=True)

_NEVER_DROPPED = frozenset({"notifications/subscriptions/acknowledged", "notifications/cancelled"})
"""These start and end a subscription, so the client would wait forever without them."""


@dataclass(frozen=True, kw_only=True)
class MCPMessage(Generic[_ContextT_co]):
    """A request or notification passing through middleware.

    To change a message, pass on a copy made with `with_meta` or
    `dataclasses.replace(message, params=...)`. Don't modify `params` in place.

    Provisional: may change in a 2.x minor release.
    """

    method: str
    """The method name. Middleware cannot change it."""

    params: Mapping[str, Any]
    """The params as JSON values under their wire names. Empty if the message has no params."""

    is_notification: bool
    """`True` for a notification and `False` for a request."""

    context: _ContextT_co
    """On a client, the `ClientSession`. On a server, the `ServerRequestContext` of the request being handled."""

    @property
    def meta(self) -> Mapping[str, Any]:
        """The `_meta` entries in `params`."""
        return meta_of(self.params)

    def with_meta(self, entries: Mapping[str, Any]) -> Self:
        """Return a copy with `entries` set in `_meta`. A value of `None` removes the entry."""
        return replace(self, params={**self.params, "_meta": merge_entries(self.meta, entries)})


SendNext = Callable[[MCPMessage], Awaitable[dict[str, Any]]]
"""Runs the remaining middleware and sends the message.

Returns the result as it is on the wire, or `{}` for a notification. An error response raises `MCPError`.
"""

SendMiddleware = Callable[[MCPMessage[_ContextT_co], SendNext], Awaitable[BaseModel | dict[str, Any] | None]]

Layer = tuple[SendMiddleware[Any], Any]
"""A middleware, and the value it receives as `MCPMessage.context`."""

NotifyFilter = Callable[[JSONRPCNotification], JSONRPCNotification | None]


@runtime_checkable
class SupportsNotifyFilter(Protocol):
    """A dispatcher that lets its owner change or drop each incoming notification before anything acts on it."""

    notify_filter: NotifyFilter


async def send_through(
    layers: Sequence[Layer],
    method: str,
    params: Mapping[str, Any] | None,
    write: Callable[[Mapping[str, Any] | None], Awaitable[dict[str, Any] | None]],
    *,
    is_notification: bool = False,
) -> dict[str, Any]:
    """Pass an outgoing message through `layers` in order, then call `write` with the final params."""
    if not layers:
        return await write(params) or {}
    (middleware, context), *remaining = layers
    forwarded = False

    async def call_next(message: MCPMessage) -> dict[str, Any]:
        nonlocal forwarded
        forwarded = True
        check_method_unchanged(method, message.method)
        next_params = None if params is None and not message.params else dump_payload(dict(message.params))
        return await send_through(remaining, method, next_params, write, is_notification=is_notification)

    message = MCPMessage(method=method, params=params or {}, is_notification=is_notification, context=context)
    result = await middleware(message, call_next)
    if result is None and not is_notification:
        raise TypeError(f"Middleware returned None for the request {method!r}; return the result of call_next")
    if method in _NEVER_DROPPED and not forwarded:
        await call_next(message)
    return dump_payload(result)


def run_filters(
    filters: Sequence[Callable[[MCPMessage], MCPMessage | None]], context: Any, notification: JSONRPCNotification
) -> JSONRPCNotification | None:
    """Pass an incoming notification through `filters`, last one first. Return `None` if it is dropped."""
    method = notification.method
    for fn in reversed(filters):
        received = MCPMessage(method=method, params=notification.params or {}, is_notification=True, context=context)
        try:
            message = fn(received)
            if message is not None and message is not received:
                check_method_unchanged(method, message.method)
                notification = notification.model_copy(update={"params": dict(message.params)})
        except Exception:
            # This runs in the dispatcher's receive loop, where an exception would close the connection.
            logger.exception("notification filter for %r raised", method)
            message = None
        if message is None and method not in _NEVER_DROPPED:
            return None
    return notification


def check_method_unchanged(before: str, after: str) -> None:
    if after != before:
        raise RuntimeError(f"Middleware cannot change the method from {before!r} to {after!r}")


def dump_result(result: Any) -> dict[str, Any]:
    """Convert what a handler or middleware returned to a result dict."""
    if result is None:
        return {}
    if isinstance(result, ErrorData):
        raise MCPError.from_error_data(result)
    if isinstance(result, BaseModel):
        return result.model_dump(by_alias=True, mode="json", exclude_none=True)
    if isinstance(result, dict):
        # Copied because the handler or middleware may still hold the dict it returned.
        return dict(cast(dict[str, Any], result))
    raise TypeError(f"handler or middleware returned {type(result).__name__}; expected BaseModel, dict, or None")


def dump_payload(payload: BaseModel | dict[str, Any] | None) -> dict[str, Any]:
    """Convert params or a result to JSON values, omitting `None` only where it is the field's default.

    A value that is not JSON raises here, in the caller's task. In a transport it would close the connection.
    """
    if isinstance(payload, BaseModel) and not isinstance(payload, ErrorData):
        data = payload.model_dump(by_alias=True, mode="json")
        _remove_default_nulls(payload, data)
        return data
    return to_jsonable_python(dump_result(payload), by_alias=True, exclude_none=True)


def _remove_default_nulls(value: Any, data: Any) -> None:
    """From `data`, the dump of `value`, remove each null in a field whose default is `None`."""
    value = value.root if getattr(value, "__pydantic_root_model__", False) else value
    if isinstance(value, BaseModel) and isinstance(data, dict):
        dumped = cast(dict[str, Any], data)
        for name, field in type(value).model_fields.items():
            key = field.serialization_alias or name
            _remove_default_nulls(vars(value).get(name), dumped.get(key))
            if dumped.get(key) is None and field.default is None:
                dumped.pop(key, None)
    else:
        for item, dumped_item in zip(_items(value), _items(data)):
            _remove_default_nulls(item, dumped_item)


def _items(value: Any) -> Iterable[Any]:
    if isinstance(value, dict):
        return cast(dict[Any, Any], value).values()
    return cast(Sequence[Any], value) if isinstance(value, list | tuple) else ()


def meta_of(params: Mapping[str, Any] | None) -> Mapping[str, Any]:
    """Return the `_meta` of `params`, or an empty mapping if it is absent or not an object."""
    meta = (params or {}).get("_meta")
    return cast(Mapping[str, Any], meta) if isinstance(meta, Mapping) else {}


def changed_entries(old: Mapping[str, Any], new: Mapping[str, Any]) -> dict[str, Any]:
    """Return the entries that differ in `new`, with `None` for each one that was removed."""
    return {key: new.get(key) for key in {**old, **new} if old.get(key) != new.get(key)}


def merge_entries(old: Mapping[str, Any], entries: Mapping[str, Any]) -> dict[str, Any]:
    """Return a copy of `old` with `entries` set. A value of `None` in `entries` removes the entry."""
    return {key: value for key, value in {**old, **entries}.items() if value is not None or key not in entries}


def progress_token_of(dctx: DispatchContext[Any]) -> ProgressToken | None:
    """Return the token that `dctx.progress` would send. A third-party dispatcher may not expose one."""
    return getattr(dctx, "progress_token", None)


def progress_params(token: ProgressToken, progress: float, total: float | None, message: str | None) -> dict[str, Any]:
    """Return the params of a `notifications/progress`."""
    params = {"progressToken": token, "progress": progress, "total": total, "message": message}
    return {key: value for key, value in params.items() if value is not None}
