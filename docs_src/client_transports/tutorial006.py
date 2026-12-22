import httpx2

from mcp import Client
from mcp.client.streamable_http import streamable_http_client


def client_for(token: str, pool: httpx2.AsyncHTTPTransport) -> Client:
    http_client = httpx2.AsyncClient(
        transport=pool,
        headers={"Authorization": f"Bearer {token}"},
        timeout=httpx2.Timeout(30.0, read=300.0),
    )
    return Client(streamable_http_client("http://localhost:8000/mcp", http_client=http_client))


async def main() -> None:
    async with httpx2.AsyncHTTPTransport(limits=httpx2.Limits(max_connections=None)) as pool:
        async with client_for("alice-token", pool) as alice:
            await alice.call_tool("search_books", {"query": "dune"})

        async with client_for("bob-token", pool) as bob:
            await bob.call_tool("search_books", {"query": "emma"})
