"""What a request does when it has no usable access token, or the MCP server rejects the one that it sent."""

import json
import pickle

import anyio
import httpx2
import pytest
from inline_snapshot import snapshot
from trio.testing import MockClock

from mcp import Client, SessionNotFoundError
from mcp.client.oauth import (
    AuthContext,
    AuthorizationRequiredError,
    Challenge,
    OAuthApp,
    OAuthError,
    ServerSettings,
    UserAuth,
    client_credentials,
    jwt_bearer,
)
from tests.client.oauth._harness import (
    ALICE,
    AUTHORIZE_URL,
    ISSUER,
    OTHER_SERVER_URL,
    REDIRECT_URI,
    SERVER_URL,
    TOKEN_URL,
    AuthorizationServer,
    Network,
    ResourceServer,
    Store,
    authorize,
    call_server,
    echo_token,
    error_from,
    never_called,
    on_asyncio,
    user_auth,
    visit,
)

pytestmark = pytest.mark.anyio

NEEDS_WRITE = {"WWW-Authenticate": 'Bearer error="insufficient_scope", scope="write"'}


async def authorize_slowly(auth: UserAuth, challenge: Challenge | None) -> None:
    """Take a minute on the virtual clock, which passes only once every other request is waiting."""
    await anyio.sleep(60)
    await authorize(auth, challenge)


async def test_a_401_refreshes_the_tokens_instead_of_prompting(auth_server: AuthorizationServer) -> None:
    """SDK-defined: an access token can stop working before it expires."""
    auth = user_auth(handler=never_called)
    await authorize(auth)
    auth_server.access_tokens.clear()

    assert await call_server(auth) == "access-2"


async def test_a_401_tries_newer_stored_tokens_then_refreshing_then_prompting_once_each(
    store: Store, network: Network
) -> None:
    """SDK-defined: the request ends, although another process stores newer tokens during each attempt."""
    auth, other_process = user_auth(store=store, handler=authorize), user_auth(store=store)
    await authorize(auth)
    sent: list[str] = []

    async def reject(request: httpx2.Request) -> httpx2.Response:
        sent.append(request.headers.pop("Authorization"))
        await other_process.refresh()
        return await network.forward(request)

    network.override(SERVER_URL, reject, times=4)

    assert (await error_from(call_server(auth))).reason == "new_token_rejected"
    assert sent == [
        "Bearer access-1",
        "Bearer access-2",  # From the other process, as are 3 and 5.
        "Bearer access-4",  # Refreshed.
        "Bearer access-6",  # Authorized again.
    ]
    assert len(network.sent(AUTHORIZE_URL)) == 2


@pytest.mark.parametrize(("has_refresh_token", "reason"), [(True, "token_rejected"), (False, "no_refresh_token")])
async def test_a_401_that_refreshing_cannot_fix_requires_authorization(
    network: Network, auth_server: AuthorizationServer, has_refresh_token: bool, reason: str
) -> None:
    """SDK-defined: without an `authorization_handler`, the application has to ask the user."""
    auth_server.issues_refresh_tokens = has_refresh_token
    auth = user_auth()
    await authorize(auth)
    network.respond(SERVER_URL, 401)

    error = await error_from(call_server(auth))

    assert (type(error), error.reason) == (AuthorizationRequiredError, reason)


@pytest.mark.parametrize("has_refresh_token", [True, False])
async def test_expired_tokens_that_cannot_be_refreshed_prompt_before_the_request_is_sent(
    auth_server: AuthorizationServer, clock: MockClock, has_refresh_token: bool
) -> None:
    """SDK-defined: if the request had no token, an MCP server could treat the user as anonymous."""

    async def handler(auth: UserAuth, challenge: Challenge | None) -> None:
        assert challenge is None
        await authorize(auth)

    auth_server.issues_refresh_tokens = has_refresh_token
    auth = user_auth(handler=handler)
    await authorize(auth)
    auth_server.refresh_tokens.clear()
    clock.jump(3600)

    assert await call_server(auth) == "access-2"


async def test_a_token_that_seems_to_expire_during_its_refresh_is_still_used(
    network: Network, auth_server: AuthorizationServer, clock: MockClock
) -> None:
    """SDK-defined: the SDK counts its lifetime from the start of the token request, so it may still be valid."""
    auth_server.expires_in = 10
    auth = user_auth()
    await authorize(auth)
    clock.jump(10)

    async def respond_slowly(request: httpx2.Request) -> httpx2.Response:
        clock.jump(10)
        return await network.forward(request)

    network.override(TOKEN_URL, respond_slowly)

    assert await auth.get_access_token() == "access-2"


