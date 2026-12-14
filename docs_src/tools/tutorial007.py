from typing import Annotated

from pydantic import Field

from mcp.server import MCPServer

mcp = MCPServer("Bookshop")


@mcp.tool()
def books_published(from_: Annotated[int, Field(alias="from")], to: int) -> str:
    """List the books published between two years."""
    return f"Found 3 books published from {from_} to {to}."
