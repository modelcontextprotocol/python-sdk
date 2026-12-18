"""Run one test over each way that a `Client` can reach a server.

The three 2026-07-28 connections dispatch messages through different code.
"""

from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from typing import Any

import anyio
import pytest

from mcp import Client
from mcp.client._memory import InMemoryTransport
from mcp.client.streamable_http import streamable_http_client
from mcp.server import MCPServer, Server
from tests.interaction._connect import BASE_URL, mounted_app

modern_connections = pytest.mark.parametrize("over", ["in-process", "stream", "http"])
all_connections = pytest.mark.parametrize("over", ["in-process", "stream", "http", "legacy-stream", "legacy-http"])


@asynccontextmanager
async def connect(server: Server | MCPServer, over: str = "in-process", **options: Any) -> AsyncIterator[Client]:
    """Yield `Client(server, **options)` on the connection named by `over`. The block fails after 5 seconds."""
    async with AsyncExitStack() as stack:
        stack.enter_context(anyio.fail_after(5))
        target = server
        if over.endswith("stream"):
            target = InMemoryTransport(server)
        elif over.endswith("http"):
            http, _ = await stack.enter_async_context(mounted_app(server))
            target = streamable_http_client(f"{BASE_URL}/mcp", http_client=http)
        mode = "legacy" if over.startswith("legacy") else "auto"
        yield await stack.enter_async_context(Client(target, mode=mode, **options))
