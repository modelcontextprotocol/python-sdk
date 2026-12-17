import os

import httpx2

from mcp import Client
from mcp.client.auth import TokenStorage
from mcp.client.auth.extensions.client_credentials import ClientCredentialsOAuthProvider
from mcp.client.streamable_http import streamable_http_client

SERVER_URL = "https://mcp.example.com/mcp"


async def report_stock(storage: TokenStorage) -> None:
    auth = ClientCredentialsOAuthProvider(
        server_url=SERVER_URL,
        storage=storage,
        issuer="https://auth.example.com",
        client_id="stock-report",
        client_secret=os.environ["BOOKSHOP_CLIENT_SECRET"],
    )
    async with httpx2.AsyncClient(auth=auth) as http_client:
        transport = streamable_http_client(SERVER_URL, http_client=http_client)
        async with Client(transport) as client:
            result = await client.call_tool("search_books", {"query": "stock:0"})
    print(f"Out of stock: {result.structured_content}")
