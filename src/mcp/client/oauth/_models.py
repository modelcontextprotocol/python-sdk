"""Immutable, JSON-serializable values. URLs are `str` because OAuth compares them as exact strings."""

import time
from collections.abc import Awaitable, Callable, Iterator, Mapping
from dataclasses import dataclass
from typing import Any, Literal, Self

from mcp_types._wire_base import enable_collection_fail_fast
from pydantic import BaseModel, ConfigDict, Field, GetCoreSchemaHandler, ValidationInfo, model_validator
from pydantic_core import CoreSchema

AssertionProvider = Callable[[str], Awaitable[str]]
"""Takes an audience and returns a signed JWT, for `private_key_jwt` client authentication."""

# Printable ASCII with no trailing space, so that the token is a valid header value.
ACCESS_TOKEN_PATTERN = r"^[\x20-\x7e]*[\x21-\x7e]$"

_EXPIRY_MARGIN_SECONDS = 30


class Document(BaseModel):
    """A JSON object that keeps unknown fields. They are left out of `repr`, because they may be secrets."""

    model_config = ConfigDict(frozen=True, extra="allow", hide_input_in_errors=True)

    @classmethod
    def __get_pydantic_core_schema__(cls, source: type[BaseModel], handler: GetCoreSchemaHandler) -> CoreSchema:
        return enable_collection_fail_fast(handler(source))

    def __repr_args__(self) -> Iterator[tuple[str | None, Any]]:
        return ((name, value) for name, value in super().__repr_args__() if name in type(self).model_fields)


class Model(Document):
    """Keeps unknown fields in JSON, which a newer SDK may have stored, but rejects unknown constructor arguments."""

    @model_validator(mode="wrap")
    @classmethod
    def _reject_unknown_arguments(cls, data: object, validate: Callable[[object], Self], info: ValidationInfo) -> Self:
        model = validate(data)
        if info.mode == "python" and model is not data and model.model_extra:
            raise ValueError(f"Unknown fields: {', '.join(model.model_extra)}")
        return model


@dataclass(frozen=True, kw_only=True)
class AuthContext:
    """The MCP server, user and account that tokens are for."""

    server_url: str
    """The MCP server's URL, exactly as you passed it."""
    user_id: str
    """Your ID for the person or team that owns the tokens."""
    account: str | None = None
    """Your label for one of the user's accounts on this MCP server."""


class AuthorizationServerMetadata(Document):
    """Authorization server metadata (RFC 8414). Use `model_dump()` to read fields that aren't listed here."""

    issuer: str
    token_endpoint: str
    authorization_endpoint: str | None = None
    registration_endpoint: str | None = None
    revocation_endpoint: str | None = None
    scopes_supported: tuple[str, ...] = ()
    code_challenge_methods_supported: tuple[str, ...] = ()
    token_endpoint_auth_methods_supported: tuple[str, ...] = ()
    client_id_metadata_document_supported: bool = False
    authorization_response_iss_parameter_supported: bool = False


class Discovery(Model):
    """An MCP server's authorization server, its `resource` identifier, and the `scopes` that it suggests."""

    authorization_server: AuthorizationServerMetadata
    resource: str
    scopes: tuple[str, ...] = ()


class RegisteredClient(Model):
    """A client ID and its credentials. The SDK sends them only to the authorization server `issuer`."""

    issuer: str
    """The issuer URL of the authorization server that the client is registered with."""
    client_id: str
    """The client's ID at that authorization server."""
    client_secret: str | None = Field(default=None, repr=False)
    """The client's secret, if it has one."""
    client_secret_expires_at: float | None = None
    """When the secret expires, as a Unix timestamp."""
    assertion_provider: AssertionProvider | None = Field(default=None, exclude=True, repr=False)
    """Signs client assertions for `private_key_jwt`. It is not serialized."""
    token_endpoint_auth_method: str | None = None
    """How to send `client_secret`. If unset, the SDK tries `client_secret_post` and `client_secret_basic`."""
    metadata: AuthorizationServerMetadata | None = Field(default=None, repr=False)
    """Endpoints to use instead of discovery. The token and revocation endpoints must have the issuer's origin.

    To sign users in, list `"S256"` in `code_challenge_methods_supported`.
    """
    kind: Literal["pre_registered", "metadata_document", "dynamic"] = "pre_registered"
    """How the client got its ID."""
    extra: dict[str, Any] = Field(default={}, repr=False)
    """The registration response's `scope`, and any fields that the authorization server added."""


class AuthorizationRequest(Model):
    """The authorization URL and its `state` parameter. Both are safe to send to the user's browser."""

    url: str = Field(repr=False)
    """The authorization URL to send the user to. A web application should link to it, and not redirect to it."""
    state: str = Field(repr=False)


