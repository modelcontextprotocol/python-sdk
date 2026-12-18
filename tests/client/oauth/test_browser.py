"""`authorize_in_browser` and its loopback listener, over real sockets."""

import queue
import re
import threading
import webbrowser
from functools import partial
from typing import NoReturn

import anyio
import anyio.to_thread
import httpx2
import pytest
from anyio.abc import SocketAttribute, SocketListener, SocketStream
from anyio.streams.stapled import MultiListener
from inline_snapshot import snapshot

from mcp.client.oauth import (
    AuthorizationFailedError,
    Challenge,
    OAuthApp,
    OAuthError,
    ServerSettings,
    UserAuth,
    authorize_in_browser,
    issuer_hash,
)
from tests.client.oauth._harness import (
    AUTHORIZE_URL,
    ISSUER,
    SERVER_URL,
    Network,
    Store,
    authorize,
    call_server,
    get_authorization_url,
    on_asyncio,
    open_url,
    user_auth,
    visit,
)

pytestmark = [pytest.mark.anyio, on_asyncio]

START_URL = re.compile(r"http://127\.0\.0\.1:\d+/[0-9a-f]{32}")


def local_auth(redirect_uri: str | None = None) -> UserAuth:
    return OAuthApp("Test app", store=Store(), redirect_uri=redirect_uri).auth(SERVER_URL, user_id="alice")


def auth_on_port(port: int, store: Store) -> UserAuth:
    return user_auth(ServerSettings(redirect_uri=f"http://127.0.0.1:{port}/{{issuer_hash}}/callback"), store=store)


async def connect_to_listener(start_url: str) -> SocketStream:
    url = httpx2.URL(start_url)
    assert url.port is not None
    return await anyio.connect_tcp(url.host, url.port)


async def send_to_listener(start_url: str, data: bytes) -> bytes:
    """Return the whole response, even though the SDK cancels `open_url` once it has the callback."""
    with anyio.fail_after(5, shield=True):
        async with await connect_to_listener(start_url) as stream:
            await stream.send(data)
            await stream.send_eof()
            return b"".join([chunk async for chunk in stream])


