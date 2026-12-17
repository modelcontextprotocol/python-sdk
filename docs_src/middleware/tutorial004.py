from mcp.server import MCPServer, MethodHandler, MethodMiddleware, ServerRequestContext
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.types import (
    CallToolRequestParams,
    CallToolResult,
    ListToolsResult,
    PaginatedRequestParams,
    Result,
    TextContent,
)


def can_use(tool_name: str) -> bool:
    token = get_access_token()
    return tool_name != "restock" or (token is not None and "staff" in token.scopes)


class StaffOnly(MethodMiddleware):
    async def on_list_tools(
        self,
        ctx: ServerRequestContext,
        params: PaginatedRequestParams,
        call_next: MethodHandler[PaginatedRequestParams, ListToolsResult],
    ) -> ListToolsResult:
        result = await call_next(ctx, params)
        result.tools = [tool for tool in result.tools if can_use(tool.name)]
        result.cache_scope = "private"
        return result

    async def on_call_tool(
        self,
        ctx: ServerRequestContext,
        params: CallToolRequestParams,
        call_next: MethodHandler[CallToolRequestParams, Result],
    ) -> Result:
        if not can_use(params.name):
            reason = TextContent(text="Staff only.")
            return CallToolResult(content=[reason], is_error=True)
        return await call_next(ctx, params)


mcp = MCPServer("Bookshop", middleware=[StaffOnly()])


@mcp.tool()
def search_books(query: str) -> str:
    """Search the catalog by title or author."""
    return f"Found 3 books matching {query!r}."


@mcp.tool()
def restock(title: str) -> str:
    """Order more copies of a book."""
    return f"Restocked {title}."
