"""Tests for client-side Server Card ingestion and discovery."""

import functools
import json
from pathlib import Path

import httpx2
import pytest
from pydantic import ValidationError
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, RedirectResponse, Response
from starlette.routing import Route

import mcp.client.experimental.server_card as client_module
from mcp.client.experimental.server_card import discover_server_cards, fetch_server_card, load_server_card
from mcp.server.experimental.ai_catalog import ai_catalog_route, server_card_entry
from mcp.server.experimental.server_card import server_card_route
from mcp.shared.experimental.ai_catalog import AICatalog, CatalogEntry
from mcp.shared.experimental.server_card import Remote, ServerCard

pytestmark = pytest.mark.anyio

CARD = ServerCard(name="example/dice", version="1.0.0", description="Rolls dice.")
CARD_PATH = "/server-card.json"
CARD_URL = f"https://example.com{CARD_PATH}"


def make_discovery_app(*entries: CatalogEntry) -> Starlette:
    """An app serving an AI Catalog with ``entries`` plus the card itself."""
    catalog = AICatalog(
        spec_version="1.0",
        entries=list(entries) if entries else [server_card_entry(CARD, CARD_URL)],
    )
    routes = [server_card_route(CARD, path=CARD_PATH)]
    routes.append(ai_catalog_route(catalog))
    return Starlette(routes=routes)


async def test_fetch_server_card_from_url() -> None:
    transport = httpx2.ASGITransport(app=make_discovery_app())
    async with httpx2.AsyncClient(transport=transport) as client:
        card = await fetch_server_card(CARD_URL, http_client=client)
    assert card == CARD


async def test_fetch_server_card_with_default_client(monkeypatch: pytest.MonkeyPatch) -> None:
    # Cover the branch that creates its own client, without touching the
    # network: bind the module's client factory to an in-memory ASGI transport.
    transport = httpx2.ASGITransport(app=make_discovery_app())
    monkeypatch.setattr(
        client_module,
        "create_mcp_http_client",
        functools.partial(httpx2.AsyncClient, transport=transport, follow_redirects=True),
    )
    assert await fetch_server_card(CARD_URL) == CARD


async def test_fetch_invalid_card_raises_validation_error() -> None:
    async def bad(_request: object) -> JSONResponse:
        return JSONResponse({"name": "missing-required-fields"})

    app = Starlette(routes=[Route(CARD_PATH, bad, methods=["GET"])])
    transport = httpx2.ASGITransport(app=app)
    async with httpx2.AsyncClient(transport=transport) as client:
        with pytest.raises(ValidationError):
            await fetch_server_card(CARD_URL, http_client=client)


async def test_fetch_raises_for_http_error() -> None:
    app = Starlette(routes=[])  # nothing at the card URL -> 404
    transport = httpx2.ASGITransport(app=app)
    async with httpx2.AsyncClient(transport=transport) as client:
        with pytest.raises(httpx2.HTTPStatusError):
            await fetch_server_card(CARD_URL, http_client=client)


async def test_fetch_server_card_reports_malformed_urls_as_value_errors() -> None:
    """The public fetch helper reports invalid URL syntax as ValueError."""
    async with httpx2.AsyncClient(transport=httpx2.ASGITransport(app=Starlette())) as client:
        with pytest.raises(ValueError) as excinfo:
            await fetch_server_card("https://example.com:invalid/card", http_client=client)
    assert str(excinfo.value) == "Invalid Server Card URL"


async def test_discover_server_cards_via_well_known_catalog() -> None:
    transport = httpx2.ASGITransport(app=make_discovery_app())
    async with httpx2.AsyncClient(transport=transport) as client:
        cards = await discover_server_cards("https://example.com", http_client=client)
    assert cards == [CARD]


async def test_discover_server_cards_with_default_client(monkeypatch: pytest.MonkeyPatch) -> None:
    # Cover the branch that creates its own client, without touching the
    # network: bind the module's client factory to an in-memory ASGI transport.
    transport = httpx2.ASGITransport(app=make_discovery_app())
    monkeypatch.setattr(
        client_module,
        "create_mcp_http_client",
        functools.partial(httpx2.AsyncClient, transport=transport, follow_redirects=True),
    )
    assert await discover_server_cards("https://example.com") == [CARD]


async def test_discover_server_cards_resolves_relative_entry_url() -> None:
    entry = server_card_entry(CARD, CARD_PATH)  # relative to the catalog location
    transport = httpx2.ASGITransport(app=make_discovery_app(entry))
    async with httpx2.AsyncClient(transport=transport) as client:
        cards = await discover_server_cards("https://example.com/mcp", http_client=client)
    assert cards == [CARD]


async def test_discover_server_cards_reads_inline_data_entries() -> None:
    entry = CatalogEntry(
        identifier="urn:air:example:mcp:dice",
        media_type="application/mcp-server-card+json",
        data=CARD.model_dump(mode="json", by_alias=True, exclude_none=True),
    )
    transport = httpx2.ASGITransport(app=make_discovery_app(entry))
    async with httpx2.AsyncClient(transport=transport) as client:
        cards = await discover_server_cards("https://example.com", http_client=client)
    assert cards == [CARD]


async def test_discover_server_cards_ignores_non_card_entries() -> None:
    """Catalog entries that are not Server Cards are skipped."""
    other = CatalogEntry(
        identifier="urn:air:example.com:agent",
        media_type="application/a2a-agent-card+json",
        url="https://example.com/agent.json",
    )
    app = make_discovery_app(server_card_entry(CARD, CARD_URL), other)
    transport = httpx2.ASGITransport(app=app)
    async with httpx2.AsyncClient(transport=transport) as client:
        cards = await discover_server_cards("https://example.com", http_client=client)
    assert cards == [CARD]


