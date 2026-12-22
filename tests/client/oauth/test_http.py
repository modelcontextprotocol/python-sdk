"""How the SDK sends its own OAuth requests, and reads their responses."""

import gzip
import json
import ssl
from collections.abc import AsyncIterator, Callable
from email.utils import formatdate
from functools import partial

import anyio
import httpx2
import pytest
from inline_snapshot import snapshot
from trio.testing import MockClock

from mcp.client.oauth import (
    Discovery,
    OAuthApp,
    OAuthError,
    OAuthSteps,
    OAuthUnavailableError,
    ServerSettings,
    StepContext,
    Tokens,
    client_credentials,
)
from tests.client.oauth._harness import (
    AUTHORIZE_URL,
    ISSUER,
    ISSUER_METADATA_URL,
    METADATA,
    REDIRECT_URI,
    SERVER_URL,
    START_TIME,
    TOKEN_URL,
    Network,
    Store,
    authorize,
    error_from,
    on_asyncio,
    user_auth,
)

pytestmark = pytest.mark.anyio

TOKEN_RESPONSE = {"access_token": "my-token", "token_type": "Bearer"}


async def request_tokens(http_client_factory: Callable[[], httpx2.AsyncClient] | None = None) -> Tokens:
    """Send one request to `TOKEN_URL`."""
    ctx = StepContext(server_url=SERVER_URL, http_client_factory=http_client_factory)
    discovery = Discovery(authorization_server=METADATA, resource=SERVER_URL)
    return await OAuthSteps().request_tokens(ctx, discovery, None, [], grant_type="client_credentials")


async def endless_response(request: httpx2.Request) -> httpx2.Response:
    """Send one byte in each second of the virtual clock."""

    async def body() -> AsyncIterator[bytes]:
        while True:
            await anyio.sleep(1)
            yield b" "

    return httpx2.Response(200, content=body())


async def test_every_oauth_request_has_the_user_agent_of_the_http_client_but_none_of_its_credentials(
    network: Network,
) -> None:
    """SDK-defined: servers choose where OAuth requests go."""
    headers = {"User-Agent": "my-app", "X-API-Key": "key"}
    factory = partial(httpx2.AsyncClient, headers=headers, auth=("user", "password"), cookies={"session": "1"})
    app = OAuthApp("Test app", store=Store(), redirect_uri=REDIRECT_URI, http_client_factory=factory)
    auth = app.auth(SERVER_URL, user_id="alice")

    await authorize(auth)
    assert await auth.delete_tokens()

    assert [request.url for request in network.requests if request.headers["User-Agent"] != "my-app"] == [AUTHORIZE_URL]
    for request in network.requests:
        assert {"x-api-key", "authorization", "cookie"}.isdisjoint(request.headers)


async def test_each_request_gets_its_own_http_client_and_closes_it(network: Network) -> None:
    """SDK-defined: the requests of different users then share no connection pool."""
    clients: list[httpx2.AsyncClient] = []

    def create_client() -> httpx2.AsyncClient:
        clients.append(httpx2.AsyncClient())
        return clients[-1]

    app = OAuthApp("Test app", store=Store(), http_client_factory=create_client)
    await app.auth(SERVER_URL, user_id="alice").discover()

    assert len(network.requests) == 3
    assert [client.is_closed for client in clients] == [True, True, True]


async def test_the_event_hooks_of_the_http_client_run(network: Network) -> None:
    """SDK-defined: an application may use them for tracing."""
    network.respond(TOKEN_URL, json=TOKEN_RESPONSE)

    async def add_header(request: httpx2.Request) -> None:
        request.headers["X-Request-Id"] = "1"

    await request_tokens(lambda: httpx2.AsyncClient(event_hooks={"request": [add_header]}))

    assert network.requests[0].headers["X-Request-Id"] == "1"


def test_the_repr_of_a_step_context_omits_the_http_client_factory() -> None:
    """SDK-defined: the repr of a `partial` shows its arguments."""
    factory = partial(httpx2.AsyncClient, proxy="http://user:password@proxy.example.com")

    assert "password" not in repr(StepContext(server_url=SERVER_URL, http_client_factory=factory))


async def test_the_params_and_content_type_of_the_http_client_are_not_sent(network: Network) -> None:
    """SDK-defined: they would replace those of the OAuth request."""
    network.respond(TOKEN_URL, json=TOKEN_RESPONSE)

    await request_tokens(lambda: httpx2.AsyncClient(params={"v": "2"}, headers={"Content-Type": "application/json"}))

    [request] = network.requests
    assert (request.query, request.headers["Content-Type"]) == ({}, "application/x-www-form-urlencoded")


async def test_cookies_from_a_response_are_not_kept(network: Network) -> None:
    """SDK-defined: OAuth endpoints have no use for them."""
    network.respond(TOKEN_URL, 307, headers={"Location": "/v2/token", "Set-Cookie": "session=1"})
    network.respond(f"{ISSUER}/v2/token", json=TOKEN_RESPONSE)

    await request_tokens()

    assert "Cookie" not in network.requests[-1].headers


