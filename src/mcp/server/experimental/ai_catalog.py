"""Experimental AI Catalog publishing."""

from __future__ import annotations

import hashlib

from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Route

from mcp.shared.experimental.ai_catalog.types import (
    AI_CATALOG_MEDIA_TYPE,
    AI_CATALOG_WELL_KNOWN_PATH,
    MCP_SERVER_CARD_MEDIA_TYPE,
    AICatalog,
    CatalogEntry,
)
from mcp.shared.experimental.server_card.types import ServerCard

__all__ = ["server_card_entry", "ai_catalog_route"]

_DISCOVERY_HEADERS = {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Methods": "GET",
    "Access-Control-Allow-Headers": "Content-Type, If-None-Match",
    "Access-Control-Expose-Headers": "ETag",
    "Cache-Control": "public, max-age=3600",
}


def _if_none_match_matches(if_none_match: str | None, etag: str) -> bool:
    if if_none_match is None:
        return False
    for candidate in if_none_match.split(","):
        candidate = candidate.strip()
        if candidate == "*":
            return True
        if candidate.startswith(("W/", "w/")):
            candidate = candidate[2:].strip()
        if candidate == etag:
            return True
    return False


def discovery_response(request: Request, body: bytes, media_type: str) -> Response:
    """Apply the shared CORS and conditional GET behavior to discovery responses."""
    if request.method == "OPTIONS":
        return Response(status_code=204, headers=_DISCOVERY_HEADERS)
    etag = f'"{hashlib.sha256(body).hexdigest()}"'
    headers = {**_DISCOVERY_HEADERS, "ETag": etag}
    if _if_none_match_matches(request.headers.get("if-none-match"), etag):
        return Response(status_code=304, headers=headers)
    return Response(body, media_type=media_type, headers=headers)


def server_card_entry(card: ServerCard, url: str) -> CatalogEntry:
    """Build the catalog entry advertising ``card``, served at ``url``.

    The identifier reverses the card's namespace, e.g.
    ``com.example/weather`` becomes ``urn:air:example.com:mcp:weather``.
    Pass the absolute URL of the published card.
    """
    namespace, _, suffix = card.name.partition("/")
    publisher = ".".join(reversed(namespace.split(".")))
    return CatalogEntry(
        identifier=f"urn:air:{publisher}:mcp:{suffix}",
        media_type=MCP_SERVER_CARD_MEDIA_TYPE,
        url=url,
    )


def ai_catalog_route(catalog: AICatalog, *, path: str = AI_CATALOG_WELL_KNOWN_PATH) -> Route:
    """Serve ``catalog`` as a Starlette route, defaulting to the well-known URL."""
    body = catalog.model_dump_json(by_alias=True, exclude_none=True).encode()

    async def endpoint(request: Request) -> Response:
        return discovery_response(request, body, AI_CATALOG_MEDIA_TYPE)

    return Route(path, endpoint=endpoint, methods=["GET", "OPTIONS"], name="ai_catalog")
