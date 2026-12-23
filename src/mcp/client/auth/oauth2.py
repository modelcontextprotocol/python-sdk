"""OAuth2 Authentication implementation for httpx2.

Implements authorization code flow with PKCE and automatic token refresh.
"""

import base64
import hashlib
import logging
import secrets
import string
import time
import warnings
from collections.abc import AsyncGenerator, Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Protocol, get_args
from urllib.parse import quote, unquote_plus, urlencode, urljoin, urlparse

import anyio
import httpx2
from mcp_types.version import is_version_at_least
from pydantic import AnyHttpUrl, BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

from mcp.client.auth._token_request import raise_if_retry_failed, retry_without_client_id, token_request_headers
from mcp.client.auth.exceptions import OAuthFlowError, OAuthRegistrationError, OAuthTokenError
from mcp.client.auth.utils import (
    build_oauth_authorization_server_metadata_discovery_urls,
    build_protected_resource_metadata_discovery_urls,
    create_client_info_from_metadata_url,
    create_client_registration_request,
    create_oauth_metadata_request,
    credentials_match_issuer,
    extract_field_from_www_auth,
    extract_resource_metadata_from_www_auth,
    extract_scope_from_www_auth,
    get_client_metadata_scopes,
    handle_auth_metadata_response,
    handle_protected_resource_response,
    handle_registration_response,
    handle_token_response_scopes,
    is_valid_client_metadata_url,
    issuers_match,
    should_use_client_metadata_url,
    union_scopes,
    validate_authorization_response_iss,
    validate_metadata_issuer,
)
from mcp.shared._httpx_utils import NO_INTERACTIVE_LOGIN, RedirectAwareAuth, redirect_note
from mcp.shared._request_clock import waiting_on_a_person
from mcp.shared.auth import (
    AuthorizationCodeResult,
    OAuthClientInformationFull,
    OAuthClientMetadata,
    OAuthMetadata,
    OAuthToken,
    ProtectedResourceMetadata,
    TokenEndpointAuthMethod,
)
from mcp.shared.auth_utils import (
    calculate_token_expiry,
    check_resource_allowed,
    resource_url_from_server_url,
)
from mcp.shared.exceptions import MCPDeprecationWarning
from mcp.shared.inbound import MCP_PROTOCOL_VERSION_HEADER

logger = logging.getLogger(__name__)

# Methods a registered client's record may carry without a token request being an error,
# derived from the set the SDK is willing to request so the two cannot drift. `None`/"none"
# send no client secret. `private_key_jwt` sends none from here either: only
# `PrivateKeyJWTOAuthProvider` signs the assertion, and only in its client-credentials
# exchange, so its inherited refresh path must pass through here without raising - a refresh
# the server then rejects falls back to a fresh client-credentials exchange, which signs.
# Anything else is a method no client here can apply.
_KNOWN_TOKEN_ENDPOINT_AUTH_METHODS: tuple[str | None, ...] = (None, *get_args(TokenEndpointAuthMethod))

# Methods that authenticate the token request with the minted `client_secret`; a
# registration assigning one is only usable if the server issued that secret.
_SECRET_TOKEN_ENDPOINT_AUTH_METHODS = ("client_secret_post", "client_secret_basic")

# Methods a registration completed by the authorization-code flow can act on. That flow
# authenticates the token request with the minted client secret (or nothing); it holds no key
# to sign a `private_key_jwt` assertion, so a server assigning that method has registered a
# client this flow cannot use. `PrivateKeyJWTOAuthProvider` never registers dynamically.
_REGISTRATION_USABLE_TOKEN_ENDPOINT_AUTH_METHODS: tuple[str | None, ...] = tuple(
    method for method in _KNOWN_TOKEN_ENDPOINT_AUTH_METHODS if method != "private_key_jwt"
)


def check_registration_usable(client_info: OAuthClientInformationFull) -> None:
    """Confirm a registration this flow completed is one it can act on.

    RFC 7591 §3.2.1 lets the authorization server replace requested metadata and leaves it to
    the client to "check the values in the response to determine if the registration is
    sufficient for use". Two substitutions make the minted credentials unusable, and both are
    judged here - before the record is persisted or any interactive authorization begins -
    rather than surfacing later as an opaque failure at the token endpoint: a token-endpoint
    auth method the authorization-code flow cannot apply (one it does not implement, or
    `private_key_jwt`, whose assertion this flow has no key to sign), and a secret-based
    method the flow could apply but for which the server issued no `client_secret`.

    Raises:
        OAuthRegistrationError: The server registered the client with a
            `token_endpoint_auth_method` this flow cannot apply, or with a secret-based
            method but no `client_secret`.
    """
    method = client_info.token_endpoint_auth_method
    if method not in _REGISTRATION_USABLE_TOKEN_ENDPOINT_AUTH_METHODS:
        raise OAuthRegistrationError(
            f"Authorization server registered the client with unsupported token_endpoint_auth_method {method!r}"
        )
    if method in _SECRET_TOKEN_ENDPOINT_AUTH_METHODS and client_info.client_secret is None:
        raise OAuthRegistrationError(
            f"Authorization server registered the client for {method!r} but issued no client_secret"
        )


