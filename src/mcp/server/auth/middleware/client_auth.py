import base64
import hmac
import time
from typing import Any
from urllib.parse import unquote

from starlette.requests import Request

from mcp.server.auth.provider import OAuthAuthorizationServerProvider
from mcp.shared.auth import OAuthClientInformationFull


class AuthenticationError(Exception):
    def __init__(self, message: str):
        self.message = message


class ClientAuthenticator:
    """ClientAuthenticator is a callable which validates requests from a client
    application, used to verify /token calls.

    If, during registration, the client requested to be issued a secret, the
    authenticator asserts that /token calls must be authenticated with
    that same secret.

    NOTE: clients can opt for no authentication during registration, in which case this
    logic is skipped.
    """

    def __init__(self, provider: OAuthAuthorizationServerProvider[Any, Any, Any]):
        """Initialize the authenticator.

        Args:
            provider: Provider to look up client information
        """
        self.provider = provider

    async def authenticate_request(self, request: Request) -> OAuthClientInformationFull:
        """Authenticate a client from an HTTP request.

        Extracts client credentials from the appropriate location based on the
        client's registered authentication method and validates them.

        Args:
            request: The HTTP request containing client credentials

        Returns:
            The authenticated client information

        Raises:
            AuthenticationError: If authentication fails
        """
        form_data = await request.form()
        auth_header = request.headers.get("Authorization", "")
        client_id = form_data.get("client_id")
        # The id may be only in the Basic header (RFC 6749 §2.3.1). That identifies any client;
        # its registered auth method still decides where the secret is read from.
        if not client_id and auth_header.startswith("Basic "):
            client_id, _ = _decode_basic_credentials(auth_header)
        if not client_id:
            raise AuthenticationError("Missing client_id")

        client = await self.provider.get_client(str(client_id))
        if not client:
            raise AuthenticationError("Invalid client_id")  # pragma: no cover

        request_client_secret: str | None = None

        if client.token_endpoint_auth_method == "client_secret_basic":
            if not auth_header.startswith("Basic "):
                raise AuthenticationError("Missing or invalid Basic authentication in Authorization header")

            basic_client_id, request_client_secret = _decode_basic_credentials(auth_header)
            if basic_client_id != client_id:
                raise AuthenticationError("Client ID mismatch in Basic auth")

        elif client.token_endpoint_auth_method == "client_secret_post":
            raw_form_data = form_data.get("client_secret")
            # form_data.get() can return an UploadFile or None, so we need to check if it's a string
            if isinstance(raw_form_data, str):
                request_client_secret = str(raw_form_data)

        elif client.token_endpoint_auth_method == "none":
            request_client_secret = None
        else:
            raise AuthenticationError(  # pragma: no cover
                f"Unsupported auth method: {client.token_endpoint_auth_method}"
            )

        # A client registered for a secret-based auth method but with no stored secret is
        # misconfigured: nothing was actually verified above, so it must not pass authentication.
        if client.token_endpoint_auth_method != "none" and not client.client_secret:
            raise AuthenticationError("Client is registered for secret-based authentication but has no stored secret")

        # If client from the store expects a secret, validate that the request provides
        # that secret
        if client.client_secret:
            if not request_client_secret:
                raise AuthenticationError("Client secret is required")

            # hmac.compare_digest requires that both arguments are either bytes or a `str` containing
            # only ASCII characters. Since we do not control `request_client_secret`, we encode both
            # arguments to bytes.
            if not hmac.compare_digest(client.client_secret.encode(), request_client_secret.encode()):
                raise AuthenticationError("Invalid client_secret")

            if client.client_secret_expires_at and client.client_secret_expires_at < int(time.time()):
                raise AuthenticationError("Client secret has expired")  # pragma: no cover

        return client


def _decode_basic_credentials(auth_header: str) -> tuple[str, str]:
    """Decode `Basic base64(client_id:client_secret)`, URL-decoding both parts per RFC 6749 §2.3.1."""
    try:
        decoded = base64.b64decode(auth_header.removeprefix("Basic ")).decode("utf-8")
        client_id, client_secret = decoded.split(":", 1)
    except ValueError as exc:
        raise AuthenticationError("Invalid Basic authentication header") from exc
    return unquote(client_id), unquote(client_secret)
