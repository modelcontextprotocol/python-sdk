"""What the streamable-HTTP client does when its standalone GET is refused.

These tests run on trio's autojumping virtual clock, so the reconnection delay costs no real time.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import anyio
import httpx2
import pytest
from mcp_types import ToolListChangedNotification
from starlette.responses import Response
from starlette.types import Receive, Scope, Send
from trio.testing import MockClock

from mcp.client import IncomingMessage
from mcp.server.mcpserver import Context, MCPServer
from tests.interaction._connect import NO_DNS_REBINDING_PROTECTION, client_via_http
from tests.interaction._requirements import requirement
from tests.interaction.transports._bridge import StreamingASGITransport

pytestmark = [
    pytest.mark.anyio,
    pytest.mark.parametrize(
        "anyio_backend",
        [pytest.param(("trio", {"clock": MockClock(autojump_threshold=0)}), id="trio-mockclock")],
    ),
]


@pytest.fixture(autouse=True)
def _module_runner_lease() -> None:
    """Opt out of the shared per-module event loop: this module parametrizes `anyio_backend`."""


@asynccontextmanager
async def _refusing_first_get(server: MCPServer, status: int) -> AsyncIterator[tuple[httpx2.AsyncClient, list[Scope]]]:
    """Serve `server` but answer the first GET with `status`; yield an HTTP client and the GETs received."""
    # JSON responses, because trio warns about the generators left over from a partly read SSE response.
    app = server.streamable_http_app(json_response=True, transport_security=NO_DNS_REBINDING_PROTECTION)
    gets: list[Scope] = []

    async def gateway(scope: Scope, receive: Receive, send: Send) -> None:
        if scope["method"] == "GET":
            gets.append(scope)
            if len(gets) == 1:
                await Response(status_code=status)(scope, receive, send)
                return
        await app(scope, receive, send)

    async with server.session_manager.run(), httpx2.AsyncClient(transport=StreamingASGITransport(gateway)) as http:
        yield http, gets


@requirement("client-transport:http:sse-405-not-retried")
async def test_a_get_answered_with_405_is_not_sent_again() -> None:
    """The spec defines 405 as "no stream is offered here". SDK-defined: the client does not ask again."""
    async with _refusing_first_get(MCPServer("no-stream"), 405) as (http, gets), client_via_http(http):
        await anyio.sleep(60)  # virtual time, well past the reconnection delay

    assert len(gets) == 1


@requirement("client-transport:http:sse-401-403-retried")
@pytest.mark.parametrize("status", [401, 403])
async def test_notifications_still_arrive_after_the_first_get_is_denied(status: int) -> None:
    """SDK-defined: a 401 or 403 can clear by itself, as when a token is being rotated, so the GET is retried."""
    server = MCPServer("announcer")

    @server.tool()
    async def announce(ctx: Context) -> None:
        # Not related to a request, so only the GET stream can carry it.
        await ctx.session.send_tool_list_changed()

    received: list[IncomingMessage] = []
    notified = anyio.Event()

    async def collect(message: IncomingMessage) -> None:
        received.append(message)
        notified.set()

    async with (
        _refusing_first_get(server, status) as (http, _),
        client_via_http(http, message_handler=collect) as client,
    ):
        await anyio.sleep(60)  # virtual time, well past the reconnection delay
        with anyio.fail_after(5):
            await client.call_tool("announce")
            await notified.wait()

    assert received == [ToolListChangedNotification()]
