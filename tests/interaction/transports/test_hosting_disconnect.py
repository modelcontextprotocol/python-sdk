"""What the HTTP server transports do when a client disconnects while sending a POST body."""

import json
import logging

import anyio
import httpx2
import pytest
from inline_snapshot import snapshot
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from mcp import Client
from mcp.client.sse import sse_client
from mcp.client.streamable_http import streamable_http_client
from mcp.server import MCPServer
from tests.interaction._connect import BASE_URL, build_sse_app
from tests.interaction._requirements import requirement
from tests.interaction.transports._bridge import StreamingASGITransport

pytestmark = pytest.mark.anyio


class _FlakyNetwork:
    """Delivers every POST twice: first cut off halfway through its body, then intact.

    A `Client` can neither abandon an upload nor see the answer to one, so this does both at the ASGI boundary.
    """

    def __init__(self, app: ASGIApp) -> None:
        self._app = app
        self.abandoned: list[tuple[str, int]] = []

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["method"] != "POST":
            return await self._app(scope, receive, send)

        intact = await receive()
        body: bytes = intact["body"]

        def receiving(*messages: Message) -> Receive:
            pending = list(messages)

            async def replay() -> Message:
                return pending.pop(0) if pending else await receive()

            return replay

        async def record_status(message: Message) -> None:
            if message["type"] == "http.response.start":
                self.abandoned.append((json.loads(body)["method"], message["status"]))

        half = {"type": "http.request", "body": body[: len(body) // 2], "more_body": True}
        await self._app(dict(scope), receiving(half, {"type": "http.disconnect"}), record_status)
        await self._app(scope, receiving(intact), send)


@requirement("hosting:http:disconnect-mid-body")
@pytest.mark.parametrize(
    ("mode", "stateless_http", "methods"),
    [
        pytest.param("legacy", False, ["initialize", "notifications/initialized", "tools/list"], id="stateful"),
        pytest.param("legacy", True, ["initialize", "notifications/initialized", "tools/list"], id="stateless"),
        pytest.param("2026-07-28", False, ["tools/list"], id="2026-07-28"),
    ],
)
async def test_abandoned_streamable_http_post_is_answered_400_and_logs_no_error(
    mode: str, stateless_http: bool, methods: list[str], caplog: pytest.LogCaptureFixture
) -> None:
    """An abandoned upload is not a server error, and sending the message again succeeds (SDK-defined)."""
    server = MCPServer("hosted")
    # With one slot, a session left behind by the abandoned `initialize` would lock the client out.
    network = _FlakyNetwork(server.streamable_http_app(stateless_http=stateless_http, max_sessions=1))

    with anyio.fail_after(5):
        async with (
            server.session_manager.run(),
            httpx2.AsyncClient(transport=StreamingASGITransport(network)) as http,
            Client(streamable_http_client(f"{BASE_URL}/mcp", http_client=http), mode=mode) as client,
        ):
            result = await client.list_tools()

    assert result.tools == []
    assert network.abandoned == [(method, 400) for method in methods]
    assert [r.getMessage() for r in caplog.records if r.name.startswith("mcp") and r.levelno >= logging.WARNING] == []


@requirement("hosting:http:disconnect-mid-body")
async def test_abandoned_sse_post_is_answered_400_and_logs_no_error(caplog: pytest.LogCaptureFixture) -> None:
    """An abandoned upload is not a server error, and the session it was sent to carries on (SDK-defined)."""
    app, _ = build_sse_app(MCPServer("hosted"))
    network = _FlakyNetwork(app)

    def httpx_client_factory(
        headers: dict[str, str] | None = None,
        timeout: httpx2.Timeout | None = None,
        auth: httpx2.Auth | None = None,
    ) -> httpx2.AsyncClient:
        return httpx2.AsyncClient(transport=StreamingASGITransport(network, cancel_on_close=False))

    transport = sse_client(f"{BASE_URL}/sse", httpx_client_factory=httpx_client_factory)
    with anyio.fail_after(5):
        async with Client(transport, mode="legacy") as client:
            result = await client.list_tools()

    assert result.tools == []
    assert network.abandoned == snapshot([("initialize", 400), ("notifications/initialized", 400), ("tools/list", 400)])
    assert [r.getMessage() for r in caplog.records if r.name.startswith("mcp") and r.levelno >= logging.WARNING] == []
