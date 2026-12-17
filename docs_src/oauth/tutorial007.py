from mcp import Client
from mcp.client.oauth import BrowserAuth, OAuthError


async def main() -> None:
    auth = BrowserAuth("Bookshop Agent")
    try:
        async with Client("https://mcp.example.com/mcp", auth=auth) as client:
            await client.list_tools()
    except OAuthError as error:
        print(f"Could not sign in: {error.reason}")