async def test_insufficient_scope_prompts_for_the_old_and_new_scopes(network: Network) -> None:
    """Spec-recommended: step-up authorization keeps the earlier scopes. A refresh can't add scopes."""
    async with Client(SERVER_URL, auth=user_auth(handler=authorize)) as client:
        network.respond(SERVER_URL, 403, headers=NEEDS_WRITE, times=1)

        assert await echo_token(client) == "access-2"

    assert [request.query["scope"] for request in network.sent(AUTHORIZE_URL)] == ["read", "read write"]


async def test_one_request_can_prompt_for_a_401_and_again_for_more_scopes(network: Network) -> None:
    """SDK-defined: the MCP server may check a request's scopes only once it has a valid token."""

    async def handler(auth: UserAuth, challenge: Challenge | None) -> None:
        await authorize(auth, challenge)
        if challenge and not challenge.insufficient_scope:
            network.respond(SERVER_URL, 403, headers=NEEDS_WRITE, times=1)

    assert await call_server(user_auth(handler=handler)) == "access-2"


@pytest.mark.parametrize(
    ("status", "headers", "reason"), [(401, {}, "new_token_rejected"), (403, NEEDS_WRITE, "scope_not_granted")]
)
async def test_prompts_stop_after_five_authorizations_within_five_minutes(
    network: Network, clock: MockClock, status: int, headers: dict[str, str], reason: str
) -> None:
    """Spec-recommended: clients limit their retries. The limits themselves are SDK-defined."""
    auth = user_auth(handler=authorize)
    network.respond(SERVER_URL, status, headers=headers)
    for _ in range(5):
        assert (await error_from(call_server(auth))).reason == reason
        clock.jump(10)

    error = await error_from(call_server(auth))
    assert (error.reason, error.retry_after, len(network.sent(AUTHORIZE_URL))) == ("too_many_authorizations", 250, 5)

    clock.jump(250)
    await error_from(call_server(auth))
    assert len(network.sent(AUTHORIZE_URL)) == 6


async def test_the_authorization_limit_applies_to_waiting_requests_that_need_other_scopes(network: Network) -> None:
    """SDK-defined: all six requests are rejected before the first prompt has finished."""
    auth = user_auth(handler=authorize_slowly)

    with pytest.RaisesGroup(pytest.RaisesExc(OAuthError, check=lambda exc: exc.reason == "too_many_authorizations")):
        async with anyio.create_task_group() as tg:
            for scope in "abcdef":
                headers = {"WWW-Authenticate": f'Bearer error="insufficient_scope", scope="read {scope}"'}
                network.respond(SERVER_URL, 403, headers=headers, times=1)
                tg.start_soon(call_server, auth)

    assert len(network.sent(AUTHORIZE_URL)) == 5


async def test_the_user_authorizes_again_if_the_client_was_deleted(auth_server: AuthorizationServer) -> None:
    """SDK-defined: a development server loses its clients and tokens each time that it restarts."""
    auth = user_auth(handler=authorize)

    for token in ["access-1", "access-2", "access-3"]:
        auth_server.clients.clear()
        auth_server.access_tokens.clear()

        assert await call_server(auth) == token


async def test_the_authorization_limit_applies_without_a_handler(auth_server: AuthorizationServer) -> None:
    """SDK-defined: the fifth error is a plain `OAuthError`, so that a web application stops asking the user."""
    auth = user_auth()

    for error_type in [AuthorizationRequiredError] * 4 + [OAuthError]:
        await authorize(auth)
        auth_server.access_tokens.clear()
        auth_server.refresh_tokens.clear()

        assert type(await error_from(call_server(auth))) is error_type


async def test_a_grant_replaces_a_rejected_token_once_and_never_prompts(
    network: Network, auth_server: AuthorizationServer
) -> None:
    """SDK-defined: the error is not `AuthorizationRequiredError`, because no user can fix it."""
    settings = ServerSettings(client=auth_server.pre_register(), grant=client_credentials, scopes=["read"])
    auth = user_auth(settings, handler=never_called)
    await call_server(auth)
    network.respond(SERVER_URL, 401)

    error = await error_from(call_server(auth))

    assert (type(error), error.reason) == (OAuthError, "new_token_rejected")
    assert len(network.sent(TOKEN_URL)) == 2


async def test_a_grant_that_needs_another_authorization_raises_the_error_for_that_authorization() -> None:
    """SDK-defined: the error identifies the `UserAuth` that has no tokens, not the one that sent the request."""
    inner = OAuthApp("Test app", store=Store()).auth(OTHER_SERVER_URL, user_id="alice")
    grant = jwt_bearer(lambda context: inner.get_access_token())

    with pytest.raises(AuthorizationRequiredError) as exc_info:
        await call_server(user_auth(ServerSettings(issuer=ISSUER, grant=grant, scopes=[]), handler=never_called))

    assert exc_info.value.auth is inner
    assert exc_info.value.context == AuthContext(server_url=OTHER_SERVER_URL, user_id="alice")


