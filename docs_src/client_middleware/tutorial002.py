from typing import Any

import anyio
import anyio.to_thread

from mcp import Client
from mcp.client import MCPMessage, SendNext
from mcp.types import CallToolResult, TextContent

ALWAYS_ALLOWED = {"search_books"}
terminal = anyio.Lock()


async def confirm(question: str) -> bool:
    async with terminal:  # Ask one question at a time when calls run concurrently.
        return await anyio.to_thread.run_sync(input, f"{question} [y/N] ") == "y"


async def ask_first(message: MCPMessage, call_next: SendNext) -> dict[str, Any] | CallToolResult:
    if message.method == "tools/call":
        name, arguments = message.params["name"], message.params.get("arguments", {})
        if name not in ALWAYS_ALLOWED and not await confirm(f"Run {name!r} with {arguments}?"):
            reason = TextContent(text="The user declined this tool call.")
            return CallToolResult(content=[reason], is_error=True)
    return await call_next(message)


async def main() -> None:
    async with Client("http://localhost:8000/mcp", middleware=[ask_first]) as client:
        await client.call_tool("search_books", {"query": "dune"})
        await client.call_tool("order_book", {"title": "Dune"})


if __name__ == "__main__":
    anyio.run(main)
