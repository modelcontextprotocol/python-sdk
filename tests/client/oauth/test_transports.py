"""How `Client` and the HTTP transports pass an `OAuthError` to the caller of the request that caused it."""

import logging
from collections.abc import Callable
from functools import partial

import anyio
import httpx2
import pytest
from inline_snapshot import snapshot
from mcp_types import (
    CancelledNotification,
    CancelledNotificationParams,
    ElicitRequestParams,
    ElicitResult,
    InputRequiredResult,
    JSONRPCRequest,
    RootsListChangedNotification,
    TextContent,
    ToolListChangedNotification,
)

from mcp import Client, ConnectionClosedError, MCPError, SessionNotFoundError
from mcp.client import ClientRequestContext
from mcp.client.oauth import (
    AuthorizationRequiredError,
    BearerAuth,
    OAuthUnavailableError,
    ServerSettings,
    UserAuth,
)
from mcp.client.sse import sse_client
from mcp.server.mcpserver import Context, MCPServer
from mcp.shared.message import SessionMessage
from tests.client.oauth._harness import (
    AUTHORIZE_URL,
    SERVER_URL,
    TOKEN_URL,
    AuthorizationServer,
    Network,
    ResourceServer,
    Store,
    authorize,
    call_server,
    echo_token,
    on_asyncio,
    step_up,
    user_auth,
)

pytestmark = [pytest.mark.anyio, on_asyncio]

Connect = Callable[[httpx2.Auth], Client]


@pytest.fixture(params=["auto", "legacy", "sse"])
def connect(request: pytest.FixtureRequest, network: Network, mcp_server: ResourceServer) -> Connect:
    """Streamable HTTP in both of `Client`'s modes, and the SSE transport."""
    if request.param == "sse":
        network.mount(SERVER_URL, mcp_server.mcp.sse_app(sse_path="/mcp", host="mcp.example.com"))
        return lambda auth: Client(sse_client(SERVER_URL, auth=auth), mode="legacy")
    return lambda auth: Client(SERVER_URL, auth=auth, mode=request.param)


async def test_an_oauth_error_while_connecting_is_not_in_an_exception_group(connect: Connect) -> None:
    """SDK-defined: a plain `except` around `async with Client(...)` catches it."""
    with anyio.fail_after(5), pytest.raises(AuthorizationRequiredError) as exc_info:
        await connect(user_auth()).__aenter__()

    assert exc_info.value.reason == "no_tokens"


async def test_an_oauth_error_that_leaves_the_client_block_is_not_in_an_exception_group(
    store: Store, connect: Connect
) -> None:
    """SDK-defined: a plain `except` around `async with Client(...)` catches it, and it keeps its cause."""
    with anyio.fail_after(5), pytest.raises(OAuthUnavailableError) as exc_info:
        async with connect(user_auth(store=store, handler=authorize)) as client:
            store.available = False
            await echo_token(client)

    assert isinstance(exc_info.value.__cause__, ConnectionError)


async def test_an_oauth_error_fails_one_request_and_the_client_stays_open(store: Store, connect: Connect) -> None:
    """SDK-defined: the caller gets the `OAuthError` itself, and can retry on the same `Client`."""
    with anyio.fail_after(5):
        async with connect(user_auth(store=store, handler=authorize)) as client:
            assert await echo_token(client) == "access-1"

            store.available = False
            with pytest.raises(OAuthUnavailableError):
                await echo_token(client)

            store.available = True
            assert await echo_token(client) == "access-1"


@pytest.mark.parametrize("connect", ["legacy", "sse"], indirect=True)
async def test_an_oauth_error_on_a_notification_is_logged_and_the_client_stays_open(
    connect: Connect, network: Network, auth_server: AuthorizationServer, caplog: pytest.LogCaptureFixture
) -> None:
    """SDK-defined: there is no caller to raise to. The log omits the cause, as a store's error may contain tokens."""
    token = auth_server.issue_tokens().access_token

    with anyio.fail_after(5):
        async with connect(BearerAuth(token)) as client:
            await echo_token(client)
            post_url = network.requests[-1].url
            network.respond(post_url, 401, times=1)

            await client.session.send_notification(RootsListChangedNotification())

            assert await echo_token(client) == token

    [record] = [record for record in caplog.records if record.levelname == "ERROR"]
    assert record.message == snapshot(
        "Failed to send a notification or response: The MCP server rejected the access token"
    )
    assert record.exc_info is None


