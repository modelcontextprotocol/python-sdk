"""Ingest MCP Server Cards (SEP-2127).

WARNING: These APIs are experimental and may change without notice.

A client discovers how to connect to the servers a host advertises by
fetching its AI Catalog and the Server Cards the catalog references::

    from mcp.client.experimental.server_card import discover_server_cards

    for card in await discover_server_cards("https://dice.example.com"):
        for remote in card.remotes or []:
            print(remote.type, remote.url, remote.supported_protocol_versions)

Returned :class:`ServerCard` objects are validated; malformed documents raise
``pydantic.ValidationError``. A missing ``$schema`` key is tolerated — see
``ServerCard.schema_uri``.
"""

from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import urljoin

import httpx2

from mcp.client.experimental.ai_catalog import fetch_ai_catalog, well_known_ai_catalog_url
from mcp.shared._httpx_utils import create_mcp_http_client, request_within_origin
from mcp.shared.experimental.ai_catalog.types import MCP_SERVER_CARD_MEDIA_TYPE
from mcp.shared.experimental.server_card.types import ServerCard

__all__ = ["fetch_server_card", "load_server_card", "discover_server_cards"]


def _origin(url: httpx2.URL) -> tuple[str, str, int | None]:
    return url.scheme, url.host, url.port


def _filter_extension_info(card: ServerCard, origin: tuple[str, str, int | None] | None = None) -> ServerCard:
    for remote in card.remotes or ():
        if remote.extensions_info is None:
            continue
        # A template's origin cannot be verified before substitution.
        if origin is not None and "{" not in remote.url and "}" not in remote.url:
            try:
                remote_url = httpx2.URL(remote.url)
            except httpx2.InvalidURL:
                pass
            else:
                if _origin(remote_url) == origin:
                    continue
        remote.extensions_info = None
    return card


async def fetch_server_card(url: str, *, http_client: httpx2.AsyncClient | None = None) -> ServerCard:
    """Fetch and validate the Server Card at ``url``.

    ``url`` is the card's location, typically taken from an AI Catalog
    entry's ``url``. Pass an existing ``http_client`` to reuse connection
    pooling / auth, otherwise a short-lived client with MCP defaults is used.

    Per-remote extension information is retained only for an HTTPS remote on
    the card's origin when no redirect crossed origins. Other card fields are
    advisory; prefer the live connection if its behavior differs.

    Raises:
        ValueError: If the URL is not absolute HTTP(S) or contains user information.
        httpx2.HTTPError: If the request fails or returns a non-2xx status.
        pydantic.ValidationError: If the document is not a valid Server Card.
    """
    if http_client is None:
        async with create_mcp_http_client() as client:
            return await fetch_server_card(url, http_client=client)
    card_url = _card_url(url)
    response = await http_client.get(card_url, headers={"Accept": f"{MCP_SERVER_CARD_MEDIA_TYPE}, application/json"})
    response.raise_for_status()
    card = ServerCard.model_validate(response.json())
    origin = _origin(response.url)
    if origin[0] != "https" or any(_origin(hop.url) != origin for hop in response.history):
        return _filter_extension_info(card)
    return _filter_extension_info(card, origin)


def _card_url(url: str) -> httpx2.URL:
    try:
        parsed = httpx2.URL(url)
    except httpx2.InvalidURL:
        raise ValueError("Invalid Server Card URL") from None
    if parsed.scheme not in ("http", "https") or not parsed.host or parsed.userinfo:
        raise ValueError("Server Card URLs must be absolute HTTP(S) URLs without user information")
    return parsed


async def discover_server_cards(url: str, *, http_client: httpx2.AsyncClient | None = None) -> list[ServerCard]:
    """Discover the MCP servers advertised by the host of ``url``.

    Fetches the host's AI Catalog from ``/.well-known/ai-catalog.json``, then
    validates the Server Card of every MCP server entry — fetched from the
    entry's ``url`` or read from its inline ``data``. Entries with other types
    are ignored. Inline cards never retain per-remote extension information.

    By default, cross-origin card URLs are fetched with a separate client.
    When supplying an ``http_client``, only same-origin card URLs are accepted
    so catalog entries cannot forward client credentials to another origin.
    Discovery does not follow cross-origin redirects. For untrusted catalogs,
    also enforce a destination policy on the supplied client: the SDK does not
    block loopback or private networks.

    Raises:
        ValueError: If an input URL is invalid or a supplied client's catalog
            references a URL on a different origin.
        httpx2.HTTPError: If a request fails or returns a non-2xx status.
        pydantic.ValidationError: If the catalog or a referenced card is invalid.
    """
    if http_client is None:
        async with create_mcp_http_client() as client:
            return await _discover_server_cards(url, client, allow_cross_origin=True)
    return await _discover_server_cards(url, http_client, allow_cross_origin=False)


async def _discover_server_cards(
    url: str, http_client: httpx2.AsyncClient, *, allow_cross_origin: bool
) -> list[ServerCard]:
    catalog_url = well_known_ai_catalog_url(url)
    catalog = await fetch_ai_catalog(catalog_url, http_client=http_client)
    catalog_origin = _origin(httpx2.URL(catalog_url))

    cards: list[ServerCard] = []
    for entry in catalog.entries:
        if entry.media_type != MCP_SERVER_CARD_MEDIA_TYPE:
            continue
        if entry.url is not None:
            # Entry URLs are usually absolute; resolve relative ones against
            # the catalog's location. The catalog is remote input — never
            # follow it to a non-http(s) scheme.
            card_url = _card_url(urljoin(catalog_url, entry.url))
            if _origin(card_url) == catalog_origin:
                cards.append(await _fetch_card_within_origin(card_url, http_client))
            elif allow_cross_origin:
                async with create_mcp_http_client() as client:
                    cards.append(await _fetch_card_within_origin(card_url, client))
            else:
                raise ValueError("Cannot fetch a cross-origin Server Card with the catalog's HTTP client")
        else:
            cards.append(_filter_extension_info(ServerCard.model_validate(entry.data)))
    return cards


async def _fetch_card_within_origin(url: httpx2.URL, client: httpx2.AsyncClient) -> ServerCard:
    response = await request_within_origin(
        client, "GET", url, headers={"Accept": f"{MCP_SERVER_CARD_MEDIA_TYPE}, application/json"}
    )
    response.raise_for_status()
    card = ServerCard.model_validate(response.json())
    return _filter_extension_info(card, _origin(url) if url.scheme == "https" else None)


def load_server_card(path: str | Path) -> ServerCard:
    """Load and validate a Server Card from a JSON file without trusting extension information.

    Raises:
        OSError: If the file cannot be read.
        json.JSONDecodeError: If the file is not valid JSON.
        pydantic.ValidationError: If the document is not a valid Server Card.
    """
    text = Path(path).read_text(encoding="utf-8")
    return _filter_extension_info(ServerCard.model_validate(json.loads(text)))
