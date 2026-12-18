import warnings
from typing import Self

from pydantic import AnyHttpUrl, BaseModel, ConfigDict, model_validator

from mcp.shared.exceptions import MCPDeprecationWarning


class ClientRegistrationOptions(BaseModel):
    """Dynamic client registration (RFC 7591) settings for an authorization server."""

    enabled: bool = False
    """Serve and advertise the `/register` endpoint."""
    client_secret_expiry_seconds: int | None = None
    """How long a newly issued client secret is valid for. `None` means it never expires."""
    valid_scopes: list[str] | None = None
    """The scopes a client may ask for when it registers. `None` allows any scope."""
    default_scopes: list[str] | None = None
    """The scopes given to a client that registers without a `scope`."""


class RevocationOptions(BaseModel):
    """Token revocation (RFC 7009) settings for an authorization server."""

    enabled: bool = False
    """Serve and advertise the `/revoke` endpoint."""


class AuthSettings(BaseModel):
    """OAuth settings for a server's HTTP transports, passed as `auth=`."""

    # Preserve empty URL paths so a path-less issuer/resource passed as a string keeps its
    # canonical form (no trailing slash). RFC 8414/9207 issuer comparison is exact string
    # comparison, so a spurious trailing slash would break it. See PR #2925 for the metadata
    # models; this applies the same to the server's own configured URLs.
    model_config = ConfigDict(url_preserve_empty_path=True)

    issuer_url: AnyHttpUrl
    """OAuth authorization server URL that issues tokens for this resource server."""
    service_documentation_url: AnyHttpUrl | None = None
    """Documentation URL for the authorization server metadata. Only used with an `auth_server_provider`."""
    client_registration_options: ClientRegistrationOptions | None = None
    """Dynamic client registration, off by default. Only used with an `auth_server_provider`."""
    revocation_options: RevocationOptions | None = None
    """Token revocation, off by default. Only used with an `auth_server_provider`."""
    required_scopes: list[str] | None = None
    """The scopes every token must carry. A token missing any of them is refused with a 403.

    The low-level `Server.streamable_http_app()` checks tokens only when it is also given a `token_verifier`.
    """
    identity_assertion_enabled: bool = False
    """Advertise and accept the SEP-990 Identity Assertion Authorization Grant at the token endpoint.

    This is the RFC 7523 jwt-bearer grant carrying an ID-JAG, for enterprise IdP flows. The provider
    must implement `exchange_identity_assertion`.
    """

    # Resource Server settings (when operating as RS only)
    resource_server_url: AnyHttpUrl | None
    """The URL of the MCP server.

    Used as the resource identifier and base route to look up OAuth Protected Resource Metadata.
    """
    scopes_supported: list[str] | None = None
    """The scopes to advertise in the Protected Resource Metadata and in 401 and 403 challenges.

    Clients request all of them when they sign in. Tokens are checked only against `required_scopes`.
    `None` advertises `required_scopes` in the metadata and on a 403.
    """
    validate_token_resource: bool | None = None
    """Only accept tokens the token verifier reports as issued for `resource_server_url`.

    The verifier reports this in `AccessToken.resource`, the RFC 8707 resource indicator. Enable the
    check when your authorization server binds tokens to the `resource` the client requested; set it to
    False when your token verifier checks the token's audience itself. With `resource_server_url` set,
    leaving it unset warns and behaves as False; 3.0 makes True the default there.
    """

    @model_validator(mode="after")
    def _check_validate_token_resource(self) -> Self:
        if self.validate_token_resource and self.resource_server_url is None:
            raise ValueError("validate_token_resource requires resource_server_url")
        if self.validate_token_resource is None and self.resource_server_url is not None:
            warnings.warn(
                "`AuthSettings.validate_token_resource` is not set, so bearer tokens are not checked "
                "against `resource_server_url`; it will default to True in 3.0 when `resource_server_url` is "
                "set. Set it to True to have the server refuse tokens issued for another resource, or to "
                "False if your TokenVerifier validates the token's audience itself.",
                MCPDeprecationWarning,
                stacklevel=3,
            )
        return self
