import anyio

from mcp import Client, MCPError, RequestTimeoutError


async def search(client: Client, query: str) -> None:
    try:
        result = await client.call_tool("search_books", {"query": query})
        print(result.structured_content)
    except RequestTimeoutError:
        print("The Bookshop took too long to answer.")
    except MCPError as error:
        print(f"The search failed: {error.message}")


async def main() -> None:
    async with Client("http://localhost:8000/mcp", read_timeout_seconds=10) as client:
        await search(client, "dune")


if __name__ == "__main__":
    anyio.run(main)