def _build_authorization_url(endpoint: str, params: dict[str, str]) -> str:
    """Add `params` to the endpoint's own query, which is retained as written (RFC 6749 §3.1).

    That section also forbids repeating a parameter, so `params` wins, except for `resource` and `prompt`.
    """
    # A hash-routed page reads its parameters from the fragment.
    page, hash_sign, route = endpoint.rpartition("#")
    path, _, query = route.partition("?")

    kept: list[str] = []
    added = dict(params)
    for pair in filter(None, query.split("&")):
        name, _, value = map(unquote_plus, pair.partition("="))
        if name not in params:
            kept.append(pair)
        elif name == "resource" and value != params[name]:  # May repeat (RFC 8707 §2).
            kept.append(pair)
        elif name == "prompt" and value != "none":  # A list, in which `none` must stand alone (OIDC Core §3.1.2.1).
            added[name] = " ".join(sorted({*value.split(), params[name]}))

    query = "&".join([*kept, urlencode(added)])
    return f"{page}{hash_sign}{path}?{query}"


def _is_scope_challenge(response: httpx2.Response) -> bool:
    return response.status_code == 403 and extract_field_from_www_auth(response, "error") == "insufficient_scope"


class PKCEParameters(BaseModel):
    """PKCE (Proof Key for Code Exchange) parameters."""

    code_verifier: str = Field(..., min_length=43, max_length=128)
    code_challenge: str = Field(..., min_length=43, max_length=128)

    @classmethod
    def generate(cls) -> "PKCEParameters":
        """Generate new PKCE parameters."""
        code_verifier = "".join(secrets.choice(string.ascii_letters + string.digits + "-._~") for _ in range(128))
        digest = hashlib.sha256(code_verifier.encode()).digest()
        code_challenge = base64.urlsafe_b64encode(digest).decode().rstrip("=")
        return cls(code_verifier=code_verifier, code_challenge=code_challenge)


class TokenStorage(Protocol):
    """Protocol for token storage implementations.

    Deprecated: use `OAuthStore` from `mcp.client.oauth` instead.
    See the [migration guide](https://py.sdk.modelcontextprotocol.io/client/oauth-migration/).
    """

    async def get_tokens(self) -> OAuthToken | None:
        """Get stored tokens."""
        ...

    async def set_tokens(self, tokens: OAuthToken) -> None:
        """Store tokens."""
        ...

    async def get_client_info(self) -> OAuthClientInformationFull | None:
        """Get stored client information."""
        ...

    async def set_client_info(self, client_info: OAuthClientInformationFull) -> None:
        """Store client information."""
        ...


@dataclass
class OAuthContext:
    """OAuth flow context."""

    server_url: str
    client_metadata: OAuthClientMetadata
    storage: TokenStorage
    redirect_handler: Callable[[str], Awaitable[None]] | None
    callback_handler: Callable[[], Awaitable[AuthorizationCodeResult]] | None
    client_metadata_url: str | None = None

    # Discovered metadata
    protected_resource_metadata: ProtectedResourceMetadata | None = None
    oauth_metadata: OAuthMetadata | None = None
    auth_server_url: str | None = None
    protocol_version: str | None = None

    # Client registration
    client_info: OAuthClientInformationFull | None = None

    # Token management
    current_tokens: OAuthToken | None = None
    token_expiry_time: float | None = None

    # State
    #
    # `lock` guards short-lived reads and writes of provider state. A request
    # that already has a usable token yields outside the lock, so a long-poll
    # GET SSE does not block other calls. A request with no usable token holds
    # the lock until that challenge finishes: the call that met the 401 is the
    # one whose timeout `waiting_on_a_person` pauses, and peers wait on the lock.
    #
    # `refresh_lock` single-flights token refresh: one refresh runs, and waiters
    # re-check the token cache instead of starting another.
    lock: anyio.Lock = field(default_factory=anyio.Lock)
    refresh_lock: anyio.Lock = field(default_factory=anyio.Lock)

    def get_authorization_base_url(self, server_url: str) -> str:
        """Extract base URL by removing path component."""
        parsed = urlparse(server_url)
        return f"{parsed.scheme}://{parsed.netloc}"

    def update_token_expiry(self, token: OAuthToken) -> None:
        """Update token expiry time using shared util function."""
        self.token_expiry_time = calculate_token_expiry(token.expires_in)

    def is_token_valid(self) -> bool:
        """Check if current token is valid."""
        return bool(
            self.current_tokens
            and self.current_tokens.access_token
            and (not self.token_expiry_time or time.time() <= self.token_expiry_time)
        )

    def can_refresh_token(self) -> bool:
        """Check if token can be refreshed."""
        return bool(self.current_tokens and self.current_tokens.refresh_token and self.client_info)

    def clear_tokens(self) -> None:
        """Clear current tokens."""
        self.current_tokens = None
        self.token_expiry_time = None

    def get_resource_url(self) -> str:
        """Get resource URL for RFC 8707.

        Uses PRM resource if it's a valid parent, otherwise uses canonical server URL.
        """
        resource = resource_url_from_server_url(self.server_url)

        # If PRM provides a resource that's a valid parent, use it
        if self.protected_resource_metadata and self.protected_resource_metadata.resource:
            prm_resource = str(self.protected_resource_metadata.resource)
            if check_resource_allowed(requested_resource=resource, configured_resource=prm_resource):
                resource = prm_resource

        return resource

    def should_include_resource_param(self, protocol_version: str | None = None) -> bool:
        """Determine if the resource parameter should be included in OAuth requests.

        Returns True if:
        - Protected resource metadata is available, OR
        - MCP-Protocol-Version header is 2025-06-18 or later
        """
        # If we have protected resource metadata, include the resource param
        if self.protected_resource_metadata is not None:
            return True

        # If no protocol version provided, don't include resource param
        if not protocol_version:
            return False

        return is_version_at_least(protocol_version, "2025-06-18")

    def prepare_token_auth(
        self, data: dict[str, str], headers: dict[str, str] | None = None
    ) -> tuple[dict[str, str], dict[str, str]]:
        """Prepare authentication for token requests.

        Args:
            data: The form data to send
            headers: Optional headers dict to update

        Returns:
            Tuple of (updated_data, updated_headers)

        Raises:
            OAuthTokenError: The client record carries a `token_endpoint_auth_method` this
                client does not know. A dynamic registration assigning an unusable method is
                rejected earlier, by `check_registration_usable`; this fires for a stored or
                pre-registered record that reaches a token request with such a method.
        """
        if headers is None:
            headers = {}  # pragma: no cover

        if not self.client_info:
            return data, headers

        auth_method = self.client_info.token_endpoint_auth_method

        if auth_method == "client_secret_basic" and self.client_info.client_secret:
            # URL-encode client ID and secret per RFC 6749 Section 2.3.1
            encoded_id = quote(self.client_info.client_id, safe="")
            encoded_secret = quote(self.client_info.client_secret, safe="")
            credentials = f"{encoded_id}:{encoded_secret}"
            encoded_credentials = base64.b64encode(credentials.encode()).decode()
            headers["Authorization"] = f"Basic {encoded_credentials}"
            # Don't include client_secret in body for basic auth
            data = {k: v for k, v in data.items() if k != "client_secret"}
        elif auth_method == "client_secret_post" and self.client_info.client_secret:
            # Include client_id and client_secret in request body (RFC 6749 §2.3.1)
            data["client_id"] = self.client_info.client_id
            data["client_secret"] = self.client_info.client_secret
        elif auth_method not in _KNOWN_TOKEN_ENDPOINT_AUTH_METHODS:
            raise OAuthTokenError(f"Registered client uses unsupported token_endpoint_auth_method {auth_method!r}")
        # For "none" (or absent), don't add any client_secret; "private_key_jwt" adds its
        # assertion in the provider that implements it, not here.

        return data, headers


