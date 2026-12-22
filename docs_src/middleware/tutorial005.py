from mcp.server import MCPServer, MethodHandler, MethodMiddleware, ServerRequestContext
from mcp.types import CallToolRequestParams, CallToolResult, Result, TextContent

MAX_CHARACTERS = 50_000


class LimitResultSize(MethodMiddleware):
    async def on_call_tool(
        self,
        ctx: ServerRequestContext,
        params: CallToolRequestParams,
        call_next: MethodHandler[CallToolRequestParams, Result],
    ) -> Result:
        result = await call_next(ctx, params)
        if isinstance(result, CallToolResult):
            size = sum(len(block.text) for block in result.content if block.type == "text")
            if size > MAX_CHARACTERS:
                reason = "The tool ran, but its result is too long. Ask for less data."
                return CallToolResult(content=[TextContent(text=reason)], is_error=True)
        return result


mcp = MCPServer("Bookshop", middleware=[LimitResultSize()])

CATALOG = [f"Book {n}" for n in range(10_000)]


@mcp.tool()
def search_books(query: str) -> str:
    """Search the catalog by title."""
    return "\n".join(title for title in CATALOG if query in title)
