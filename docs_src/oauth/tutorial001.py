import anyio

from mcp import Client
from mcp.client.oauth import BrowserAuth


async def main() -> None:
    auth = BrowserAuth("Bookshop Agent")
    async with Client("https://mcp.example.com/mcp", auth=auth) as client:
        result = await client.list_tools()
        print([tool.name for tool in result.tools])


if __name__ == "__main__":
    anyio.run(main)
