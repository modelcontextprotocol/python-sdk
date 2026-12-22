from mcp.server import Extension, ExtensionMiddleware, MethodHandler, MethodMiddleware, ServerRequestContext
from mcp.types import CallToolRequestParams, CallToolResult, Result


class AddCost(MethodMiddleware):
    def __init__(self, prices: dict[str, int]) -> None:
        self.prices = prices

    # Overrides MethodMiddleware.on_call_tool().
    async def on_call_tool(
        self,
        ctx: ServerRequestContext,
        params: CallToolRequestParams,
        call_next: MethodHandler[CallToolRequestParams, Result],
    ) -> Result:
        result = await call_next(ctx, params)
        # Charge only if the tool finished without an error.
        if isinstance(result, CallToolResult) and not result.is_error:
            result.meta = (result.meta or {}) | {"com.example/credits": self.prices.get(params.name, 0)}
        return result


class Costs(Extension):
    identifier = "com.example/costs"

    def __init__(self, prices: dict[str, int]) -> None:
        self.prices = prices

    # Overrides Extension.middleware_layers().
    def middleware_layers(self) -> list[ExtensionMiddleware]:
        return [AddCost(self.prices)]