class PendingAuthorization(Model):
    """The values from an authorization request that `OAuthSteps.finish_authorization` needs.

    It contains the PKCE code verifier, so never send it to the browser. Use it only once.
    """

    url: str = Field(repr=False)
    """The authorization URL to send the user to."""
    state: str = Field(repr=False)
    code_verifier: str = Field(repr=False)
    discovery: Discovery
    client: RegisteredClient
    redirect_uri: str
    scopes: tuple[str, ...]
    expires_at: float


@dataclass(frozen=True, kw_only=True)
class AuthorizationResult(AuthContext):
    """The MCP server, user and account of an authorization that succeeded."""

    data: Mapping[str, Any]
    """The `data` passed to `start_authorization`."""
    repeated: bool = False
    """Whether an earlier callback had already finished this authorization."""


class Tokens(Model):
    """An access token, and everything that is needed to refresh or revoke it."""

    access_token: str = Field(repr=False, pattern=ACCESS_TOKEN_PATTERN)
    """The token to send to the MCP server."""
    refresh_token: str | None = Field(default=None, repr=False)
    """The refresh token, if the authorization server issued one."""
    token_type: str = "Bearer"
    issued_at: float = Field(default_factory=lambda: time.time())
    expires_at: float | None = Field(default=None, allow_inf_nan=False)
    """When the access token expires, as a Unix timestamp, or `None` if that is unknown."""
    scopes: tuple[str, ...] = ()
    """The scopes that the authorization server granted."""
    requested_scopes: tuple[str, ...] = ()
    """The scopes that the client asked for."""
    authorization_server: AuthorizationServerMetadata = Field(repr=False)
    """The issuer of the tokens, and the endpoints that refresh and revoke them."""
    resource: str | None = None
    """The `resource` (RFC 8707) that the tokens are for. The SDK sends it again when it refreshes them."""
    client: RegisteredClient | None = None
    """The client that the tokens were issued to, without any credentials that are in your settings."""
    extra: dict[str, Any] = Field(default={}, repr=False)
    """Other fields of the token response, such as `id_token`."""

    @property
    def expired(self) -> bool:
        """Whether the access token has expired."""
        return self.expires_at is not None and time.time() >= self.expires_at

    @property
    def expires_soon(self) -> bool:
        """Whether the access token has expired, or is close enough to expiry that it should be refreshed."""
        if self.expires_at is None:
            return False
        lifetime = max(self.expires_at - self.issued_at, 0)
        return time.time() >= self.expires_at - min(_EXPIRY_MARGIN_SECONDS, lifetime / 2)


class RefreshFailure(Model):
    """The latest failure to get new tokens with the refresh token or `ServerSettings.grant`."""

    kind: Literal["unavailable", "authorization_required", "error"]
    """Whether calls raise `OAuthUnavailableError`, `AuthorizationRequiredError` or `OAuthError` until `retry_at`."""
    message: str
    reason: str
    error_code: str | None = None
    count: int = 1
    """The number of consecutive failures."""
    first_failed_at: float
    """When the failures with this `error_code` began."""
    retry_at: float | None = None
    """When the SDK may try again. If `None`, it tries again only when you call `UserAuth.refresh`."""


@dataclass(frozen=True, kw_only=True)
class AuthStatus:
    """The status of the tokens stored for one user and MCP server."""

    state: Literal["not_authorized", "authorized", "expired"]
    """`"expired"` means that the SDK can't refresh the tokens, so the user has to authorize again."""
    scopes: tuple[str, ...] = ()
    """The scopes that the authorization server granted."""
    failure: RefreshFailure | None = None
    """Set if the latest refresh failed, or if the stored tokens don't match your current settings."""


class StoredTokens(Model):
    """The value stored under a `StoreKey` of kind `"tokens"`. Parse it with `model_validate_json`.

    The value also has fields that are private to the SDK, so always store the original string.
    """

    context: AuthContext
    tokens: Tokens | None = None
    """The tokens, which may have expired, or `None` if there are none."""
    failure: RefreshFailure | None = None

    @property
    def status(self) -> AuthStatus:
        """The status of these tokens at the current time."""
        if self.tokens is None:
            return AuthStatus(state="not_authorized", failure=self.failure)
        refresh_refused = self.failure is not None and self.failure.kind == "authorization_required"
        expired = refresh_refused or (self.tokens.expired and not self.tokens.refresh_token)
        return AuthStatus(state="expired" if expired else "authorized", scopes=self.tokens.scopes, failure=self.failure)
