"""Request checks shared by the HTTP server transports: Host/Origin header validation and body size limits."""

import logging
from collections import deque
from typing import Final

from pydantic import BaseModel, Field
from starlette.datastructures import Headers
from starlette.requests import Request
from starlette.responses import Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

logger = logging.getLogger(__name__)

DEFAULT_MAX_REQUEST_BODY_SIZE: Final = 4 * 1024 * 1024
"""Default maximum HTTP request body size in bytes (4 MiB)."""


# TODO(Marcelo): We should flatten these settings. To be fair, I don't think we should even have this middleware.
class TransportSecuritySettings(BaseModel):
    """Settings for MCP transport security features.

    These settings help protect against DNS rebinding attacks by validating incoming request headers.
    """

    enable_dns_rebinding_protection: bool = True
    """Enable DNS rebinding protection (recommended for production)."""

    allowed_hosts: list[str] = Field(default_factory=list)
    """List of allowed Host header values, compared case-insensitively.

    Only applies when `enable_dns_rebinding_protection` and `validate_host` are `True`.
    """

    allowed_origins: list[str] = Field(default_factory=list)
    """List of allowed Origin header values, compared case-insensitively.

    An entry such as `moz-extension://*` allows every origin with that scheme. `http://*` and `https://*`
    are not wildcards: list each HTTP or HTTPS origin.

    Only applies when `enable_dns_rebinding_protection` and `validate_origin` are `True`.
    """

    validate_host: bool = True
    """Check the Host header against `allowed_hosts`.

    Turn this off only if something else, such as a reverse proxy, validates the Host header.

    Only applies when `enable_dns_rebinding_protection` is `True`.
    """

    validate_origin: bool = True
    """Check the Origin header, when a request has one, against `allowed_origins`.

    The MCP specification requires servers to validate the Origin header, so turning this off leaves that to you.

    Only applies when `enable_dns_rebinding_protection` is `True`.
    """


def _is_allowed(value: str, allowlist: list[str]) -> bool:
    """Whether a Host or Origin value is in the allowlist, where an entry ending in `:*` matches any port."""
    # Scheme and host are case-insensitive (RFC 9110 section 4.2.3), and neither header carries a path.
    value = value.lower()
    entries = {entry.lower() for entry in allowlist}
    if value in entries:
        return True
    base, colon, port = value.rpartition(":")
    return bool(colon and port.isascii() and port.isdigit() and f"{base}:*" in entries)


def _is_scheme_allowed(origin: str, allowlist: list[str]) -> bool:
    """Whether the allowlist has a `<scheme>://*` entry for this origin's scheme, ignoring case."""
    scheme, separator, _ = origin.lower().partition("://")
    # A wildcard for http or https would let in every website.
    if not separator or scheme in ("http", "https"):
        return False
    return any(entry.lower() == f"{scheme}://*" for entry in allowlist)


# TODO(Marcelo): This should be a proper ASGI middleware. I'm sad to see this.
class TransportSecurityMiddleware:
    """Middleware to enforce DNS rebinding protection for MCP transport endpoints."""

    def __init__(self, settings: TransportSecuritySettings | None = None):
        # If not specified, disable DNS rebinding protection by default for backwards compatibility
        self.settings = settings or TransportSecuritySettings(enable_dns_rebinding_protection=False)

    def _validate_host(self, host: str | None) -> bool:
        """Validate the Host header against allowed values."""
        if not host:
            logger.warning("Missing Host header in request")
            return False

        if _is_allowed(host, self.settings.allowed_hosts):
            return True

        logger.warning("Invalid Host header: %r", host[:256])
        return False

    def _validate_origin(self, origin: str | None) -> bool:
        """Validate the Origin header against allowed values."""
        # Origin can be absent for same-origin requests
        if not origin:
            return True

        allowlist = self.settings.allowed_origins
        if _is_allowed(origin, allowlist) or _is_scheme_allowed(origin, allowlist):
            return True

        logger.warning("Invalid Origin header: %r", origin[:256])
        return False

    def _validate_content_type(self, content_type: str | None) -> bool:
        """Validate the Content-Type header for POST requests."""
        return content_type is not None and content_type.lower().startswith("application/json")

    async def validate_request(self, request: Request, is_post: bool = False) -> Response | None:
        """Validate request headers for DNS rebinding protection.

        Returns None if validation passes, or an error Response if validation fails.
        """
        # Always validate Content-Type for POST requests
        if is_post:
            content_type = request.headers.get("content-type")
            if not self._validate_content_type(content_type):
                return Response("Invalid Content-Type header", status_code=400)

        # Skip remaining validation if DNS rebinding protection is disabled
        if not self.settings.enable_dns_rebinding_protection:
            return None

        # Validate Host header
        if self.settings.validate_host:
            hosts = request.headers.getlist("host")
            if len(hosts) > 1:
                logger.warning("Multiple Host headers in request")
                return Response("Invalid Host header", status_code=421)
            if not self._validate_host(hosts[0] if hosts else None):
                return Response("Invalid Host header", status_code=421)

        # Validate Origin header
        if self.settings.validate_origin:
            origins = request.headers.getlist("origin")
            if len(origins) > 1:
                logger.warning("Multiple Origin headers in request")
                return Response("Invalid Origin header", status_code=403)
            if not self._validate_origin(origins[0] if origins else None):
                return Response("Invalid Origin header", status_code=403)

        return None


class RequestBodyLimitMiddleware:
    """Reject oversized HTTP request bodies before invoking an ASGI application."""

    def __init__(self, app: ASGIApp, max_body_size: int) -> None:
        self.app = app
        self.max_body_size = max_body_size

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = Headers(scope=scope)
        content_length = headers.get("content-length")
        if content_length is not None:
            try:
                declared_size = int(content_length)
            except ValueError:
                pass
            else:
                if declared_size > self.max_body_size:
                    response = Response("Request body too large", status_code=413)
                    return await response(scope, receive, send)

        received_body = bytearray()
        received_request = False
        body_complete = False
        trailing_message: Message | None = None
        while True:
            message = await receive()
            if message["type"] != "http.request":
                trailing_message = message
                break

            received_request = True
            body = message.get("body", b"")
            if len(received_body) + len(body) > self.max_body_size:
                response = Response("Request body too large", status_code=413)
                return await response(scope, receive, send)
            received_body.extend(body)
            if not message.get("more_body", False):
                body_complete = True
                break

        cached_messages: deque[Message] = deque()
        if received_request:
            cached_messages.append(
                {"type": "http.request", "body": bytes(received_body), "more_body": not body_complete}
            )
        if trailing_message is not None:
            cached_messages.append(trailing_message)

        async def replay() -> Message:
            if cached_messages:
                return cached_messages.popleft()
            return await receive()

        await self.app(scope, replay, send)
