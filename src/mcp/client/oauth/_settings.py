"""The settings for one MCP server, and the context that `OAuthSteps` and grants receive."""

import hashlib
import math
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal
from urllib.parse import urlsplit

import httpx2

from mcp.client.oauth._challenge import Challenge
from mcp.client.oauth._errors import OAuthError
from mcp.client.oauth._models import AssertionProvider, AuthContext, RefreshFailure, RegisteredClient, Tokens
from mcp.client.oauth._urls import is_ambiguous, is_https_or_loopback, issuers_match, origin
from mcp.client.oauth._utils import check_scopes, digest, without_none
from mcp.shared.auth import JWT_BEARER_GRANT_TYPE

ISSUER_HASH = "{issuer_hash}"


@dataclass(frozen=True, kw_only=True)
class GrantContext(AuthContext):
    """The argument to a `grant` function. It describes the token request that the SDK is about to send."""

    issuer: str
    """The issuer URL of the authorization server that receives the request."""
    resource: str
    """The `resource` (RFC 8707) that identifies the MCP server."""
    scopes: tuple[str, ...]
    """The scopes that the SDK requests."""
    client_id: str | None
    """The ID of the client that sends the request, or `None` if your settings have no client."""


Grant = Callable[[GrantContext], Awaitable[Mapping[str, str]]]
"""Returns the `grant_type` and other parameters of a token request that needs no user interaction."""


async def client_credentials(context: GrantContext) -> Mapping[str, str]:
    """The client credentials grant (RFC 6749, section 4.4). Pass this function as `ServerSettings.grant`."""
    return {"grant_type": "client_credentials"}


def jwt_bearer(get_assertion: Callable[[GrantContext], Awaitable[str]]) -> Grant:
    """Return a `ServerSettings.grant` function for the JWT bearer grant (RFC 7523).

    Enterprise-managed authorization and workload identity use this grant.
    """

    async def grant(context: GrantContext) -> Mapping[str, str]:
        return {"grant_type": JWT_BEARER_GRANT_TYPE, "assertion": await get_assertion(context)}

    return grant


def issuer_hash(issuer: str) -> str:
    """Return the value that replaces `{issuer_hash}` in a redirect URI. It is the same in every SDK version."""
    return hashlib.sha256(issuer.rstrip("/").encode()).hexdigest()[:32]


@dataclass(frozen=True, kw_only=True)
class ServerSettings:
    """OAuth settings for one MCP server.

    The SDK trusts these settings. If you use an egress proxy, you can let a customer enter `scopes` and the `issuer`,
    `client_id` and `client_secret` of their own `client`. Never fill other fields from untrusted input. Their issuer
    receives whatever `grant` and `token_params` send, so don't put your own credentials in those.
    """

    client: RegisteredClient | None = None
    """A pre-registered client. The SDK never stores its secret."""
    client_registration: Literal["auto", "metadata_document", "dynamic"] = "auto"
    """How to get a client ID if `client` is unset. `"auto"` prefers your Client ID Metadata Document."""
    registration_params: Mapping[str, Any] = field(default_factory=dict[str, Any], repr=False)
    """Client metadata to add to Dynamic Client Registration requests. A value of `None` removes that field."""
    issuer: str | None = None
    """The authorization server to use instead of those that the MCP server lists."""
    resource: str | None = None
    """The `resource` to request instead of the one in the Protected Resource Metadata.

    If this is unset, the `resource` in the metadata must be the MCP server's URL. Unless `grant` is set, it may also be
    that URL's origin. If someone else runs a server on that origin, set this to the MCP server's URL.
    """
    grant: Grant | None = field(default=None, repr=False)
    """A grant to use instead of the authorization code flow. Requires `scopes`, and either `client` or `issuer`.

    If you use several grant functions for one user and MCP server, give each its own `account`.
    """
    scopes: Sequence[str] | None = None
    """The scopes to request instead of those that the MCP server suggests.

    Step-up authorization can add scopes, unless `grant` is set.
    """
    redirect_uri: str | None = None
    """The redirect URI to use instead of the one passed to `OAuthApp`."""
    allow_fixed_redirect_uri: bool = False
    """Allow a `redirect_uri` without `{issuer_hash}`.

    This also allows a Client ID Metadata Document with an authorization server that doesn't support `iss` (RFC 9207).
    Set it only for an MCP server that you trust, because the SDK may be unable to tell which authorization server
    issued a code.
    """
    authorization_params: Mapping[str, str | None] = field(default_factory=dict[str, str | None])
    """Parameters to add to the authorization URL. A value of `None` removes that parameter."""
    token_params: Mapping[str, str | None] = field(default_factory=dict[str, str | None], repr=False)
    """Parameters to add to token requests. A value of `None` removes that parameter.

    Adding parameters requires `client` or `issuer`. If you change them, users have to authorize again.
    """
    token_timeout: float = 30
    """The number of seconds to wait for the token endpoint."""
    assume_pkce_support: bool = False
    """Authorize with S256 PKCE even if the authorization server metadata lists no PKCE methods.

    The specification requires clients to refuse such a server. Set this only if you know that it supports S256.
    """
    skip_issuer_metadata_validation: bool = False
    """Log a warning instead of failing if the authorization server metadata has a different `issuer`.

    The specification requires the issuers to match. The SDK still compares `iss` with the expected issuer.
    """
    allow_insecure_http: bool = False
    """Allow an `http://` MCP server, `issuer` or `redirect_uri` that is not on a loopback address."""

    def __post_init__(self) -> None:
        check_scopes(self.scopes)
        if self.client:
            _check_client(self.client, self)
        if self.redirect_uri:
            _check_redirect_uri(self.redirect_uri, self)
        if self.resource and is_ambiguous(self.resource):
            raise ValueError("resource= must be a valid URI with no credentials, fragment or dot segments")
        if self.grant and not configured_issuer(self):
            raise ValueError("grant= needs client= or issuer=")
        if self.grant and self.scopes is None:
            raise ValueError("grant= needs scopes=. Pass [] for the authorization server's default scopes")
        if without_none(self.token_params) and not configured_issuer(self):
            raise ValueError("token_params= needs client= or issuer=")
        if "resource" in without_none(self.authorization_params) or "resource" in without_none(self.token_params):
            raise ValueError("Use resource= instead of adding resource to authorization_params= or token_params=")
        if not 0 < self.token_timeout < math.inf:
            raise ValueError("token_timeout= must be positive and finite")


