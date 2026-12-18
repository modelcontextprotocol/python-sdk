"""Middleware for the messages a server sends."""

from contextlib import nullcontext
from dataclasses import replace
from typing import Any

import anyio

from mcp.server.context import CallNext, HandlerResult, ServerRequestContext
from mcp.shared._middleware import MCPMessage, SendMiddleware, SendNext


class OutgoingMiddleware:
    """Run `async fn(message, call_next)` around each message the server sends while handling a request.

    Add it to the same list as other server middleware. `fn` receives everything that the handler
    and later middleware send through `ctx.session`: progress, log messages, `subscriptions/listen`
    events, custom notifications and, before 2026-07-28, requests to the client. To drop a
    notification, return without calling `call_next`. `notifications/subscriptions/acknowledged` and
    `notifications/cancelled` are never dropped, because they start and end a subscription.

    Provisional: may change in a 2.x minor release.

    Example:
        ```python
        async def check_access(message: MCPMessage, call_next: SendNext):
            if message.method == "notifications/resources/updated" and not can_read(message.params["uri"]):
                return None
            return await call_next(message)

        mcp = MCPServer("Bookshop", middleware=[OutgoingMiddleware(check_access)])
        ```
    """

    def __init__(self, fn: SendMiddleware[ServerRequestContext[Any, Any]]) -> None:
        self._fn = fn

    async def __call__(self, ctx: ServerRequestContext[Any, Any], call_next: CallNext) -> HandlerResult:
        # Without the lock, an `fn` that awaits would reorder notifications sent from concurrent tasks.
        lock = anyio.Lock()

        async def in_order(message: MCPMessage, send: SendNext) -> HandlerResult:
            async with lock if message.is_notification else nullcontext():
                return await self._fn(message, send)

        session = ctx.session._with_layer((in_order, ctx))  # pyright: ignore[reportPrivateUsage]
        return await call_next(replace(ctx, session=session))
