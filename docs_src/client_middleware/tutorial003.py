from typing import Any

import anyio

from mcp import Client, ConnectionClosedError
from mcp.client import MCPMessage, SendNext

READ_ONLY_TOOLS = {"search_books"}
RETRY_DELAYS = [0.5, 1, 2]


def is_read_only(message: MCPMessage) -> bool:
    if message.method == "tools/call":
        return message.params["name"] in READ_ONLY_TOOLS
    return message.method in {"server/discover", "tools/list", "resources/list", "resources/read"}


async def retry(message: MCPMessage, call_next: SendNext) -> dict[str, Any]:
    if is_read_only(message):
        for seconds in RETRY_DELAYS:
            try:
                return await call_next(message)
            except ConnectionClosedError:
                await anyio.sleep(seconds)
    return await call_next(message)


async def main() -> None:
    url = "http://localhost:8000/mcp"
    async with Client(url, middleware=[retry], keep_open_on_network_error=True) as client:
        result = await client.call_tool("search_books", {"query": "dune"})
        print(result.structured_content)


if __name__ == "__main__":
    anyio.run(main)
