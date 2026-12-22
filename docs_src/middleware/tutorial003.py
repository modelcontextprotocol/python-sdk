from typing import Any

from mcp.server import MCPMessage, MCPServer, OutgoingMiddleware, SendNext
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ResourceError

# Who may read each resource. Replace this table with your database.
READERS = {"reports://sales": {"alice", "bob"}}


def can_read(uri: str) -> bool:
    token = get_access_token()
    return token is not None and token.subject in READERS.get(uri, ())


async def check_access(message: MCPMessage, call_next: SendNext) -> dict[str, Any] | None:
    if message.method == "notifications/resources/updated" and not can_read(message.params["uri"]):
        return None
    return await call_next(message)


mcp = MCPServer("Bookshop", middleware=[OutgoingMiddleware(check_access)])
sales: list[str] = []


@mcp.resource("reports://sales")
def sales_report() -> str:
    if not can_read("reports://sales"):
        raise ResourceError("You don't have access to this report.")
    return "\n".join(sales)


@mcp.tool()
async def record_sale(title: str, ctx: Context) -> str:
    """Record the sale of a book."""
    sales.append(title)
    await ctx.notify_resource_updated("reports://sales")
    return f"Sold {title}."
