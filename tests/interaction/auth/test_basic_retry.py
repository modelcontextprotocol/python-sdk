"""HTTP Basic clients against token endpoints that disagree about the `client_id` form field.

The SDK's own token endpoint accepts a Basic request with or without the field, so a shim in front of it
supplies the refusal. The assertions are on the recorded `/token` requests, which `Client` cannot observe.
"""

from urllib.parse import parse_qsl

import anyio
import pytest
from inline_snapshot import snapshot
from mcp_types import ListToolsResult, PaginatedRequestParams
from pydantic import AnyUrl
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from mcp.client.auth import OAuthTokenError
from mcp.client.auth.extensions.client_credentials import ClientCredentialsOAuthProvider
from mcp.client.auth.extensions.identity_assertion import IdentityAssertionOAuthProvider
from mcp.server import Server, ServerRequestContext
from mcp.shared.auth import JWT_BEARER_GRANT_TYPE, OAuthClientInformationFull
from tests.interaction._connect import BASE_URL
from tests.interaction._requirements import requirement
from tests.interaction.auth._harness import (
    REDIRECT_URI,
    InMemoryTokenStorage,
    RecordedRequest,
    auth_settings,
    connect_with_oauth,
    record_requests,
    shim,
)
from tests.interaction.auth._provider import VALID_ASSERTION, InMemoryAuthorizationServerProvider

pytestmark = pytest.mark.anyio

INVALID_REQUEST = b'{"error":"invalid_request"}'


async def list_tools(ctx: ServerRequestContext, params: PaginatedRequestParams | None) -> ListToolsResult:
    return ListToolsResult(tools=[])


def reject_client_id_field(app: ASGIApp) -> ASGIApp:
    """Refuse token requests that have a `client_id` field, and pass the rest to the real server."""

    async def wrapped(scope: Scope, receive: Receive, send: Send) -> None:
        if scope["path"] != "/token":
            await app(scope, receive, send)
            return

        # The streaming bridge delivers the whole request body in one message.
        message = await receive()

        async def replay() -> Message:
            return message

        if b"client_id=" in message["body"]:
            refusal = JSONResponse({"error": "invalid_request", "error_description": "multiple methods"}, 400)
            await refusal(scope, receive, send)
        else:
            await app(scope, replay, send)

    return wrapped


def preregister(
    provider: InMemoryAuthorizationServerProvider, method: str = "client_secret_basic"
) -> InMemoryTokenStorage:
    """Register a client with the server and return client storage that holds the same credentials."""
    provider.clients["cid"] = OAuthClientInformationFull(
        client_id="cid",
        client_secret="secret",
        token_endpoint_auth_method=method,
        redirect_uris=[AnyUrl(REDIRECT_URI)],
        grant_types=["authorization_code", "refresh_token", JWT_BEARER_GRANT_TYPE],
        scope="mcp",
    )
    return InMemoryTokenStorage(client_info=provider.clients["cid"].model_copy())


def identity_assertion_auth(storage: InMemoryTokenStorage) -> IdentityAssertionOAuthProvider:
    async def assertion_provider(audience: str, resource: str) -> str:
        return VALID_ASSERTION

    return IdentityAssertionOAuthProvider(
        server_url=f"{BASE_URL}/mcp",
        storage=storage,
        client_id="cid",
        client_secret="secret",
        issuer=f"{BASE_URL}/",
        assertion_provider=assertion_provider,
        token_endpoint_auth_method="client_secret_basic",
    )


def token_attempts(recorded: list[RecordedRequest]) -> list[tuple[str, str | None]]:
    """The `grant_type` and `client_id` fields of each token request, in order."""
    forms = [dict(parse_qsl(r.content.decode())) for r in recorded if r.path == "/token"]
    return [(form["grant_type"], form.get("client_id")) for form in forms]


@requirement("client-auth:token-endpoint-auth-method:basic-retry")
async def test_login_and_refresh_succeed_when_the_server_rejects_client_id_alongside_basic() -> None:
    """SDK-defined: each rejected request is sent again, with nothing changed but the missing field."""
    recorded, on_request = record_requests()
    provider = InMemoryAuthorizationServerProvider(issue_expired_first=True)
    storage = preregister(provider)
    server = Server("guarded", on_list_tools=list_tools)

    with anyio.fail_after(5):
        async with connect_with_oauth(
            server, provider=provider, storage=storage, app_shim=reject_client_id_field, on_request=on_request
        ) as (client, _):
            await client.list_tools()

    assert token_attempts(recorded) == snapshot(
        [("authorization_code", "cid"), ("authorization_code", None), ("refresh_token", "cid"), ("refresh_token", None)]
    )
    first, retry, *_ = (r for r in recorded if r.path == "/token")
    assert retry.content == first.content.replace(b"&client_id=cid", b"")
    assert retry.headers == first.headers | {"content-length": str(len(retry.content))}


@requirement("client-auth:token-endpoint-auth-method:basic-retry")
async def test_a_refresh_after_a_401_succeeds_when_the_server_rejects_client_id_alongside_basic() -> None:
    """SDK-defined: when the server stops accepting the access token, the refresh is retried and no login follows."""
    recorded, on_request = record_requests()
    provider = InMemoryAuthorizationServerProvider()
    storage = preregister(provider)
    server = Server("guarded", on_list_tools=list_tools)

    with anyio.fail_after(5):
        async with connect_with_oauth(
            server, provider=provider, storage=storage, app_shim=reject_client_id_field, on_request=on_request
        ) as (client, _):
            provider.access_tokens.clear()
            await client.list_tools()

    assert token_attempts(recorded)[2:] == snapshot([("refresh_token", "cid"), ("refresh_token", None)])


