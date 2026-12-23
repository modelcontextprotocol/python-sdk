"""Tests for server-side Server Card generation and serving."""

import re

import httpx2
import pytest
from starlette.applications import Starlette
from starlette.routing import Mount

from mcp.server.experimental.server_card import (
    build_server_card,
    mount_server_card,
    server_card_route,
)
from mcp.server.lowlevel import Server
from mcp.shared.experimental.server_card import Remote, Repository, ServerCard

pytestmark = pytest.mark.anyio

CARD_PATH = "/server-card.json"
ENDPOINT_URL = "https://dice.example.com/mcp"


def make_server() -> Server:
    return Server(
        "dice-roller",
        version="1.0.0",
        title="Dice Roller",
        description="Rolls dice for tabletop games.",
        website_url="https://example.com/dice",
    )


def test_build_server_card_from_server_identity() -> None:
    card = build_server_card(
        make_server(),
        name="com.example/dice-roller",
        url=ENDPOINT_URL,
        repository=Repository(url="https://github.com/example/dice", source="github"),
        meta={"com.example/x": 1},
    )
    assert card.name == "com.example/dice-roller"
    assert card.version == "1.0.0"
    assert card.title == "Dice Roller"
    assert card.description == "Rolls dice for tabletop games."
    assert card.website_url == "https://example.com/dice"
    assert card.remotes == [Remote(type="streamable-http", url=ENDPOINT_URL)]
    assert card.meta == {"com.example/x": 1}


def test_build_server_card_requires_version() -> None:
    server = Server("no-version", description="desc")  # version defaults to ""
    with pytest.raises(ValueError) as excinfo:
        build_server_card(server, name="example/no-version", url=ENDPOINT_URL)
    assert str(excinfo.value) == "server.version must be set to build a Server Card"


def test_build_server_card_requires_description() -> None:
    server = Server("no-desc", version="1.0.0")  # description defaults to None
    with pytest.raises(ValueError) as excinfo:
        build_server_card(server, name="example/no-desc", url=ENDPOINT_URL)
    assert str(excinfo.value) == "server.description must be set to build a Server Card"


@pytest.mark.parametrize(
    "url",
    [
        "/mcp",
        "ftp://example.com/mcp",
        "https:///mcp",
        "https://user@example.com/mcp",
        "https://example.com:bad/mcp",
        "https://example.com/{tenant}/mcp",
        "https://example.com/\tmcp",
        "https://[::1/mcp",
    ],
)
def test_build_server_card_rejects_invalid_public_endpoints(url: str) -> None:
    """The SDK builder validates its configured endpoint before publishing a card."""
    with pytest.raises(ValueError):
        build_server_card(make_server(), name="example/dice", url=url)


async def _get(app: Starlette, path: str, headers: dict[str, str] | None = None) -> httpx2.Response:
    transport = httpx2.ASGITransport(app=app)
    async with httpx2.AsyncClient(transport=transport, base_url="https://dice.example.com") as client:
        return await client.get(path, headers=headers)


async def _head(app: Starlette, path: str) -> httpx2.Response:
    transport = httpx2.ASGITransport(app=app)
    async with httpx2.AsyncClient(transport=transport, base_url="https://dice.example.com") as client:
        return await client.head(path)


async def _options(app: Starlette, path: str) -> httpx2.Response:
    transport = httpx2.ASGITransport(app=app)
    async with httpx2.AsyncClient(transport=transport, base_url="https://dice.example.com") as client:
        return await client.options(path)


async def test_server_card_route_serves_card_with_discovery_headers() -> None:
    card = build_server_card(make_server(), name="example/dice", url=ENDPOINT_URL)
    app = Starlette(routes=[server_card_route(card, path=CARD_PATH)])
    response = await _get(app, CARD_PATH)
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/mcp-server-card+json"
    # Discovery requires CORS headers (MUST) and caching headers (SHOULD).
    assert response.headers["access-control-allow-origin"] == "*"
    assert response.headers["access-control-allow-methods"] == "GET"
    assert response.headers["access-control-allow-headers"] == "Content-Type, If-None-Match"
    assert response.headers["access-control-expose-headers"] == "ETag"
    assert response.headers["cache-control"] == "public, max-age=3600"
    etag = response.headers["etag"]
    assert re.fullmatch(r'"[0-9a-f]{64}"', etag)
    assert (await _get(app, CARD_PATH)).headers["etag"] == etag
    assert (await _head(app, CARD_PATH)).headers["etag"] == etag
    assert response.text == card.model_dump_json(by_alias=True, exclude_none=True)
    assert ServerCard.model_validate(response.json()) == card

    not_modified = await _get(app, CARD_PATH, headers={"If-None-Match": etag})
    assert not_modified.status_code == 304
    assert not_modified.headers["etag"] == etag
    assert not_modified.headers["cache-control"] == "public, max-age=3600"
    assert not_modified.content == b""

    weak_match = await _get(app, CARD_PATH, headers={"If-None-Match": f'"not-it", W/{etag}'})
    assert weak_match.status_code == 304
    assert weak_match.content == b""

    wildcard = await _get(app, CARD_PATH, headers={"If-None-Match": "*"})
    assert wildcard.status_code == 304
    assert wildcard.headers["etag"] == etag
    assert wildcard.content == b""

    non_matching = await _get(app, CARD_PATH, headers={"If-None-Match": '"not-it"'})
    assert non_matching.status_code == 200
    assert non_matching.headers["etag"] == etag
    assert non_matching.text == card.model_dump_json(by_alias=True, exclude_none=True)


async def test_server_card_route_answers_cors_preflight() -> None:
    """A browser conditional GET sends `If-None-Match`, a non-safelisted header,
    so it preflights with OPTIONS; the route must answer it with the CORS headers."""
    card = build_server_card(make_server(), name="example/dice", url=ENDPOINT_URL)
    app = Starlette(routes=[server_card_route(card, path=CARD_PATH)])
    response = await _options(app, CARD_PATH)
    assert response.status_code == 204
    assert response.headers["access-control-allow-origin"] == "*"
    assert response.headers["access-control-allow-methods"] == "GET"
    assert response.headers["access-control-allow-headers"] == "Content-Type, If-None-Match"
    assert response.headers["access-control-expose-headers"] == "ETag"
    assert response.content == b""


async def test_mounted_server_card_is_reachable_before_a_root_mount() -> None:
    """SDK mount helper places discovery before a fallback app."""
    remotes = [Remote(type="sse", url="https://legacy.example.com/sse")]
    card = build_server_card(
        make_server(),
        name="example/dice",
        url=ENDPOINT_URL,
        remotes=remotes,
    )
    app = Starlette(routes=[Mount("/", app=Starlette())])
    mount_server_card(app, card, path=CARD_PATH)

    response = await _get(app, CARD_PATH, headers={"Host": "other.example"})
    assert response.status_code == 200
    fetched = ServerCard.model_validate(response.json())
    assert fetched == card
    assert fetched.remotes == remotes
