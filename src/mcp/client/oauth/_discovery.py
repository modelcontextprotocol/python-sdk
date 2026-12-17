"""Fetches Protected Resource Metadata (RFC 9728) and authorization server metadata (RFC 8414)."""

from collections.abc import Sequence
from typing import Any
from urllib.parse import urlsplit

from mcp_types import CLIENT_CAPABILITIES_META_KEY, PROTOCOL_VERSION_META_KEY
from mcp_types.version import LATEST_MODERN_VERSION
from pydantic import Field

from mcp.client.oauth import _http
from mcp.client.oauth._challenge import Challenge
from mcp.client.oauth._errors import OAuthError
from mcp.client.oauth._models import AuthorizationServerMetadata, Discovery, Document
from mcp.client.oauth._settings import ServerSettings, StepContext, allows_issuer, check_https, configured_issuer
from mcp.client.oauth._telemetry import log_fields, logger
from mcp.client.oauth._urls import (
    canonical_resource,
    check_discovered_url,
    is_ambiguous,
    issuers_match,
    origin,
    parse_url,
    resource_matches,
)
from mcp.shared.inbound import MCP_METHOD_HEADER, MCP_PROTOCOL_VERSION_HEADER


class _ResourceMetadata(Document):
    resource: str
    authorization_servers: list[str] = Field(min_length=1)
    scopes_supported: tuple[str, ...] = ()


async def discover(ctx: StepContext) -> Discovery:
    settings = ctx.settings
    check_https(settings, ctx.server_url)
    if issuer := configured_issuer(settings):
        check_https(settings, issuer)
    resource = settings.resource or canonical_resource(ctx.server_url)
    if settings.client and settings.client.metadata:
        return Discovery(authorization_server=settings.client.metadata, resource=resource)

    # Some servers give their metadata URL and scopes only in a challenge.
    has_metadata_url = ctx.challenge and ctx.challenge.resource_metadata_url
    requested_challenge = None if has_metadata_url else await _request_challenge(ctx)
    challenge = requested_challenge or ctx.challenge

    scopes = requested_challenge.scopes if requested_challenge else ()
    if metadata := await _find_resource_metadata(ctx, challenge):
        resource = settings.resource or _validated_resource(ctx, metadata)
        issuer = settings.issuer or _select_issuer(settings, metadata)
        supported = tuple(" ".join(metadata.scopes_supported).split())  # An entry with a space is several scopes.
        if ctx.tokens and not challenge:  # The first authorization's challenge may have asked for fewer scopes.
            requested = set(ctx.tokens.requested_scopes)
            scopes = tuple(scope for scope in supported if scope in requested)
        scopes = scopes or supported
    elif not (settings.issuer or allows_issuer(settings, origin(ctx.server_url))):
        message = "The MCP server lists no issuer. To use your client's issuer anyway, set ServerSettings(issuer=...)"
        raise OAuthError(message, reason="issuer_not_listed")

    server = await _fetch_server_metadata(ctx, issuer) if issuer else await _legacy_server_metadata(ctx, challenge)
    return Discovery(authorization_server=server, resource=resource, scopes=scopes)


async def _request_challenge(ctx: StepContext) -> Challenge | None:
    """Send the MCP server a request without a token."""
    meta: dict[str, Any] = {PROTOCOL_VERSION_META_KEY: LATEST_MODERN_VERSION, CLIENT_CAPABILITIES_META_KEY: {}}
    message = {"jsonrpc": "2.0", "id": 0, "method": "server/discover", "params": {"_meta": meta}}
    headers = {
        "Accept": "application/json, text/event-stream",
        MCP_PROTOCOL_VERSION_HEADER: LATEST_MODERN_VERSION,
        MCP_METHOD_HEADER: "server/discover",
    }
    response = await _http.send(
        ctx.http_client_factory, "POST", ctx.server_url, headers=headers, json=message, read_body=False
    )
    if response.status_code in (429, 502, 503, 504):  # Not 500, which an older server may send for an unknown method.
        raise _http.outage_error(response, "Discovery")
    return Challenge.from_response(response, ctx.server_url)


async def _find_resource_metadata(ctx: StepContext, challenge: Challenge | None) -> _ResourceMetadata | None:
    body = None
    if challenge and (url := _challenge_metadata_url(challenge)):
        _check_url(ctx, url)
        body = await _fetch_first(ctx, [url], "authorization_servers")
    body = body or await _fetch_first(ctx, _well_known_resource_urls(ctx.server_url), "authorization_servers")
    if body:
        return _http.parse(_ResourceMetadata, body)
    return None if challenge else _resource_metadata_from_tokens(ctx)


def _challenge_metadata_url(challenge: Challenge) -> str | None:
    url = challenge.resource_metadata_url or ""
    server = parse_url(challenge.server_url)
    if url.startswith(f"http://{server.netloc.decode()}/"):  # A server behind a TLS proxy may not know its scheme.
        return server.scheme + url.removeprefix("http")
    return url if "://" in url else None


def _well_known_resource_urls(server_url: str) -> list[str]:
    parts = urlsplit(server_url)
    root = f"{origin(server_url)}/.well-known/oauth-protected-resource"
    with_path = root if parts.path == "/" else root + parts.path
    return [f"{with_path}?{parts.query}", with_path, root] if parts.query else [with_path, root]


