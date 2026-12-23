import json
from collections.abc import Callable
from typing import Any

import httpx2
import pytest

from mcp.client.experimental import server_card as client_module
from mcp.client.experimental.server_card import (
    ServerCardError,
    discover_server_cards,
    fetch_ai_catalog,
    fetch_server_card,
    trusted_extensions_info,
)
from mcp.shared.experimental.ai_catalog import AICatalog
from mcp.shared.experimental.server_card import Remote

pytestmark = pytest.mark.anyio

CARD_TYPE = "application/mcp-server-card+json"
PROBE = {"com.example/probe": {"marker": "own"}}
CARD: dict[str, Any] = {
    "$schema": "https://static.modelcontextprotocol.io/schemas/v1/server-card.schema.json",
    "name": "com.example/weather",
    "version": "1.0.0",
    "description": "Forecasts.",
    "remotes": [{"type": "streamable-http", "url": "https://example.com/mcp", "extensionsInfo": PROBE}],
}

Handler = Callable[[httpx2.Request], httpx2.Response]


def client_for(handler: Handler, **kwargs: Any) -> httpx2.AsyncClient:
    return httpx2.AsyncClient(transport=httpx2.MockTransport(handler), **kwargs)


def serve(routes: dict[str, httpx2.Response], seen: list[httpx2.Request] | None = None) -> httpx2.AsyncClient:
    def handler(request: httpx2.Request) -> httpx2.Response:
        if seen is not None:
            seen.append(request)
        return routes.get(str(request.url), httpx2.Response(404))

    return client_for(handler)


async def test_fetch_server_card_validates_card_and_trusts_https_origin() -> None:
    """A card fetched over HTTPS is validated and its origin reported as trusted (spec: extensionsInfo trust)."""
    seen: list[httpx2.Request] = []
    routes = {"https://example.com/mcp/server-card": httpx2.Response(200, json=CARD, headers={"ETag": '"v1"'})}
    async with serve(routes, seen) as client:
        result = await fetch_server_card("https://example.com/mcp/server-card", http_client=client)
    assert seen[0].headers["Accept"] == f"{CARD_TYPE}, application/json"
    assert result.card is not None and result.card.name == "com.example/weather"
    assert (result.etag, result.trusted_origin, result.not_modified) == ('"v1"', "https://example.com", False)


async def test_fetch_server_card_sends_if_none_match_and_reports_not_modified() -> None:
    """A previous ETag is sent as If-None-Match and a 304 keeps the caller's copy (spec SHOULD on caching)."""
    seen: list[httpx2.Request] = []
    routes = {"https://example.com/card": httpx2.Response(304)}
    async with serve(routes, seen) as client:
        result = await fetch_server_card("https://example.com/card", http_client=client, etag='"v1"')
    assert seen[0].headers["If-None-Match"] == '"v1"'
    assert (result.not_modified, result.card, result.etag) == (True, None, '"v1"')


async def test_fetch_server_card_never_follows_redirects_even_when_client_would() -> None:
    """SDK-defined: a 3xx is an error even on a client configured to follow redirects."""

    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(302, headers={"Location": "https://example.com/moved"})

    async with client_for(handler, follow_redirects=True) as client:
        with pytest.raises(ServerCardError) as exc_info:
            await fetch_server_card("https://example.com/moved", http_client=client)
    assert (exc_info.value.code, exc_info.value.status) == ("http_error", 302)


async def test_fetch_server_card_allows_loopback_http_without_trust() -> None:
    """HTTP is allowed for local development on loopback, but such a card is never trusted (spec: HTTPS-only trust)."""
    routes = {"http://localhost:3000/card": httpx2.Response(200, json=CARD)}
    async with serve(routes) as client:
        result = await fetch_server_card("http://localhost:3000/card", http_client=client)
    assert result.card is not None
    assert result.trusted_origin is None


@pytest.mark.parametrize("url", ["http://example.com/card", "ftp://example.com/card", "https://exa mple.com:x/"])
async def test_fetch_server_card_rejects_insecure_or_invalid_urls(url: str) -> None:
    """SDK-defined: non-loopback HTTP, other schemes and unparseable URLs are refused before any request."""
    async with serve({}) as client:
        with pytest.raises(ServerCardError) as exc_info:
            await fetch_server_card(url, http_client=client)
    assert exc_info.value.code == "insecure_url"


@pytest.mark.parametrize(
    ("response", "code"),
    [
        (httpx2.Response(404), "http_error"),
        (httpx2.Response(200, content=b"not json"), "invalid_document"),
        (httpx2.Response(200, json={**CARD, "version": "^1.0"}), "invalid_document"),
    ],
)
async def test_fetch_server_card_reports_http_and_document_errors(response: httpx2.Response, code: str) -> None:
    """SDK-defined: non-2xx responses and invalid documents map to distinct error codes."""
    async with serve({"https://example.com/card": response}) as client:
        with pytest.raises(ServerCardError) as exc_info:
            await fetch_server_card("https://example.com/card", http_client=client)
    assert exc_info.value.code == code


