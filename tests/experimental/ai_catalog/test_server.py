import httpx2
import pytest
from inline_snapshot import snapshot
from starlette.applications import Starlette

from mcp.server.experimental.ai_catalog import ai_catalog_route, server_card_entry
from mcp.shared.experimental.ai_catalog import AICatalog
from mcp.shared.experimental.server_card import ServerCard


@pytest.mark.anyio
async def test_catalog_publishes_linked_card_with_forward_dns_identifier() -> None:
    """The catalog links to the card without duplicating its human-readable fields."""
    card = ServerCard(name="com.example/weather", version="1.0", description="Weather.", title="Weather Server")
    entry = server_card_entry(card, "https://example.com/mcp/server-card")
    catalog = AICatalog(spec_version="1.0", entries=[entry])
    app = Starlette(routes=[ai_catalog_route(catalog)])

    async with httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app), base_url="https://example.com") as client:
        response = await client.get("/.well-known/ai-catalog.json")

    assert response.status_code == 200
    assert response.json() == snapshot(
        {
            "specVersion": "1.0",
            "entries": [
                {
                    "identifier": "urn:air:example.com:mcp:weather",
                    "type": "application/mcp-server-card+json",
                    "url": "https://example.com/mcp/server-card",
                }
            ],
        }
    )
