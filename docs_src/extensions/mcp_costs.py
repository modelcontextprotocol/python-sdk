from typing import Any

from mcp.client import ClientExtension, ClientMiddleware, MCPMessage, SendNext
from mcp.server import Extension, ExtensionMiddleware, MethodHandler, MethodMiddleware, ServerRequestContext
from mcp.types import CallToolRequestParams, CallToolResult, Result

EXTENSION_ID = "com.example/costs"
CREDITS = "com.example/credits"


class AddCost(MethodMiddleware):
    def __init__(self, prices: dict[str, int]) -> None:
        self.prices = prices

    async def on_call_tool(
        self,
        ctx: ServerRequestContext,
        params: CallToolRequestParams,
        call_next: MethodHandler[CallToolRequestParams, Result],
    ) -> Result:
        result = await call_next(ctx, params)
        if isinstance(result, CallToolResult) and not result.is_error:
            result.meta = (result.meta or {}) | {CREDITS: self.prices.get(params.name, 0)}
        return result


class Costs(Extension):
    identifier = EXTENSION_ID

    def __init__(self, prices: dict[str, int]) -> None:
        self.prices = prices

    def middleware_layers(self) -> list[ExtensionMiddleware]:
        return [AddCost(self.prices)]


class CostTracker(ClientExtension):
    identifier = EXTENSION_ID

    def __init__(self) -> None:
        self.total = 0

    def middleware_layers(self) -> list[ClientMiddleware]:
        return [self.add_to_total]

    async def add_to_total(self, message: MCPMessage, call_next: SendNext) -> dict[str, Any]:
        result = await call_next(message)
        self.total += result.get("_meta", {}).get(CREDITS, 0)
        return result
