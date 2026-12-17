"""Builds the authorization request, and validates the authorization response."""

import base64
import hashlib
import secrets
import time
from collections.abc import Mapping, Sequence
from urllib.parse import parse_qs, parse_qsl, quote, unquote, unquote_plus, urlencode, urlsplit

from mcp.client.oauth import _clients, _http
from mcp.client.oauth._errors import AuthorizationFailedError, OAuthError
from mcp.client.oauth._models import AuthorizationServerMetadata, Discovery, PendingAuthorization, RegisteredClient
from mcp.client.oauth._settings import StepContext, build_redirect_uri
from mcp.client.oauth._utils import scope_param, without_none

AUTHORIZATION_LIFETIME_SECONDS = 30 * 60


def build_request(
    ctx: StepContext,
    discovery: Discovery,
    client: RegisteredClient,
    scopes: Sequence[str],
    params: Mapping[str, str | None],
) -> PendingAuthorization:
    server = discovery.authorization_server
    _clients.check_issuer(ctx, server, client)
    _clients.check_assertion_provider(ctx, client)
    if not server.authorization_endpoint:
        message = f"{server.issuer!r:.200} has no authorization endpoint"
        raise OAuthError(message, reason="no_authorization_endpoint")
    _check_pkce_support(ctx, server)
    if client.kind == "metadata_document" and not _clients.can_share_redirect_uri(ctx, server):
        raise OAuthError(_clients.ISS_NOT_ADVERTISED, reason="iss_not_advertised")
    if params.get("resource") is not None:
        raise OAuthError("Use ServerSettings(resource=...) to change the resource", reason="invalid_settings")

    state = secrets.token_urlsafe(32)
    code_verifier = secrets.token_urlsafe(64)
    redirect_uri = build_redirect_uri(ctx.settings, server.issuer, metadata_document=client.kind == "metadata_document")
    required = {
        "response_type": "code",
        "client_id": client.client_id,
        "redirect_uri": redirect_uri,
        "scope": scope_param(scopes),
        "code_challenge": _code_challenge(code_verifier),
        "code_challenge_method": "S256",
        "state": state,  # Keep this last, so that the flow fails if a browser truncates the URL.
    }
    optional = {"resource": discovery.resource, **ctx.settings.authorization_params, **params}
    if "offline_access" in scopes and "prompt" not in parse_qs(server.authorization_endpoint.partition("?")[2]):
        optional.setdefault("prompt", "consent")  # OpenID Connect Core, section 11.
    if reserved := sorted(optional.keys() & required.keys()):
        message = f"You can't override these authorization parameters: {', '.join(reserved)}"
        raise OAuthError(message, reason="invalid_settings")

    return PendingAuthorization(
        url=_add_query(server.authorization_endpoint, optional | required),
        state=state,
        code_verifier=code_verifier,
        discovery=discovery,
        client=_clients.without_credentials(ctx, client),
        redirect_uri=redirect_uri,
        scopes=tuple(scopes),
        expires_at=time.time() + AUTHORIZATION_LIFETIME_SECONDS,
    )


def callback_params(callback_url: str) -> dict[str, str]:
    try:
        pairs = parse_qsl(urlsplit(callback_url).query, keep_blank_values=True)
    except ValueError:
        raise AuthorizationFailedError("callback_url is not a valid URL", reason="invalid_callback") from None
    params = dict(pairs)
    for name, value in pairs:
        if name in ("state", "code", "iss") and value != params[name]:
            raise AuthorizationFailedError(f"The callback has conflicting {name} values", reason="invalid_callback")
    return params


def authorization_code(pending: PendingAuthorization, callback_url: str) -> str:
    """Check that `callback_url` is a successful response to `pending`, and return its authorization code."""
    params = callback_params(callback_url)
    server = pending.discovery.authorization_server
    if not secrets.compare_digest(params.get("state", "").encode(), pending.state.encode()):
        raise AuthorizationFailedError("The callback's state parameter is unknown", reason="unknown_state")
    if time.time() > pending.expires_at:
        raise AuthorizationFailedError("This authorization request has expired", reason="expired")
    # The path identifies the issuer (RFC 9700, section 4.4.2.2). A proxy may have changed the scheme and host.
    if _path(callback_url) != _path(pending.redirect_uri):
        message = f"The callback's path must be {urlsplit(pending.redirect_uri).path!r}"
        raise AuthorizationFailedError(message, reason="redirect_uri_mismatch")
    if "iss" not in params and server.authorization_response_iss_parameter_supported:
        raise AuthorizationFailedError("The callback has no iss parameter", reason="iss_missing")
    if "iss" in params and params["iss"] != server.issuer:
        raise AuthorizationFailedError(f"The callback's iss is not {server.issuer!r:.200}", reason="iss_mismatch")
    if "error" in params or not params.get("code"):
        error_code = _http.error_code(params.get("error"))
        raise AuthorizationFailedError(
            "The authorization request failed" + (f": {error_code!r}" if error_code else ""),
            reason="access_denied" if error_code == "access_denied" else "authorization_refused",
            error_code=error_code,
            description=params.get("error_description"),
        )
    # A web framework may have decoded "%3F" in the path to "?", so the SDK can't tell where the query starts.
    if "?" in urlsplit(callback_url).query:
        raise AuthorizationFailedError("callback_url contains more than one '?'", reason="invalid_callback")
    return params["code"]


def _check_pkce_support(ctx: StepContext, server: AuthorizationServerMetadata) -> None:
    methods = server.code_challenge_methods_supported
    if "S256" in methods or (not methods and ctx.settings.assume_pkce_support):
        return
    message = f"{server.issuer!r:.200} does not advertise PKCE with S256"
    if not methods:
        message += ". If it supports S256, set ServerSettings(assume_pkce_support=True)"
    raise OAuthError(message, reason="pkce_not_advertised")


def _code_challenge(code_verifier: str) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(code_verifier.encode()).digest()).decode().rstrip("=")


def _add_query(endpoint: str, params: Mapping[str, str | None]) -> str:
    """Add `params` to the endpoint's query (RFC 6749, section 3.1), replacing parameters of the same name."""
    endpoint = quote(endpoint, safe="%:/?#[]@!&+,=")
    page, hash_sign, route = endpoint.rpartition("#")  # A hash-routed page reads its parameters from the fragment.
    path, _, query = route.partition("?")
    kept = [pair for pair in query.split("&") if pair and unquote_plus(pair.partition("=")[0]) not in params]
    return f"{page}{hash_sign}{path}?" + "&".join([*kept, urlencode(without_none(params))])


def _path(url: str) -> str:
    return unquote(urlsplit(url).path).rstrip("/")
