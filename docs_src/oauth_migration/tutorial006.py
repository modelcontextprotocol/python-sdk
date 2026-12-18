import os

from mcp import Client
from mcp.client.oauth import ClientCredentialsAuth

SERVER_URL = "https://mcp.example.com/mcp"


async def report_stock() -> None:
    auth = ClientCredentialsAuth(
        SERVER_URL,
        issuer="https://auth.example.com",
        client_id="stock-report",
        client_secret=os.environ["BOOKSHOP_CLIENT_SECRET"],
        scopes=["books:read"],
    )
    async with Client(SERVER_URL, auth=auth) as client:
        result = await client.call_tool("search_books", {"query": "stock:0"})
    print(f"Out of stock: {result.structured_content}")