async def test_an_oauth_error_on_the_get_stream_is_logged_without_its_cause(
    network: Network, auth_server: AuthorizationServer, caplog: pytest.LogCaptureFixture
) -> None:
    """SDK-defined: a store's error may contain tokens."""
    caplog.set_level(logging.DEBUG, "mcp.client.streamable_http")

    async def reject_get(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(401) if request.method == "GET" else await network.forward(request)

    network.override(SERVER_URL, reject_get)

    with anyio.fail_after(5):
        async with Client(SERVER_URL, auth=BearerAuth(auth_server.issue_tokens().access_token), mode="legacy"):
            await anyio.wait_all_tasks_blocked()

    assert {record.exc_info for record in caplog.records if record.message.startswith("GET stream error")} == {None}


async def test_a_get_stream_that_could_not_be_authorized_reopens_after_the_user_authorizes(
    network: Network, auth_server: AuthorizationServer, mcp_server: ResourceServer
) -> None:
    """SDK-defined: the GET request doesn't prompt, so it waits until a POST request succeeds."""
    auth_server.issues_refresh_tokens = False
    auth, notified = user_auth(ServerSettings(client=auth_server.pre_register()), handler=authorize), anyio.Event()
    first_stream = httpx2.Response(200, content="retry: 0\ndata:\n\n", headers={"Content-Type": "text/event-stream"})
    responses = iter([first_stream])

    async def end_stream_then_reject(request: httpx2.Request) -> httpx2.Response:
        if request.method == "GET" and request.headers["Authorization"] == "Bearer access-1":
            return next(responses, httpx2.Response(401))
        return await network.forward(request)

    async def on_message(message: object) -> None:
        assert isinstance(message, ToolListChangedNotification)
        notified.set()

    @mcp_server.mcp.tool()
    async def notify(ctx: Context) -> None:
        await ctx.session.send_tool_list_changed()

    network.override(SERVER_URL, end_stream_then_reject)

    with anyio.fail_after(5):
        async with Client(SERVER_URL, auth=auth, mode="legacy", message_handler=on_message) as client:
            await anyio.wait_all_tasks_blocked()
            auth_server.access_tokens.clear()
            assert await echo_token(client) == "access-2"
            await anyio.wait_all_tasks_blocked()

            await client.call_tool("notify")
            await notified.wait()


async def test_a_get_stream_stays_closed_if_the_server_rejects_a_token_that_works_for_posts(
    network: Network, auth: UserAuth
) -> None:
    """SDK-defined: otherwise each call would cause more GET requests, and each of those a refresh."""
    first_stream = httpx2.Response(200, content="retry: 0\ndata:\n\n", headers={"Content-Type": "text/event-stream"})
    responses = iter([first_stream])

    async def end_stream_then_reject(request: httpx2.Request) -> httpx2.Response:
        return next(responses, httpx2.Response(401)) if request.method == "GET" else await network.forward(request)

    network.override(SERVER_URL, end_stream_then_reject)

    with anyio.fail_after(5):
        async with Client(SERVER_URL, auth=auth, mode="legacy") as client:
            await anyio.wait_all_tasks_blocked()
            await client.list_tools()
            await anyio.wait_all_tasks_blocked()
            network.requests.clear()

            await client.list_tools()
            await anyio.wait_all_tasks_blocked()

            assert network.log == [f"POST {SERVER_URL}"]


async def test_a_get_stream_reopens_each_time_an_anonymous_client_gets_a_token(network: Network) -> None:
    """SDK-defined: a POST request without a token doesn't show that authorization works."""
    token: str | None = None
    unused_tokens = ["Bearer first", "Bearer second"]
    server = MCPServer()
    network.mount(SERVER_URL, server.streamable_http_app(host="mcp.example.com"))
    stream = partial(httpx2.Response, 200, content="retry: 0\ndata:\n\n", headers={"Content-Type": "text/event-stream"})
    responses = iter([stream()])

    async def get_token() -> str | None:
        return token

    async def one_stream_for_each_token(request: httpx2.Request) -> httpx2.Response:
        if request.method != "GET":
            return await network.forward(request)
        if request.headers.get("Authorization") in unused_tokens:
            unused_tokens.remove(request.headers["Authorization"])
            return stream()
        return next(responses, httpx2.Response(401))

    network.override(SERVER_URL, one_stream_for_each_token)

    with anyio.fail_after(5):
        async with (
            server.session_manager.run(),
            Client(SERVER_URL, auth=BearerAuth(get_token), mode="legacy") as client,
        ):
            await anyio.wait_all_tasks_blocked()
            for token in (None, "first", None, "second"):
                await client.list_tools()
                await anyio.wait_all_tasks_blocked()

    assert unused_tokens == []


async def test_a_get_stream_reopens_if_a_post_succeeded_during_its_last_attempt(
    network: Network, auth_server: AuthorizationServer
) -> None:
    """SDK-defined: it doesn't wait for another POST request."""
    auth, posted = BearerAuth(auth_server.issue_tokens().access_token), anyio.Event()
    first_stream = httpx2.Response(200, content="retry: 0\ndata:\n\n", headers={"Content-Type": "text/event-stream"})
    last_rejection = httpx2.Response(401)
    responses = [first_stream, httpx2.Response(401), last_rejection, httpx2.Response(405)]

    async def respond_to_get(request: httpx2.Request) -> httpx2.Response:
        if request.method != "GET":
            return await network.forward(request)
        if responses[0] is last_rejection:
            await posted.wait()
        return responses.pop(0)

    network.override(SERVER_URL, respond_to_get)

    with anyio.fail_after(5):
        async with Client(SERVER_URL, auth=auth, mode="legacy") as client:
            await anyio.wait_all_tasks_blocked()
            await echo_token(client)
            posted.set()
            await anyio.wait_all_tasks_blocked()

    assert responses == []


async def test_an_oauth_error_is_not_logged_if_the_sse_session_has_closed(
    auth: UserAuth, store: Store, network: Network, mcp_server: ResourceServer, caplog: pytest.LogCaptureFixture
) -> None:
    """SDK-defined: a store's error may contain tokens. The test uses the raw streams so that it can close one."""
    network.mount(SERVER_URL, mcp_server.mcp.sse_app(sse_path="/mcp", host="mcp.example.com"))

    with anyio.fail_after(5):
        async with sse_client(SERVER_URL, auth=auth) as (read_stream, write_stream):
            store.available = False
            await read_stream.aclose()
            await write_stream.send(SessionMessage(JSONRPCRequest(jsonrpc="2.0", id=1, method="ping")))
            await anyio.wait_all_tasks_blocked()

    assert [record.message for record in caplog.records if record.exc_info] == []


async def test_an_oauth_error_on_listen_is_raised_and_the_client_stays_open(
    network: Network, auth_server: AuthorizationServer
) -> None:
    """SDK-defined: `listen` sends its request from a background task, but its caller gets the error."""
    token = auth_server.issue_tokens().access_token

    with anyio.fail_after(5):
        async with Client(SERVER_URL, auth=BearerAuth(token)) as client:
            network.respond(SERVER_URL, 401, times=1)
            with pytest.raises(AuthorizationRequiredError):
                await client.listen(tools_list_changed=True).__aenter__()
            assert network.requests[-1].json["method"] == "subscriptions/listen"

            assert await echo_token(client) == token


async def test_an_oauth_error_while_resuming_a_response_stream_raises_connection_closed_error(
    network: Network, auth_server: AuthorizationServer
) -> None:
    """SDK-defined: the tool has started, so the caller is not told to authorize and call it again."""
    token = auth_server.issue_tokens().access_token

    with anyio.fail_after(5):
        async with Client(SERVER_URL, auth=BearerAuth(token), mode="legacy") as client:
            await echo_token(client)
            # The stream ends after its first event, and the token is no longer valid when the client reconnects.
            first_event = "id: 1\nretry: 0\ndata:\n\n"
            network.respond(SERVER_URL, content=first_event, headers={"Content-Type": "text/event-stream"}, times=1)
            auth_server.access_tokens.clear()

            with pytest.raises(ConnectionClosedError):
                await echo_token(client)
            assert network.requests[-1].headers["Last-Event-ID"] == "1"


async def test_an_oauth_error_while_fetching_the_output_schema_says_that_the_tool_ran(
    connect: Connect, auth_server: AuthorizationServer, mcp_server: ResourceServer
) -> None:
    """SDK-defined: a caller that got `AuthorizationRequiredError` would authorize and run the tool again."""

    @mcp_server.mcp.tool()
    async def sign_out() -> None:
        auth_server.access_tokens.clear()

    with anyio.fail_after(5):
        async with connect(BearerAuth(auth_server.issue_tokens().access_token)) as client:
            with pytest.raises(RuntimeError) as exc_info:
                await client.call_tool("sign_out")
            assert isinstance(exc_info.value.__cause__, AuthorizationRequiredError)

    assert str(exc_info.value) == snapshot(
        "Tool sign_out ran, but its output schema could not be fetched: The MCP server rejected the access token"
    )


async def test_a_call_that_is_cancelled_while_it_waits_for_a_token_is_not_sent_again(
    connect: Connect, auth: UserAuth, network: Network, auth_server: AuthorizationServer
) -> None:
    """SDK-defined: the server would run a tool that the caller has given up on. The new token is still stored."""
    with anyio.fail_after(5):
        async with connect(auth) as client:
            await client.list_tools()
            auth_server.access_tokens.clear()
            refresh = network.hold(TOKEN_URL)
            async with anyio.create_task_group() as tg:
                tg.start_soon(client.call_tool, "buy_book")
                await refresh.ready.wait()
                tg.cancel_scope.cancel()
                refresh.release.set()
            await anyio.wait_all_tasks_blocked()

            assert await echo_token(client) == "access-2"

    attempts = [request for request in network.requests if b"buy_book" in request.content]
    assert [request.headers["Authorization"] for request in attempts] == ["Bearer access-1"]


async def test_telling_the_server_about_a_cancellation_does_not_prompt(network: Network, store: Store) -> None:
    """SDK-defined: the user has signed out, and is not waiting for anything."""
    auth = user_auth(store=store, handler=authorize)
    await authorize(auth)
    cancelled = CancelledNotification(params=CancelledNotificationParams(request_id=1))

    with anyio.fail_after(5):
        async with Client(SERVER_URL, auth=auth, mode="legacy") as client:
            await echo_token(client)
            await auth.delete_tokens()
            await client.session.send_notification(cancelled)
            await anyio.wait_all_tasks_blocked()

    assert any(b"notifications/cancelled" in request.content for request in network.requests)
    assert (await auth.status()).state != "authorized"


async def test_a_call_that_is_cancelled_before_its_401_arrives_is_not_sent_again(
    network: Network, auth_server: AuthorizationServer
) -> None:
    """SDK-defined: the server would run a tool that the caller has given up on."""

    async def new_token() -> str:
        return auth_server.issue_tokens().access_token

    with anyio.fail_after(5):
        async with Client(SERVER_URL, auth=BearerAuth(new_token), mode="legacy") as client:
            await echo_token(client)
            network.respond(SERVER_URL, 401, times=1)
            rejection = network.hold(SERVER_URL)
            async with anyio.create_task_group() as tg:
                tg.start_soon(client.call_tool, "buy_book")
                await rejection.ready.wait()
                tg.cancel_scope.cancel()
            rejection.release.set()
            await anyio.wait_all_tasks_blocked()

    assert len([request for request in network.requests if b"buy_book" in request.content]) == 1


async def test_a_rejected_initialized_notification_is_sent_again_after_a_prompt(
    network: Network, auth_server: AuthorizationServer
) -> None:
    """SDK-defined: unlike other notifications, the session can't start without it."""
    auth_server.issues_refresh_tokens = False
    auth = user_auth(ServerSettings(client=auth_server.pre_register()), handler=authorize)

    async def reject_first_token(request: httpx2.Request) -> httpx2.Response:
        if b"notifications/initialized" in request.content and request.headers["Authorization"] == "Bearer access-1":
            return httpx2.Response(401)
        return await network.forward(request)

    network.override(SERVER_URL, reject_first_token)

    with anyio.fail_after(5):
        async with Client(SERVER_URL, auth=auth, mode="legacy") as client:
            assert await echo_token(client) == "access-2"


@pytest.mark.parametrize("connect", ["legacy", "sse"], indirect=True)
async def test_a_session_continues_after_the_tokens_are_revoked_and_the_user_authorizes_again(
    connect: Connect, auth_server: AuthorizationServer
) -> None:
    """SDK-defined: the new access token has the client ID that the MCP server bound the session to."""
    with anyio.fail_after(5):
        async with connect(user_auth(handler=authorize)) as client:
            await echo_token(client)
            auth_server.access_tokens.clear()
            auth_server.refresh_tokens.clear()

            assert await echo_token(client) == "access-2"


@pytest.mark.parametrize("connect", ["legacy", "sse"], indirect=True)
async def test_a_session_continues_after_a_step_up_to_a_registered_scope(
    connect: Connect, mcp_server: ResourceServer
) -> None:
    """SDK-defined: an application can register more scopes than it first requests."""
    auth = user_auth(ServerSettings(registration_params={"scope": "read write"}), handler=authorize)

    with anyio.fail_after(5):
        async with connect(auth) as client:
            await echo_token(client)
            mcp_server.require_scope("write")

            assert await echo_token(client) == "access-2"


async def test_a_multi_round_trip_request_continues_after_the_user_authorizes_again_between_rounds(
    auth_server: AuthorizationServer, mcp_server: ResourceServer
) -> None:
    """SDK-defined: the new access token has the client ID that the MCP server bound `requestState` to."""
    request_state = "first round"

    @mcp_server.mcp.tool()
    async def two_rounds(ctx: Context) -> str | InputRequiredResult:
        if ctx.request_state:
            return ctx.request_state
        auth_server.access_tokens.clear()
        auth_server.refresh_tokens.clear()
        return InputRequiredResult(request_state=request_state)

    with anyio.fail_after(5):
        async with Client(SERVER_URL, auth=user_auth(handler=authorize)) as client:
            result = await client.call_tool("two_rounds")

    assert result.content == [TextContent(text=request_state)]


@pytest.mark.parametrize("connect", ["legacy", "sse"], indirect=True)
async def test_a_call_raises_session_not_found_if_the_session_belongs_to_the_previous_client_id(
    connect: Connect, auth: UserAuth
) -> None:
    """SDK-defined: a scope that wasn't registered needs a new client, so the application has to reconnect."""
    with anyio.fail_after(5):
        async with connect(auth) as client:
            await echo_token(client)
            await authorize(auth, step_up("write"))
            with pytest.raises(SessionNotFoundError):
                await echo_token(client)

        async with connect(auth) as client:
            assert await echo_token(client) == "access-2"


@pytest.mark.parametrize("connect", ["legacy", "sse"], indirect=True)
@pytest.mark.parametrize("user_consents", [False, True], ids=["declined", "new_client_id"])
async def test_a_call_fails_if_the_response_that_its_tool_waits_for_is_not_accepted_after_a_prompt(
    connect: Connect, auth_server: AuthorizationServer, mcp_server: ResourceServer, user_consents: bool
) -> None:
    """SDK-defined: otherwise the call would hang, because the server keeps waiting for the response."""

    @mcp_server.mcp.tool()
    async def confirm(ctx: Context) -> None:
        mcp_server.require_scope("write")
        auth_server.user_consents = user_consents
        await ctx.session.elicit_form("Continue?", {"type": "object", "properties": {}})

    with anyio.fail_after(5):
        async with connect(user_auth(handler=authorize)) as client:
            await echo_token(client)
            with pytest.raises(ConnectionClosedError):
                await client.call_tool("confirm")
            assert len(auth_server.clients) == 2


async def test_a_rejected_elicitation_result_prompts_and_fails_the_call_if_the_user_declines(
    network: Network, auth_server: AuthorizationServer, mcp_server: ResourceServer
) -> None:
    """SDK-defined: otherwise the call would hang, because the server keeps waiting for the result."""
    auth_server.issues_refresh_tokens = False
    auth = user_auth(handler=authorize)

    @mcp_server.mcp.tool()
    async def confirm(ctx: Context) -> None:
        await ctx.session.elicit_form("Continue?", {"type": "object", "properties": {}})

    async def answer(context: ClientRequestContext, params: ElicitRequestParams) -> ElicitResult:
        network.respond(SERVER_URL, 401, times=1)
        auth_server.user_consents = False
        return ElicitResult(action="accept")

    with anyio.fail_after(5):
        async with Client(SERVER_URL, auth=auth, mode="legacy", elicitation_callback=answer) as client:
            await echo_token(client)
            with pytest.raises(ConnectionClosedError):
                await client.call_tool("confirm")
            assert await echo_token(client) == "access-1"

    assert len(network.sent(AUTHORIZE_URL)) == 2


@pytest.mark.parametrize("connect", ["legacy", "sse"], indirect=True)
async def test_a_rejected_ping_result_does_not_prompt_or_fail_an_open_call(
    connect: Connect, network: Network, auth_server: AuthorizationServer, mcp_server: ResourceServer
) -> None:
    """SDK-defined: the server can ping at any time, including when the user is away."""
    auth_server.issues_refresh_tokens = False

    @mcp_server.mcp.tool()
    async def ping(ctx: Context) -> None:
        network.respond(network.requests[-1].url, 401, times=1)
        async with anyio.create_task_group() as tg:
            tg.start_soon(ctx.session.send_ping)
            await anyio.wait_all_tasks_blocked()
            tg.cancel_scope.cancel()

    with anyio.fail_after(5):
        async with connect(user_auth(handler=authorize)) as client:
            await echo_token(client)
            assert not (await client.call_tool("ping")).is_error
            assert network.requests[-1].json["result"] == {}

    assert len(network.sent(AUTHORIZE_URL)) == 1


async def test_a_rejected_error_response_is_sent_again_after_a_prompt(
    network: Network, auth_server: AuthorizationServer, mcp_server: ResourceServer
) -> None:
    """SDK-defined: the server waits for an error response as it does for a result."""
    auth_server.issues_refresh_tokens = False
    auth = user_auth(ServerSettings(client=auth_server.pre_register()), handler=authorize)

    @mcp_server.mcp.tool()
    async def confirm(ctx: Context) -> None:
        network.respond(SERVER_URL, 401, times=1)
        await ctx.session.elicit_form("Continue?", {"type": "object", "properties": {}})

    with anyio.fail_after(5):
        async with Client(SERVER_URL, auth=auth, mode="legacy") as client:
            await echo_token(client)
            with pytest.raises(MCPError) as exc_info:
                await client.call_tool("confirm")
            assert exc_info.value.message == snapshot("Elicitation not supported")

    assert len(network.sent(AUTHORIZE_URL)) == 2


async def test_keep_open_on_network_error_applies_to_a_client_with_auth(
    network: Network, auth_server: AuthorizationServer
) -> None:
    """SDK-defined: `auth=` makes `Client` create the HTTP client, but changes no other transport option."""
    token, failure = auth_server.issue_tokens().access_token, httpx2.ConnectError("Connection refused")

    with anyio.fail_after(5):
        async with Client(SERVER_URL, auth=BearerAuth(token), keep_open_on_network_error=True) as client:
            network.fail(SERVER_URL, failure)
            with pytest.raises(MCPError) as exc_info:
                await echo_token(client)
            assert await echo_token(client) == token

    assert exc_info.value.__cause__ is failure


async def test_a_request_that_is_redirected_within_the_origin_uses_the_same_tokens(
    auth: UserAuth, network: Network
) -> None:
    """SDK-defined: tokens belong to the URL that the transport was given, not to the URL of each request."""
    network.respond(SERVER_URL, 307, headers={"Location": f"{SERVER_URL}?region=eu"}, times=1)

    with anyio.fail_after(5):
        assert await call_server(auth) == "access-1"

    [redirected] = [request for request in network.sent(SERVER_URL) if request.query]
    assert redirected.headers["Authorization"] == "Bearer access-1"
