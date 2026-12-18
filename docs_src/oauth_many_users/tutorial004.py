import os

import httpx2

from mcp import Client
from mcp.client.oauth import FileOAuthStore, OAuthApp
from mcp.client.streamable_http import streamable_http_client

PROXY = "http://egress-proxy:3128"
TIMEOUT = httpx2.Timeout(30.0, read=300.0)

oauth = OAuthApp(
    "Bookshop Assistant",
    store=FileOAuthStore("~/.bookshop-web", encryption_key=os.environ["BOOKSHOP_STORE_KEY"]),
    redirect_uri="https://app.example.com/oauth/{issuer_hash}/callback",
    http_client_factory=lambda: httpx2.AsyncClient(proxy=PROXY),
)


async def tool_names(server_url: str, user_id: str) -> list[str]:
    auth = oauth.auth(server_url, user_id=user_id)
    async with httpx2.AsyncClient(auth=auth, proxy=PROXY, timeout=TIMEOUT) as http_client:
        async with Client(streamable_http_client(server_url, http_client=http_client)) as client:
            result = await client.list_tools()
    return [tool.name for tool in result.tools]
