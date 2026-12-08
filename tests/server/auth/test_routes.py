import httpx2
import pytest
from httpx2 import ASGITransport
from pydantic import AnyHttpUrl
from starlette.applications import Starlette
from starlette.routing import Route

from mcp.server.auth.routes import build_metadata, create_auth_routes, validate_issuer_url
from mcp.server.auth.settings import AuthSettings, ClientRegistrationOptions, RevocationOptions
from tests.server.mcpserver.auth.test_auth_integration import MockOAuthProvider


def _auth_routes(issuer_url: str) -> list[Route]:
    return create_auth_routes(
        MockOAuthProvider(),
        issuer_url=AnyHttpUrl(issuer_url),
        client_registration_options=ClientRegistrationOptions(enabled=True),
        revocation_options=RevocationOptions(enabled=True),
    )


def test_validate_issuer_url_https_allowed():
    validate_issuer_url(AnyHttpUrl("https://example.com/path"))


def test_validate_issuer_url_http_localhost_allowed():
    validate_issuer_url(AnyHttpUrl("http://localhost:8080/path"))


def test_validate_issuer_url_http_127_0_0_1_allowed():
    validate_issuer_url(AnyHttpUrl("http://127.0.0.1:8080/path"))


def test_validate_issuer_url_http_ipv6_loopback_allowed():
    validate_issuer_url(AnyHttpUrl("http://[::1]:8080/path"))


def test_validate_issuer_url_http_non_loopback_rejected():
    with pytest.raises(ValueError, match="Issuer URL must be HTTPS"):
        validate_issuer_url(AnyHttpUrl("http://evil.com/path"))


def test_validate_issuer_url_http_127_prefix_domain_rejected():
    """A domain like 127.0.0.1.evil.com is not loopback."""
    with pytest.raises(ValueError, match="Issuer URL must be HTTPS"):
        validate_issuer_url(AnyHttpUrl("http://127.0.0.1.evil.com/path"))


def test_validate_issuer_url_http_127_prefix_subdomain_rejected():
    """A domain like 127.0.0.1something.example.com is not loopback."""
    with pytest.raises(ValueError, match="Issuer URL must be HTTPS"):
        validate_issuer_url(AnyHttpUrl("http://127.0.0.1something.example.com/path"))


def test_validate_issuer_url_fragment_rejected():
    with pytest.raises(ValueError, match="fragment"):
        validate_issuer_url(AnyHttpUrl("https://example.com/path#frag"))


def test_validate_issuer_url_query_rejected():
    with pytest.raises(ValueError, match="query"):
        validate_issuer_url(AnyHttpUrl("https://example.com/path?q=1"))


def test_auth_settings_preserves_path_less_issuer():
    """A path-less issuer passed as a string keeps its canonical form (no trailing slash)."""
    settings = AuthSettings(
        issuer_url="https://as.example.com",  # type: ignore[arg-type]
        resource_server_url="https://rs.example.com",  # type: ignore[arg-type]
        validate_token_resource=True,
    )
    assert str(settings.issuer_url) == "https://as.example.com"
    assert str(settings.resource_server_url) == "https://rs.example.com"


def test_build_metadata_serves_issuer_without_trailing_slash():
    """The served issuer matches the configured one exactly (RFC 8414/9207 string comparison)."""
    settings = AuthSettings(
        issuer_url="https://as.example.com",  # type: ignore[arg-type]
        resource_server_url="https://rs.example.com",  # type: ignore[arg-type]
        validate_token_resource=True,
    )
    metadata = build_metadata(settings.issuer_url, None, ClientRegistrationOptions(), RevocationOptions())

    served = metadata.model_dump(mode="json", exclude_none=True)
    assert served["issuer"] == "https://as.example.com"
    assert served["authorization_endpoint"] == "https://as.example.com/authorize"
    assert served["token_endpoint"] == "https://as.example.com/token"


def test_create_auth_routes_registers_root_paths_for_pathless_issuer():
    """A path-less issuer keeps the auth routes at the root, as before."""
    paths = [route.path for route in _auth_routes("https://example.com")]
    assert paths == [
        "/.well-known/oauth-authorization-server",
        "/authorize",
        "/token",
        "/register",
        "/revoke",
    ]


def test_create_auth_routes_prefixes_paths_with_issuer_path():
    """With an issuer under a custom path, the routes move under that path.

    RFC 8414 §3.1: the discovery URL inserts /.well-known before the issuer
    path, while the endpoints themselves live under it. The advertised
    metadata endpoints must match the registered routes exactly, or clients
    following the metadata get 404s behind a gateway.
    """
    routes = _auth_routes("https://example.com/custom/path")
    paths = [route.path for route in routes]
    assert paths == [
        "/.well-known/oauth-authorization-server/custom/path",
        "/custom/path/authorize",
        "/custom/path/token",
        "/custom/path/register",
        "/custom/path/revoke",
    ]

    metadata = build_metadata(
        AnyHttpUrl("https://example.com/custom/path"),
        None,
        ClientRegistrationOptions(enabled=True),
        RevocationOptions(enabled=True),
    )
    advertised = metadata.model_dump(mode="json", exclude_none=True)
    assert advertised["authorization_endpoint"] == "https://example.com/custom/path/authorize"
    assert advertised["token_endpoint"] == "https://example.com/custom/path/token"
    assert advertised["registration_endpoint"] == "https://example.com/custom/path/register"
    assert advertised["revocation_endpoint"] == "https://example.com/custom/path/revoke"


def test_create_auth_routes_strips_trailing_slash_from_issuer_path():
    """A trailing slash on the issuer path does not produce double slashes."""
    paths = [route.path for route in _auth_routes("https://example.com/base/")]
    assert paths == [
        "/.well-known/oauth-authorization-server/base",
        "/base/authorize",
        "/base/token",
        "/base/register",
        "/base/revoke",
    ]


@pytest.mark.anyio
async def test_custom_path_metadata_is_served_at_discovery_url():
    """The discovery URL from RFC 8414 §3.1 actually serves the metadata.

    With issuer https://gw.example.com/custom/path, a client discovers the
    authorization server at /.well-known/oauth-authorization-server/custom/path;
    the old root discovery URL must not serve it instead.
    """
    app = Starlette(routes=_auth_routes("https://gw.example.com/custom/path"))
    async with httpx2.AsyncClient(transport=ASGITransport(app=app), base_url="https://gw.example.com") as client:
        response = await client.get("/.well-known/oauth-authorization-server/custom/path")
        assert response.status_code == 200
        metadata = response.json()
        assert metadata["issuer"] == "https://gw.example.com/custom/path"
        assert metadata["authorization_endpoint"] == "https://gw.example.com/custom/path/authorize"
        assert metadata["token_endpoint"] == "https://gw.example.com/custom/path/token"

        assert (await client.get("/.well-known/oauth-authorization-server")).status_code == 404
