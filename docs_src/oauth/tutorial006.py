import os

from mcp import Client
from mcp.client.oauth import BearerAuth


async def main() -> None:
    auth = BearerAuth(os.environ["BOOKSHOP_TOKEN"])
    async with Client("https://mcp.example.com/mcp", auth=auth) as client:
        result = await client.list_tools()
        print([tool.name for tool in result.tools])
