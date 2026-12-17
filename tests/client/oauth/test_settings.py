"""The values that `ServerSettings` and `StepContext` accept."""

import math
from typing import Any

import pytest
from inline_snapshot import snapshot

from mcp.client.oauth import (
    AuthorizationServerMetadata,
    Challenge,
    OAuthApp,
    OAuthError,
    OAuthSteps,
    RegisteredClient,
    ServerSettings,
    StepContext,
    client_credentials,
)
from tests.client.oauth._harness import (
    CLIENT,
    CLIENT_METADATA_URL,
    ISSUER,
    OTHER_ISSUER,
    OTHER_SERVER_URL,
    REDIRECT_URI,
    SERVER_URL,
    TOKEN_URL,
    Store,
    authorize,
)

pytestmark = pytest.mark.anyio


def settings_error(**settings: Any) -> str:
    with pytest.raises(ValueError) as exc_info:
        ServerSettings(**settings)
    return str(exc_info.value)


def test_settings_that_may_send_credentials_need_a_client_or_issuer() -> None:
    """SDK-defined: the application chooses the authorization server that receives them."""
    assert settings_error(grant=client_credentials) == snapshot("grant= needs client= or issuer=")
    assert settings_error(token_params={"api_key": "my-key"}) == snapshot("token_params= needs client= or issuer=")


def test_a_grant_needs_scopes() -> None:
    """SDK-defined: there is no user to approve the scopes that an MCP server suggests."""
    assert settings_error(issuer=ISSUER, grant=client_credentials) == snapshot(
        "grant= needs scopes=. Pass [] for the authorization server's default scopes"
    )


def test_a_client_must_agree_with_the_other_settings() -> None:
    """SDK-defined: neither of two conflicting settings is silently ignored."""
    assert settings_error(client=CLIENT, client_registration="dynamic") == snapshot(
        "Pass either client= or client_registration="
    )
    assert settings_error(client=CLIENT, issuer=f"{ISSUER}/tenant") == snapshot("issuer= must be the client's issuer")


def test_a_client_cannot_be_a_metadata_document() -> None:
    """SDK-defined: the document is configured on `OAuthApp`."""
    client = RegisteredClient(kind="metadata_document", issuer=ISSUER, client_id=CLIENT_METADATA_URL)

    assert settings_error(client=client) == snapshot('Use client_registration="metadata_document" instead of client=')


@pytest.mark.parametrize("field", ["token_endpoint", "revocation_endpoint"])
def test_the_endpoints_of_a_client_must_have_the_origin_of_its_issuer(field: str) -> None:
    """SDK-defined: the client's credentials are sent only to its issuer."""
    fields = {"issuer": ISSUER, "token_endpoint": TOKEN_URL, field: OTHER_ISSUER}
    metadata = AuthorizationServerMetadata.model_validate(fields)
    client = RegisteredClient(issuer=ISSUER, client_id="my-client", metadata=metadata)

    assert settings_error(client=client) == snapshot(
        "The token and revocation endpoints in metadata= must have the issuer's origin"
    )


@pytest.mark.parametrize("field", ["authorization_params", "token_params"])
@pytest.mark.parametrize("resource", [SERVER_URL, ""])
def test_extra_parameters_can_remove_the_resource_but_not_set_it(field: str, resource: str) -> None:
    """SDK-defined: the authorization request and the token request have to name the same resource."""
    removed: dict[str, Any] = {field: {"resource": None}}
    ServerSettings(**removed)

    assert settings_error(issuer=ISSUER, **{field: {"resource": resource}}) == snapshot(
        "Use resource= instead of adding resource to authorization_params= or token_params="
    )


@pytest.mark.parametrize("path", ["/callback", "/%7Bissuer_hash%7D/callback"])
@pytest.mark.parametrize("client", [None, CLIENT])
def test_a_redirect_uri_needs_issuer_hash(path: str, client: RegisteredClient | None) -> None:
    """SDK-defined (see RFC 9700, section 4.4.2.2): this applies to a pre-registered client too."""
    assert settings_error(client=client, redirect_uri=f"https://app.example.com{path}") == snapshot(
        "redirect_uri needs {issuer_hash} in its path, as in /{issuer_hash}/callback. "
        "If you trust the MCP server, you can use ServerSettings(redirect_uri=..., allow_fixed_redirect_uri=True)"
    )


@pytest.mark.parametrize("suffix", ["/{issuer}", "?server={issuer_hash}"])
def test_the_only_placeholder_in_a_redirect_uri_is_issuer_hash_in_the_path(suffix: str) -> None:
    """SDK-defined: the SDK compares only the path of the callback URL."""
    assert settings_error(redirect_uri=REDIRECT_URI + suffix) == snapshot(
        "The only placeholder allowed in redirect_uri is {issuer_hash}, and it must be in the path"
    )


@pytest.mark.parametrize("suffix", ["#tools", "/../other"])
def test_a_resource_cannot_have_a_fragment_or_dot_segments(suffix: str) -> None:
    """Spec-mandated (RFC 8707, section 2) for the fragment. URL parsers differ in how they resolve dot segments."""
    assert settings_error(resource=SERVER_URL + suffix) == snapshot(
        "resource= must be a valid URI with no credentials, fragment or dot segments"
    )


@pytest.mark.parametrize("seconds", [0, math.inf, math.nan])
def test_the_token_timeout_must_be_positive_and_finite(seconds: float) -> None:
    """SDK-defined: cancellation waits for a token request, so it has to end."""
    assert settings_error(token_timeout=seconds) == snapshot("token_timeout= must be positive and finite")


async def test_scopes_cannot_be_a_string() -> None:
    """SDK-defined: type checkers accept a string as a `Sequence[str]`, and each character would be a scope."""
    steps, ctx = OAuthSteps(), StepContext(server_url=SERVER_URL)
    discovery = await steps.discover(ctx)

    assert settings_error(scopes="read") == snapshot("Pass scopes as a list, not a string")
    with pytest.raises(ValueError):
        StepContext(server_url=SERVER_URL, additional_scopes="read")
    with pytest.raises(ValueError):
        await steps.request_tokens(ctx, discovery, CLIENT, "read", grant_type="client_credentials")


def test_a_challenge_must_be_from_the_same_mcp_server() -> None:
    """SDK-defined: a challenge determines the authorization server and the scopes."""
    with pytest.raises(ValueError) as exc_info:
        StepContext(server_url=SERVER_URL, challenge=Challenge(server_url=OTHER_SERVER_URL))

    assert str(exc_info.value) == snapshot("This challenge came from a different MCP server")


async def test_a_missing_redirect_uri_raises_when_the_authorization_code_flow_starts() -> None:
    """SDK-defined: an application that only uses grants or stored tokens doesn't need one."""
    auth = OAuthApp("Test app", store=Store()).auth(SERVER_URL, user_id="alice")

    with pytest.raises(OAuthError) as exc_info:
        await authorize(auth)

    assert exc_info.value.reason == "invalid_settings"
    assert str(exc_info.value) == snapshot("The authorization code flow needs a redirect_uri")
