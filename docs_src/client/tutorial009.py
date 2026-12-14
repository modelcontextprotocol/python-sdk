import anyio

from mcp import Client, ConnectionClosedError


async def search(client: Client, query: str) -> None:
    try:
        result = await client.call_tool("search_books", {"query": query})
        print(result.structured_content)
    except ConnectionClosedError:
        print(f"Lost the connection while searching for {query}.")


async def main() -> None:
    async with Client("http://localhost:8000/mcp", survive_network_errors=True) as client:
        await search(client, "dune")
        await search(client, "emma")


if __name__ == "__main__":
    anyio.run(main)
