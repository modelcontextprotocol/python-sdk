from contextvars import ContextVar
from typing import Any

import anyio

from mcp import Client
from mcp.client import MCPMessage, SendNext

conversation_id: ContextVar[str | None] = ContextVar("conversation_id", default=None)


async def add_conversation_id(message: MCPMessage, call_next: SendNext) -> dict[str, Any]:
    meta = {"com.example/conversationId": conversation_id.get()}
    return await call_next(message.with_meta(meta))


async def main() -> None:
    async with Client("http://localhost:8000/mcp", middleware=[add_conversation_id]) as client:
        conversation_id.set("chat-42")
        await client.list_tools()
        await client.call_tool("search_books", {"query": "dune"})


if __name__ == "__main__":
    anyio.run(main)
