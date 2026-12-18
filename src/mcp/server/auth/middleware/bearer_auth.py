import json
import logging
import time
from typing import Any, TypedDict

from pydantic import AnyHttpUrl, ValidationError
from starlette.authentication import AuthCredentials, AuthenticationBackend, SimpleUser
from starlette.datastructures import Headers
from starlette.requests import HTTPConnection
from starlette.types import Receive, Scope, Send

from mcp.server.auth.provider import AccessToken, TokenVerifier, principal_components

logger = logging.getLogger(__name__)


class AuthenticatedUser(SimpleUser):
    """User with authentication info."""

    def __init__(self, auth_info: AccessToken):
        super().__init__(auth_info.client_id)
        self.access_token = auth_info
        self.scopes = auth_info.scopes


class AuthorizationContext(TypedDict):
    client_id: str
    issuer: str | None
    subject: str | None


def authorization_context(user: AuthenticatedUser) -> AuthorizationContext:
    """Identify the principal `user` represents, for transports to compare
    against the principal that created a session. Components the token
    verifier does not supply are `None`, so the comparison degrades to the
    remaining components.

    See `examples/servers/simple-auth/mcp_simple_auth/token_verifier.py` for
    a verifier that populates `subject` and `claims` from an introspection
    response."""
    client_id, issuer, subject = principal_components(user.access_token)
    return AuthorizationContext(client_id=client_id, issuer=issuer, subject=subject)


def _bearer_token(headers: Headers) -> str | None:
    auth_header = next((headers.get(key) for key in headers if key.lower() == "authorization"), None)
    if not auth_header or not auth_header.lower().startswith("bearer "):
        return None
    return auth_header[7:]  # Remove "Bearer " prefix


class BearerAuthBackend(AuthenticationBackend):
    """Authentication backend that validates Bearer tokens using a TokenVerifier.

    When `resource_server_url` is given, only a token whose `AccessToken.resource`
    (its RFC 8707 resource indicator / audience) is that URL is accepted.
    """

    def __init__(self, token_verifier: TokenVerifier, *, resource_server_url: AnyHttpUrl | None = None):
        self.token_verifier = token_verifier
        self.resource_server_url = resource_server_url

    async def authenticate(self, conn: HTTPConnection):
        token = _bearer_token(conn.headers)
        if token is None:
            return None

        # Validate the token with the verifier
        auth_info = await self.token_verifier.verify_token(token)

        if not auth_info:
            return None

        if auth_info.expires_at and auth_info.expires_at < int(time.time()):
            return None

        if self.resource_server_url and not self._issued_for_this_resource(auth_info.resource):
            logger.warning(
                "Bearer token resource %r is not resource_server_url %s", auth_info.resource, self.resource_server_url
            )
            return None

        return AuthCredentials(auth_info.scopes), AuthenticatedUser(auth_info)

    def _issued_for_this_resource(self, resource: str | None) -> bool:
        """Compare as URLs (so case and default-port spelling do not matter), a trailing slash aside."""
        try:
            token_resource = str(AnyHttpUrl(resource or ""))
        except ValidationError:
            return False
        return token_resource.removesuffix("/") == str(self.resource_server_url).removesuffix("/")


class RequireAuthMiddleware:
    """Middleware that requires a valid Bearer token in the Authorization header.

    This will validate the token with the auth provider and store the resulting
    auth info in the request state.
    """

    def __init__(
        self,
        app: Any,
        required_scopes: list[str],
        resource_metadata_url: AnyHttpUrl | None = None,
        *,
        scopes_supported: list[str] | None = None,
    ):
        """Initialize the middleware.

        Args:
            app: ASGI application
            required_scopes: List of scopes that the token must have
            resource_metadata_url: Optional protected resource metadata URL for WWW-Authenticate header
            scopes_supported: Scopes that the WWW-Authenticate header tells clients to request.
                With `None`, the header lists `required_scopes` on a 403 and no scopes on a 401.
        """
        self.app = app
        self.required_scopes = required_scopes
        self.resource_metadata_url = resource_metadata_url
        self.scopes_supported = scopes_supported

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        auth_user = scope.get("user")
        if not isinstance(auth_user, AuthenticatedUser):
            error, description = "invalid_token", "Authentication required"
            if _bearer_token(Headers(raw=list(scope.get("headers", [])))) is None:
                # RFC 6750 §3.1: the challenge reports no error when no token was sent.
                await self._send_challenge(send, 401, error, description, error_in_header=False)
            else:
                await self._send_auth_error(send, status_code=401, error=error, description=description)
            return

        auth_credentials = scope.get("auth")

        for required_scope in self.required_scopes:
            # auth_credentials should always be provided; this is just paranoia
            if auth_credentials is None or required_scope not in auth_credentials.scopes:
                await self._send_auth_error(
                    send, status_code=403, error="insufficient_scope", description=f"Required scope: {required_scope}"
                )
                return

        await self.app(scope, receive, send)

    async def _send_auth_error(self, send: Send, status_code: int, error: str, description: str) -> None:
        """Refuse the token that was sent. Subclasses outside the SDK override this, so keep its signature."""
        await self._send_challenge(send, status_code, error, description, error_in_header=True)

    async def _send_challenge(
        self, send: Send, status_code: int, error: str, description: str, *, error_in_header: bool
    ) -> None:
        """Send an authentication error response with WWW-Authenticate header."""
        # Clients prefer the challenge's scopes to the metadata's, so sending `required_scopes` on a 401
        # would make them request fewer scopes than a server's own metadata route may advertise.
        scopes = self.scopes_supported
        if scopes is None and status_code == 403:
            scopes = self.required_scopes

        # Build WWW-Authenticate header value
        www_auth_parts = [f'error="{error}"', f'error_description="{description}"'] if error_in_header else []
        if self.resource_metadata_url:
            www_auth_parts.append(f'resource_metadata="{self.resource_metadata_url}"')
        if scopes:
            www_auth_parts.append(f'scope="{" ".join(scopes)}"')
        if not www_auth_parts:
            # RFC 6750 §3: a challenge needs at least one parameter.
            www_auth_parts.append('realm="mcp"')

        www_authenticate = f"Bearer {', '.join(www_auth_parts)}"

        # Send response
        body = {"error": error, "error_description": description}
        body_bytes = json.dumps(body).encode()

        await send(
            {
                "type": "http.response.start",
                "status": status_code,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body_bytes)).encode()),
                    (b"www-authenticate", www_authenticate.encode()),
                ],
            }
        )

        await send(
            {
                "type": "http.response.body",
                "body": body_bytes,
            }
        )
