from mcp_editing import Editing

from mcp.server import MCPServer

documents = {"shop://hours": "Open 9 to 5."}

mcp = MCPServer("Bookshop", extensions=[Editing(documents)])


@mcp.resource("shop://hours")
def hours() -> str:
    """The shop's opening hours."""
    return documents["shop://hours"]
