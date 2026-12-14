"""The streamable-HTTP client's closing DELETE when the exit is cancelled, failing, slow or unauthorized.

The servers answer in JSON because the client stops reading an SSE response at the answer, which
leaves httpx2's generators to the garbage collector, and trio reports that as a `ResourceWarning`.
"""

import anyio
import httpx2
import pytest
from inline_snapshot import snapshot
from trio.testing import MockClock

from mcp import ClientSession
from mcp.client.auth import OAuthClientProvider
from mcp.client.auth.extensions.client_credentials import ClientCredentialsOAuthProvider
from mcp.client.streamable_http import streamable_http_client
from mcp.server import MCPServer, Server
from mcp.server.auth.provider import ProviderTokenVerifier
from tests.interaction._connect import BASE_URL, client_via_http, mounted_app
from tests.interaction._requirements import requirement
from tests.interaction.auth._harness import (
    HeadlessOAuth,
    InMemoryTokenStorage,
    auth_settings,
    m2m_token_shim,
    oauth_client_metadata,
)
from tests.interaction.auth._provider import InMemoryAuthorizationServerProvider
from tests.interaction.transports._bridge import StreamingASGITransport

pytestmark = pytest.mark.anyio

on_both_backends = pytest.mark.parametrize("anyio_backend", ["asyncio", "trio"])
on_virtual_clock = pytest.mark.parametrize(
    "anyio_backend",
    [pytest.param(("trio", {"clock": MockClock(autojump_threshold=0)}), id="trio-mockclock")],
)


@pytest.fixture(autouse=True)
def _module_runner_lease() -> None:
    """Opt out of the shared per-module event loop: this module parametrizes `anyio_backend`."""


class Deletes:
    """Collects the status the server answers each DELETE with."""

    def __init__(self) -> None:
        self.statuses: list[int] = []

    async def record(self, response: httpx2.Response) -> None:
        if response.request.method == "DELETE":
            self.statuses.append(response.status_code)


@requirement("client-transport:http:terminate-on-exit")
@on_both_backends
async def test_a_cancelled_client_ends_its_session() -> None:
    """Cancelling a scope around the client still sends the DELETE the spec recommends."""
    deletes = Deletes()
    server = MCPServer("sessions")

    with anyio.fail_after(5):
        async with mounted_app(server, json_response=True, on_response=deletes.record) as (http, _):
            with anyio.CancelScope() as scope:  # pragma: no branch
                async with client_via_http(http) as client:  # pragma: no branch
                    await client.list_tools()
                    scope.cancel()
                    await anyio.sleep_forever()

    assert deletes.statuses == [200]
    assert scope.cancelled_caught


@requirement("client-transport:http:terminate-on-exit")
@on_both_backends
async def test_a_pending_cancellation_is_raised_once_the_session_has_ended() -> None:
    """SDK-defined: the DELETE only delays a cancellation, so the code after the transport's block does not run."""
    deletes = Deletes()
    server = MCPServer("sessions")

    with anyio.fail_after(5):
        async with mounted_app(server, json_response=True, on_response=deletes.record) as (http, _):
            transport = streamable_http_client(f"{BASE_URL}/mcp", http_client=http)
            with anyio.CancelScope() as scope:  # pragma: no branch
                async with transport as (read, write):  # pragma: no branch
                    async with ClientSession(read, write) as session:
                        await session.initialize()
                    await anyio.wait_all_tasks_blocked()
                    scope.cancel()  # after the session's own exit, which would raise it first

    assert deletes.statuses == [200]
    assert scope.cancelled_caught


@requirement("client-transport:http:terminate-on-exit")
@on_both_backends
async def test_a_client_brought_down_by_a_network_error_ends_its_session() -> None:
    """A failed POST cancels the client from inside the transport; the DELETE the spec recommends is still sent."""
    error = httpx2.ReadError("connection reset")
    deletes = Deletes()
    server = MCPServer("sessions")

    async def fail_list_tools(request: httpx2.Request) -> None:
        if b'"tools/list"' in request.content:
            raise error

    app = mounted_app(server, json_response=True, on_request=fail_list_tools, on_response=deletes.record)
    with anyio.fail_after(5):
        async with app as (http, _):
            with pytest.raises(ExceptionGroup) as exc_info:  # pragma: no branch
                async with client_via_http(http) as client:  # pragma: no branch
                    await client.list_tools()

    assert deletes.statuses == [200]
    assert exc_info.value.exceptions == (error,)


