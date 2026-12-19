from mcp.extensions.files.server import Files, LocalFileStore
from mcp.server import MCPServer

store = LocalFileStore("uploads")
files = Files(store)
mcp = MCPServer("Shop", extensions=[files])
mcp.custom_route("/mcp/files/{key}", methods=["GET", "PUT"])(store.handle)


@mcp.tool()
async def export_orders(year: int) -> str:
    """Export the orders of a year as a CSV file."""
    name = f"orders-{year}.csv"
    content = b"id,total\n1,12.50\n2,8.00\n"
    target = await store.publish(content, name=name, mime_type="text/csv")
    files.add_download(target)
    return f"Exported 2 orders to {name}."
