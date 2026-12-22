from contextvars import ContextVar

import anyio
import httpx2

from mcp import Client
from mcp.client.streamable_http import streamable_http_client

correlation_id: ContextVar[str | None] = ContextVar("correlation_id", default=None)


async def add_correlation_id(request: httpx2.Request) -> None:
    if value := correlation_id.get():
        request.headers["X-Correlation-ID"] = value


async def handle_order(client: Client, order_id: str, title: str) -> None:
    correlation_id.set(order_id)
    await client.call_tool("search_books", {"query": title})


async def main() -> None:
    async with httpx2.AsyncClient(
        event_hooks={"request": [add_correlation_id]},
        timeout=httpx2.Timeout(30.0, read=300.0),
    ) as http_client:
        transport = streamable_http_client("http://localhost:8000/mcp", http_client=http_client)
        async with Client(transport) as client, anyio.create_task_group() as tg:
            tg.start_soon(handle_order, client, "order-1", "dune")
            tg.start_soon(handle_order, client, "order-2", "emma")