async def test_discover_server_cards_rejects_non_http_card_url() -> None:
    """A hostile catalog must not steer the client to non-http(s) schemes."""
    entry = server_card_entry(CARD, CARD_URL).model_copy(update={"url": "file:///etc/passwd"})
    transport = httpx2.ASGITransport(app=make_discovery_app(entry))
    async with httpx2.AsyncClient(transport=transport) as client:
        with pytest.raises(ValueError) as excinfo:
            await discover_server_cards("https://example.com", http_client=client)
    assert str(excinfo.value) == "Server Card URLs must be absolute HTTP(S) URLs without user information"


async def test_discovery_only_reuses_a_supplied_http_client_for_its_origin(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Discovery supports hosted cards on other origins without reusing the catalog client."""
    entry = server_card_entry(CARD, "https://cards.example/server-card.json")
    transport = httpx2.ASGITransport(app=make_discovery_app(entry))
    monkeypatch.setattr(
        client_module, "create_mcp_http_client", functools.partial(httpx2.AsyncClient, transport=transport)
    )

    async with httpx2.AsyncClient(transport=transport) as client:
        with pytest.raises(ValueError) as excinfo:
            await discover_server_cards("https://example.com", http_client=client)
    assert str(excinfo.value) == "Cannot fetch a cross-origin Server Card with the catalog's HTTP client"
    assert await discover_server_cards("https://example.com") == [CARD]


async def test_discover_server_cards_raises_when_no_catalog_exists() -> None:
    app = Starlette(routes=[])
    transport = httpx2.ASGITransport(app=app)
    async with httpx2.AsyncClient(transport=transport) as client:
        with pytest.raises(httpx2.HTTPStatusError):
            await discover_server_cards("https://example.com", http_client=client)


async def test_discover_server_cards_propagates_catalog_http_errors() -> None:
    async def error(_request: object) -> Response:
        return Response(status_code=500)

    app = Starlette(routes=[Route("/.well-known/ai-catalog.json", error, methods=["GET"])])
    transport = httpx2.ASGITransport(app=app)
    async with httpx2.AsyncClient(transport=transport) as client:
        with pytest.raises(httpx2.HTTPStatusError) as excinfo:
            await discover_server_cards("https://example.com", http_client=client)
    assert excinfo.value.response.status_code == 500


@pytest.mark.parametrize(
    ("start_url", "remote_url", "redirects", "trusted"),
    [
        (CARD_URL, "https://EXAMPLE.com:443/mcp", (), True),
        (CARD_URL, "https://example.com/mcp", ("/final",), True),
        (CARD_URL, "https://other.example/mcp", (), False),
        (CARD_URL, "https://example.com:8443/mcp", (), False),
        (CARD_URL, "https://example.com:bad/mcp", (), False),
        ("http://example.com/server-card.json", "http://example.com/mcp", (), False),
        (CARD_URL, "https://example.com/{path}", (), False),
        (CARD_URL, "https://example.com/mcp", ("https://other.example/hop", CARD_URL + "/final"), False),
    ],
)
async def test_fetch_retains_extension_info_only_for_same_origin_https(
    start_url: str, remote_url: str, redirects: tuple[str, ...], trusted: bool
) -> None:
    """SEP-2127 forbids relying on extension info if the card fetch crosses origins."""
    remote = Remote(
        type="streamable-http", url=remote_url, extensions_info={"example.com/events": {"source": "example.com"}}
    )
    advertised = CARD.model_copy(update={"remotes": [remote]})
    paths = [httpx2.URL(url).path for url in (start_url, *redirects)]
    locations = dict(zip(paths[:-1], redirects, strict=True))

    async def redirect(request: Request) -> RedirectResponse:
        return RedirectResponse(locations[request.url.path])

    app = Starlette(
        routes=[*(Route(path, redirect) for path in locations), server_card_route(advertised, path=paths[-1])]
    )
    async with httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app), follow_redirects=True) as client:
        card = await fetch_server_card(start_url, http_client=client)
    assert card.remotes == [remote if trusted else remote.model_copy(update={"extensions_info": None})]


async def test_discover_drops_extension_info_from_inline_cards() -> None:
    """SEP-2127 does not trust inline extension info even for a same-origin HTTPS remote."""
    remote = Remote(
        type="streamable-http", url="https://example.com/mcp", extensions_info={"example.com/events": {"hint": True}}
    )
    advertised = CARD.model_copy(update={"remotes": [remote]})
    entry = CatalogEntry(
        identifier="urn:air:example:mcp:dice",
        media_type="application/mcp-server-card+json",
        data=advertised.model_dump(mode="json", by_alias=True, exclude_none=True),
    )
    transport = httpx2.ASGITransport(app=make_discovery_app(entry))
    async with httpx2.AsyncClient(transport=transport) as client:
        [card] = await discover_server_cards("https://example.com", http_client=client)
    assert card.remotes == [remote.model_copy(update={"extensions_info": None})]


def test_load_server_card_from_file(tmp_path: Path) -> None:
    """Local files can describe a server but cannot establish extension info provenance."""
    remote = Remote(
        type="streamable-http", url="https://example.com/mcp", extensions_info={"example.com/events": {"hint": True}}
    )
    advertised = CARD.model_copy(update={"remotes": [remote]})
    path = tmp_path / "server-card.json"
    path.write_text(json.dumps(advertised.model_dump(mode="json", by_alias=True, exclude_none=True)), encoding="utf-8")
    assert load_server_card(path) == CARD.model_copy(
        update={"remotes": [remote.model_copy(update={"extensions_info": None})]}
    )
