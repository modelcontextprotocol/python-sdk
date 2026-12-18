"""The log record and the OpenTelemetry span for each step that `OAuthApp` runs."""

import logging
from typing import Any

import anyio
import pytest
from inline_snapshot import snapshot
from logfire.testing import CaptureLogfire
from opentelemetry.trace import StatusCode

from mcp import Client, ClientSession
from mcp.client import MCPMessage, SendNext
from mcp.client.oauth import (
    AuthorizationRequiredError,
    BearerAuth,
    Discovery,
    OAuthApp,
    OAuthError,
    OAuthSteps,
    StepContext,
)
from tests.client.oauth._harness import (
    ISSUER_METADATA_URL,
    REDIRECT_URI,
    SERVER_URL,
    AuthorizationServer,
    Network,
    Store,
    authorize,
    user_auth,
)

pytestmark = pytest.mark.anyio


@pytest.fixture(autouse=True)
def _capture_oauth_logs(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.WARNING)
    caplog.set_level(logging.DEBUG, "mcp.client.oauth")


async def test_each_step_logs_one_message(caplog: pytest.LogCaptureFixture) -> None:
    """SDK-defined: the messages contain no tokens, and only the origin of the MCP server's URL."""
    auth = user_auth()

    await authorize(auth)
    await auth.refresh()
    await auth.delete_tokens()

    assert {(record.name, record.levelname) for record in caplog.records} == {("mcp.client.oauth", "INFO")}
    assert caplog.messages == snapshot(
        [
            "OAuth discover for https://mcp.example.com: ok",
            "OAuth select_scopes for https://mcp.example.com: ok",
            "OAuth get_client for https://mcp.example.com: ok",
            "OAuth start_authorization for https://mcp.example.com: ok",
            "OAuth finish_authorization for https://mcp.example.com: ok",
            "OAuth refresh for https://mcp.example.com: ok",
            "OAuth revoke for https://mcp.example.com: ok",
        ]
    )


async def test_the_log_record_of_a_failed_step_has_the_user_and_the_reason(
    auth_server: AuthorizationServer, caplog: pytest.LogCaptureFixture
) -> None:
    """SDK-defined: an application can build metrics from the `oauth_*` fields."""
    app = OAuthApp("Test app", store=Store(), redirect_uri=REDIRECT_URI)
    auth = app.auth(SERVER_URL, user_id="alice", account="work")
    await authorize(auth)
    auth_server.refresh_tokens.clear()

    with pytest.raises(AuthorizationRequiredError):
        await auth.refresh()

    fields = {name: value for name, value in vars(caplog.records[-1]).items() if name.startswith("oauth_")}
    assert isinstance(fields.pop("oauth_seconds"), float)
    assert fields == snapshot(
        {
            "oauth_server": "https://mcp.example.com",
            "oauth_user_id": "alice",
            "oauth_account": "work",
            "oauth_step": "refresh",
            "oauth_reason": "token_request_refused",
            "oauth_error_code": "invalid_grant",
        }
    )


async def test_a_cancelled_step_is_logged_as_interrupted(network: Network, caplog: pytest.LogCaptureFixture) -> None:
    """SDK-defined: a step that didn't finish is not counted as a success."""
    network.hold(ISSUER_METADATA_URL)

    with anyio.move_on_after(1):
        await user_auth().discover()

    assert caplog.messages == snapshot(["OAuth discover for https://mcp.example.com: interrupted"])


async def test_a_step_has_one_span(capfire: CaptureLogfire) -> None:
    """SDK-defined: unlike the log record, the span doesn't identify the user."""
    await user_auth().discover()

    [span] = capfire.exporter.exported_spans_as_dict()
    assert span["name"] == snapshot("oauth discover")
    attributes = {name: value for name, value in span["attributes"].items() if not name.startswith("logfire.")}
    assert attributes == snapshot({"mcp.server.origin": "https://mcp.example.com"})
    assert capfire.exporter.exported_spans[-1].status.is_unset


async def test_the_span_of_a_failed_step_has_the_reason_but_not_the_exception(capfire: CaptureLogfire) -> None:
    """SDK-defined: the text of the application's exception may contain a secret."""

    class Steps(OAuthSteps):
        async def discover(self, ctx: StepContext) -> Discovery:
            raise KeyError("my-secret")

    with pytest.raises(OAuthError):
        await user_auth(steps=Steps()).discover()

    span = capfire.exporter.exported_spans[-1]
    assert span.attributes is not None and span.attributes["error.type"] == "application_error"
    assert (span.status.status_code, span.status.description, span.events) == (StatusCode.ERROR, None, ())


async def test_the_span_of_a_request_with_middleware_does_not_record_an_oauth_error(capfire: CaptureLogfire) -> None:
    """SDK-defined: the cause of the error may contain a secret."""

    async def get_token() -> str:
        raise RuntimeError("Invalid key: secret-1")

    async def forward(message: MCPMessage[ClientSession], call_next: SendNext) -> dict[str, Any]:
        return await call_next(message)

    async with Client(SERVER_URL, auth=BearerAuth(get_token), middleware=[forward], mode="2026-07-28") as client:
        with pytest.raises(OAuthError):
            await client.list_tools()

    span = capfire.exporter.exported_spans[-1]
    assert (span.name, span.status.is_ok) == ("MCP send tools/list", False)
    assert "secret-1" not in span.to_json()
