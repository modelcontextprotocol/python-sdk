"""Parses, compares and validates URLs."""

import ipaddress
import re
import socket
from collections.abc import Sequence
from typing import Literal
from urllib.parse import unquote, urlsplit

import httpx2

from mcp.client.oauth._errors import OAuthError


def parse_url(url: str) -> httpx2.URL:
    try:
        parsed, parts = httpx2.URL(url), urlsplit(url)  # `urlsplit` rejects some hosts and ports that httpx2 accepts.
        # Allow only the host characters that all URL parsers treat the same way.
        has_plain_host = parsed.host and re.fullmatch(rb"[\w.:-]+", parsed.raw_host) and "\\" not in parts.netloc
        if parsed.scheme in ("http", "https") and has_plain_host and parts.port != 0:
            return parsed
    except (httpx2.InvalidURL, ValueError):
        pass
    raise OAuthError("Expected an http or https URL", reason="invalid_url")


def origin(url: str) -> str:
    parsed = parse_url(url)
    return f"{parsed.scheme}://{parsed.netloc.decode('ascii')}"


def issuers_match(a: str, b: str) -> bool:
    """Compare two issuers as strings, but ignore a trailing slash on an issuer that has no path."""
    shorter, longer = sorted((a, b), key=len)
    return a == b or (longer == f"{shorter}/" and re.fullmatch(r"https?://[^/?#]+", shorter) is not None)


def is_ambiguous(url: str) -> bool:
    """Whether URL parsers could disagree about the host or path of `url`."""
    parts = urlsplit(url)
    return bool(
        re.search(r"[\s#]", url)
        or "@" in parts.netloc
        or not parts.netloc.isascii()
        or "\\" in unquote(parts.netloc + parts.path)
        or {".", ".."} & set(unquote(parts.path).split("/"))
    )


def canonical_resource(server_url: str) -> str:
    """Return the resource identifier (RFC 8707) of an MCP server."""
    resource = str(parse_url(server_url).copy_with(userinfo=b"", fragment=None))
    if is_ambiguous(resource):
        raise OAuthError("The MCP server URL has a backslash or dot segment", reason="unsafe_url")
    return resource


def resource_matches(resource: str, server_url: str, *, allow_broader: bool = True) -> bool:
    """Whether `resource` is `server_url`. `allow_broader` also accepts that URL without its query, and its origin."""
    try:
        if origin(resource) != origin(server_url) or is_ambiguous(resource):
            return False
    except OAuthError:  # A resource may be any URI.
        return False
    path, query = _path_and_query(parse_url(server_url))
    published = _path_and_query(parse_url(resource))
    return published == (path, query) or (allow_broader and published in [(path, []), ([], [])])


def is_https_or_loopback(url: str) -> bool:
    return parse_url(url).scheme == "https" or _address_type(url) == "loopback"


def check_discovered_url(url: str, configured_urls: Sequence[str]) -> None:
    """Check a URL that a server supplied.

    Unspecified addresses are always refused. Unless the URL has a configured origin, it must be HTTPS or loopback,
    and its address must be public or of the same type as a configured URL's.
    """
    if parse_url(url).userinfo:
        raise OAuthError("Refusing an OAuth URL that contains credentials", reason="unsafe_url")
        address_type = _address_type(url)
    if address_type == "unspecified":
        raise OAuthError(f"Refusing the unspecified address {origin(url)}", reason="unsafe_url")
    if origin(url) in map(origin, configured_urls):
        return
    if address_type not in ("public", *map(_address_type, configured_urls)):
        raise OAuthError(f"Refusing the private address {origin(url)}", reason="unsafe_url")
    if not is_https_or_loopback(url):
        raise OAuthError(f"Refusing {origin(url)} because it is not HTTPS", reason="unsafe_url")


def _path_and_query(url: httpx2.URL) -> tuple[list[str], list[tuple[str, str]]]:
    segments = urlsplit(str(url)).path.rstrip("/").split("/")[1:]
    return [unquote(segment) for segment in segments], url.params.multi_items()


def _address_type(url: str) -> Literal["public", "loopback", "link_local", "private", "unspecified"]:
    """Classify the host of `url`. Names are not resolved, so all but `localhost` count as public."""
    host = parse_url(url).raw_host.decode("ascii").rstrip(".")
    if host == "localhost" or host.endswith(".localhost"):
        return "loopback"
    try:
        # `inet_aton` also reads short and hexadecimal IPv4 addresses, as the system resolver does.
        address = ipaddress.ip_address(host if ":" in host else socket.inet_aton(host))
    except (OSError, ValueError):
        return "public"
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
        address = address.ipv4_mapped
    if address.is_unspecified:
        return "unspecified"
    if address.is_loopback:
        return "loopback"
    if address.is_link_local:
        return "link_local"
    return "public" if address.is_global else "private"
