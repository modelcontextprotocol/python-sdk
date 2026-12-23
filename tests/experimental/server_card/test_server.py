import re

import httpx2
import pytest
from inline_snapshot import snapshot
from starlette.applications import Starlette

from mcp.server.experimental.ai_catalog import ai_catalog_route
from mcp.server.experimental.server_card import build_server_card, server_card_route
from mcp.server.lowlevel import Server
from mcp.shared.experimental.ai_catalog import AICatalog
from mcp.shared.experimental.server_card import ServerCard

ENDPOINT_URL = "https://example.com/mcp"


def test_builder_copies_server_identity_and_uses_configured_endpoint() -> None:
    """The SDK builds a Streamable HTTP card from server metadata and an explicit URL."""
    server = Server(
        "weather", version="1.0", description="Forecasts.", title="Weather", website_url="https://example.com"
    )
    card = build_server_card(server, name="com.example/weather", url=ENDPOINT_URL)
    assert card.model_dump(mode="json", by_alias=True, exclude_none=True) == snapshot(
        {
            "$schema": "https://static.modelcontextprotocol.io/schemas/v1/server-card.schema.json",
            "name": "com.example/weather",
            "version": "1.0",
            "description": "Forecasts.",
            "title": "Weather",
            "websiteUrl": "https://example.com",
            "remotes": [{"type": "streamable-http", "url": "https://example.com/mcp"}],
        }
    )


@pytest.mark.parametrize(
    ("version", "description", "url"),
    [
        ("", "Forecasts.", ENDPOINT_URL),
        ("1.0", None, ENDPOINT_URL),
        ("1.0", "Forecasts.", "/mcp"),
        ("1.0", "Forecasts.", "https:///mcp"),
        ("1.0", "Forecasts.", "https://user@example.com/mcp"),
        ("1.0", "Forecasts.", "https://example.com:bad/mcp"),
        ("1.0", "Forecasts.", "https://example.com/{tenant}/mcp"),
        ("1.0", "Forecasts.", "https://example.com/\tmcp"),
    ],
)
def test_builder_rejects_missing_identity_or_invalid_endpoint(version: str, description: str | None, url: str) -> None:
    """Publishing needs a version, a description and a concrete public HTTP(S) URL."""
    server = Server("weather", version=version, description=description)
    with pytest.raises(ValueError):
        build_server_card(server, name="com.example/weather", url=url)


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("path", "media_type"),
    [
        ("/mcp/server-card", "application/mcp-server-card+json"),
        ("/.well-known/ai-catalog.json", "application/ai-catalog+json"),
    ],
)
async def test_discovery_routes_support_cors_and_conditional_get(path: str, media_type: str) -> None:
    """Both discovery documents are cacheable and revalidatable by a browser.

    The preflight allows If-None-Match, GET exposes the ETag, and unchanged
    responses keep the CORS and cache headers without a body.
    """
    card = ServerCard(name="com.example/weather", version="1.0", description="Forecasts.")
    app = Starlette(
        routes=[
            server_card_route(card, path="/mcp/server-card"),
            ai_catalog_route(AICatalog(spec_version="1.0", entries=[])),
        ]
    )
    expected_headers = {
        "access-control-allow-origin": "*",
        "access-control-allow-methods": "GET",
        "access-control-allow-headers": "Content-Type, If-None-Match",
        "access-control-expose-headers": "ETag",
        "cache-control": "public, max-age=3600",
    }
    async with httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app), base_url="https://example.com") as client:
        preflight = await client.options(
            path,
            headers={
                "Origin": "https://client.example",
                "Access-Control-Request-Method": "GET",
                "Access-Control-Request-Headers": "if-none-match",
            },
        )
        response = await client.get(path, headers={"If-None-Match": '"stale"'})
        assert preflight.status_code == 204 and preflight.content == b""
        assert response.status_code == 200 and response.headers["content-type"] == media_type
        etag = response.headers["etag"]
        assert re.fullmatch(r'"[0-9a-f]{64}"', etag)
        assert (await client.head(path)).headers["etag"] == etag

        assert expected_headers.items() <= set(preflight.headers.items())
        assert expected_headers.items() <= set(response.headers.items())
        for validator in (etag, f'"stale", W/{etag}', "*"):
            unchanged = await client.get(path, headers={"If-None-Match": validator})
            assert unchanged.status_code == 304 and unchanged.content == b""
            assert unchanged.headers["etag"] == etag
            assert expected_headers.items() <= set(unchanged.headers.items())
        assert (await client.post(path)).status_code == 405
