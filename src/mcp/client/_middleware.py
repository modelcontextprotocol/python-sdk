"""Middleware for a client."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from functools import partial
from typing import TYPE_CHECKING, Any, TypeAlias

from pydantic import BaseModel

from mcp.shared._callable_inspection import is_async_callable
from mcp.shared._middleware import Layer, MCPMessage, SendMiddleware, SendNext
from mcp.shared._otel import SendSpan

if TYPE_CHECKING:
    from mcp.client.session import ClientSession


@dataclass(frozen=True)
class NotificationFilter:
    """Change or drop each notification from the server before the client acts on it.

    Add it to `Client(middleware=[...])`.

    `fn` returns the message to deliver, or `None` to drop it. If `fn` raises, the exception is logged
    and the notification is dropped. `notifications/subscriptions/acknowledged` and
    `notifications/cancelled` are never dropped, because they start and end a subscription.

    `fn` is not async, so that notifications and results are still delivered in the order they arrive.

    Provisional: may change in a 2.x minor release.
    """

    fn: Callable[[MCPMessage[ClientSession]], MCPMessage[ClientSession] | None]

    def __post_init__(self) -> None:
        if is_async_callable(self.fn):
            raise TypeError("NotificationFilter takes a synchronous function")


ClientMiddleware: TypeAlias = SendMiddleware["ClientSession"] | NotificationFilter
"""An entry in `Client(middleware=[...])`: an `async (message, call_next)` function or a `NotificationFilter`.

A function wraps each request and notification that the client sends, and returns the result. The first
entry is the outermost: it sees outgoing messages first, and results and incoming notifications last.
"""


def with_trace_context(span: SendSpan, layers: Sequence[Layer]) -> list[Layer]:
    """Wrap `layers` so that they see the trace context of `span` in `_meta`, and can change it."""
    initial = span.trace_context()

    async def add(message: MCPMessage, call_next: SendNext) -> dict[str, Any]:
        return await call_next(message.with_meta(initial) if initial else message)

    return [(add, None), *((partial(_update_trace_context, span, fn), context) for fn, context in layers)]


async def _update_trace_context(
    span: SendSpan, middleware: SendMiddleware, message: MCPMessage, call_next: SendNext
) -> BaseModel | dict[str, Any] | None:
    """Run `middleware`, and put any baggage that it attaches in the `_meta` of the message that it passes on."""
    before = span.trace_context()

    async def update(message: MCPMessage) -> dict[str, Any]:
        after = span.trace_context()
        # An entry that middleware set or removed in `_meta` stays that way.
        entries = {key: after.get(key) for key in before | after if message.meta.get(key) == before.get(key)}
        return await call_next(message.with_meta(entries) if entries else message)

    return await middleware(message, update)