async def test_by_default_the_url_is_printed_and_the_system_browser_opens_a_loopback_url_that_redirects_to_it(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """SDK-defined: the flow finishes even if `webbrowser.open` blocks until the user closes the browser."""
    auth, opened_urls, browser_closed = local_auth(), queue.Queue[str](), threading.Event()

    def open_until_closed(url: str) -> None:
        opened_urls.put(url)
        assert browser_closed.wait(5)

    monkeypatch.setattr(webbrowser, "open", open_until_closed)

    with anyio.fail_after(5):
        async with anyio.create_task_group() as tg:
            tg.start_soon(authorize_in_browser, auth)
            start_url = await anyio.to_thread.run_sync(partial(opened_urls.get, timeout=5))
            assert START_URL.fullmatch(start_url)
            url = await get_authorization_url(start_url)
            await open_url(start_url)
            assert capsys.readouterr() == ("", f"Open this URL to authorize the application: {url}\n")
    browser_closed.set()

    assert await call_server(auth) == "access-1"


async def test_open_url_receives_a_loopback_url_that_redirects_to_the_authorization_url() -> None:
    """SDK-defined: it is the same kind of URL that the SDK opens by default."""
    auth = local_auth()

    async def browser(url: str) -> None:
        assert START_URL.fullmatch(url)
        await open_url(url)

    with anyio.fail_after(5):
        await authorize_in_browser(auth, open_url=browser)

    assert await call_server(auth) == "access-1"


async def test_the_flow_requests_the_scopes_of_the_challenge() -> None:
    """Spec-recommended: the challenge's scopes have priority over those in the metadata."""
    auth, challenge = local_auth(), Challenge(server_url=SERVER_URL, params={"scope": "write"})

    with anyio.fail_after(5):
        await authorize_in_browser(auth, challenge, open_url=open_url)

    assert (await auth.status()).scopes == ("write",)


@pytest.mark.parametrize(
    ("configured", "without_port"),
    [
        (None, f"http://127.0.0.1/{issuer_hash(ISSUER)}/callback"),
        ("http://localhost:0/{issuer_hash}/done", f"http://localhost/{issuer_hash(ISSUER)}/done"),
    ],
)
async def test_the_redirect_uri_gets_a_free_port(network: Network, configured: str | None, without_port: str) -> None:
    """SDK-defined: an authorization server must allow any port on a loopback address (RFC 8252, section 7.3)."""
    auth = local_auth(configured)

    with anyio.fail_after(5):
        await authorize_in_browser(auth, open_url=open_url)

    [request] = network.sent(AUTHORIZE_URL)
    assert httpx2.URL(request.query["redirect_uri"]).copy_with(port=None) == without_port
    assert await call_server(auth) == "access-1"


async def test_a_later_flow_listens_on_the_registered_port_and_keeps_its_client_id(
    monkeypatch: pytest.MonkeyPatch, store: Store, network: Network
) -> None:
    """SDK-defined: the SDK reuses a client only with the same redirect URI."""
    listener = await anyio.create_tcp_listener(local_host="127.0.0.1")  # Keeps other processes from taking the port.
    port = listener.extra(SocketAttribute.local_port)
    await authorize(auth_on_port(port, store))
    auth = OAuthApp("Test app", store=store).auth(SERVER_URL, user_id="alice")

    async def create_tcp_listener(*, local_host: str, local_port: int) -> MultiListener[SocketStream]:
        assert local_port == port
        return listener

    monkeypatch.setattr(anyio, "create_tcp_listener", create_tcp_listener)

    with anyio.fail_after(5):
        await authorize_in_browser(auth, open_url=open_url)

    assert [request.query["client_id"] for request in network.sent(AUTHORIZE_URL)] == ["client-1", "client-1"]


@pytest.mark.parametrize(("configured_port", "expected_ports"), [(0, [8000, 0]), (9000, [9000])])
async def test_a_later_flow_changes_port_if_the_registered_port_is_in_use_or_another_is_configured(
    monkeypatch: pytest.MonkeyPatch, store: Store, configured_port: int, expected_ports: list[int]
) -> None:
    """SDK-defined: the SDK registers a new client for the new redirect URI."""
    await authorize(auth_on_port(8000, store))
    auth = auth_on_port(configured_port, store)
    listener = await anyio.create_tcp_listener(local_host="127.0.0.1")
    ports: list[int] = []

    async def create_tcp_listener(*, local_host: str, local_port: int) -> MultiListener[SocketStream]:
        ports.append(local_port)
        if local_port == 8000:
            raise OSError("Address already in use")
        return listener

    monkeypatch.setattr(anyio, "create_tcp_listener", create_tcp_listener)

    with anyio.fail_after(5):
        await authorize_in_browser(auth, open_url=open_url)

    assert ports == expected_ports
    assert await call_server(auth) == "access-2"


@pytest.mark.parametrize("host", ["127.0.0.1", "[::1]", "localhost"])
async def test_a_configured_port_that_is_in_use_raises(monkeypatch: pytest.MonkeyPatch, host: str) -> None:
    """SDK-defined: the SDK doesn't choose another port, because the redirect URI may be pre-registered."""

    async def create_tcp_listener(*, local_host: str, local_port: int) -> NoReturn:
        assert (local_host, local_port) == (host.strip("[]"), 8000)
        raise OSError("Address already in use")

    # With a real conflict, anyio 4.10 doesn't close a socket, and its `ResourceWarning` fails a later test.
    monkeypatch.setattr(anyio, "create_tcp_listener", create_tcp_listener)

    with pytest.raises(OAuthError) as exc_info:
        await authorize_in_browser(local_auth(f"http://{host}:8000/{{issuer_hash}}/callback"), open_url=open_url)

    assert exc_info.value.reason == "port_unavailable"


@pytest.mark.parametrize("origin", ["http://0.0.0.0:0", "https://127.0.0.1:0", "http://127.0.0.1"])
async def test_a_redirect_uri_that_is_not_loopback_http_with_a_port_raises(network: Network, origin: str) -> None:
    """SDK-defined: it raises before it registers a client that could never receive its callback."""
    with pytest.raises(OAuthError) as exc_info:
        await authorize_in_browser(local_auth(origin + "/{issuer_hash}/callback"), open_url=open_url)

    assert exc_info.value.reason == "invalid_settings"
    assert network.requests == []


async def test_the_response_to_the_callback_tells_the_user_to_close_the_tab() -> None:
    """SDK-defined: the response is complete before the listener closes."""
    responses: list[bytes] = []

    async def browser(url: str) -> None:
        callback_url = httpx2.URL(await visit(await get_authorization_url(url)))
        responses.append(await send_to_listener(url, b"GET %b HTTP/1.1\r\n\r\n" % callback_url.raw_path))

    with anyio.fail_after(5):
        await authorize_in_browser(local_auth(), open_url=browser)

    assert responses == snapshot(
        [b"HTTP/1.0 200 OK\r\nContent-Type: text/plain\r\n\r\nYou can close this tab and return to the application."]
    )


@pytest.mark.parametrize(
    "data",
    [
        pytest.param(b"GET /favicon.ico HTTP/1.1\r\n\r\n", id="other-path"),
        pytest.param(b"GET /callback?code=old&state=old HTTP/1.1\r\n\r\n", id="earlier-flow"),
        pytest.param(b"GET /call", id="incomplete"),
        pytest.param(b"hello\r\n\r\n", id="not-http"),
        pytest.param(b"a" * 64 * 1024, id="too-long"),
    ],
)
async def test_any_other_request_gets_a_404_and_the_flow_continues(data: bytes) -> None:
    """SDK-defined: only a request with this flow's `state` is the callback."""
    auth = local_auth()

    async def browser(url: str) -> None:
        assert (await send_to_listener(url, data)).startswith(b"HTTP/1.0 404 ")
        await open_url(url)

    with anyio.fail_after(5):
        await authorize_in_browser(auth, open_url=browser)

    assert await call_server(auth) == "access-1"


async def test_a_callback_whose_path_starts_with_two_slashes_does_not_match_the_redirect_uri() -> None:
    """SDK-defined: the first segment is part of the path, and not a host."""

    async def browser(url: str) -> None:
        callback_url = httpx2.URL(await visit(await get_authorization_url(url)))
        await send_to_listener(url, b"GET //other%b HTTP/1.1\r\n\r\n" % callback_url.raw_path)

    with anyio.fail_after(5), pytest.raises(AuthorizationFailedError) as exc_info:
        await authorize_in_browser(local_auth(), open_url=browser)

    assert exc_info.value.reason == "redirect_uri_mismatch"


@pytest.mark.parametrize("failure", [OSError, anyio.BrokenResourceError])
async def test_the_flow_continues_after_accepting_a_connection_fails(
    monkeypatch: pytest.MonkeyPatch, failure: type[Exception]
) -> None:
    """SDK-defined: the failure is simulated, because a reset connection causes it only on macOS and Windows."""
    auth, serve = local_auth(), SocketListener.serve

    async def fail_once(*args: object) -> NoReturn:
        monkeypatch.setattr(SocketListener, "serve", serve)
        raise failure

    monkeypatch.setattr(SocketListener, "serve", fail_once)

    with anyio.fail_after(5):
        await authorize_in_browser(auth, open_url=open_url)

    assert await call_server(auth) == "access-1"


async def test_the_flow_finishes_while_open_url_still_has_an_idle_connection() -> None:
    """SDK-defined: browsers open connections in advance, and `open_url` may run until its window closes."""
    auth = local_auth()

    async def browser(url: str) -> None:
        async with await connect_to_listener(url):
            with anyio.CancelScope(shield=True):
                await open_url(url)
            await anyio.sleep_forever()

    with anyio.fail_after(5):
        await authorize_in_browser(auth, open_url=browser)

    assert await call_server(auth) == "access-1"


async def test_the_flow_fails_if_the_callback_does_not_arrive_within_the_timeout() -> None:
    """SDK-defined: the SDK can't detect that the user has closed the tab."""
    with anyio.fail_after(5), pytest.raises(AuthorizationFailedError) as exc_info:
        await authorize_in_browser(local_auth(), open_url=lambda url: anyio.sleep_forever(), timeout=0)

    assert exc_info.value.reason == "expired"


async def test_an_exception_from_open_url_is_the_cause_of_an_oauth_error() -> None:
    """SDK-defined: the error is not in an exception group, although the listener runs in a task group."""
    failure = FileNotFoundError("firefox")

    async def browser(url: str) -> None:
        raise failure

    with anyio.fail_after(5), pytest.raises(OAuthError) as exc_info:
        await authorize_in_browser(local_auth(), open_url=browser)

    assert exc_info.value.reason == "application_error"
    assert exc_info.value.__cause__ is failure
