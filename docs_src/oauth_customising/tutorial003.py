import os

import anyio

from mcp import Client
from mcp.client.oauth import GrantContext, InMemoryOAuthStore, OAuthApp, ServerSettings, jwt_bearer

SERVER_URL = "https://mcp.example.com/mcp"


async def read_jwt(context: GrantContext) -> str:
    jwt = await anyio.Path(os.environ["WORKLOAD_JWT_FILE"]).read_text(encoding="utf-8")
    return jwt.strip()


async def main() -> None:
    settings = ServerSettings(issuer="https://auth.example.com", grant=jwt_bearer(read_jwt), scopes=["books:read"])
    oauth = OAuthApp("Stock Report", store=InMemoryOAuthStore(), server_settings={SERVER_URL: settings})
    auth = oauth.auth(SERVER_URL, user_id="stock-report")
    async with Client(SERVER_URL, auth=auth) as client:
        result = await client.list_tools()
        print([tool.name for tool in result.tools])