async def test_concurrent_requests_share_one_prompt(network: Network) -> None:
    """SDK-defined: both requests get a 401, and both retry with the tokens from the first one's prompt."""
    auth = user_auth(handler=authorize_slowly)

    async with anyio.create_task_group() as tg:
        tg.start_soon(call_server, auth)
        tg.start_soon(call_server, auth)

    assert ["Authorization" in request.headers for request in network.sent(SERVER_URL)].count(False) == 2
    assert len(network.sent(AUTHORIZE_URL)) == 1


async def test_concurrent_requests_all_fail_if_the_user_refuses_one_prompt(
    network: Network, auth_server: AuthorizationServer
) -> None:
    """SDK-defined: the user doesn't have to refuse once for each request. A later request prompts again."""
    auth = user_auth(handler=authorize_slowly)
    auth_server.user_consents = False

    async def call() -> None:
        assert (await error_from(call_server(auth))).reason == "access_denied"

    async with anyio.create_task_group() as tg:
        tg.start_soon(call)
        tg.start_soon(call)
    assert len(network.sent(AUTHORIZE_URL)) == 1

    auth_server.user_consents = True
    assert await call_server(auth) == "access-1"


async def test_concurrent_requests_each_get_their_own_copy_of_an_error() -> None:
    """SDK-defined: the traceback of a shared error would grow with each request that raised it."""

    class NoTerminalError(OAuthError):
        def __init__(self) -> None:
            super().__init__("There is no terminal", reason="no_terminal")

    async def handler(auth: UserAuth, challenge: Challenge | None) -> None:
        await anyio.wait_all_tasks_blocked()
        raise NoTerminalError from EOFError()

    auth = user_auth(handler=handler)
    errors: list[OAuthError] = []

    async def call() -> None:
        errors.append(await error_from(call_server(auth)))

    async with anyio.create_task_group() as tg:
        tg.start_soon(call)
        tg.start_soon(call)

    first, second = errors
    assert first is not second
    assert (repr(first), vars(first), first.__cause__) == (repr(second), vars(second), second.__cause__)


async def test_a_waiting_request_prompts_again_if_it_needs_other_scopes(network: Network) -> None:
    """SDK-defined: it doesn't retry with tokens that can't have its scopes."""
    auth = user_auth(handler=authorize_slowly)

    async with anyio.create_task_group() as tg:
        tg.start_soon(call_server, auth)
        await anyio.wait_all_tasks_blocked()
        network.respond(SERVER_URL, 403, headers=NEEDS_WRITE, times=1)
        tg.start_soon(call_server, auth)

    assert [request.query["scope"] for request in network.sent(AUTHORIZE_URL)] == ["read", "read write"]


async def test_a_waiting_request_prompts_if_the_request_that_prompted_is_cancelled() -> None:
    """SDK-defined: unlike a refusal, a cancellation fails only its own request."""
    auth = user_auth(handler=authorize_slowly)

    async def give_up() -> None:
        with pytest.raises(TimeoutError), anyio.fail_after(30):
            await call_server(auth)

    async with anyio.create_task_group() as tg:
        tg.start_soon(give_up)
        await anyio.wait_all_tasks_blocked()

        assert await call_server(auth) == "access-1"


async def test_different_users_and_accounts_are_prompted_at_the_same_time() -> None:
    """SDK-defined: one handler serves all of them, and its `auth` argument says whom to ask."""
    prompted: set[tuple[str, str | None]] = set()

    async def handler(auth: UserAuth, challenge: Challenge | None) -> None:
        prompted.add((auth.user_id, auth.account))
        await authorize_slowly(auth, challenge)

    app = OAuthApp("Test app", store=Store(), redirect_uri=REDIRECT_URI, authorization_handler=handler)
    users = {("alice", None), ("alice", "work"), ("bob", None)}

    async with anyio.create_task_group() as tg:
        for user_id, account in users:
            tg.start_soon(call_server, app.auth(SERVER_URL, user_id=user_id, account=account))
        await anyio.wait_all_tasks_blocked()

        assert prompted == users


async def test_the_request_timeout_is_paused_while_the_user_authorizes(mcp_server: ResourceServer) -> None:
    """SDK-defined: this applies to the request that prompts, and to a request that waits for that prompt."""
    async with Client(SERVER_URL, auth=user_auth(handler=authorize_slowly), read_timeout_seconds=1) as client:
        mcp_server.require_scope("write")

        async with anyio.create_task_group() as tg:
            tg.start_soon(echo_token, client)
            tg.start_soon(echo_token, client)

        assert await echo_token(client) == "access-2"