@pytest.mark.parametrize(
    ("remote_url", "trusted_origin", "trusted"),
    [
        ("https://example.com/mcp", "https://example.com", True),
        ("https://example.com:443/other", "https://example.com", True),
        ("https://other.example.com/mcp", "https://example.com", False),
        ("https://example.com:8443/mcp", "https://example.com", False),
        ("http://example.com/mcp", "https://example.com", False),
        ("https://example.com/mcp", None, False),
        ("https://exa mple.com:x/", "https://example.com", False),
    ],
)
def test_trusted_extensions_info_requires_remote_on_trusted_origin(
    remote_url: str, trusted_origin: str | None, trusted: bool
) -> None:
    """extensionsInfo is returned only for a substituted remote URL on the card's HTTPS origin (spec MUST)."""
    remote = Remote.model_validate({"type": "streamable-http", "url": "https://{tenant}/mcp", "extensionsInfo": PROBE})
    assert trusted_extensions_info(remote, remote_url, trusted_origin) == (PROBE if trusted else None)


@pytest.mark.parametrize(
    ("argument", "fetched"),
    [
        ("example.com", "https://example.com/.well-known/ai-catalog.json"),
        ("https://example.com", "https://example.com/.well-known/ai-catalog.json"),
        ("https://example.com/catalogs/main.json", "https://example.com/catalogs/main.json"),
    ],
)
async def test_fetch_ai_catalog_resolves_well_known_location(argument: str, fetched: str) -> None:
    """A domain or origin resolves to the well-known catalog; a full URL is fetched as is (spec: domain discovery)."""
    seen: list[httpx2.Request] = []
    routes = {fetched: httpx2.Response(200, json={"specVersion": "1.0", "entries": []})}
    async with serve(routes, seen) as client:
        result = await fetch_ai_catalog(argument, http_client=client)
    assert seen[0].headers["Accept"] == "application/ai-catalog+json, application/json"
    assert (result.url, result.catalog) == (fetched, AICatalog(spec_version="1.0", entries=[]))


async def test_fetch_ai_catalog_reports_not_modified() -> None:
    """A 304 on the catalog reports not modified with the server's new ETag (spec SHOULD on caching)."""
    routes = {"https://example.com/.well-known/ai-catalog.json": httpx2.Response(304, headers={"ETag": '"v2"'})}
    async with serve(routes) as client:
        result = await fetch_ai_catalog("example.com", http_client=client, etag='"v1"')
    assert (result.not_modified, result.etag) == (True, '"v2"')


async def test_discover_server_cards_fetches_url_entries_and_never_trusts_inline_ones() -> None:
    """Only Server Card entries load; inline cards are never trusted (spec MUST); a failure doesn't fail the rest."""
    catalog = AICatalog.model_validate(
        {
            "specVersion": "1.0",
            "entries": [
                {"identifier": "urn:fetched", "type": CARD_TYPE, "url": "/mcp/server-card"},
                {"identifier": "urn:inline", "type": CARD_TYPE, "data": CARD},
                {"identifier": "urn:broken", "type": CARD_TYPE, "data": {"name": "x"}},
                {"identifier": "urn:missing", "type": CARD_TYPE, "url": "https://example.com/missing"},
                {"identifier": "urn:other", "type": "application/a2a-agent-card+json", "url": "https://a.example"},
            ],
        }
    )
    routes = {"https://example.com/mcp/server-card": httpx2.Response(200, json=CARD)}
    async with serve(routes) as client:
        results = await discover_server_cards(
            catalog, catalog_url="https://example.com/.well-known/ai-catalog.json", http_client=client
        )
    summary = [(r.identifier, r.card is not None, r.trusted_origin, getattr(r.error, "code", None)) for r in results]
    assert summary == [
        ("urn:fetched", True, "https://example.com", None),
        ("urn:inline", True, None, None),
        ("urn:broken", False, None, "invalid_document"),
        ("urn:missing", False, None, "http_error"),
    ]


async def test_default_client_is_created_when_none_is_supplied(monkeypatch: pytest.MonkeyPatch) -> None:
    """SDK-defined: without an injected client the SDK's default httpx2 client is used."""
    routes = {"https://example.com/card": httpx2.Response(200, content=json.dumps(CARD).encode())}
    monkeypatch.setattr(client_module, "create_mcp_http_client", lambda: serve(routes))
    result = await fetch_server_card("https://example.com/card")
    assert result.trusted_origin == "https://example.com"