ServerSettingsLookup = Callable[[AuthContext], Awaitable[ServerSettings | None]]
"""Returns the settings for a user and MCP server, or `None` for the defaults."""


@dataclass(frozen=True, kw_only=True)
class StepContext(AuthContext):
    """The first argument of every `OAuthSteps` method. See `OAuthApp` for the fields named after its arguments."""

    user_id: str = ""
    """`OAuthApp` always sets this. You can omit it if you call `OAuthSteps` directly."""
    settings: ServerSettings = field(default_factory=ServerSettings)
    client_name: str | None = None
    client_metadata_url: str | None = None
    assertion_provider: AssertionProvider | None = field(default=None, repr=False)
    http_client_factory: Callable[[], httpx2.AsyncClient] | None = field(default=None, repr=False)
    challenge: Challenge | None = None
    """The MCP server's challenge, if a rejected request caused this step."""
    tokens: Tokens | None = None
    """The tokens that were stored before this step."""
    failure: RefreshFailure | None = None
    """Why the previous attempt to replace `tokens` failed, if it did."""
    additional_scopes: Sequence[str] = ()
    """The `additional_scopes` passed to `UserAuth.start_authorization`."""
    reusable_client: RegisteredClient | None = None
    """The user's dynamically registered client, if `get_client` can return it instead of registering again."""

    def __post_init__(self) -> None:
        check_scopes(self.additional_scopes)
        if self.challenge and self.challenge.server_url != self.server_url:
            raise ValueError("This challenge came from a different MCP server")


def configured_issuer(settings: ServerSettings) -> str | None:
    return settings.client.issuer if settings.client else settings.issuer


def allows_issuer(settings: ServerSettings, issuer: str) -> bool:
    configured = configured_issuer(settings)
    return configured is None or issuers_match(configured, issuer)


def allows_resource(settings: ServerSettings, resource: str | None) -> bool:
    return not settings.resource or resource in (None, settings.resource)


def configured_endpoints(client: RegisteredClient) -> list[str]:
    """Return the endpoints in `client.metadata` that receive the client's credentials."""
    if client.metadata is None:
        return []
    return [url for url in (client.metadata.token_endpoint, client.metadata.revocation_endpoint) if url]


def build_redirect_uri(settings: ServerSettings, issuer: str, *, metadata_document: bool = False) -> str:
    if not settings.redirect_uri:
        raise OAuthError("The authorization code flow needs a redirect_uri", reason="invalid_settings")
    if urlsplit(settings.redirect_uri).scheme == "http":
        check_https(settings, settings.redirect_uri)
    # A Client ID Metadata Document lists the same redirect URIs for every issuer.
    return settings.redirect_uri.replace(ISSUER_HASH, "cimd" if metadata_document else issuer_hash(issuer))


def settings_digest(settings: ServerSettings) -> str:
    """Hash the settings that determine which tokens the authorization server issues."""
    client = settings.client
    return digest(
        configured_issuer(settings),
        (client.client_id, configured_endpoints(client)) if client else None,
        settings.resource,
        None if settings.scopes is None else sorted(settings.scopes),
        without_none(settings.token_params),
    )


def check_https(settings: ServerSettings, url: str) -> None:
    if not (is_https_or_loopback(url) or settings.allow_insecure_http):
        message = (
            f"Refusing to send credentials to {origin(url)}. "
            "Use HTTPS, or set allow_insecure_http=True in ServerSettings, ClientCredentialsAuth or BearerAuth"
        )
        raise OAuthError(message, reason="insecure_server_url")


def _check_redirect_uri(redirect_uri: str, settings: ServerSettings) -> None:
    if redirect_uri.count("{") != urlsplit(redirect_uri).path.count(ISSUER_HASH):
        raise ValueError(f"The only placeholder allowed in redirect_uri is {ISSUER_HASH}, and it must be in the path")
    if ISSUER_HASH not in redirect_uri and not settings.allow_fixed_redirect_uri:
        raise ValueError(
            f"redirect_uri needs {ISSUER_HASH} in its path, as in /{ISSUER_HASH}/callback. "
            "If you trust the MCP server, you can use ServerSettings(redirect_uri=..., allow_fixed_redirect_uri=True)"
        )


def _check_client(client: RegisteredClient, settings: ServerSettings) -> None:
    if settings.client_registration != "auto":
        raise ValueError("Pass either client= or client_registration=")
    if client.kind == "metadata_document":
        raise ValueError('Use client_registration="metadata_document" instead of client=')
    if settings.issuer and not issuers_match(settings.issuer, client.issuer):
        raise ValueError("issuer= must be the client's issuer")
    if any(origin(url) != origin(client.issuer) for url in configured_endpoints(client)):
        raise ValueError("The token and revocation endpoints in metadata= must have the issuer's origin")
