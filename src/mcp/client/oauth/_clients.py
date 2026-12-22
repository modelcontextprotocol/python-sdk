"""Finds the clients that the application configured, and keeps their credentials out of the store."""

from mcp.client.oauth._errors import AuthorizationRequiredError, OAuthError
from mcp.client.oauth._models import AuthorizationServerMetadata, RegisteredClient
from mcp.client.oauth._settings import StepContext, allows_issuer, configured_endpoints
from mcp.client.oauth._urls import issuers_match

SECRET_METHODS = ("client_secret_post", "client_secret_basic")
ISS_NOT_ADVERTISED = (
    "The SDK can't use client_metadata_url, because the authorization server does not advertise iss (RFC 9207). "
    "If you trust the MCP server, you can set ServerSettings(allow_fixed_redirect_uri=True) to use it anyway"
)


def configured_client(ctx: StepContext, issuer: str) -> RegisteredClient | None:
    """Return the client that the application set with `client` or `client_registration`, if any."""
    if ctx.settings.client_registration == "metadata_document":
        return _metadata_document_client(ctx, issuer)
    return ctx.settings.client


def metadata_document_client_if_supported(
    ctx: StepContext, server: AuthorizationServerMetadata
) -> RegisteredClient | None:
    """Return the client for the application's Client ID Metadata Document, if it can be used with `server`."""
    if not ctx.client_metadata_url or ctx.settings.client_registration == "dynamic":
        return None
    if not (server.client_id_metadata_document_supported and can_share_redirect_uri(ctx, server)):
        return None
    client = _metadata_document_client(ctx, server.issuer)
    methods = server.token_endpoint_auth_methods_supported
    if methods and client.token_endpoint_auth_method not in methods and server.registration_endpoint:
        return None
    return client


def can_share_redirect_uri(ctx: StepContext, server: AuthorizationServerMetadata) -> bool:
    """Whether `server` can use a Client ID Metadata Document's redirect URI, which is the same for every issuer."""
    return server.authorization_response_iss_parameter_supported or ctx.settings.allow_fixed_redirect_uri


def check_issuer(ctx: StepContext, server: AuthorizationServerMetadata, client: RegisteredClient | None) -> None:
    """Raise if `client` or the settings belong to a different authorization server."""
    if not allows_issuer(ctx.settings, server.issuer) or (client and not issuers_match(client.issuer, server.issuer)):
        raise OAuthError(f"The client or settings are not for {server.issuer!r:.200}", reason="client_issuer_mismatch")


def check_assertion_provider(ctx: StepContext, client: RegisteredClient) -> None:
    """Raise if `client` has an `assertion_provider` that `with_credentials` couldn't restore."""
    configured = _find_in_settings(ctx, client)
    if client.assertion_provider and not (configured and configured.assertion_provider):
        message = "An assertion_provider can't be stored, so pass its client as ServerSettings(client=...)"
        raise OAuthError(message, reason="invalid_settings")


def is_still_selected(ctx: StepContext, client: RegisteredClient) -> bool:
    """Whether a new authorization would use `client` too."""
    if ctx.settings.client:
        return client.client_id == ctx.settings.client.client_id
    return client.client_id == ctx.client_metadata_url and ctx.settings.client_registration != "dynamic"


def without_credentials(ctx: StepContext, client: RegisteredClient) -> RegisteredClient:
    """Remove the credentials that `with_credentials` can restore from the application's settings."""
    return client.model_copy(
        update={
            "client_secret": None if _find_in_settings(ctx, client) else client.client_secret,
            "assertion_provider": None,
            "token_endpoint_auth_method": _auth_method(client),
        }
    )


def with_credentials(ctx: StepContext, stored: RegisteredClient) -> RegisteredClient:
    """Add the application's current credentials to a client that `without_credentials` returned."""
    if stored.client_secret or stored.assertion_provider:
        return stored
    if client := _find_in_settings(ctx, stored):
        method = client.token_endpoint_auth_method
        if method is None and stored.token_endpoint_auth_method in SECRET_METHODS:
            method = stored.token_endpoint_auth_method
        return client.model_copy(update={"token_endpoint_auth_method": method, "metadata": stored.metadata})
    if stored.token_endpoint_auth_method == "none":
        return stored
    raise AuthorizationRequiredError("The client's credentials are no longer configured", reason="settings_changed")


def _auth_method(client: RegisteredClient) -> str | None:
    """Return how `client` authenticates, or `None` if it has a secret but no `token_endpoint_auth_method`."""
    if client.assertion_provider:
        return "private_key_jwt"
    return client.token_endpoint_auth_method if client.client_secret else "none"


def _find_in_settings(ctx: StepContext, stored: RegisteredClient) -> RegisteredClient | None:
    if stored.kind == "metadata_document" and stored.client_id == ctx.client_metadata_url:
        return _metadata_document_client(ctx, stored.issuer)
    client = ctx.settings.client
    if client is None or (client.kind, client.client_id) != (stored.kind, stored.client_id):
        return None
    # Endpoints that were configured for one client must not receive the credentials of another.
    if stored.metadata and configured_endpoints(stored) != configured_endpoints(client):
        return None
    return client if issuers_match(client.issuer, stored.issuer) else None


def _metadata_document_client(ctx: StepContext, issuer: str) -> RegisteredClient:
    if not ctx.client_metadata_url:
        message = 'client_registration="metadata_document" needs client_metadata_url='
        raise OAuthError(message, reason="invalid_settings")
    return RegisteredClient(
        kind="metadata_document",
        issuer=issuer,
        client_id=ctx.client_metadata_url,
        assertion_provider=ctx.assertion_provider,
        token_endpoint_auth_method="private_key_jwt" if ctx.assertion_provider else "none",
    )
