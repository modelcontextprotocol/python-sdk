"""Dynamic Client Registration (RFC 7591)."""

from collections.abc import Sequence
from urllib.parse import urlsplit

from mcp.client.oauth import _http
from mcp.client.oauth._clients import ISS_NOT_ADVERTISED, SECRET_METHODS, can_share_redirect_uri
from mcp.client.oauth._errors import OAuthError, PreRegistrationRequiredError, convert_error
from mcp.client.oauth._models import AuthorizationServerMetadata, RegisteredClient
from mcp.client.oauth._settings import StepContext, build_redirect_uri
from mcp.client.oauth._utils import scope_param, without_none

_PRE_REGISTRATION_REQUIRED = (
    "The authorization server does not allow Dynamic Client Registration. "
    "Pre-register a client and pass it as ServerSettings(client=...)"
)


async def register(ctx: StepContext, server: AuthorizationServerMetadata, scopes: Sequence[str]) -> RegisteredClient:
    redirect_uri = build_redirect_uri(ctx.settings, server.issuer)
    if not server.registration_endpoint:
        raise _pre_registration_required(ctx, OAuthError(reason="registration_not_supported"), server, redirect_uri)

    is_web = urlsplit(redirect_uri).scheme == "https"
    request = {
        "client_name": ctx.client_name,
        "redirect_uris": [redirect_uri],
        "application_type": "web" if is_web else "native",
        "grant_types": ["authorization_code", "refresh_token"],
        "response_types": ["code"],
        "token_endpoint_auth_method": _preferred_auth_method(server, can_keep_secret=is_web),
        "scope": scope_param(scopes),
        **ctx.settings.registration_params,
    }
    response = await _http.send(
        ctx.http_client_factory, "POST", server.registration_endpoint, json=without_none(request)
    )
    try:
        _http.raise_for_error(response, "Registration", "registration_refused")
    except OAuthError as exc:
        if response.status_code in (401, 403, 404):
            raise _pre_registration_required(ctx, exc, server, redirect_uri) from None
        raise

    body = _http.json_object(response)
    fields = {
        "kind": "dynamic",
        "issuer": server.issuer,
        "client_id": body.pop("client_id", None),
        "client_secret": body.pop("client_secret", None),
        "client_secret_expires_at": body.pop("client_secret_expires_at", None) or None,  # 0 means never.
        "token_endpoint_auth_method": body.get("token_endpoint_auth_method", request["token_endpoint_auth_method"]),
        "extra": {name: value for name, value in body.items() if name not in request or name == "scope"},
    }
    return _http.parse(RegisteredClient, fields)


def _preferred_auth_method(server: AuthorizationServerMetadata, *, can_keep_secret: bool) -> str | None:
    methods = (*SECRET_METHODS, "none") if can_keep_secret else ("none", *SECRET_METHODS)
    return next((method for method in methods if method in server.token_endpoint_auth_methods_supported), None)


def _pre_registration_required(
    ctx: StepContext, cause: OAuthError, server: AuthorizationServerMetadata, redirect_uri: str
) -> PreRegistrationRequiredError:
    message = _PRE_REGISTRATION_REQUIRED
    has_document = ctx.client_metadata_url and server.client_id_metadata_document_supported
    if has_document and not can_share_redirect_uri(ctx, server):
        message += f". {ISS_NOT_ADVERTISED}"
    error = convert_error(cause, PreRegistrationRequiredError, message)
    error.issuer = server.issuer
    error.redirect_uri = redirect_uri
    return error
