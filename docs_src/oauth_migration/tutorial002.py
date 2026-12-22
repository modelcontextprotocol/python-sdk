import os

from mcp import Client
from mcp.client.oauth import BrowserAuth, FileOAuthStore

SERVER_URL = "https://mcp.example.com/mcp"


async def search(query: str) -> None:
    store = FileOAuthStore("~/.bookshop", encryption_key=os.environ["BOOKSHOP_STORE_KEY"])
    auth = BrowserAuth("Bookshop CLI", store=store)
    async with Client(SERVER_URL, auth=auth) as client:
        result = await client.call_tool("search_books", {"query": query})
    print(result.structured_content)
