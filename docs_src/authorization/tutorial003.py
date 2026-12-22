from pydantic import AnyHttpUrl

from mcp.server import MCPServer
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.provider import AccessToken, TokenVerifier
from mcp.server.auth.settings import AuthSettings
from mcp.server.mcpserver.exceptions import ToolError

RESOURCE = "http://127.0.0.1:8000/mcp"

KNOWN_TOKENS = {
    "alice-token": AccessToken(token="alice-token", client_id="alice", scopes=["notes:read"], resource=RESOURCE),
    "bob-token": AccessToken(
        token="bob-token", client_id="bob", scopes=["notes:read", "notes:write"], resource=RESOURCE
    ),
}


class StaticTokenVerifier(TokenVerifier):
    async def verify_token(self, token: str) -> AccessToken | None:
        return KNOWN_TOKENS.get(token)


mcp = MCPServer(
    "Notes",
    token_verifier=StaticTokenVerifier(),
    auth=AuthSettings(
        issuer_url=AnyHttpUrl("https://auth.example.com"),
        resource_server_url=AnyHttpUrl(RESOURCE),
        required_scopes=["notes:read"],
        scopes_supported=["notes:read", "notes:write"],
        validate_token_resource=True,
    ),
)


@mcp.tool()
def add_note(text: str) -> str:
    """Add a note to the notebook."""
    token = get_access_token()
    if token is None or "notes:write" not in token.scopes:
        raise ToolError("Adding a note needs the notes:write scope.")
    return f"Added: {text}"
