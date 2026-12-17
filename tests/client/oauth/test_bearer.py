"""`BearerAuth`, used through `Client`."""

import httpx2
import pytest
from inline_snapshot import snapshot

from mcp import Client
from mcp.client.oauth import AuthorizationRequiredError, BearerAuth, OAuthError
from tests.client.oauth._harness import (
    RESOURCE_METADATA_URL,
    SERVER_URL,
    AuthorizationServer,
    Network,
    ResourceServer,
    call_server,
    echo_token,
    never_called,
)

pytestmark = pytest.mark.anyio


async def test_bearer_auth_sends_its_token(auth_server: AuthorizationServer) -> None:
    """Spec-mandated: the access token goes in the `Authorization` header, where the MCP server reads it."""
    token = auth_server.issue_tokens().access_token

    assert await call_server(BearerAuth(token)) == token


async def test_bearer_auth_refuses_http_unless_it_is_allowed(
    network: Network, auth_server: AuthorizationServer
) -> None:
    """Spec-mandated (RFC 6750, section 5.3): bearer tokens need TLS."""
    url, token = "http://mcp.example.com/mcp", auth_server.issue_tokens().access_token

    with pytest.raises(OAuthError) as exc_info:
        await call_server(BearerAuth(token), url)

    assert (exc_info.value.reason, network.requests) == ("insecure_server_url", [])
    assert await call_server(BearerAuth(token, allow_insecure_http=True), url) == token


async def test_bearer_auth_calls_its_token_function_for_each_request(auth_server: AuthorizationServer) -> None:
    """SDK-defined: an open `Client` uses a new token at once, even though the old one is still valid."""
    token = auth_server.issue_tokens().access_token

    async def get_token() -> str:
        return token

    async with Client(SERVER_URL, auth=BearerAuth(get_token)) as client:
        assert await echo_token(client) == token
        token = auth_server.issue_tokens().access_token
        assert await echo_token(client) == token


async def test_bearer_auth_calls_on_unauthorized_and_retries_with_the_new_token(
    auth_server: AuthorizationServer,
) -> None:
    """SDK-defined: `on_unauthorized` receives the rejected token, and the caller doesn't see the 401."""
    token = "expired"

    async def get_token() -> str:
        return token

    async def on_unauthorized(rejected_token: str) -> None:
        nonlocal token
        assert rejected_token == token
        token = auth_server.issue_tokens().access_token

    assert await call_server(BearerAuth(get_token, on_unauthorized=on_unauthorized)) == "access-1"


@pytest.mark.parametrize(
    ("tokens", "sent", "reason"),
    [
        pytest.param([None], [None], "no_tokens", id="no-token"),
        pytest.param(["a", "a"], ["Bearer a"], "token_rejected", id="same-token"),
        pytest.param(["a", "b", "c"], ["Bearer a", "Bearer b"], "token_rejected", id="new-token-is-rejected-too"),
    ],
)
async def test_bearer_auth_raises_with_the_challenge_after_a_401_that_it_cannot_fix(
    network: Network, tokens: list[str | None], sent: list[str | None], reason: str
) -> None:
    """SDK-defined: it retries only once, and only with a different token."""
    remaining = iter(tokens)

    async def get_token() -> str | None:
        return next(remaining)

    with pytest.raises(AuthorizationRequiredError) as exc_info:
        await call_server(BearerAuth(get_token))

    error = exc_info.value
    assert error.reason == reason
    assert error.challenge is not None and error.challenge.resource_metadata_url == RESOURCE_METADATA_URL
    assert error.response is not None and error.response.status_code == 401
    with pytest.raises(RuntimeError):  # The request would contain the token.
        _ = error.response.request
    assert [request.headers.get("Authorization") for request in network.requests] == sent


async def test_bearer_auth_raises_with_the_required_scopes_after_a_403(
    auth_server: AuthorizationServer, mcp_server: ResourceServer
) -> None:
    """SDK-defined: it doesn't call `on_unauthorized`, because a refreshed token would have the same scopes."""
    mcp_server.require_scope("write")

    async def get_token() -> str:
        return auth_server.issue_tokens(scopes=["read"]).access_token

    with pytest.raises(AuthorizationRequiredError) as exc_info:
        await call_server(BearerAuth(get_token, on_unauthorized=never_called))

    error = exc_info.value
    assert error.reason == "insufficient_scope"
    assert error.challenge is not None and error.challenge.scopes == ("read", "write")


async def test_an_exception_from_the_token_function_is_the_cause_of_an_oauth_error() -> None:
    """SDK-defined: any other type of exception would close the transport."""
    failure = KeyError("MCP_TOKEN")

    async def get_token() -> str:
        raise failure

    with pytest.raises(OAuthError) as exc_info:
        await call_server(BearerAuth(get_token))

    assert exc_info.value.reason == "application_error"
    assert str(exc_info.value) == snapshot("Your token function failed with KeyError")
    assert exc_info.value.__cause__ is failure


async def test_bearer_auth_does_not_send_a_token_that_is_not_a_valid_header_value(network: Network) -> None:
    """SDK-defined: a token read from a file often ends with a newline. The error doesn't contain the token."""
    with pytest.raises(OAuthError) as exc_info:
        await call_server(BearerAuth("access-1\n"))

    assert exc_info.value.reason == "invalid_value"
    assert str(exc_info.value) == snapshot("The access token has a character that a header can't contain")
    assert network.requests == []


def test_bearer_auth_rejects_on_unauthorized_with_a_fixed_token() -> None:
    """SDK-defined: the function would have no way to change the token."""
    with pytest.raises(ValueError) as exc_info:
        BearerAuth("access-1", on_unauthorized=never_called)

    assert str(exc_info.value) == snapshot("on_unauthorized= requires token to be a function")


def test_a_sync_http_client_raises_instead_of_sending_the_request_without_a_token() -> None:
    """SDK-defined: by default, an async-only `httpx2.Auth` does nothing on a sync client."""
    with httpx2.Client(transport=httpx2.BaseTransport()) as http, pytest.raises(RuntimeError) as exc_info:
        http.get(SERVER_URL, auth=BearerAuth("access-1"))

    assert str(exc_info.value) == snapshot("BearerAuth needs an httpx2.AsyncClient")