async def test_a_request_asks_for_uncompressed_json(network: Network) -> None:
    """SDK-defined: some token endpoints respond with a form unless the request asks for JSON."""
    network.respond(TOKEN_URL, json=TOKEN_RESPONSE)

    await request_tokens()

    [request] = network.requests
    assert (request.headers["Accept"], request.headers["Accept-Encoding"]) == snapshot(("application/json", "identity"))


async def test_a_redirect_within_the_origin_is_followed_with_the_same_body(network: Network) -> None:
    """SDK-defined: the rule is the same as for MCP requests."""
    network.respond(TOKEN_URL, 307, headers={"Location": "/v2/token"})
    network.respond(f"{ISSUER}/v2/token", json=TOKEN_RESPONSE)

    assert (await request_tokens()).access_token == "my-token"

    first, second = network.requests
    assert second.form == first.form


@pytest.mark.parametrize(("status", "location"), [(307, "https://login.example.com/token"), (302, "/v2/token")])
async def test_a_redirect_that_changes_the_origin_or_method_is_not_followed(
    network: Network, status: int, location: str
) -> None:
    """SDK-defined: this applies even if the HTTP client follows redirects."""
    network.respond(TOKEN_URL, status, headers={"Location": location})

    error = await error_from(request_tokens(lambda: httpx2.AsyncClient(follow_redirects=True)))

    assert error.response is not None and error.response.status_code == status
    assert network.log == [f"POST {TOKEN_URL}"]


@pytest.mark.parametrize(("location", "requests"), [(TOKEN_URL, 6), ("https:token", 1)], ids=["loop", "invalid"])
async def test_a_redirect_that_leads_to_no_response_raises(network: Network, location: str, requests: int) -> None:
    """SDK-defined: the SDK follows at most five redirects."""
    network.respond(TOKEN_URL, 307, headers={"Location": location})

    with pytest.raises(OAuthError):
        await request_tokens()

    assert len(network.requests) == requests


@pytest.mark.parametrize(
    ("failure", "reason"),
    [(httpx2.ConnectError, "network_error"), (ssl.SSLError, "network_error"), (httpx2.ReadTimeout, "timeout")],
)
async def test_an_httpx_error_becomes_an_unavailable_error(
    network: Network, failure: type[Exception], reason: str
) -> None:
    """SDK-defined: the caller has to catch only `OAuthError`."""
    network.fail(TOKEN_URL, failure("Failed"))

    error = await error_from(request_tokens())

    assert (type(error), error.reason) == (OAuthUnavailableError, reason)
    assert isinstance(error.__cause__, failure) == (reason == "network_error")


@pytest.mark.parametrize(("url", "seconds"), [(ISSUER_METADATA_URL, 30), (TOKEN_URL, 20)])
async def test_the_timeout_applies_to_the_whole_response(
    network: Network, clock: MockClock, url: str, seconds: int
) -> None:
    """SDK-defined: the limit is `token_timeout` for the token endpoint, and 30 seconds for discovery."""
    network.override(url, endless_response)
    auth = user_auth(ServerSettings(issuer=ISSUER, grant=client_credentials, scopes=[], token_timeout=20))

    with pytest.raises(OAuthUnavailableError) as exc_info:
        await auth.get_access_token()

    assert (exc_info.value.reason, clock.current_time()) == ("timeout", seconds)


async def test_the_timeout_replaces_that_of_the_http_client(network: Network) -> None:
    """SDK-defined: httpx2's default of 5 seconds is too short for some token endpoints."""
    timeouts: dict[str, float] = {}

    async def respond(request: httpx2.Request) -> httpx2.Response:
        timeouts.update(request.extensions["timeout"])
        return httpx2.Response(200, json=TOKEN_RESPONSE)

    network.override(TOKEN_URL, respond)

    await request_tokens()

    assert timeouts == snapshot({"connect": 10, "read": 30, "write": 30, "pool": 10})


async def test_discovery_does_not_wait_for_the_body_of_the_mcp_servers_response(network: Network) -> None:
    """SDK-defined: the body may be an event stream that stays open."""
    network.override(SERVER_URL, endless_response)

    assert (await user_auth().discover()).resource == SERVER_URL


