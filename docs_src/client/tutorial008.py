import anyio

from mcp import Client, MCPError
from mcp.types import REQUEST_TIMEOUT


async def search(client: Client) -> None:
    try:
        result = await client.call_tool("search_books", {"query": "dune"}, read_timeout_seconds=120)
        print(result.structured_content)
    except MCPError as error:
        if error.code != REQUEST_TIMEOUT:
            raise
        print("The search took too long.")


async def main() -> None:
    async with Client("http://localhost:8000/mcp", read_timeout_seconds=30) as client:
        await search(client)


if __name__ == "__main__":
    anyio.run(main)