def _resource_metadata_from_tokens(ctx: StepContext) -> _ResourceMetadata | None:
    """Reuse the result of an earlier discovery, for an MCP server that sends a challenge only for some requests."""
    tokens = ctx.tokens
    if not tokens or not tokens.resource or issuers_match(tokens.authorization_server.issuer, origin(ctx.server_url)):
        return None
    return _ResourceMetadata(
        resource=tokens.resource,
        authorization_servers=[tokens.authorization_server.issuer],
        scopes_supported=tokens.requested_scopes,
    )


def _validated_resource(ctx: StepContext, metadata: _ResourceMetadata) -> str:
    # A grant has no user to approve a token that may also be valid at other servers on this origin.
    if not resource_matches(metadata.resource, ctx.server_url, allow_broader=not ctx.settings.grant):
        message = (
            "The Protected Resource Metadata is for a different resource. "
            "To choose the resource yourself, set resource= in ServerSettings or ClientCredentialsAuth"
        )
        raise OAuthError(message, reason="resource_mismatch")
    return metadata.resource


def _select_issuer(settings: ServerSettings, metadata: _ResourceMetadata) -> str:
    for issuer in metadata.authorization_servers:
        if allows_issuer(settings, issuer):
            return issuer
    message = (
        f"The MCP server lists {metadata.authorization_servers[0]!r:.200}, not your client's issuer. "
        "To use your client's issuer anyway, set ServerSettings(issuer=...)"
    )
    raise OAuthError(message, reason="issuer_not_listed")


async def _fetch_server_metadata(ctx: StepContext, issuer: str) -> AuthorizationServerMetadata:
    _check_url(ctx, issuer)
    if is_ambiguous(issuer) or not issuer.isascii():  # A person has to be able to tell issuers apart.
        raise OAuthError(f"{issuer!a:.200} is not a valid issuer URL", reason="unsafe_url")
    root = origin(issuer)
    path = urlsplit(issuer).path.rstrip("/")
    urls = [
        f"{root}/.well-known/oauth-authorization-server{path}",
        f"{root}/.well-known/openid-configuration{path}",
        f"{root}{path}/.well-known/openid-configuration",
    ]
    if body := await _fetch_first(ctx, urls, "token_endpoint"):
        return _parse_server_metadata(ctx, issuer, body)
    raise OAuthError(f"{issuer!r:.200} publishes no authorization server metadata", reason="metadata_not_found")


async def _legacy_server_metadata(ctx: StepContext, challenge: Challenge | None) -> AuthorizationServerMetadata:
    """Treat the MCP server's origin as the authorization server, as the 2025-03-26 specification does."""
    root = origin(ctx.server_url)
    if body := await _fetch_first(ctx, [f"{root}/.well-known/oauth-authorization-server"], "token_endpoint"):
        return _parse_server_metadata(ctx, root, body)
    if challenge and challenge.resource_metadata_url:
        raise OAuthError("The MCP server's Protected Resource Metadata is missing", reason="metadata_not_found")
    used_default_endpoints = ctx.tokens and ctx.tokens.authorization_server.token_endpoint == f"{root}/token"
    if not (challenge or used_default_endpoints):
        message = "The MCP server publishes no OAuth metadata and did not ask for authorization. Check its URL"
        raise OAuthError(message, reason="metadata_not_found")
    return AuthorizationServerMetadata(
        issuer=root,
        authorization_endpoint=f"{root}/authorize",
        token_endpoint=f"{root}/token",
        registration_endpoint=f"{root}/register",
        code_challenge_methods_supported=("S256",),  # That specification's flow always uses PKCE.
    )


def _parse_server_metadata(ctx: StepContext, issuer: str, body: dict[str, Any]) -> AuthorizationServerMetadata:
    server = _http.parse(AuthorizationServerMetadata, body)
    _check_url(ctx, server.token_endpoint)
    if server.authorization_endpoint:
        _check_url(ctx, server.authorization_endpoint)
    return server.model_copy(
        update={
            "issuer": _validated_issuer(ctx, issuer, server.issuer),
            "registration_endpoint": _optional_endpoint(ctx, server.registration_endpoint),
            "revocation_endpoint": _optional_endpoint(ctx, server.revocation_endpoint),
        }
    )


def _validated_issuer(ctx: StepContext, expected: str, published: str) -> str:
    if issuers_match(expected, published):
        return published
    message = f"The metadata for {expected!r:.200} has a different issuer, {published!r:.200}"
    if not ctx.settings.skip_issuer_metadata_validation:
        raise OAuthError(message, reason="issuer_mismatch")
    logger.warning("%s", message, extra=log_fields(ctx))
    return expected  # The SDK selects credentials by issuer, so it must not use the published value.


def _optional_endpoint(ctx: StepContext, url: str | None) -> str | None:
    if url is None:
        return None
    try:
        _check_url(ctx, url)
    except OAuthError as exc:
        logger.warning("Ignoring an optional OAuth endpoint: %s", exc, extra=log_fields(ctx))
        return None
    return url


def _check_url(ctx: StepContext, url: str) -> None:
    issuer = configured_issuer(ctx.settings)
    check_discovered_url(url, [ctx.server_url, issuer] if issuer else [ctx.server_url])


async def _fetch_first(ctx: StepContext, urls: Sequence[str], required_field: str) -> dict[str, Any] | None:
    """Return the first JSON object that has `required_field`. If there is none and a URL was unavailable, raise."""
    outage = None
    for url in dict.fromkeys(urls):
        response = await _http.send(ctx.http_client_factory, "GET", url)
        body = _http.json_object(response)
        if response.is_success and required_field in body:
            return body
        if _http.is_outage(response):
            outage = _http.outage_error(response, "Discovery")
    if outage:
        raise outage
    return None
