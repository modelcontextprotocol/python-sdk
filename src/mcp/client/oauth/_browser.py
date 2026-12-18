"""Runs the authorization code flow in a local browser, with a loopback redirect URI (RFC 8252)."""

import secrets
import sys
import threading
import webbrowser
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager, suppress
from urllib.parse import parse_qsl, urlsplit

import anyio
import httpx2
from anyio.abc import Listener, SocketAttribute, SocketStream
from anyio.streams.buffered import BufferedByteReceiveStream
from anyio.streams.stapled import MultiListener

from mcp.client.oauth._challenge import Challenge
from mcp.client.oauth._errors import AuthorizationFailedError, OAuthError, wrap_errors
from mcp.client.oauth._models import AuthorizationRequest
from mcp.client.oauth._user_auth import UserAuth
from mcp.shared._per_request_error import ungroup_per_request_error

_DEFAULT_REDIRECT_URI = "http://127.0.0.1:0/{issuer_hash}/callback"
_ACCEPT_RETRY_SECONDS = 0.01
_MAX_REQUEST_BYTES = 64 * 1024
_OK = b"HTTP/1.0 200 OK\r\nContent-Type: text/plain\r\n\r\nYou can close this tab and return to the application."
_NOT_FOUND = b"HTTP/1.0 404 Not Found\r\n\r\n"


def _open_browser(authorization_url: str, start_url: str) -> None:
    def run() -> None:
        print(f"Open this URL to authorize the application: {authorization_url}", file=sys.stderr)
        webbrowser.open(start_url)

    # Some browsers block until they are closed, and an abandoned anyio worker thread would keep the process alive.
    threading.Thread(target=run, daemon=True).start()


async def authorize_in_browser(
    auth: UserAuth,
    challenge: Challenge | None = None,
    *,
    open_url: Callable[[str], Awaitable[object]] | None = None,
    timeout: float = 300,
) -> None:
    """Run the authorization code flow in this machine's browser. You can pass this as `authorization_handler`.

    This listens for the callback on the configured redirect URI. It picks a free loopback port if there is no
    redirect URI or its port is 0. See `BrowserAuth` for `open_url`.

    Raises:
        AuthorizationFailedError: The flow failed, or the user declined or did not finish within `timeout` seconds.
    """
    settings = await auth.get_settings()
    session_id = secrets.token_hex(16)
    port = await _registered_port(auth)
    async with _listen(settings.redirect_uri or _DEFAULT_REDIRECT_URI, port) as (listener, redirect_uri):
        request = await auth.start_authorization(challenge, session_id=session_id, redirect_uri=redirect_uri)
        callback_url = await _receive_callback(listener, request, open_url, timeout)
    await auth.finish_authorization(callback_url, session_id=session_id)


async def _registered_port(auth: UserAuth) -> int | None:
    """Return the port of the registered redirect URI. The SDK reuses a client only with the same redirect URI."""
    inputs = (await auth._load()).registration_inputs  # pyright: ignore[reportPrivateUsage]
    return urlsplit(inputs.redirect_uri).port if inputs else None


@asynccontextmanager
async def _listen(
    redirect_uri: str, preferred_port: int | None
) -> AsyncGenerator[tuple[MultiListener[SocketStream], str]]:
    """Yield a listener, and `redirect_uri` with the listener's port."""
    url = urlsplit(redirect_uri)
    if url.scheme != "http" or url.hostname not in ("127.0.0.1", "::1", "localhost") or url.port is None:
        raise OAuthError("authorize_in_browser needs a loopback redirect_uri with a port", reason="invalid_settings")
    # With port 0, each address of `localhost` could get a different port.
    host = "127.0.0.1" if (url.hostname, url.port) == ("localhost", 0) else url.hostname
    listener = None
    if url.port == 0 and preferred_port:
        with suppress(OSError):
            listener = await anyio.create_tcp_listener(local_host=host, local_port=preferred_port)
    try:
        listener = listener or await anyio.create_tcp_listener(local_host=host, local_port=url.port)
    except OSError as exc:
        raise OAuthError(f"Could not listen for the callback on {url.netloc}", reason="port_unavailable") from exc
    async with listener:
        netloc = f"{url.netloc.rpartition(':')[0]}:{listener.extra(SocketAttribute.local_port)}"
        yield listener, url._replace(netloc=netloc).geturl()


async def _receive_callback(
    listener: MultiListener[SocketStream],
    request: AuthorizationRequest,
    open_url: Callable[[str], Awaitable[object]] | None,
    timeout: float,
) -> str:
    callback_urls: list[str] = []
    host, port = listener.listeners[0].extra(SocketAttribute.local_address)
    origin = str(httpx2.URL(scheme="http", host=host, port=port))
    start_path = f"/{secrets.token_hex(16)}"
    responses = {start_path: f"HTTP/1.0 302 Found\r\nLocation: {request.url}\r\n\r\n".encode()}

    async def respond(stream: SocketStream) -> None:
        async with stream:
            target = await _read_request_target(stream)
            is_callback = ("state", request.state) in parse_qsl(target.partition("?")[2])
            with suppress(anyio.BrokenResourceError):
                await stream.send(_OK if is_callback else responses.get(target, _NOT_FOUND))
        if is_callback:
            callback_urls.append(origin + target)
            waiting.cancel()

    async def serve(socket_listener: Listener[SocketStream]) -> None:
        while True:
            try:
                await socket_listener.serve(respond, tg)
            except (OSError, anyio.BrokenResourceError):  # Accepting a connection can fail if the peer has reset it.
                await anyio.sleep(_ACCEPT_RETRY_SECONDS)

    async def open_start_url() -> None:
        with wrap_errors("open_url"):
            if open_url:
                await open_url(origin + start_path)
            else:
                _open_browser(request.url, origin + start_path)

    with ungroup_per_request_error(), anyio.move_on_after(timeout) as waiting:
        async with anyio.create_task_group() as tg:
            tg.start_soon(open_start_url)
            for socket_listener in listener.listeners:
                tg.start_soon(serve, socket_listener)
    if not callback_urls:
        raise AuthorizationFailedError("Timed out waiting for the user to authorize in the browser", reason="expired")
    return callback_urls[0]


async def _read_request_target(stream: SocketStream) -> str:
    """Return the path and query of an HTTP request, or an empty string if the peer sends anything else."""
    try:
        head = await BufferedByteReceiveStream(stream).receive_until(b"\r\n\r\n", _MAX_REQUEST_BYTES)
        _method, target, _rest = head.decode("latin-1").split(" ", 2)
    except (anyio.IncompleteRead, anyio.DelimiterNotFound, anyio.BrokenResourceError, ValueError):
        return ""
    return target
