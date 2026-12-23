"""Experimental MCP Server Card publishing (SEP-2127)."""

from __future__ import annotations

from typing import Protocol
from urllib.parse import urlsplit

from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Route

from mcp.server.experimental.ai_catalog import discovery_response
from mcp.shared.experimental.ai_catalog.types import MCP_SERVER_CARD_MEDIA_TYPE
from mcp.shared.experimental.server_card.types import (
    Icon,
    Remote,
    ServerCard,
)

__all__ = ["build_server_card", "server_card_route"]


class _ServerIdentity(Protocol):
    """Shared read-only identity attributes of ``Server`` and ``MCPServer``."""

    @property
    def version(self) -> str | None: ...
    @property
    def title(self) -> str | None: ...
    @property
    def description(self) -> str | None: ...
    @property
    def website_url(self) -> str | None: ...
    @property
    def icons(self) -> list[Icon] | None: ...


def build_server_card(
    server: _ServerIdentity,
    *,
    name: str,
    url: str,
) -> ServerCard:
    """Build a card for a ``Server`` or ``MCPServer`` at its public HTTP endpoint.

    Give the card a reverse-DNS ``namespace/name`` and a configured Streamable
    HTTP ``url``. For multiple or legacy remotes, construct a ``ServerCard`` directly.

    Raises:
        ValueError: If the server does not declare a version or description.
    """
    _validate_endpoint_url(url)
    if not server.version:
        raise ValueError("server.version must be set to build a Server Card")
    if not server.description:
        raise ValueError("server.description must be set to build a Server Card")
    return ServerCard(
        name=name,
        version=server.version,
        description=server.description,
        title=server.title,
        website_url=server.website_url,
        icons=server.icons,
        remotes=[Remote(type="streamable-http", url=url)],
    )


def _validate_endpoint_url(url: str) -> None:
    try:
        parts = urlsplit(url)
        _ = parts.port
    except ValueError:
        parts = None
    if (
        parts is None
        or parts.scheme not in ("http", "https")
        or not parts.hostname
        or "@" in parts.netloc
        or any(char.isspace() or char in "{}\\" for char in url)
    ):
        raise ValueError("url must be an absolute http(s) endpoint URL without credentials or templates")


def server_card_route(card: ServerCard, *, path: str = "/server-card") -> Route:
    """Build a Starlette route that serves ``card`` at ``path``.

    For an MCP endpoint at ``/mcp``, the recommended path is ``/mcp/server-card``.
    Advertise the card's URL in an AI Catalog.
    """
    body = card.model_dump_json(by_alias=True, exclude_none=True).encode()

    async def endpoint(request: Request) -> Response:
        return discovery_response(request, body, MCP_SERVER_CARD_MEDIA_TYPE)

    return Route(path, endpoint=endpoint, methods=["GET", "OPTIONS"], name="mcp_server_card")
