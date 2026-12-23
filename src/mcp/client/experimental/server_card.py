"""Experimental MCP Server Card discovery (SEP-2127).

WARNING: These APIs are experimental and may change without notice.

Card contents are advisory: the live connection is authoritative. A remote's
`extensions_info` may inform security decisions only when
`trusted_extensions_info` returns it.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, TypeVar
from urllib.parse import urljoin

import httpx2
from pydantic import BaseModel, JsonValue, ValidationError

from mcp.shared._httpx_utils import create_mcp_http_client
from mcp.shared.experimental.ai_catalog.types import (
    AI_CATALOG_MEDIA_TYPE,
    AI_CATALOG_WELL_KNOWN_PATH,
    MCP_SERVER_CARD_MEDIA_TYPE,
    AICatalog,
)
from mcp.shared.experimental.server_card.types import Remote, ServerCard

__all__ = [
    "AICatalogResult",
    "DiscoveredServerCard",
    "ServerCardError",
    "ServerCardResult",
    "discover_server_cards",
    "fetch_ai_catalog",
    "fetch_server_card",
    "trusted_extensions_info",
]

_ModelT = TypeVar("_ModelT", bound=BaseModel)

_LOOPBACK_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})


class ServerCardError(Exception):
    """A Server Card or AI Catalog could not be fetched or validated."""

    def __init__(
        self,
        code: Literal["insecure_url", "http_error", "invalid_document"],
        message: str,
        *,
        status: int | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.status = status


@dataclass(frozen=True)
class ServerCardResult:
    """A fetched Server Card. `card` is `None` when the server answered 304 Not Modified."""

    url: str
    card: ServerCard | None
    etag: str | None = None
    trusted_origin: str | None = None
    """The card's origin, set only for an HTTPS response. Pass it to `trusted_extensions_info`."""

    @property
    def not_modified(self) -> bool:
        return self.card is None


@dataclass(frozen=True)
class AICatalogResult:
    """A fetched AI Catalog. `catalog` is `None` when the server answered 304 Not Modified."""

    url: str
    catalog: AICatalog | None
    etag: str | None = None

    @property
    def not_modified(self) -> bool:
        return self.catalog is None


@dataclass(frozen=True)
class DiscoveredServerCard:
    """One Server Card entry of a catalog: either `card` or `error` is set."""

    identifier: str
    card: ServerCard | None = None
    trusted_origin: str | None = None
    error: ServerCardError | httpx2.HTTPError | None = None


async def fetch_server_card(
    url: str, *, http_client: httpx2.AsyncClient | None = None, etag: str | None = None
) -> ServerCardResult:
    """Fetch and validate the Server Card at `url`, such as `<mcp-url>/server-card`.

    Redirects are never followed, including on a supplied `http_client`: a 3xx
    response is an `http_error`. A custom transport that follows redirects
    internally would defeat this. Pass `etag` from a previous result to send
    `If-None-Match`; a 304 returns a result whose `card` is `None`.

    Raises:
        ServerCardError: If the URL is not HTTPS (HTTP is allowed on loopback
            hosts), the response is not 2xx or 304, or the card is invalid.
        httpx2.HTTPError: If the request fails.
    """
    response = await _get(url, MCP_SERVER_CARD_MEDIA_TYPE, http_client, etag)
    new_etag = response.headers.get("ETag", etag)
    if response.status_code == 304:
        return ServerCardResult(url=url, card=None, etag=new_etag)
    card = _parse(ServerCard, response)
    trusted = _origin(response.url) if response.url.scheme == "https" else None
    return ServerCardResult(url=url, card=card, etag=new_etag, trusted_origin=trusted)


