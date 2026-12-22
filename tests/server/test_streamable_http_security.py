"""Tests for StreamableHTTP server DNS rebinding protection."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import anyio
import httpx2
import pytest
from starlette.applications import Starlette
from starlette.routing import Mount

from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from mcp.server import Server
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from mcp.server.transport_security import TransportSecuritySettings
from tests.interaction.transports import StreamingASGITransport

SERVER_NAME = "test_streamable_http_security_server"

# The in-process app is mounted at this origin purely so URLs are well-formed and the default
# Host header is a localhost form; nothing listens here.
BASE_URL = "http://127.0.0.1:8000"


@asynccontextmanager
async def streamable_http_security_client(
    security_settings: TransportSecuritySettings | None = None,
    headers: dict[str, str] | None = None,
) -> AsyncIterator[httpx2.AsyncClient]:
    """Yield an httpx2 client served in process by a StreamableHTTP app with the given settings."""
    session_manager = StreamableHTTPSessionManager(app=Server(SERVER_NAME), security_settings=security_settings)
    app = Starlette(routes=[Mount("/", app=session_manager.handle_request)])

    async with session_manager.run():
        async with httpx2.AsyncClient(
            transport=StreamingASGITransport(app), base_url=BASE_URL, headers=headers
        ) as client:
            yield client


def _base_headers() -> dict[str, str]:
    """Headers every well-formed request carries, so each test varies only the header under test."""
    return {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}


def _initialize_body() -> dict[str, object]:
    """A minimal initialize POST body; these tests assert header validation, not the handshake."""
    return {"jsonrpc": "2.0", "method": "initialize", "id": 1, "params": {}}


@pytest.mark.anyio
async def test_streamable_http_security_default_settings() -> None:
    """With default security settings, a request with localhost headers is served."""
    async with streamable_http_security_client() as client:
        response = await client.post("/", json=_initialize_body(), headers=_base_headers())
        assert response.status_code == 200
        assert "mcp-session-id" in response.headers


@pytest.mark.anyio
async def test_streamable_http_security_invalid_host_header() -> None:
    """A Host header outside allowed_hosts is rejected with 421."""
    security_settings = TransportSecuritySettings(enable_dns_rebinding_protection=True)

    async with streamable_http_security_client(security_settings) as client:
        response = await client.post("/", json=_initialize_body(), headers=_base_headers() | {"Host": "evil.com"})
        assert response.status_code == 421
        assert response.text == "Invalid Host header"


@pytest.mark.anyio
async def test_streamable_http_security_invalid_origin_header() -> None:
    """An Origin header outside allowed_origins is rejected with 403."""
    security_settings = TransportSecuritySettings(enable_dns_rebinding_protection=True, allowed_hosts=["127.0.0.1:*"])

    async with streamable_http_security_client(security_settings) as client:
        response = await client.post(
            "/", json=_initialize_body(), headers=_base_headers() | {"Origin": "http://evil.com"}
        )
        assert response.status_code == 403
        assert response.text == "Invalid Origin header"


@pytest.mark.anyio
async def test_streamable_http_security_invalid_content_type() -> None:
    """A POST whose Content-Type is not application/json (or is missing) is rejected with 400."""
    async with streamable_http_security_client() as client:
        response = await client.post("/", headers=_base_headers() | {"Content-Type": "text/plain"}, content="test")
        assert response.status_code == 400
        assert response.text == "Invalid Content-Type header"

        response = await client.post("/", headers={"Accept": "application/json, text/event-stream"}, content="test")
        assert response.status_code == 400
        assert response.text == "Invalid Content-Type header"


@pytest.mark.anyio
async def test_streamable_http_security_disabled() -> None:
    """With protection explicitly disabled, a disallowed Host is still served."""
    settings = TransportSecuritySettings(enable_dns_rebinding_protection=False)

    async with streamable_http_security_client(settings) as client:
        response = await client.post("/", json=_initialize_body(), headers=_base_headers() | {"Host": "evil.com"})
        assert response.status_code == 200


@pytest.mark.anyio
async def test_streamable_http_security_custom_allowed_hosts() -> None:
    """A custom entry in allowed_hosts is served."""
    settings = TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=["localhost", "127.0.0.1", "custom.host"],
        allowed_origins=["http://localhost", "http://127.0.0.1", "http://custom.host"],
    )

    async with streamable_http_security_client(settings) as client:
        response = await client.post("/", json=_initialize_body(), headers=_base_headers() | {"Host": "custom.host"})
        assert response.status_code == 200


@pytest.mark.anyio
async def test_client_connects_to_a_host_allowlisted_in_uppercase() -> None:
    """An uppercase entry, such as a Windows machine name, admits a client whose URL spells it the same way.

    The client lowercases the host it sends, and RFC 9110 section 4.2.3 makes the two equivalent.
    """
    settings = TransportSecuritySettings(allowed_hosts=["MYHOST:*"])

    with anyio.fail_after(5):
        async with (
            streamable_http_security_client(settings) as http,
            Client(streamable_http_client("http://MYHOST:8000/", http_client=http)) as client,
        ):
            server_info = client.server_info

    assert server_info is not None
    assert server_info.name == SERVER_NAME


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("entry", "host", "status"),
    [
        ("MYHOST", "myhost", 200),
        ("myhost", "MYHOST", 200),
        ("MYHOST:*", "myhost:8000", 200),
        ("myhost:*", "MYHOST:8000", 200),
        ("MYHOST:80", "myhost:8000", 421),
        ("MYHOST:*", "myhost.evil.example:8000", 421),
        ("MYHOST:*", "evilmyhost:8000", 421),
    ],
)
async def test_host_may_differ_from_its_allowlist_entry_only_by_case(entry: str, host: str, status: int) -> None:
    """Hosts are case-insensitive (RFC 9110 section 4.2.3). Raw HTTP, because `Client` hides the status code."""
    settings = TransportSecuritySettings(allowed_hosts=[entry])

    async with streamable_http_security_client(settings) as http:
        response = await http.post("/", json=_initialize_body(), headers=_base_headers() | {"Host": host})

    assert response.status_code == status


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("entry", "origin", "status"),
    [
        ("HTTP://MYHOST", "http://myhost", 200),
        ("http://myhost", "HTTP://MYHOST", 200),
        ("HTTP://MYHOST:*", "http://myhost:8000", 200),
        ("http://myhost:*", "HTTP://MYHOST:8000", 200),
        ("HTTPS://MYHOST", "http://myhost", 403),
        ("HTTP://MYHOST:*", "http://myhost.evil.example:8000", 403),
    ],
)
async def test_origin_may_differ_from_its_allowlist_entry_only_by_case(entry: str, origin: str, status: int) -> None:
    """An origin's scheme and host are case-insensitive (RFC 6454 section 4).

    Raw HTTP, because `Client` hides the status code.
    """
    settings = TransportSecuritySettings(allowed_hosts=["127.0.0.1:*"], allowed_origins=[entry])

    async with streamable_http_security_client(settings) as http:
        response = await http.post("/", json=_initialize_body(), headers=_base_headers() | {"Origin": origin})

    assert response.status_code == status


@pytest.mark.anyio
@pytest.mark.parametrize("mode", ["auto", "legacy"])
async def test_browser_extension_client_connects_when_its_scheme_is_allowlisted(mode: str) -> None:
    """SDK-defined: a scheme wildcard admits a Firefox extension, whose origin differs on every install."""
    settings = TransportSecuritySettings(allowed_hosts=["127.0.0.1:*"], allowed_origins=["moz-extension://*"])
    origin = "moz-extension://2c127fa4-62c7-4e4f-90e5-472b45eecfdc"

    with anyio.fail_after(5):
        async with (
            streamable_http_security_client(settings, headers={"Origin": origin}) as http,
            Client(streamable_http_client(f"{BASE_URL}/", http_client=http), mode=mode) as client,
        ):
            server_info = client.server_info

    assert server_info is not None
    assert server_info.name == SERVER_NAME


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("entry", "origin", "status"),
    [
        ("chrome-extension://*", "chrome-extension://abc", 200),
        ("MOZ-EXTENSION://*", "moz-extension://abc", 200),
        ("moz-extension://*", "MOZ-EXTENSION://abc", 200),
        ("moz-extension://*", "chrome-extension://abc", 403),
        ("moz-extension://*", "moz-extension-evil://abc", 403),
        ("moz-extension://*", "moz-extension", 403),
        ("moz-extension://*", "https://evil.example", 403),
        ("moz-extension://*", "null", 403),
        ("moz-extension://abc", "moz-extension://def", 403),
        ("http://*", "http://evil.example", 403),
        ("https://*", "https://evil.example", 403),
        ("HTTPS://*", "HTTPS://evil.example", 403),
    ],
)
async def test_scheme_wildcard_admits_its_own_scheme_but_never_a_website(entry: str, origin: str, status: int) -> None:
    """SDK-defined: `<scheme>://*` matches that scheme in any case, unless it is http or https.

    Raw HTTP, because `Client` hides the status code.
    """
    settings = TransportSecuritySettings(allowed_hosts=["127.0.0.1:*"], allowed_origins=[entry])

    async with streamable_http_security_client(settings) as http:
        response = await http.post("/", json=_initialize_body(), headers=_base_headers() | {"Origin": origin})

    assert response.status_code == status


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("headers", "status"),
    [
        pytest.param({"Host": "tenant.example"}, 200, id="no-origin"),
        pytest.param({"Host": "tenant.example", "Origin": "https://app.example"}, 200, id="listed-origin"),
        pytest.param({"Host": "tenant.example", "Origin": "https://evil.example"}, 403, id="unlisted-origin"),
    ],
)
async def test_turning_off_host_validation_keeps_the_origin_check(headers: dict[str, str], status: int) -> None:
    """SDK-defined: `validate_host=False` serves any Host. Raw HTTP, because `Client` hides the status code."""
    settings = TransportSecuritySettings(validate_host=False, allowed_origins=["https://app.example"])

    async with streamable_http_security_client(settings) as http:
        response = await http.post("/", json=_initialize_body(), headers=_base_headers() | headers)

    assert response.status_code == status


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("headers", "status"),
    [
        pytest.param({"Origin": "https://any.example"}, 200, id="listed-host"),
        pytest.param({"Origin": "https://any.example", "Host": "evil.example"}, 421, id="unlisted-host"),
        # A web page can send text/plain to another origin without a CORS preflight.
        pytest.param({"Origin": "https://any.example", "Content-Type": "text/plain"}, 400, id="not-json"),
    ],
)
async def test_turning_off_origin_validation_keeps_the_other_checks(headers: dict[str, str], status: int) -> None:
    """SDK-defined: `validate_origin=False` serves any Origin. Raw HTTP, because `Client` hides the status code."""
    settings = TransportSecuritySettings(validate_origin=False, allowed_hosts=["127.0.0.1:*"])

    async with streamable_http_security_client(settings) as http:
        response = await http.post("/", json=_initialize_body(), headers=_base_headers() | headers)

    assert response.status_code == status


@pytest.mark.anyio
async def test_streamable_http_security_get_request() -> None:
    """GET requests pass the same Host validation before any session handling."""
    security_settings = TransportSecuritySettings(enable_dns_rebinding_protection=True, allowed_hosts=["127.0.0.1"])

    async with streamable_http_security_client(security_settings) as client:
        response = await client.get("/", headers={"Accept": "text/event-stream", "Host": "evil.com"})
        assert response.status_code == 421
        assert response.text == "Invalid Host header"

        response = await client.get("/", headers={"Accept": "text/event-stream", "Host": "127.0.0.1"})
        # An allowed host passes security and fails on session validation instead.
        assert response.status_code == 400
        body = response.json()
        assert "Missing session ID" in body["error"]["message"]