@requirement("client-auth:token-endpoint-auth-method:basic-retry")
async def test_identity_assertion_succeeds_when_the_server_rejects_client_id_alongside_basic() -> None:
    """SDK-defined: the identity-assertion provider, which has its own flow, retries the same way."""
    recorded, on_request = record_requests()
    provider = InMemoryAuthorizationServerProvider()

    with anyio.fail_after(5):
        async with connect_with_oauth(
            Server("guarded", on_list_tools=list_tools),
            provider=provider,
            settings=auth_settings(identity_assertion_enabled=True),
            auth=identity_assertion_auth(preregister(provider)),
            app_shim=reject_client_id_field,
            on_request=on_request,
        ) as (client, _):
            await client.list_tools()

    assert token_attempts(recorded) == [(JWT_BEARER_GRANT_TYPE, "cid"), (JWT_BEARER_GRANT_TYPE, None)]


@requirement("client-auth:token-endpoint-auth-method:basic-retry")
@pytest.mark.parametrize("grant", ["authorization_code", "identity_assertion"])
async def test_both_errors_are_reported_when_the_retry_also_fails(grant: str) -> None:
    """SDK-defined: either response may hold the real reason. Here it is the second, a wrong secret."""
    provider = InMemoryAuthorizationServerProvider()
    storage = preregister(provider)
    provider.clients["cid"].client_secret = "rotated"
    auth = identity_assertion_auth(storage) if grant == "identity_assertion" else None
    error = pytest.RaisesExc(
        OAuthTokenError,
        check=lambda exc: str(exc)
        == snapshot(
            'Token exchange failed (400): {"error":"invalid_request","error_description":"multiple methods"}; '
            "retry without client_id in the body failed (401): "
            '{"error":"invalid_client","error_description":"Invalid client_secret"}'
        ),
    )

    with anyio.fail_after(5), pytest.RaisesGroup(error, flatten_subgroups=True):
        async with connect_with_oauth(
            Server("guarded"), provider=provider, storage=storage, auth=auth, app_shim=reject_client_id_field
        ):
            raise NotImplementedError


@requirement("client-auth:token-endpoint-auth-method:basic-retry")
async def test_a_refresh_that_fails_both_ways_falls_back_to_a_new_login() -> None:
    """SDK-defined: like any other failed refresh, it does not raise."""
    recorded, on_request = record_requests()
    provider = InMemoryAuthorizationServerProvider(issue_expired_first=True, fail_next_refresh=True)
    storage = preregister(provider)
    server = Server("guarded", on_list_tools=list_tools)

    with anyio.fail_after(5):
        async with connect_with_oauth(
            server, provider=provider, storage=storage, app_shim=reject_client_id_field, on_request=on_request
        ) as (client, _):
            await client.list_tools()

    assert token_attempts(recorded)[2:] == snapshot(
        [("refresh_token", "cid"), ("refresh_token", None), ("authorization_code", "cid"), ("authorization_code", None)]
    )


@requirement("client-auth:token-endpoint-auth-method:basic-retry")
@pytest.mark.parametrize(
    ("method", "status", "body", "attempts"),
    [
        pytest.param("client_secret_basic", 400, INVALID_REQUEST, 2, id="retried-once"),
        pytest.param("client_secret_post", 400, INVALID_REQUEST, 1, id="not-basic"),
        pytest.param("client_secret_basic", 500, INVALID_REQUEST, 1, id="other-status"),
        pytest.param("client_secret_basic", 400, b'{"error":"invalid_grant"}', 1, id="other-error"),
        pytest.param("client_secret_basic", 400, b"Bad Request", 1, id="not-json"),
    ],
)
async def test_only_a_basic_request_answered_with_400_invalid_request_is_retried(
    method: str, status: int, body: bytes, attempts: int
) -> None:
    """SDK-defined: an authorization code is single-use, so no other failure sends it again."""
    recorded, on_request = record_requests()
    provider = InMemoryAuthorizationServerProvider()

    with anyio.fail_after(5), pytest.RaisesGroup(OAuthTokenError, flatten_subgroups=True):
        async with connect_with_oauth(
            Server("guarded"),
            provider=provider,
            storage=preregister(provider, method),
            app_shim=shim(serve={"/token": (status, body)}),
            on_request=on_request,
        ):
            raise NotImplementedError

    assert len(token_attempts(recorded)) == attempts


@requirement("client-auth:token-endpoint-auth-method:basic-retry")
async def test_a_basic_request_without_a_client_id_field_is_not_retried() -> None:
    """SDK-defined: the client-credentials grant already leaves the field out, so a retry would be identical."""
    recorded, on_request = record_requests()
    auth = ClientCredentialsOAuthProvider(
        server_url=f"{BASE_URL}/mcp",
        storage=InMemoryTokenStorage(),
        client_id="cid",
        client_secret="secret",
        issuer=BASE_URL,
    )

    with anyio.fail_after(5), pytest.RaisesGroup(OAuthTokenError, flatten_subgroups=True):
        async with connect_with_oauth(
            Server("guarded"),
            provider=InMemoryAuthorizationServerProvider(),
            auth=auth,
            app_shim=shim(serve={"/token": (400, INVALID_REQUEST)}),
            on_request=on_request,
        ):
            raise NotImplementedError

    assert token_attempts(recorded) == snapshot([("client_credentials", None)])
