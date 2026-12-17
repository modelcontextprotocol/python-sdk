from mcp_editing.server import Editing

from mcp.server import MCPServer

shop = {"hours": "Open 9 to 5."}


async def save_hours(text: str) -> None:
    shop["hours"] = text


editing = Editing({"shop://hours": save_hours}, required_scope=None)
mcp = MCPServer("Bookshop", extensions=[editing])


@mcp.resource("shop://hours")
def hours() -> str:
    """The shop's opening hours."""
    return shop["hours"]