_ORIGIN_URL = TypeAdapter(AnyHttpUrl, config=ConfigDict(url_preserve_empty_path=True))


def _origin_issuer(server_url: str) -> str:
    """The resource server's origin as an issuer identifier: `scheme://authority`, rendered the way
    `OAuthMetadata.issuer` renders URLs (host case, default ports) so the two compare as strings."""
    parsed = urlparse(server_url)
    return str(_ORIGIN_URL.validate_python(f"{parsed.scheme}://{parsed.netloc}"))


class OAuthClientProvider(RedirectAwareAuth):
    """OAuth2 authentication for httpx2.

    Deprecated: use `BrowserAuth` or `OAuthApp` from `mcp.client.oauth` instead.
    See the [migration guide](https://py.sdk.modelcontextprotocol.io/client/oauth-migration/).

    Handles OAuth flow with automatic client registration and token storage.
    """

    requires_response_body = True

    def __init__(
        self,
        server_url: str,
        client_metadata: OAuthClientMetadata,
        storage: TokenStorage,
        redirect_handler: Callable[[str], Awaitable[None]] | None = None,
        callback_handler: Callable[[], Awaitable[AuthorizationCodeResult]] | None = None,
        client_metadata_url: str | None = None,
        validate_resource_url: Callable[[str, str | None], Awaitable[None]] | None = None,
        *,
        select_scopes: Callable[[list[str]], Awaitable[list[str]]] | None = None,
        generate_state: Callable[[], Awaitable[str]] | None = None,
    ):
        """Initialize OAuth2 authentication.

        Args:
            server_url: The MCP server URL.
            client_metadata: OAuth client metadata for registration. The provider works on its own
                copy and updates that copy's `scope` when the server answers 401 or 403
                `insufficient_scope`; use `select_scopes` to choose what is requested.
            storage: Token storage implementation.
            redirect_handler: Handler for authorization redirects.
            callback_handler: Handler for authorization callbacks.
            client_metadata_url: URL-based client ID. When provided and the server
                advertises client_id_metadata_document_supported=True, this URL will be
                used as the client_id instead of performing dynamic client registration.
                Must be a valid HTTPS URL with a non-root pathname.
            validate_resource_url: Optional callback to override resource URL validation.
                Called with (server_url, prm_resource) where prm_resource is the resource
                from Protected Resource Metadata (or None if not present). If not provided,
                default validation rejects mismatched resources per RFC 8707.
            select_scopes: Optional callback that chooses the scopes to request. Awaited before
                each authorization, step-up included, with the scopes that would otherwise be
                requested. Returning an empty list omits the `scope` parameter, which leaves the
                choice to the authorization server.
            generate_state: Optional callback that returns the `state` for an authorization request,
                in place of a random one. The value is the flow's CSRF protection, so it must be
                unguessable and new on every call.

        Raises:
            ValueError: If client_metadata_url is provided but not a valid HTTPS URL
                with a non-root pathname.
        """
        # Validate client_metadata_url if provided
        if client_metadata_url is not None and not is_valid_client_metadata_url(client_metadata_url):
            raise ValueError(
                f"client_metadata_url must be a valid HTTPS URL with a non-root pathname, got: {client_metadata_url}"
            )

        self.context = OAuthContext(
            server_url=server_url,
            client_metadata=client_metadata.model_copy(),
            storage=storage,
            redirect_handler=redirect_handler,
            callback_handler=callback_handler,
            client_metadata_url=client_metadata_url,
        )
        self._generate_state_callback = generate_state
        self._validate_resource_url_callback = validate_resource_url
        self._select_scopes_callback = select_scopes
        self._initialized = False

    async def _handle_protected_resource_response(self, response: httpx2.Response) -> bool:
        """Handle protected resource metadata discovery response.

        Per SEP-985, supports fallback when discovery fails at one URL.

        Returns:
            True if metadata was successfully discovered, False if we should try next URL
        """
        if response.status_code == 200:
            try:
                content = await response.aread()
                metadata = ProtectedResourceMetadata.model_validate_json(content)
                self.context.protected_resource_metadata = metadata
                if metadata.authorization_servers:  # pragma: no branch
                    self.context.auth_server_url = str(metadata.authorization_servers[0])
                return True

            except ValidationError:  # pragma: no cover
                # Invalid metadata - try next URL
                logger.warning(f"Invalid protected resource metadata at {response.request.url}")
                return False
        elif response.status_code == 404:  # pragma: no cover
            # Not found - try next URL in fallback chain
            logger.debug(f"Protected resource metadata not found at {response.request.url}, trying next URL")
            return False
        else:
            # Other error - fail immediately
            raise OAuthFlowError(
                f"Protected Resource Metadata request failed: {response.status_code}"
            )  # pragma: no cover

    async def _read_oauth_metadata(self, response: httpx2.Response, expected_issuer: str) -> bool:
        """Validate and keep any authorization server metadata in `response`. Returns True if discovery should stop."""
        ok, asm = await handle_auth_metadata_response(response)
        if asm is None:
            return not ok
        # SEP-2468 / RFC 8414 §3.3: the metadata must name the expected issuer.
        # On the legacy path a root issuer rendered with its trailing slash
        # names the same origin.
        if self.context.auth_server_url is None and issuers_match(str(asm.issuer), expected_issuer):
            expected_issuer = str(asm.issuer)
        validate_metadata_issuer(asm, expected_issuer)
        self.context.oauth_metadata = asm
        return True

    async def _read_registration(
        self, response: httpx2.Response, asm_attempts: list[str]
    ) -> OAuthClientInformationFull:
        """Parse a registration response. If no metadata was found, add the discovery attempts to any error."""
        try:
            return await handle_registration_response(response)
        except OAuthRegistrationError as e:
            if self.context.oauth_metadata is not None:
                raise
            raise OAuthRegistrationError(
                f"No usable authorization server metadata ({', '.join(asm_attempts)}), "
                f"so registration fell back to /register on the MCP server. {e}"
            ) from e

    async def _perform_authorization(self) -> httpx2.Request:
        """Perform the authorization flow."""
        auth_code, code_verifier = await self._perform_authorization_code_grant()
        token_request = await self._exchange_token_authorization_code(auth_code, code_verifier)
        return token_request

    async def _perform_authorization_code_grant(self) -> tuple[str, str]:
        """Perform the authorization redirect and get auth code."""
        if self.context.client_metadata.redirect_uris is None:
            raise OAuthFlowError("No redirect URIs provided for authorization code grant")  # pragma: no cover
        if not self.context.redirect_handler:
            raise OAuthFlowError("No redirect handler provided for authorization code grant")
        if not self.context.callback_handler:
            raise OAuthFlowError("No callback handler provided for authorization code grant")  # pragma: no cover

        if self.context.oauth_metadata and self.context.oauth_metadata.authorization_endpoint:
            auth_endpoint = str(self.context.oauth_metadata.authorization_endpoint)
        else:
            auth_base_url = self.context.get_authorization_base_url(self.context.server_url)
            auth_endpoint = urljoin(auth_base_url, "/authorize")

        if not self.context.client_info:
            raise OAuthFlowError("No client info available for authorization")  # pragma: no cover

        # Generate PKCE parameters
        pkce_params = PKCEParameters.generate()
        if self._generate_state_callback is None:
            state = secrets.token_urlsafe(32)
        else:
            state = await self._generate_state_callback()

        auth_params = {
            "response_type": "code",
            "client_id": self.context.client_info.client_id,
            "redirect_uri": str(self.context.client_metadata.redirect_uris[0]),
            "state": state,
            "code_challenge": pkce_params.code_challenge,
            "code_challenge_method": "S256",
        }

        # Only include resource param if conditions are met
        if self.context.should_include_resource_param(self.context.protocol_version):
            auth_params["resource"] = self.context.get_resource_url()  # RFC 8707

        if self.context.client_metadata.scope:
            auth_params["scope"] = self.context.client_metadata.scope

            # OIDC requires prompt=consent when offline_access is requested
            # https://openid.net/specs/openid-connect-core-1_0.html#OfflineAccess
            if "offline_access" in self.context.client_metadata.scope.split():
                auth_params["prompt"] = "consent"

        authorization_url = _build_authorization_url(auth_endpoint, auth_params)
        with waiting_on_a_person():
            await self.context.redirect_handler(authorization_url)
            result = await self.context.callback_handler()

        # Compared as bytes: `compare_digest` raises `TypeError` for a non-ASCII `str`.
        if result.state is None or not secrets.compare_digest(result.state.encode(), state.encode()):
            raise OAuthFlowError(f"State parameter mismatch: {result.state} != {state}")

        # RFC 9207: validate the authorization-response issuer
        validate_authorization_response_iss(result.iss, self.context.oauth_metadata)

        if not result.code:
            raise OAuthFlowError("No authorization code received")

        # Return auth code and code verifier for token exchange
        return result.code, pkce_params.code_verifier

    def _get_token_endpoint(self) -> str:
        if self.context.oauth_metadata and self.context.oauth_metadata.token_endpoint:
            token_url = str(self.context.oauth_metadata.token_endpoint)
        else:
            auth_base_url = self.context.get_authorization_base_url(self.context.server_url)
            token_url = urljoin(auth_base_url, "/token")
        return token_url

    def _token_issuer(self) -> str:
        """Return the authorization server's issuer, or the default token endpoint URL if there is no metadata."""
        metadata = self.context.oauth_metadata
        return str(metadata.issuer) if metadata else self._get_token_endpoint()

    async def _exchange_token_authorization_code(self, auth_code: str, code_verifier: str) -> httpx2.Request:
        """Build token exchange request for authorization_code flow."""
        if self.context.client_metadata.redirect_uris is None:
            raise OAuthFlowError("No redirect URIs provided for authorization code grant")  # pragma: no cover
        if not self.context.client_info:
            raise OAuthFlowError("Missing client info")  # pragma: no cover

        token_url = self._get_token_endpoint()
        token_data: dict[str, Any] = {
            "grant_type": "authorization_code",
            "code": auth_code,
            "redirect_uri": str(self.context.client_metadata.redirect_uris[0]),
            "client_id": self.context.client_info.client_id,
            "code_verifier": code_verifier,
        }

        # Only include resource param if conditions are met
        if self.context.should_include_resource_param(self.context.protocol_version):
            token_data["resource"] = self.context.get_resource_url()  # RFC 8707

        # Prepare authentication based on preferred method
        headers = token_request_headers()
        token_data, headers = self.context.prepare_token_auth(token_data, headers)

        return httpx2.Request("POST", token_url, data=token_data, headers=headers)

    async def _handle_token_response(self, response: httpx2.Response) -> None:
        """Handle token exchange response."""
        if response.status_code not in {200, 201}:
            body = await response.aread()
            body_text = body.decode("utf-8")
            raise OAuthTokenError(
                f"Token exchange failed ({response.status_code}){redirect_note(response)}: {body_text}"
            )

        # Parse and validate response with scope validation
        token_response = await handle_token_response_scopes(response)

        # RFC 6749 §5.1: an omitted scope means the granted scope equals the requested
        # scope. Record it explicitly so the persisted token is self-describing — the
        # SEP-2350 step-up union reads it after a restart, when client_metadata.scope
        # has reverted to its constructor value.
        if token_response.scope is None:
            token_response.scope = self.context.client_metadata.scope

        await self._store_tokens(token_response)

    async def _store_tokens(self, tokens: OAuthToken) -> None:
        """Keep newly issued tokens, bound to the server that issued them and the client they were issued to."""
        tokens.bound_issuer = self._token_issuer()
        tokens.bound_client_id = self.context.client_info.client_id if self.context.client_info else None
        self.context.current_tokens = tokens
        self.context.update_token_expiry(tokens)
        await self.context.storage.set_tokens(tokens)

    def _may_refresh(self) -> bool:
        """Whether there is a refresh token, and a refresh would send it to its issuer with the same client ID."""
        tokens, client_info = self.context.current_tokens, self.context.client_info
        if tokens is None or client_info is None or not self.context.can_refresh_token():
            return False
        if tokens.bound_issuer is None:
            # Discovery discards refresh tokens without `bound_issuer`, so this case is for applications
            # that set `oauth_metadata` themselves.
            return self.context.oauth_metadata is not None
        return tokens.bound_client_id == client_info.client_id and issuers_match(
            tokens.bound_issuer, self._token_issuer()
        )

    async def _refresh_token(self) -> httpx2.Request:
        """Build token refresh request."""
        if not self.context.current_tokens or not self.context.current_tokens.refresh_token:
            raise OAuthTokenError("No refresh token available")  # pragma: no cover

        if not self.context.client_info or not self.context.client_info.client_id:
            raise OAuthTokenError("No client info available")  # pragma: no cover

        token_url = self._get_token_endpoint()
        refresh_data: dict[str, str] = {
            "grant_type": "refresh_token",
            "refresh_token": self.context.current_tokens.refresh_token,
            "client_id": self.context.client_info.client_id,
        }

        # Only include resource param if conditions are met
        if self.context.should_include_resource_param(self.context.protocol_version):
            refresh_data["resource"] = self.context.get_resource_url()  # RFC 8707

        # Prepare authentication based on preferred method
        headers = token_request_headers()
        refresh_data, headers = self.context.prepare_token_auth(refresh_data, headers)

        return httpx2.Request("POST", token_url, data=refresh_data, headers=headers)

    async def _handle_refresh_response(self, response: httpx2.Response) -> bool:
        """Handle token refresh response. Returns True if successful."""
        if response.status_code != 200:
            logger.warning(f"Token refresh failed: {response.status_code}{redirect_note(response)}")
            self.context.clear_tokens()
            return False

        try:
            content = await response.aread()
            token_response = OAuthToken.model_validate_json(content)

            # RFC 6749 §6: a refresh response may omit scope (unchanged) and refresh_token
            # (the AS does not rotate). Carry both forward so the persisted token stays
            # self-describing for the SEP-2350 step-up union and the next expiry can
            # still refresh instead of forcing a full re-authorization.
            prior = self.context.current_tokens
            if token_response.scope is None and prior is not None:
                token_response.scope = prior.scope
            if token_response.refresh_token is None and prior is not None:
                token_response.refresh_token = prior.refresh_token

            await self._store_tokens(token_response)

            return True
        except ValidationError:  # pragma: no cover
            logger.exception("Invalid refresh response")
            self.context.clear_tokens()
            return False

    async def _initialize(self) -> None:
        """Load stored tokens and client info."""
        self.context.current_tokens = await self.context.storage.get_tokens()
        self.context.client_info = await self.context.storage.get_client_info()
        self._initialized = True

    def _discard_credentials_not_for(self, expected_issuer: str) -> None:
        # SEP-2352: stored credentials are bound to the issuer that registered them.
        # Decided before any metadata is fetched: if the expected issuer is a different
        # server, drop them (and the old tokens) so the flow re-registers instead of
        # presenting another server's credentials.
        if self.context.client_info is not None and not credentials_match_issuer(
            self.context.client_info, expected_issuer, self.context.client_metadata_url
        ):
            logger.debug("Authorization server changed; discarding bound credentials and re-registering")
            self.context.client_info = None
            self.context.clear_tokens()
            # Any cached AS metadata is for the old server; drop it so a failed
            # rediscovery cannot leak the old registration/token endpoints into the flow.
            self.context.oauth_metadata = None

        # Without `bound_issuer`, the refresh token could be from a different authorization server.
        if (tokens := self.context.current_tokens) and tokens.bound_issuer is None:
            self.context.current_tokens = tokens.model_copy(update={"refresh_token": None})

    def _add_auth_header(self, request: httpx2.Request) -> None:
        """Add authorization header to request if we have valid tokens."""
        if self.context.current_tokens and self.context.current_tokens.access_token:  # pragma: no branch
            request.headers["Authorization"] = f"Bearer {self.context.current_tokens.access_token}"

    async def _handle_oauth_metadata_response(self, response: httpx2.Response) -> None:
        content = await response.aread()
        metadata = OAuthMetadata.model_validate_json(content)
        self.context.oauth_metadata = metadata

    async def _validate_resource_match(self, prm: ProtectedResourceMetadata) -> None:
        """Validate that PRM resource matches the server URL per RFC 8707."""
        prm_resource = str(prm.resource) if prm.resource else None

        if self._validate_resource_url_callback is not None:
            await self._validate_resource_url_callback(self.context.server_url, prm_resource)
            return

        if not prm_resource:
            return  # pragma: no cover
        default_resource = resource_url_from_server_url(self.context.server_url)
        if check_resource_allowed(requested_resource=default_resource, configured_resource=prm_resource):
            return

        # Parsing the metadata dropped any default port, so try without ours. Use the parser that sends
        # the request: `AnyHttpUrl` can read a different host from a URL with a backslash.
        normalized_url = str(httpx2.URL(default_resource))
        if not check_resource_allowed(requested_resource=normalized_url, configured_resource=prm_resource):
            raise OAuthFlowError(f"Protected resource {prm_resource} does not match expected {default_resource}")
        # Keep the spelling that matched, so that `get_resource_url` selects the metadata's resource.
        self.context.server_url = normalized_url

    def _select_authorization_server(self, advertised: list[str]) -> str:
        """Which of the servers listed in protected resource metadata to use: the first (the list is never empty)."""
        return advertised[0]

    def _needs_token_refresh(self) -> bool:
        return (not self.context.is_token_valid()) and self._may_refresh()

    def _unauthorized_token_changed(self, response: httpx2.Response, sent_access_token: str | None) -> bool:
        """True when a 401 is stale because another request already replaced the access token."""
        if response.status_code != 401:
            return False
        current = self.context.current_tokens.access_token if self.context.current_tokens else None
        return current is not None and current != sent_access_token

    def _expected_issuer(self) -> str:
        """The issuer that authorization server metadata and client credentials must belong to: the
        PRM-advertised server, or on the legacy no-PRM path the resource server's origin, which is what
        the 2025-03-26 well-known URL is built from (RFC 8414 §3.3)."""
        return self.context.auth_server_url or _origin_issuer(self.context.server_url)

    def _check_authorization_server(self) -> None:
        """Raise if the discovered authorization server must not be used; by default any may be."""

    def _warn_on_scope_fallback(self, challenge: httpx2.Response) -> None:
        """Warn if the authorization server's whole `scopes_supported` list is about to be requested."""
        if self._select_scopes_callback is not None:
            return
        mcp_server_scope = get_client_metadata_scopes(
            extract_scope_from_www_auth(challenge), self.context.protected_resource_metadata
        )
        if mcp_server_scope is None and self.context.oauth_metadata and self.context.oauth_metadata.scopes_supported:
            host = urlparse(self.context.server_url).hostname  # the rest of the URL may hold credentials
            warnings.warn(
                f"The MCP server at {host} lists no scopes, so the OAuth client is falling back to every scope the "
                "authorization server lists. This fallback is deprecated and will be removed in 3.0; pass a "
                "`select_scopes` callback that returns the scopes you need.",
                MCPDeprecationWarning,
            )

    async def _apply_select_scopes(self, scope: str | None) -> str | None:
        """Return the scopes that the `select_scopes` callback chooses, or `scope` if there is no callback."""
        if self._select_scopes_callback is None:
            return scope
        with waiting_on_a_person():
            selected = await self._select_scopes_callback(scope.split() if scope else [])
        # Remove duplicates: on a step-up the callback receives the scopes it added earlier and may add them again.
        return " ".join(dict.fromkeys(selected)) or None

    def _step_up_declined(self, offered_scope: str | None) -> bool:
        """Whether `select_scopes` left out an offered scope and chose none that the current token lacks."""
        tokens = self.context.current_tokens
        selected = set((self.context.client_metadata.scope or "").split())
        if tokens is None or selected.issuperset((offered_scope or "").split()):
            return False
        # `offline_access` gives no access to the resource, and a token response may not list it.
        return selected <= {*(tokens.scope or "").split(), "offline_access"}

    async def _unauthorized_followups(
        self,
        request: httpx2.Request,
        response: httpx2.Response,
        sent_access_token: str | None,
    ) -> AsyncGenerator[httpx2.Request, httpx2.Response]:
        """Run discovery and login after a 401 or scope step-up.

        Caller holds ``context.lock``. Each yield is a follow-up HTTP request.
        """
        step_up = _is_scope_challenge(response)
        if self._unauthorized_token_changed(response, sent_access_token):
            # Another request refreshed or re-authorized while this one was in flight.
            self._add_auth_header(request)
            yield request
            return

        # Perform full OAuth flow
        try:
            # Read before discovery, which may clear the tokens: on a restart the stored
            # token's scope is the only record of what was granted (see Step 3).
            granted_scope = self.context.current_tokens.scope if self.context.current_tokens else None
            asm_attempts: list[str] = []

            # OAuth flow must be inline due to generator constraints.
            # Steps 1-2 run on every 401. A scope step-up reuses the metadata discovered earlier
            # in this process, and discovers it first when none is held yet (for example when
            # tokens were loaded from storage), so re-authorization targets the right server.
            if response.status_code == 401 or self.context.oauth_metadata is None:
                www_auth_resource_metadata_url = extract_resource_metadata_from_www_auth(response)

                # Step 1: Discover protected resource metadata (SEP-985 with fallback support)
                prm_discovery_urls = build_protected_resource_metadata_discovery_urls(
                    www_auth_resource_metadata_url, self.context.server_url
                )

                prm_request_failed: int | None = None
                for url in prm_discovery_urls:
                    discovery_request = create_oauth_metadata_request(url)

                    discovery_response = yield discovery_request  # sending request

                    if discovery_response.status_code >= 500 or discovery_response.status_code == 429:
                        prm_request_failed = discovery_response.status_code
                    prm = await handle_protected_resource_response(discovery_response)
                    if prm:
                        # Validate PRM resource matches server URL (RFC 8707)
                        await self._validate_resource_match(prm)
                        self.context.protected_resource_metadata = prm

                        self.context.auth_server_url = self._select_authorization_server(
                            [str(url) for url in prm.authorization_servers]
                        )
                        break
                    else:
                        logger.debug(f"Protected resource metadata discovery failed: {url}")
                else:
                    if prm_request_failed is not None:
                        # A server error says nothing about whether the resource publishes
                        # metadata, so it must not send the flow down the legacy path.
                        raise OAuthFlowError(f"Protected resource metadata request failed: HTTP {prm_request_failed}")

                expected_issuer = self._expected_issuer()
                self._discard_credentials_not_for(expected_issuer)

                asm_discovery_urls = build_oauth_authorization_server_metadata_discovery_urls(
                    self.context.auth_server_url, self.context.server_url
                )

                # Step 2: Discover OAuth Authorization Server Metadata (OASM) (with fallback for legacy servers)
                for url in asm_discovery_urls:  # pragma: no branch
                    oauth_metadata_request = create_oauth_metadata_request(url)
                    oauth_metadata_response = yield oauth_metadata_request
                    redacted_url = oauth_metadata_request.url.copy_with(userinfo=b"")
                    asm_attempts.append(f"HTTP {oauth_metadata_response.status_code} from {redacted_url}")

                    if await self._read_oauth_metadata(oauth_metadata_response, expected_issuer):
                        break
                    logger.debug(f"OAuth metadata discovery failed: {url}")

            # Try the refresh token before asking the user. It cannot widen scope, so a step-up skips it.
            if not step_up and "refresh_token" in self.context.client_metadata.grant_types and self._may_refresh():
                refresh_request = await self._refresh_token()
                refresh_response = yield refresh_request
                if retry := await retry_without_client_id(refresh_request, refresh_response):
                    refresh_response = yield retry

                if await self._handle_refresh_response(refresh_response):
                    self._add_auth_header(request)
                    response = yield request
                    step_up = _is_scope_challenge(response)
                    if response.status_code != 401 and not step_up:
                        return
                else:
                    # The failure may be temporary, so the next request reads storage again.
                    self._initialized = False

            # Step 3: Apply scope selection strategy
            # Check the issuer first. The check discards another issuer's metadata, which a later
            # refresh would use if the code below returned or raised before the check ran.
            self._check_authorization_server()
            self._warn_on_scope_fallback(response)
            challenged_scope = get_client_metadata_scopes(
                extract_scope_from_www_auth(response),
                self.context.protected_resource_metadata,
                self.context.oauth_metadata,
                self.context.client_metadata.grant_types,
            )
            # SEP-2350: union previously requested scopes with the newly challenged ones so
            # escalating one operation keeps the others' grants, folding in the granted
            # scope read above since client_metadata.scope is not reloaded on a restart.
            prior_scope = union_scopes(self.context.client_metadata.scope, granted_scope)
            scope = union_scopes(prior_scope, challenged_scope) if step_up else challenged_scope
            self.context.client_metadata.scope = await self._apply_select_scopes(scope)
            if step_up and self._step_up_declined(scope):
                return

            # Step 4: Register client or use URL-based client ID (CIMD)
            if not self.context.client_info:
                # SEP-2352: the issuer to bind these credentials to, once metadata for it
                # was actually found.
                discovered_issuer = self._expected_issuer() if self.context.oauth_metadata is not None else None

                if should_use_client_metadata_url(self.context.oauth_metadata, self.context.client_metadata_url):
                    # Use URL-based client ID (CIMD). CIMD records are portable across
                    # authorization servers, so the issuer stamp is informational.
                    logger.debug(f"Using URL-based client ID (CIMD): {self.context.client_metadata_url}")
                    client_information = create_client_info_from_metadata_url(
                        self.context.client_metadata_url,  # type: ignore[arg-type]
                        redirect_uris=self.context.client_metadata.redirect_uris,
                    )
                    client_information.issuer = discovered_issuer
                    self.context.client_info = client_information
                    await self.context.storage.set_client_info(client_information)
                else:
                    # Fallback to Dynamic Client Registration
                    fallback_base = self.context.get_authorization_base_url(self.context.server_url)
                    registration_request = create_client_registration_request(
                        self.context.oauth_metadata, self.context.client_metadata, fallback_base
                    )
                    registration_response = yield registration_request
                    client_information = await self._read_registration(registration_response, asm_attempts)
                    check_registration_usable(client_information)
                    # Only record the issuer when the registration above actually targeted
                    # the discovered AS — either via its published registration_endpoint,
                    # or because the resource-origin /register fallback is on the issuer's
                    # own host (legacy same-origin embedded AS). Otherwise the fallback hit
                    # a different server and recording a binding to the PRM-advertised AS
                    # would persist a binding that was never established.
                    if (
                        self.context.oauth_metadata is not None
                        and discovered_issuer is not None
                        and (
                            self.context.oauth_metadata.registration_endpoint is not None
                            or self.context.get_authorization_base_url(discovered_issuer) == fallback_base
                        )
                    ):
                        client_information.issuer = discovered_issuer
                    self.context.client_info = client_information
                    await self.context.storage.set_client_info(client_information)

            # Step 5: Perform authorization and complete token exchange
            token_request = await self._perform_authorization()
            token_response = yield token_request
            if retry := await retry_without_client_id(token_request, token_response):
                retry_response = yield retry
                await raise_if_retry_failed(token_response, retry_response)
                token_response = retry_response
            await self._handle_token_response(token_response)
            # A failed refresh sets this to False, but reloading from storage now could lose the new tokens.
            self._initialized = True
        except Exception:
            logger.exception("OAuth flow error")
            raise

        # Retry with new tokens
        self._add_auth_header(request)
        yield request

    async def _auth_flow(self, request: httpx2.Request) -> AsyncGenerator[httpx2.Request, httpx2.Response]:
        """The OAuth flow proper; `async_auth_flow` drives it (see `RedirectAwareAuth`).

        ``context.lock`` is held only while reading or mutating provider state,
        except while a request that has no usable token is in flight. That
        challenge holds the lock through discovery and login so a peer waits
        here instead of starting a second login. A request that already carries
        a token yields outside the lock. ``refresh_lock`` single-flights refresh.
        """
        needs_refresh = False
        async with self.context.lock:
            if not self._initialized:
                await self._initialize()

            # Capture protocol version from request headers
            self.context.protocol_version = request.headers.get(MCP_PROTOCOL_VERSION_HEADER)
            needs_refresh = self._needs_token_refresh()

        if needs_refresh:
            async with self.context.refresh_lock:
                # Re-check outside the inner `async with` so a peer refresh that
                # landed while this caller waited is a normal branch, not one
                # hidden in the lock's exit.
                still_needs_refresh = False
                async with self.context.lock:
                    still_needs_refresh = self._needs_token_refresh()
                refresh_request = None
                if still_needs_refresh:
                    async with self.context.lock:
                        refresh_request = await self._refresh_token()
                if refresh_request is not None:
                    refresh_response = yield refresh_request
                    if retry := await retry_without_client_id(refresh_request, refresh_response):
                        refresh_response = yield retry
                    refresh_ok = False
                    async with self.context.lock:
                        refresh_ok = await self._handle_refresh_response(refresh_response)
                    if not refresh_ok:
                        async with self.context.lock:
                            self._initialized = False

        attached = False
        async with self.context.lock:
            if self.context.is_token_valid():
                self._add_auth_header(request)
                attached = True
            sent_access_token = self.context.current_tokens.access_token if self.context.current_tokens else None

        # No token yet: hold the lock across this yield and the login it starts.
        # A peer blocks on the lock, so the challenged request is the one whose
        # read timeout `waiting_on_a_person` pauses.
        holding = False
        try:
            if not attached:
                await self.context.lock.acquire()
                holding = True
            response = yield request

            # Machine-to-machine providers have no redirect handler, so they can still get a new token.
            may_authorize = not request.extensions.get(NO_INTERACTIVE_LOGIN) or self.context.redirect_handler is None

            step_up = _is_scope_challenge(response)
            if may_authorize and (response.status_code == 401 or step_up):
                if not holding:
                    await self.context.lock.acquire()
                    holding = True
                followups = self._unauthorized_followups(request, response, sent_access_token)
                try:
                    try:
                        outgoing = await followups.__anext__()
                    except StopAsyncIteration:
                        return
                    while True:
                        incoming = yield outgoing
                        try:
                            outgoing = await followups.asend(incoming)
                        except StopAsyncIteration:
                            break
                finally:
                    await followups.aclose()
        finally:
            if holding:
                self.context.lock.release()
