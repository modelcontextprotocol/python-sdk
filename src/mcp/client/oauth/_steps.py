"""The steps of MCP authorization, without storage."""

import time
from collections.abc import Sequence

from mcp.client.oauth import _authorization_endpoint, _clients, _discovery, _registration, _token_endpoint
from mcp.client.oauth._challenge import is_step_up, step_up_scopes
from mcp.client.oauth._errors import (
    AuthorizationFailedError,
    AuthorizationRequiredError,
    OAuthError,
    OAuthUnavailableError,
    convert_error,
)
from mcp.client.oauth._models import Discovery, PendingAuthorization, RegisteredClient, Tokens
from mcp.client.oauth._settings import StepContext
from mcp.client.oauth._urls import issuers_match
from mcp.client.oauth._utils import scope_param

# A server may reject a Client ID Metadata Document because it can't fetch it. Treat that as an outage for this long.
_METADATA_DOCUMENT_OUTAGE_SECONDS = 60 * 60


class OAuthSteps:
    """One method for each step of MCP authorization. The methods store nothing, and never call each other.

    To change what `OAuthApp` does, override methods in a subclass and pass an instance as `steps`. One instance
    handles all users and MCP servers. If you store and refresh tokens yourself, call the methods directly.

    Methods that take `params` add them to the OAuth request. A value of `None` removes that parameter.
    """

    async def discover(self, ctx: StepContext, /) -> Discovery:
        """Fetch the MCP server's Protected Resource Metadata and its authorization server's metadata.

        The SDK sends your client credentials to the endpoints that an override returns. Never return endpoints from
        untrusted input, or a cached result that was discovered with different `ctx.settings`.

        Raises:
            OAuthError: The metadata is missing or invalid.
            OAuthUnavailableError: A server is unavailable.
        """
        return await _discovery.discover(ctx)

    async def select_scopes(self, ctx: StepContext, discovery: Discovery, /) -> list[str]:
        """Return the scopes to request. If there are none, the authorization server uses its default scopes."""
        settings = ctx.settings
        if settings.grant:  # There is no user to approve the scopes that the MCP server suggests.
            return list(settings.scopes or ())
        scopes = [
            *_scopes_to_keep(ctx, discovery),
            *(_suggested_scopes(ctx, discovery) if settings.scopes is None else settings.scopes),
            *step_up_scopes(ctx.challenge),
            *ctx.additional_scopes,
        ]
        return list(dict.fromkeys(scopes))

    async def get_client(self, ctx: StepContext, discovery: Discovery, scopes: Sequence[str], /) -> RegisteredClient:
        """Return the client for an authorization code flow.

        This is `ServerSettings.client`, or else your Client ID Metadata Document, or else `ctx.reusable_client`,
        or else a new dynamic registration. To share a registration between users, override this method to return a
        client that you store. To register it, pass `dataclasses.replace(ctx, reusable_client=None)` to `super()`.

        Raises:
            PreRegistrationRequiredError: The SDK can't get a client ID in any of these ways.
        """
        server = discovery.authorization_server
        return (
            _clients.configured_client(ctx, server.issuer)
            or _clients.metadata_document_client_if_supported(ctx, server)
            or ctx.reusable_client
            or await _registration.register(ctx, server, scopes)
        )

    async def start_authorization(
        self,
        ctx: StepContext,
        discovery: Discovery,
        client: RegisteredClient,
        scopes: Sequence[str],
        /,
        **params: str | None,
    ) -> PendingAuthorization:
        """Build the authorization URL to send the user to."""
        return _authorization_endpoint.build_request(ctx, discovery, client, scopes, params)

    async def finish_authorization(
        self, ctx: StepContext, pending: PendingAuthorization, callback_url: str, /, **params: str | None
    ) -> Tokens:
        """Validate the authorization response, and exchange its authorization code for tokens.

        If you call this directly, first check that `pending` belongs to the browser that requested the callback.
        If an override raises, `OAuthApp` doesn't store the new tokens.

        Raises:
            AuthorizationFailedError: The callback is invalid, or the user or authorization server refused.
            OAuthUnavailableError: The token endpoint is unavailable.
        """
        params |= {
            "grant_type": "authorization_code",
            "code": _authorization_endpoint.authorization_code(pending, callback_url),
            "code_verifier": pending.code_verifier,
            "redirect_uri": pending.redirect_uri,
        }
        discovery = pending.discovery
        client = _clients.with_credentials(ctx, pending.client)
        try:
            return await _token_endpoint.request_tokens(
                ctx, discovery.authorization_server, client, params, resource=discovery.resource, scopes=pending.scopes
            )
        except OAuthError as exc:
            if _token_endpoint.is_refusal(exc):
                raise convert_error(exc, AuthorizationFailedError) from None
            raise

    async def refresh(self, ctx: StepContext, tokens: Tokens, /, **params: str | None) -> Tokens:
        """Exchange the refresh token for new tokens, at the token endpoint that issued it.

        A refresh token may be valid only once. If you call this directly, hold a lock until you have stored the
        result. If you override it, don't raise after the refresh has succeeded.

        Raises:
            AuthorizationRequiredError: The authorization server refused. If `error_code` is `"invalid_grant"`,
                `OAuthApp` stops retrying.
            OAuthUnavailableError: The token endpoint is unavailable, or it has been rejecting your Client ID Metadata
                Document for less than an hour, according to `ctx.failure`.
            OAuthError: The authorization server rejected `ServerSettings.client`, so authorizing would also fail.
        """
        if not tokens.refresh_token:
            raise AuthorizationRequiredError("There is no refresh token", reason="no_refresh_token")
        params |= {"grant_type": "refresh_token", "refresh_token": tokens.refresh_token}
        client = _clients.with_credentials(ctx, tokens.client) if tokens.client else None
        try:
            refreshed = await _token_endpoint.request_tokens(
                ctx, tokens.authorization_server, client, params, resource=tokens.resource, scopes=tokens.scopes
            )
        except OAuthError as exc:
            if _token_endpoint.is_refusal(exc):
                raise convert_error(exc, _refresh_error_type(ctx, client, exc)) from None
            raise
        return tokens.model_copy(
            update={
                **dict(refreshed),
                "refresh_token": refreshed.refresh_token or tokens.refresh_token,
                "requested_scopes": tokens.requested_scopes,
                "extra": tokens.extra | refreshed.extra,
            }
        )

    async def request_tokens(
        self,
        ctx: StepContext,
        discovery: Discovery,
        client: RegisteredClient | None,
        scopes: Sequence[str],
        /,
        **params: str | None,
    ) -> Tokens:
        """Request tokens with a grant such as client credentials. `params` has `grant_type` and its parameters.

        Raises:
            OAuthError: The authorization server refused.
            OAuthUnavailableError: The token endpoint is unavailable.
        """
        params = {"scope": scope_param(scopes), **ctx.settings.token_params, **params}
        return await _token_endpoint.request_tokens(
            ctx, discovery.authorization_server, client, params, resource=discovery.resource, scopes=scopes
        )

    async def revoke(self, ctx: StepContext, tokens: Tokens, /) -> bool:
        """Revoke `tokens` (RFC 7009). Return `False` if their authorization server has no revocation endpoint."""
        endpoint = tokens.authorization_server.revocation_endpoint
        if not endpoint:
            return False
        await _token_endpoint.revoke(ctx, endpoint, tokens)
        return True


