"""How `Challenge` reads an MCP server's response."""

import httpx2
import pytest

from mcp.client.oauth import Challenge
from tests.client.oauth._harness import RESOURCE_METADATA_URL, SERVER_URL


def parse(status: int, *headers: str) -> Challenge | None:
    response = httpx2.Response(status, headers=[("WWW-Authenticate", header) for header in headers])
    return Challenge.from_response(response, SERVER_URL)


@pytest.mark.parametrize(
    ("status", "error", "is_challenge"),
    [
        (401, "invalid_token", True),
        (403, "insufficient_scope", True),
        (403, "invalid_token", False),
        (400, "insufficient_scope", False),
    ],
)
def test_only_a_401_or_a_403_with_insufficient_scope_is_a_challenge(
    status: int, error: str, is_challenge: bool
) -> None:
    """Spec-mandated for a 401, and spec-recommended for step-up authorization."""
    assert (parse(status, f'Bearer error="{error}"') is not None) is is_challenge


@pytest.mark.parametrize(
    ("header", "params"),
    [
        ("Bearer realm=mcp,scope=read", {"realm": "mcp", "scope": "read"}),
        ('BEARER Scope = "Read"', {"scope": "Read"}),
        ('Bearer realm="a, scope=b", scope=""', {"realm": "a, scope=b", "scope": ""}),
        (r'Bearer realm="a \"b\" \\"', {"realm": 'a "b" \\'}),
        ('Basic realm="a", Bearer scope="read", DPoP algs="ES256"', {"scope": "read"}),
        ('Negotiate YWJjZA==, Bearer scope="read"', {"scope": "read"}),
    ],
)
def test_a_challenge_has_the_parameters_of_the_bearer_scheme(header: str, params: dict[str, str]) -> None:
    """Spec-mandated (RFC 9110, section 11): names ignore case, and one header may have several schemes."""
    assert parse(401, header) == Challenge(server_url=SERVER_URL, params=params)


def test_the_metadata_url_may_be_in_the_header_of_another_scheme() -> None:
    """SDK-defined: RFC 9728, section 5.1 lets a server send `resource_metadata` with any scheme."""
    challenge = parse(401, f'DPoP scope="write", resource_metadata="{RESOURCE_METADATA_URL}"', 'Bearer scope="read"')

    assert challenge is not None
    assert challenge.params == {"resource_metadata": RESOURCE_METADATA_URL, "scope": "read"}


@pytest.mark.parametrize(
    "header",
    [
        pytest.param('realm="mcp", scope="read"', id="no-scheme"),
        pytest.param('Bearer realm="mcp" scope="read"', id="no-comma"),
        pytest.param('Bearer realm=mcp server, scope="read"', id="unquoted-space"),
        pytest.param('Bearer realm="mcp", scope="read", scope="write"', id="repeated-parameter"),
    ],
)
def test_common_syntax_errors_are_tolerated(header: str) -> None:
    """SDK-defined: many servers build this header by hand."""
    assert parse(401, header) == Challenge(server_url=SERVER_URL, params={"realm": "mcp", "scope": "read"})
