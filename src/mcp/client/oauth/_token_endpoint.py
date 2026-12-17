"""Sends requests with client authentication to the token and revocation endpoints."""

import base64
import math
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import quote

import httpx2

from mcp.client.oauth import _clients, _http
from mcp.client.oauth._errors import OAuthError, OAuthUnavailableError, wrap_errors
from mcp.client.oauth._models import AuthorizationServerMetadata, RegisteredClient, Tokens
from mcp.client.oauth._settings import StepContext
from mcp.client.oauth._utils import without_none

_CLIENT_ERROR_CODES = ("invalid_client", "unauthorized_client")
_JWT_ASSERTION_TYPE = "urn:ietf:params:oauth:client-assertion-type:jwt-bearer"
_STORED_METADATA_FIELDS = {"issuer", "token_endpoint", "revocation_endpoint", "token_endpoint_auth_methods_supported"}


@dataclass(frozen=True, repr=False)
class _Credentials:
    """One way to authenticate a client."""

    method: str
    form: Mapping[str, str]
    headers: Mapping[str, str] = field(default_factory=dict[str, str])


async def request_tokens(
    ctx: StepContext,
    server: AuthorizationServerMetadata,
    client: RegisteredClient | None,
    params: Mapping[str, str | None],
    *,
    resource: str | None,
    scopes: Sequence[str],
) -> Tokens:
    issued_at = time.time()
    form = without_none({"resource": resource, **ctx.settings.token_params, **params})
    response, method = await _post(ctx, server, client, server.token_endpoint, form)
    body = _successful_body(response)
    if client:
        client = _clients.without_credentials(ctx, client.model_copy(update={"token_endpoint_auth_method": method}))

    granted = body.pop("scope", scopes)
    fields = {
        "access_token": body.pop("access_token", None),
        "refresh_token": body.pop("refresh_token", None),
        "token_type": body.pop("token_type", "Bearer"),
        "issued_at": issued_at,
        "expires_at": _expires_at(issued_at, body.pop("expires_in", None)),
        "scopes": granted.split() if isinstance(granted, str) else granted,
        "requested_scopes": scopes,
        "authorization_server": server.model_dump(include=_STORED_METADATA_FIELDS),
        "resource": resource,
        "client": client,
        "extra": body,
    }
    return _http.parse(Tokens, fields)


def is_refusal(error: OAuthError) -> bool:
    """Whether `request_tokens` raised `error` because the token endpoint responded but issued no tokens."""
    return error.reason in ("client_rejected", "token_request_refused", "invalid_response")


async def revoke(ctx: StepContext, endpoint: str, tokens: Tokens) -> None:
    client = _clients.with_credentials(ctx, tokens.client) if tokens.client else None
    form = {
        "token": tokens.refresh_token or tokens.access_token,
        "token_type_hint": "refresh_token" if tokens.refresh_token else "access_token",
    }
    response, _ = await _post(ctx, tokens.authorization_server, client, endpoint, form)
    _http.raise_for_error(response, "Revocation", "revocation_refused")


async def _post(
    ctx: StepContext,
    server: AuthorizationServerMetadata,
    client: RegisteredClient | None,
    url: str,
    form: Mapping[str, str],
) -> tuple[httpx2.Response, str]:
    """Try each way to authenticate `client` until one is accepted. Return the response and the method."""
    _clients.check_issuer(ctx, server, client)
    rejections: list[tuple[httpx2.Response, str]] = []
    for credentials in await _credentials_to_try(server, client):
        response = await _http.send(
            ctx.http_client_factory,
            "POST",
            url,
            headers=credentials.headers,
            data={**form, **credentials.form},
            timeout=ctx.settings.token_timeout,
        )
        if _http.json_object(response).get("error") not in (*_CLIENT_ERROR_CODES, "invalid_request"):
            return response, credentials.method
        rejections.append((response, credentials.method))
    return rejections[0]


async def _credentials_to_try(
    server: AuthorizationServerMetadata, client: RegisteredClient | None
) -> list[_Credentials]:
    if client is None:
        return [_Credentials("none", {})]
    client_id = {"client_id": client.client_id}
    if client.assertion_provider:
        with wrap_errors("assertion_provider", OAuthUnavailableError, "assertion_provider_failed"):
            assertion = await client.assertion_provider(server.issuer)
        form = {**client_id, "client_assertion_type": _JWT_ASSERTION_TYPE, "client_assertion": assertion}
        return [_Credentials("private_key_jwt", form)]
    if not client.client_secret or client.token_endpoint_auth_method == "none":
        return [_Credentials("none", client_id)]

    post = [_Credentials("client_secret_post", {**client_id, "client_secret": client.client_secret})]
    header = _basic_header(client.client_id, client.client_secret)
    # Some servers reject `client_id` in the body of a Basic request, and others require it.
    basic = [_Credentials("client_secret_basic", {}, header), _Credentials("client_secret_basic", client_id, header)]
    match client.token_endpoint_auth_method:
        case "client_secret_post":
            return post
        case "client_secret_basic":
            return basic
        case None:  # The metadata lists the server's methods, but not the one that this client was registered with.
            supports_post = "client_secret_post" in server.token_endpoint_auth_methods_supported
            return post + basic if supports_post else basic + post
        case method:
            raise OAuthError(f"Can't send a client secret with {method!r:.50}", reason="unsupported_auth_method")


def _basic_header(client_id: str, client_secret: str) -> dict[str, str]:
    credentials = f"{quote(client_id, safe='')}:{quote(client_secret, safe='')}"  # RFC 6749, section 2.3.1.
    return {"Authorization": f"Basic {base64.b64encode(credentials.encode()).decode()}"}


def _successful_body(response: httpx2.Response) -> dict[str, Any]:
    body = _http.json_object(response)
    # The next two responses usually come from a maintenance page or firewall, so the grant may still be valid.
    if response.is_success and not body:
        raise OAuthUnavailableError("The token response is not a JSON object", reason="server_unavailable")
    if response.status_code in (403, 404) and body.get("error") in (None, response.reason_phrase):
        raise _http.outage_error(response, "The token request")
    reason = "client_rejected" if body.get("error") in _CLIENT_ERROR_CODES else "token_request_refused"
    _http.raise_for_error(response, "The token request", reason)
    return body


def _expires_at(issued_at: float, expires_in: Any) -> float | None:
    try:
        lifetime = float(expires_in)
    except (TypeError, ValueError, OverflowError):
        return None
    return issued_at + lifetime if 0 < lifetime < math.inf else None
