from mcp.server import MCPServer

mcp = MCPServer(
    "Bookshop",
    instructions="Call check_stock before reserve_book. If a book is out of stock, offer order_book instead.",
)


@mcp.tool()
def check_stock(title: str) -> int:
    """Count the copies of a book on the shelves."""
    return 3 if title == "Dune" else 0


@mcp.tool()
def reserve_book(title: str) -> str:
    """Hold a copy at the counter."""
    return f"Reserved {title!r}."


@mcp.tool()
def order_book(title: str) -> str:
    """Order a copy from the publisher."""
    return f"Ordered {title!r}."
