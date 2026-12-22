"""Sends the SDK's own OAuth requests, and reads their responses."""

import re
import ssl
import time
import zlib
from collections.abc import AsyncGenerator, Callable, Mapping
from contextlib import aclosing, asynccontextmanager, suppress
from email.utils import parsedate_to_datetime
from http.cookiejar import CookieJar, DefaultCookiePolicy
from typing import Any, TypeVar

import anyio
import httpx2
from pydantic import TypeAdapter, ValidationError

from mcp.client.oauth._errors import OAuthError, OAuthUnavailableError
from mcp.client.oauth._models import Document
from mcp.client.oauth._urls import origin, parse_url
from mcp.shared._httpx_utils import next_request_within_origin

_TIMEOUT_SECONDS = 30  # The connect timeout is a third of this, and has to allow for a five-second DNS retry.
_MAX_RETRY_AFTER_SECONDS = 3600
_MAX_BODY_BYTES = 256 * 1024
_MAX_REDIRECTS = 5

_JSON_OBJECT = TypeAdapter(dict[str, Any])
_DocumentT = TypeVar("_DocumentT", bound=Document)


async def send(
    http_client_factory: Callable[[], httpx2.AsyncClient] | None,
    method: str,
    url: str,
    *,
    headers: Mapping[str, str] | None = None,
    data: Mapping[str, str] | None = None,
    json: Mapping[str, Any] | None = None,
    timeout: float = _TIMEOUT_SECONDS,
    read_body: bool = True,
) -> httpx2.Response:
    """Send a request with a new HTTP client, so that it shares no connections with the requests of other users."""
    async with (http_client_factory or httpx2.AsyncClient)() as client:
        _remove_credentials(client)  # A server may have chosen `url`.
        # Leave time for the response, because a refresh token may only work once.
        timeouts = httpx2.Timeout(timeout, pool=timeout / 3, connect=timeout / 3)
        request = client.build_request(method, parse_url(url), data=data, json=json, timeout=timeouts)
        request.headers.update({"Accept": "application/json", "Accept-Encoding": "identity", **(headers or {})})
        try:
            with anyio.fail_after(timeout):
                async with _stream(client, request) as response:
                    return without_request(response, await _read_body(response) if read_body else b"")
        # Don't chain httpx2's tracebacks. Some loggers print their variables, which contain the request.
        except (httpx2.TimeoutException, TimeoutError):
            raise OAuthUnavailableError(f"A request to {origin(url)} timed out", reason="timeout") from None
        # httpx2 doesn't raise `RequestError` for an invalid `Location`, or for a TLS error after the handshake.
        except (httpx2.RequestError, httpx2.InvalidURL, UnicodeError, ssl.SSLError) as exc:
            exc.__traceback__ = None
            raise OAuthUnavailableError(f"A request to {origin(url)} failed", reason="network_error") from exc


def without_request(response: httpx2.Response, body: bytes = b"") -> httpx2.Response:
    """Copy the status and headers of `response`, but not its request, which may contain secrets."""
    headers = response.headers.copy()
    headers.pop("Content-Encoding", None)
    headers.pop("Content-Length", None)
    return httpx2.Response(response.status_code, headers=headers, content=body)


def json_object(response: httpx2.Response) -> dict[str, Any]:
    """Return the JSON object in `response`, without the nulls and empty strings that servers use for unset fields."""
    try:
        body = _JSON_OBJECT.validate_json(response.content.decode("utf-8-sig", "replace"))  # RFC 8259, section 8.1.
    except ValidationError:
        return {}
    return {name: value for name, value in body.items() if value not in (None, "")}


def parse(model: type[_DocumentT], body: Mapping[str, Any]) -> _DocumentT:
    try:
        return model.model_validate(body)
    except ValidationError as exc:
        fields = ", ".join(sorted({str(error["loc"][0]) for error in exc.errors()}))
        message = f"The server's response has a missing or invalid {fields}"
        raise OAuthError(message, reason="invalid_response") from None


def error_code(value: object) -> str | None:
    """Return `value` if it looks like an OAuth error code. Some servers copy the request's secrets into `error`."""
    return value if isinstance(value, str) and re.fullmatch(r"[a-z_]{1,48}|[A-Z_]{1,48}", value) else None


def is_outage(response: httpx2.Response) -> bool:
    return (
        response.is_server_error
        or response.status_code in (408, 429)
        or json_object(response).get("error") in ("server_error", "temporarily_unavailable")
    )


def outage_error(response: httpx2.Response, action: str) -> OAuthError:
    return _response_error(OAuthUnavailableError, response, action, "server_unavailable")


def raise_for_error(response: httpx2.Response, action: str, reason: str) -> None:
    """Raise `OAuthUnavailableError` for an outage, or `OAuthError` with `reason` if the server refused."""
    if is_outage(response):
        raise outage_error(response, action)
    if not response.is_success or "error" in json_object(response):
        raise _response_error(OAuthError, response, action, reason)


def _remove_credentials(client: httpx2.AsyncClient) -> None:
    client.cookies = CookieJar(DefaultCookiePolicy(netscape=False))  # Neither parses nor sends cookies.
    client.params = {}  # These would replace the query of the URL.
    client.headers = [header for header in client.headers.raw if header[0].lower() == b"user-agent"]


@asynccontextmanager
async def _stream(client: httpx2.AsyncClient, request: httpx2.Request) -> AsyncGenerator[httpx2.Response]:
    for _ in range(_MAX_REDIRECTS + 1):
        response = await client.send(request, stream=True, auth=httpx2.Auth(), follow_redirects=False)
        async with aclosing(response):
            next_request = next_request_within_origin(response)
            if next_request is None:
                yield response
                return
        request = next_request
    raise httpx2.TooManyRedirects("Too many redirects")


async def _read_body(response: httpx2.Response) -> bytes:
    """Return at most `_MAX_BODY_BYTES` of the body. The limit applies both before and after decompression."""
    response.headers.pop("Content-Encoding", None)  # Otherwise httpx2 decompresses the body before the limit applies.
    body = bytearray()
    async for chunk in response.aiter_bytes():
        body += chunk
        if len(body) >= _MAX_BODY_BYTES:
            break
    with suppress(zlib.error):  # Some servers ignore `Accept-Encoding`. Adding 32 detects gzip and deflate.
        return zlib.decompressobj(zlib.MAX_WBITS + 32).decompress(body, _MAX_BODY_BYTES)
    return bytes(body[:_MAX_BODY_BYTES])


def _response_error(error_type: type[OAuthError], response: httpx2.Response, action: str, reason: str) -> OAuthError:
    body = json_object(response)
    code = error_code(body.get("error"))
    return error_type(
        f"{action} failed with HTTP {response.status_code}" + (f": {code!r}" if code else ""),
        reason=reason,
        error_code=code,
        description=str(body["error_description"]) if "error_description" in body else None,
        response=response,
        retry_after=_retry_after(response),
    )


def _retry_after(response: httpx2.Response) -> float | None:
    value = response.headers.get("Retry-After", "")
    try:
        seconds = int(value) if value.isdigit() else parsedate_to_datetime(value).timestamp() - time.time()
    except (ValueError, OverflowError):
        return None
    return min(seconds, _MAX_RETRY_AFTER_SECONDS) if seconds > 0 else None
