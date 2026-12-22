from typing import Any

from mcp.client import ClientExtension, ClientMiddleware, MCPMessage, SendNext


class CostTracker(ClientExtension):
    identifier = "com.example/costs"

    def __init__(self) -> None:
        self.total = 0

    async def add_to_total(self, message: MCPMessage, call_next: SendNext) -> dict[str, Any]:
        result = await call_next(message)
        self.total += result.get("_meta", {}).get("com.example/credits", 0)
        return result

    # Overrides ClientExtension.middleware_layers().
    def middleware_layers(self) -> list[ClientMiddleware]:
        return [self.add_to_total]