async def fetch_ai_catalog(
    domain_or_url: str, *, http_client: httpx2.AsyncClient | None = None, etag: str | None = None
) -> AICatalogResult:
    """Fetch and validate an AI Catalog.

    A bare domain (`example.com`) or an origin (`https://example.com`) resolves
    to its `/.well-known/ai-catalog.json`; any other URL is fetched as is.
    Redirects and `etag` behave as in `fetch_server_card`.

    Raises:
        ServerCardError: If the URL is not HTTPS (HTTP is allowed on loopback
            hosts), the response is not 2xx or 304, or the catalog is invalid.
        httpx2.HTTPError: If the request fails.
    """
    url = domain_or_url if "://" in domain_or_url else f"https://{domain_or_url}"
    if _checked_url(url).path == "/":
        url = urljoin(url, AI_CATALOG_WELL_KNOWN_PATH)
    response = await _get(url, AI_CATALOG_MEDIA_TYPE, http_client, etag)
    new_etag = response.headers.get("ETag", etag)
    if response.status_code == 304:
        return AICatalogResult(url=url, catalog=None, etag=new_etag)
    return AICatalogResult(url=url, catalog=_parse(AICatalog, response), etag=new_etag)


async def discover_server_cards(
    catalog: AICatalog, *, catalog_url: str | None = None, http_client: httpx2.AsyncClient | None = None
) -> list[DiscoveredServerCard]:
    """Load the Server Card entries of `catalog`, one result per entry.

    `url` entries are fetched with `fetch_server_card` (relative URLs resolve
    against `catalog_url`); inline `data` entries are validated and never
    trusted. A failing entry is reported in its result's `error`. A supplied
    `http_client` sends its configured headers and auth to every card URL the
    catalog lists, so don't pass one carrying credentials for untrusted catalogs.
    """
    results: list[DiscoveredServerCard] = []
    for entry in catalog.entries:
        if entry.media_type != MCP_SERVER_CARD_MEDIA_TYPE:
            continue
        try:
            if entry.url is None:
                results.append(DiscoveredServerCard(entry.identifier, card=_validate(ServerCard, entry.data)))
            else:
                url = urljoin(catalog_url, entry.url) if catalog_url else entry.url
                fetched = await fetch_server_card(url, http_client=http_client)
                results.append(DiscoveredServerCard(entry.identifier, fetched.card, fetched.trusted_origin))
        except (ServerCardError, httpx2.HTTPError) as error:
            results.append(DiscoveredServerCard(entry.identifier, error=error))
    return results


def trusted_extensions_info(
    remote: Remote, remote_url: str, trusted_origin: str | None
) -> dict[str, dict[str, JsonValue]] | None:
    """Return `remote.extensions_info` only if it may inform security decisions.

    `remote_url` is the remote's URL after variable substitution. Its origin must
    equal `trusted_origin`, the origin of the HTTPS response the card came from
    (`ServerCardResult.trusted_origin`).
    """
    if trusted_origin is None:
        return None
    try:
        origin = _origin(httpx2.URL(remote_url))
    except httpx2.InvalidURL:
        return None
    return remote.extensions_info if origin == trusted_origin else None


async def _get(url: str, accept: str, http_client: httpx2.AsyncClient | None, etag: str | None) -> httpx2.Response:
    target = _checked_url(url)
    headers = {"Accept": f"{accept}, application/json"}
    if etag is not None:
        headers["If-None-Match"] = etag
    if http_client is None:
        async with create_mcp_http_client() as client:
            response = await client.get(target, headers=headers, follow_redirects=False)
    else:
        response = await http_client.get(target, headers=headers, follow_redirects=False)
    if response.status_code != 304 and not response.is_success:
        raise ServerCardError("http_error", f"GET {url} returned {response.status_code}", status=response.status_code)
    return response


def _checked_url(url: str) -> httpx2.URL:
    try:
        parsed = httpx2.URL(url)
    except httpx2.InvalidURL:
        raise ServerCardError("insecure_url", f"Invalid URL: {url!r}") from None
    if parsed.scheme == "https" or (parsed.scheme == "http" and parsed.host in _LOOPBACK_HOSTS):
        return parsed
    raise ServerCardError("insecure_url", f"Server Cards must be fetched over HTTPS: {url!r}")


def _origin(url: httpx2.URL) -> str:
    return f"{url.scheme}://{url.netloc.decode('ascii')}"


def _parse(model: type[_ModelT], response: httpx2.Response) -> _ModelT:
    try:
        return model.model_validate_json(response.content)
    except ValidationError as error:
        raise ServerCardError("invalid_document", str(error)) from None


def _validate(model: type[_ModelT], data: object) -> _ModelT:
    try:
        return model.model_validate(data)
    except ValidationError as error:
        raise ServerCardError("invalid_document", str(error)) from None
