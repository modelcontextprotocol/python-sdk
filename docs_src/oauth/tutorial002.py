import os

from mcp import Client
from mcp.client.oauth import BrowserAuth, FileOAuthStore

SERVER_URL = "https://mcp.example.com/mcp"

store = FileOAuthStore("~/.bookshop", encryption_key=os.environ["BOOKSHOP_STORE_KEY"])
auth = BrowserAuth("Bookshop Agent", store=store)


async def main() -> None:
    async with Client(SERVER_URL, auth=auth) as client:
        result = await client.list_tools()
        print([tool.name for tool in result.tools])


async def sign_out() -> None:
    await auth.for_server(SERVER_URL).delete_tokens()