@on_asyncio
@pytest.mark.parametrize(
    ("encoding", "start"),
    [
        pytest.param("identity", b"x", id="plain"),
        pytest.param("gzip", gzip.compress(b"x" * 300_000), id="gzip"),
    ],
)
async def test_reading_a_response_stops_after_256_kib(network: Network, encoding: str, start: bytes) -> None:
    """SDK-defined: OAuth responses are much smaller. The limit applies both before and after decompression."""

    async def body() -> AsyncIterator[bytes]:
        yield start
        yield b"x" * 200_000
        yield b"x" * 200_000
        raise NotImplementedError

    async def respond(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(400, content=body(), headers={"Content-Encoding": encoding})

    network.override(TOKEN_URL, respond)

    error = await error_from(request_tokens())

    assert error.response is not None and error.response.content == b"x" * 256 * 1024


@pytest.mark.parametrize(
    ("encoding", "charset", "name"),
    [("utf-8", "utf-16", "Zoë"), ("utf-8-sig", "utf-8", "Zoë"), ("latin-1", "latin-1", "Zo\N{REPLACEMENT CHARACTER}")],
)
async def test_json_is_read_as_utf_8_whatever_its_charset(
    network: Network, encoding: str, charset: str, name: str
) -> None:
    """Spec-mandated (RFC 8259, section 8.1) for UTF-8. Accepting a BOM or invalid bytes is SDK-defined."""
    content = '{"access_token": "my-token", "name": "Zoë"}'.encode(encoding)
    network.respond(TOKEN_URL, content=content, headers={"Content-Type": f"application/json; charset={charset}"})

    assert (await request_tokens()).extra == {"name": name}


async def test_a_compressed_response_is_accepted(network: Network) -> None:
    """SDK-defined: some servers ignore `Accept-Encoding`."""
    content = gzip.compress(json.dumps(TOKEN_RESPONSE).encode())
    network.respond(TOKEN_URL, content=content, headers={"Content-Encoding": "gzip"})

    assert (await request_tokens()).access_token == "my-token"


async def test_a_response_is_decompressed_only_once(network: Network) -> None:
    """SDK-defined: the SDK decompresses it instead of httpx2, so that the size limit applies."""
    inner = gzip.compress(b"x")

    async def respond(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(
            400, stream=httpx2.ByteStream(gzip.compress(inner)), headers={"Content-Encoding": "gzip"}
        )

    network.override(TOKEN_URL, respond)

    error = await error_from(request_tokens())

    assert error.response is not None and error.response.content == inner


async def test_null_and_empty_fields_count_as_unset(network: Network) -> None:
    """SDK-defined: some servers send every field, including `error` in a successful response."""
    network.respond(TOKEN_URL, json={**TOKEN_RESPONSE, "error": None, "refresh_token": ""})

    assert (await request_tokens()).refresh_token is None


@pytest.mark.parametrize(
    ("status", "code", "error_type"),
    [
        (500, "invalid_grant", OAuthUnavailableError),
        (408, None, OAuthUnavailableError),
        (429, None, OAuthUnavailableError),
        (400, "server_error", OAuthUnavailableError),
        (400, "temporarily_unavailable", OAuthUnavailableError),
        (400, None, OAuthError),
        (200, "BAD_REQUEST", OAuthError),
    ],
)
async def test_the_status_and_error_code_determine_whether_a_failure_is_temporary(
    network: Network, status: int, code: str | None, error_type: type[OAuthError]
) -> None:
    """SDK-defined: `OAuthUnavailableError` means that the same request may succeed later."""
    network.respond(TOKEN_URL, status, json={"error": code})

    error = await error_from(request_tokens())

    assert (type(error), error.error_code) == (error_type, code)


async def test_an_error_has_the_servers_response_but_not_the_request(network: Network) -> None:
    """SDK-defined: the request may contain secrets, and applications log errors."""
    body = {"error": "invalid_scope", "error_description": "Unknown scope"}
    network.respond(TOKEN_URL, 400, json=body, headers={"X-Request-Id": "1"})

    error = await error_from(request_tokens())

    assert str(error) == snapshot("The token request failed with HTTP 400: 'invalid_scope'")
    assert error.description == body["error_description"]
    assert error.response is not None
    assert (error.response.json(), error.response.headers["X-Request-Id"]) == (body, "1")
    with pytest.raises(RuntimeError):
        error.response.request


@pytest.mark.parametrize("value", ["unknown token refresh-1", "a" * 49, {"code": 400}])
async def test_an_error_field_that_is_not_an_error_code_is_left_out_of_the_message(
    network: Network, value: str | dict[str, int]
) -> None:
    """SDK-defined: some servers copy parts of the request into it."""
    network.respond(TOKEN_URL, 400, json={"error": value})

    error = await error_from(request_tokens())

    assert (str(error), error.error_code) == snapshot(("The token request failed with HTTP 400", None))


@pytest.mark.parametrize(
    ("header", "seconds"),
    [
        ("120", 120),
        ("86400", 3600),
        (formatdate(START_TIME + 90, usegmt=True), 90),
        (formatdate(START_TIME - 90, usegmt=True), None),
        ("soon", None),
    ],
)
async def test_retry_after_is_a_number_of_seconds_up_to_one_hour(
    network: Network, header: str, seconds: int | None
) -> None:
    """Spec-mandated (RFC 9110, section 10.2.3): the header has seconds or a date. The limit is SDK-defined."""
    network.respond(TOKEN_URL, 429, headers={"Retry-After": header})

    assert (await error_from(request_tokens())).retry_after == seconds