def _suggested_scopes(ctx: StepContext, discovery: Discovery) -> list[str]:
    scopes = list(ctx.challenge.scopes if ctx.challenge and ctx.challenge.scopes else discovery.scopes)
    # Requesting only `offline_access` would replace the authorization server's default scopes.
    if scopes and "offline_access" in discovery.authorization_server.scopes_supported:
        scopes.append("offline_access")
    return scopes


def _scopes_to_keep(ctx: StepContext, discovery: Discovery) -> Sequence[str]:
    """Return the scopes of the current tokens that the new tokens should have too."""
    tokens = ctx.tokens
    server = discovery.authorization_server
    if tokens is None or not issuers_match(tokens.authorization_server.issuer, server.issuer):
        return ()
    if is_step_up(ctx.challenge) or ctx.additional_scopes:
        return tokens.requested_scopes or tokens.scopes
    if ctx.settings.scopes is not None:
        return ()
    # A scope that is no longer supported could make every new authorization fail.
    supported = {*server.scopes_supported, *discovery.scopes}
    granted = [scope for scope in tokens.requested_scopes if scope in tokens.scopes]
    kept = [scope for scope in granted if scope in supported]
    # Requesting only some of the granted scopes would replace the authorization server's default scopes.
    return kept if kept == granted or _suggested_scopes(ctx, discovery) else ()


def _refresh_error_type(ctx: StepContext, client: RegisteredClient | None, error: OAuthError) -> type[OAuthError]:
    """Choose the error for a refused refresh, by whether authorizing again is likely to help."""
    if error.error_code != "invalid_client" or not (client and _clients.is_still_selected(ctx, client)):
        return AuthorizationRequiredError
    if client.kind != "metadata_document":
        return OAuthError
    if ctx.failure and ctx.failure.error_code == "invalid_client":
        if time.time() >= ctx.failure.first_failed_at + _METADATA_DOCUMENT_OUTAGE_SECONDS:
            return AuthorizationRequiredError
    return OAuthUnavailableError
