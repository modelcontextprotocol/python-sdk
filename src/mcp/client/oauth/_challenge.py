"""Parses the `WWW-Authenticate` header of an MCP server's response."""

import re
from typing import Self

import httpx2

from mcp.client.oauth._models import Model

# Matches either an authentication scheme or one of its parameters (RFC 9110, section 11.6.1).
_SCHEME_OR_PARAM = re.compile(
    r"""
    (?P<separator> (?:^|,) \s*+ )?
    (?P<name> [^\s,="]+ )
    (?: \s*=\s* (?P<value> "(?:[^"\\]|\\.)*" | [^\s,]* ) )?
    """,
    re.VERBOSE,
)


class Challenge(Model):
    """The `WWW-Authenticate: Bearer` challenge that an MCP server sent when it rejected a request.

    A challenge determines which authorization server the SDK uses, so never accept one from a browser.
    """

    server_url: str
    params: dict[str, str] = {}

    @classmethod
    def from_response(cls, response: httpx2.Response, server_url: str) -> Self | None:
        """Return the challenge of a 401 response, or of a 403 with `insufficient_scope`. Otherwise return `None`."""
        if response.status_code not in (401, 403):
            return None
        challenge = cls(server_url=server_url, params=_bearer_params(response.headers.get("WWW-Authenticate", "")))
        return challenge if response.status_code == 401 or challenge.insufficient_scope else None

    @property
    def scopes(self) -> tuple[str, ...]:
        """The scopes that the request needs."""
        return tuple(self.params.get("scope", "").split())

    @property
    def insufficient_scope(self) -> bool:
        """Whether the access token is valid but needs more scopes."""
        return self.params.get("error") == "insufficient_scope"

    @property
    def resource_metadata_url(self) -> str | None:
        """The URL of the MCP server's Protected Resource Metadata."""
        return self.params.get("resource_metadata")


def is_step_up(challenge: Challenge | None) -> bool:
    return challenge is not None and challenge.insufficient_scope


def step_up_scopes(challenge: Challenge | None) -> tuple[str, ...]:
    return challenge.scopes if challenge and challenge.insufficient_scope else ()


def _bearer_params(header: str) -> dict[str, str]:
    scheme = "bearer"
    params: dict[str, str] = {}
    for match in _SCHEME_OR_PARAM.finditer(header):
        name, value = match["name"].lower(), match["value"]
        if value is None:
            if match["separator"] is not None:
                scheme = name
        elif scheme == "bearer" or name == "resource_metadata":  # RFC 9728 allows this parameter on any scheme.
            params.setdefault(name, _unquote(value))
    return params


def _unquote(value: str) -> str:
    if value.startswith('"') and value.endswith('"'):
        return re.sub(r"\\(.)", r"\1", value[1:-1])
    return value
