from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any

from mcp import MCPError
from mcp.server import Extension, MethodBinding, ServerRequestContext
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.types import INVALID_PARAMS, INVALID_REQUEST

from .protocol import EXTENSION_ID, SAVE, SaveParams, SaveResult


class Editing(Extension):
    identifier = EXTENSION_ID
    requires_capabilities = ["resources"]

    def __init__(self, writers: dict[str, Callable[[str], Awaitable[None]]], *, required_scope: str | None) -> None:
        self.writers = writers
        self.required_scope = required_scope

    def settings(self) -> dict[str, Any]:
        return {"uris": list(self.writers)}

    def methods(self) -> list[MethodBinding]:
        return [SAVE.server_binding(self.save)]

    async def save(self, ctx: ServerRequestContext, params: SaveParams) -> SaveResult:
        token = get_access_token()
        scopes = token.scopes if token else []
        if self.required_scope is not None and self.required_scope not in scopes:
            raise MCPError(INVALID_REQUEST, f"Saving needs the {self.required_scope} scope")
        if params.uri not in self.writers:
            raise MCPError(INVALID_PARAMS, f"{params.uri} is not editable")
        await self.writers[params.uri](params.text)
        return SaveResult(saved_at=datetime.now(UTC))
