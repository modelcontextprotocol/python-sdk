import warnings
from collections.abc import Callable

import httpx2
import pytest
from pydantic import AnyHttpUrl, ValidationError
from starlette.applications import Starlette

from mcp.server import MCPServer
from mcp.server.auth.provider import AccessToken, TokenVerifier
from mcp.server.auth.settings import AuthSettings
from mcp.shared.exceptions import MCPDeprecationWarning

ISSUER = AnyHttpUrl("https://auth.example.com")
RESOURCE = AnyHttpUrl("https://mcp.example.com/mcp")


def test_validate_token_resource_requires_a_resource_server_url():
    """SDK-defined: asking the bearer gate to compare tokens against `resource_server_url` without
    configuring one is refused at construction time rather than silently comparing nothing."""
    AuthSettings(issuer_url=ISSUER, resource_server_url=RESOURCE, validate_token_resource=True)
    with pytest.raises(ValidationError, match="validate_token_resource requires resource_server_url"):
        AuthSettings(issuer_url=ISSUER, resource_server_url=None, validate_token_resource=True)


def test_leaving_validate_token_resource_unset_warns_when_a_resource_server_url_is_configured():
    """Unset behaves as False but says so: a resource server that has not chosen gets an
    `MCPDeprecationWarning` pointing at its own `AuthSettings(...)` call (3.0 flips the default)."""
    with pytest.warns(MCPDeprecationWarning, match="validate_token_resource") as record:
        settings = AuthSettings(issuer_url=ISSUER, resource_server_url=RESOURCE)
    assert settings.validate_token_resource is None
    assert record[0].filename == __file__


@pytest.mark.parametrize("kwargs", [{"validate_token_resource": False}, {"resource_server_url": None}])
def test_an_explicit_choice_or_no_resource_server_url_does_not_warn(kwargs: dict[str, object]):
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        AuthSettings.model_validate({"issuer_url": ISSUER, "resource_server_url": RESOURCE, **kwargs})


@pytest.mark.anyio
@pytest.mark.parametrize("build_app", [MCPServer.streamable_http_app, MCPServer.sse_app])
@pytest.mark.parametrize(
    ("scopes_supported", "advertised"),
    [
        pytest.param(None, ["read"], id="unset"),
        pytest.param(["api://notes/read"], ["api://notes/read"], id="disjoint"),
        pytest.param([], [], id="empty"),
    ],
)
async def test_resource_metadata_lists_the_required_scopes_unless_scopes_supported_is_set(
    build_app: Callable[[MCPServer], Starlette], scopes_supported: list[str] | None, advertised: list[str]
) -> None:
    """SDK-defined: on both HTTP transports `scopes_supported` replaces `required_scopes` in the metadata
    and is never merged with it. Raw HTTP, because `Client` does not expose the document.

    The empty case pins a known gap: RFC 9728 section 3.2 says to omit a parameter with no values.
    """

    class UnusedVerifier(TokenVerifier):
        async def verify_token(self, token: str) -> AccessToken | None:
            raise NotImplementedError

    server = MCPServer(
        "notes",
        token_verifier=UnusedVerifier(),
        auth=AuthSettings(
            issuer_url=ISSUER,
            resource_server_url=RESOURCE,
            required_scopes=["read"],
            scopes_supported=scopes_supported,
            validate_token_resource=True,
        ),
    )

    async with httpx2.AsyncClient(transport=httpx2.ASGITransport(app=build_app(server))) as http:
        response = await http.get("https://mcp.example.com/.well-known/oauth-protected-resource/mcp")

    assert response.json()["scopes_supported"] == advertised