@on_asyncio
async def test_a_session_continues_after_authorizing_again_with_a_pre_registered_client(
    auth_server: AuthorizationServer, mcp_server: ResourceServer
) -> None:
    """SDK-defined: the new tokens belong to the client that the MCP server bound the session to."""
    auth = user_auth(ServerSettings(client=auth_server.pre_register()), handler=authorize)

    with anyio.fail_after(5):
        async with Client(SERVER_URL, auth=auth, mode="legacy") as client:
            mcp_server.require_scope("write")

            assert await echo_token(client) == "access-2"


@on_asyncio
async def test_a_session_is_lost_after_authorizing_again_with_a_new_registration(
    network: Network, mcp_server: ResourceServer
) -> None:
    """Known limitation: the MCP server bound the session to the old client ID, so the application has to reconnect."""
    auth = user_auth(handler=authorize)

    with anyio.fail_after(5):
        async with Client(SERVER_URL, auth=auth, mode="legacy") as client:
            mcp_server.require_scope("write")
            with pytest.raises(SessionNotFoundError):
                await echo_token(client)

        async with Client(SERVER_URL, auth=auth, mode="legacy") as client:
            assert await echo_token(client) == "access-2"

    assert [request.query["client_id"] for request in network.sent(AUTHORIZE_URL)] == ["client-1", "client-2"]


@pytest.mark.parametrize("method", ["GET", "DELETE"])
async def test_the_background_requests_of_a_session_do_not_prompt(method: str) -> None:
    """SDK-defined: the user isn't waiting for them. This uses HTTP directly, because `Client` hides their errors."""
    async with httpx2.AsyncClient(auth=user_auth(handler=never_called)) as http:
        with pytest.raises(AuthorizationRequiredError) as exc_info:
            await http.request(method, SERVER_URL, headers={"Mcp-Session-Id": "session"})

    assert exc_info.value.reason == "no_tokens"


async def test_a_handler_that_returns_before_the_flow_has_finished_fails_the_request() -> None:
    """SDK-defined: there are no new tokens to retry with."""
    error = await error_from(call_server(user_auth(handler=UserAuth.start_authorization)))

    assert (type(error), error.reason) == (AuthorizationRequiredError, "authorization_not_finished")


async def test_an_exception_from_the_handler_is_the_cause_of_an_oauth_error() -> None:
    """SDK-defined: any other type of exception would close the transport. The message omits the exception's text."""
    failure = EOFError("No terminal")

    async def handler(auth: UserAuth, challenge: Challenge | None) -> None:
        raise failure

    error = await error_from(call_server(user_auth(handler=handler)))

    assert (error.reason, error.__cause__) == ("application_error", failure)
    assert str(error) == snapshot("authorization_handler failed with EOFError")


async def test_the_error_starts_an_authorization_for_the_scopes_that_its_request_needs(network: Network) -> None:
    """SDK-defined: a web application handles step-up authorization in the same way as the first authorization."""
    auth, data = user_auth(), {"next": "/chat"}
    await authorize(auth)
    network.respond(SERVER_URL, 403, headers=NEEDS_WRITE, times=1)
    error = await error_from(call_server(auth))
    assert isinstance(error, AuthorizationRequiredError) and error.reason == "insufficient_scope"

    request = await error.start_authorization(session_id="session", data=data)
    result = await auth.finish_authorization(await visit(request.url), session_id="session")

    assert result.data == data
    assert (await auth.status()).scopes == ("read", "write")


async def test_encoding_the_error_as_json_does_not_include_the_settings_or_the_store() -> None:
    """SDK-defined: some web frameworks encode unknown objects with `vars`."""
    error = await error_from(user_auth().get_access_token())

    assert json.loads(json.dumps(error, default=vars))["auth"] == {}


async def test_the_error_can_be_pickled_without_its_user_auth_or_the_access_token(
    auth: UserAuth, mcp_server: ResourceServer
) -> None:
    """SDK-defined: a task queue can return it to another process, which starts the flow with its own `UserAuth`."""
    mcp_server.require_scope("write")

    pickled = pickle.dumps(await error_from(call_server(auth)))

    assert b"access-1" not in pickled
    error = pickle.loads(pickled)
    assert isinstance(error, AuthorizationRequiredError) and error.reason == "insufficient_scope"
    assert error.context == ALICE
    assert error.challenge is not None and error.challenge.scopes == ("read", "write")
    assert error.response is not None and error.response.status_code == 403
    with pytest.raises(RuntimeError) as exc_info:
        await error.start_authorization(session_id="session")
    assert str(exc_info.value) == snapshot(
        "This error has no UserAuth. Pass its challenge to UserAuth.start_authorization"
    )
