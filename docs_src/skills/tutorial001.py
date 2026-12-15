from pathlib import Path

from mcp.extensions.skills.server import Skills
from mcp.server import MCPServer

mcp = MCPServer("Bookshop", extensions=[Skills(Path(__file__).parent / "skills")])


@mcp.tool()
def get_order(order_id: str) -> str:
    """Look up an order."""
    return f"Order {order_id}: Dune, $12.00, delivered 9 days ago."


@mcp.tool()
def request_refund(order_id: str, reason: str) -> str:
    """Ask the shop to refund an order."""
    return f"Refund requested for order {order_id}: {reason}"
