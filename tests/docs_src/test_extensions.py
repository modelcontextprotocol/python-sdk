"""`docs/advanced/extensions.md`: the page's examples, proved against the real SDK."""

import pytest
from inline_snapshot import snapshot

from docs_src.apps import tutorial001 as apps_server
from docs_src.extensions import skills_client
from docs_src.skills import tutorial001 as skills_server
from mcp import Client
from mcp.client import ClientExtension, advertise

# See test_index.py for why this is a per-module mark and not a conftest hook.
pytestmark = [pytest.mark.anyio, pytest.mark.filterwarnings("error::mcp.MCPDeprecationWarning")]


async def test_the_client_prints_the_skills_of_the_server(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """skills_client, run against the page's server, prints the line the page shows."""

    def in_process(url: str, extensions: list[ClientExtension]) -> Client:
        return Client(skills_server.mcp, extensions=extensions)

    monkeypatch.setattr(skills_client, "Client", in_process)
    await skills_client.main()
    assert capsys.readouterr().out == snapshot(
        "refunds: Handle a refund. Use when a customer wants to return a book.\n"
    )


async def test_a_client_without_the_extension_sees_its_identifier_and_calls_the_tools() -> None:
    """The page's `supports_skills` snippet, from a client that didn't enable Skills."""
    async with Client(skills_server.mcp) as client:
        assert "io.modelcontextprotocol/skills" in (client.server_capabilities.extensions or {})
        result = await client.call_tool("get_order", {"order_id": "1"})
    assert not result.is_error


async def test_advertise_tells_the_server_that_the_client_displays_apps() -> None:
    """The page's `advertise` snippet: the tool returns its result for an app instead of its text fallback."""
    apps = advertise("io.modelcontextprotocol/ui", {"mimeTypes": ["text/html;profile=mcp-app"]})

    async with Client(apps_server.mcp, extensions=[apps]) as client:
        result = await client.call_tool("get_time")
    assert result.structured_content == snapshot({"result": "2026-06-26T12:00:00Z"})