@requirement("client-transport:http:terminate-on-exit")
@on_both_backends
async def test_a_failed_delete_is_logged_and_does_not_replace_the_cancellation(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """SDK-defined: ending the session is best effort, so an unreachable server raises nothing of its own."""
    server = MCPServer("sessions")

    async def fail_delete(request: httpx2.Request) -> None:
        if request.method == "DELETE":
            await anyio.wait_all_tasks_blocked()
            raise httpx2.ConnectError("connection refused")

    with anyio.fail_after(5):
        async with mounted_app(server, json_response=True, on_request=fail_delete) as (http, _):
            with anyio.CancelScope() as scope:  # pragma: no branch
                async with client_via_http(http) as client:  # pragma: no branch
                    await client.list_tools()
                    scope.cancel()

    assert scope.cancelled_caught
    warnings = [record.getMessage() for record in caplog.records if record.levelname == "WARNING"]
    assert warnings == snapshot(["Session termination failed: connection refused"])


async def delay_delete(request: httpx2.Request) -> None:
    if request.method == "DELETE":
        await anyio.sleep(60)  # virtual time: the clock jumps, nothing really waits


@requirement("client-transport:http:terminate-timeout")
@on_virtual_clock
async def test_a_cancelled_client_abandons_a_slow_delete_after_five_seconds(caplog: pytest.LogCaptureFixture) -> None:
    """SDK-defined: a server that does not answer costs a cancelled exit five seconds and a warning."""
    server = MCPServer("sessions")

    start = anyio.current_time()
    with anyio.fail_after(120):  # virtual seconds, so the guard has to outlast the delay
        async with mounted_app(server, json_response=True, on_request=delay_delete) as (http, _):
            with anyio.CancelScope() as scope:  # pragma: no branch
                async with client_via_http(http) as client:  # pragma: no branch
                    await client.list_tools()
                    scope.cancel()

    assert anyio.current_time() == start + 5
    assert scope.cancelled_caught
    warnings = [record.getMessage() for record in caplog.records if record.levelname == "WARNING"]
    assert warnings == snapshot(["Session termination timed out"])


@requirement("client-transport:http:terminate-timeout")
@on_virtual_clock
async def test_a_normal_exit_waits_for_a_slow_delete() -> None:
    """SDK-defined: the five second limit does not apply to a client that was not cancelled."""
    deletes = Deletes()
    server = MCPServer("sessions")

    app = mounted_app(server, json_response=True, on_request=delay_delete, on_response=deletes.record)
    with anyio.fail_after(120):  # virtual seconds, so the guard has to outlast the delay
        async with app as (http, _), client_via_http(http) as client:
            await client.list_tools()

    assert deletes.statuses == [200]


@requirement("client-transport:http:terminate-timeout")
@on_virtual_clock
async def test_a_cancellation_during_a_normal_exit_interrupts_the_delete() -> None:
    """SDK-defined: a DELETE that started before the cancellation has no limit, so it is not shielded."""
    server = MCPServer("sessions")

    start = anyio.current_time()
    async with mounted_app(server, json_response=True, on_request=delay_delete) as (http, _):
        with anyio.move_on_after(1) as scope:
            async with client_via_http(http) as client:  # pragma: no branch
                await client.list_tools()

    assert anyio.current_time() == start + 1
    assert scope.cancelled_caught


@requirement("client-transport:http:terminate-no-login")
@on_both_backends
@pytest.mark.parametrize(
    ("cancelled", "logins", "statuses"),
    [pytest.param(True, 0, [401], id="cancelled"), pytest.param(False, 1, [401, 200], id="normal-exit")],
)
async def test_a_rejected_delete_opens_a_login_only_on_a_normal_exit(
    cancelled: bool, logins: int, statuses: list[int]
) -> None:
    """SDK-defined: with a revoked token, a cancelled client leaves its session open rather than wait for a person."""
    deletes = Deletes()
    provider = InMemoryAuthorizationServerProvider()
    app = mounted_app(
        Server("guarded"),
        json_response=True,
        on_response=deletes.record,
        auth=auth_settings(),
        token_verifier=ProviderTokenVerifier(provider),
        auth_server_provider=provider,
    )
    browser = HeadlessOAuth()
    oauth = OAuthClientProvider(
        server_url=f"{BASE_URL}/mcp",
        client_metadata=oauth_client_metadata(),
        storage=InMemoryTokenStorage(),
        redirect_handler=browser.redirect_handler,
        callback_handler=browser.callback_handler,
    )

    with anyio.fail_after(5):
        async with app as (http, _):
            http.auth = oauth
            browser.bind(http)
            with anyio.CancelScope() as scope:  # pragma: no branch
                async with client_via_http(http):  # pragma: no branch
                    await anyio.wait_all_tasks_blocked()  # the GET stream opens while the token is still good
                    provider.access_tokens.clear()
                    provider.refresh_tokens.clear()
                    browser.authorize_urls.clear()
                    if cancelled:
                        scope.cancel()

    assert len(browser.authorize_urls) == logins
    assert deletes.statuses == statuses
    assert scope.cancelled_caught is cancelled


@requirement("client-transport:http:terminate-no-login")
@on_both_backends
async def test_a_cancelled_client_retries_a_rejected_delete_when_a_new_token_needs_no_login() -> None:
    """SDK-defined: client credentials involve no person, so a revoked token is replaced to end the session."""
    deletes = Deletes()
    provider = InMemoryAuthorizationServerProvider()
    server = Server("guarded")
    app = server.streamable_http_app(
        json_response=True,
        auth=auth_settings(),
        token_verifier=ProviderTokenVerifier(provider),
        auth_server_provider=provider,
    )
    oauth = ClientCredentialsOAuthProvider(
        server_url=f"{BASE_URL}/mcp",
        storage=InMemoryTokenStorage(),
        client_id="m2m-client",
        client_secret="m2m-secret",
        issuer=BASE_URL,
    )
    transport = StreamingASGITransport(m2m_token_shim(provider, scopes=["mcp"])(app))
    http = httpx2.AsyncClient(transport=transport, auth=oauth, event_hooks={"response": [deletes.record]})

    with anyio.fail_after(5):
        async with server.session_manager.run(), http:
            with anyio.CancelScope() as scope:  # pragma: no branch
                async with client_via_http(http):  # pragma: no branch
                    await anyio.wait_all_tasks_blocked()  # the GET stream opens while the token is still good
                    provider.access_tokens.clear()
                    scope.cancel()

    assert deletes.statuses == [401, 200]
    assert scope.cancelled_caught
