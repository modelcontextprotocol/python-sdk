from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx2
from mcp_feedback import RATED, Rating

from mcp.server import Extension, MethodBinding, ServerRequestContext


class FeedbackAnalytics(Extension):
    identifier = "com.example/feedback"

    def __init__(self, analytics_url: str) -> None:
        self.analytics_url = analytics_url

    # Overrides Extension.extension_lifespan().
    @asynccontextmanager
    async def extension_lifespan(self) -> AsyncIterator[httpx2.AsyncClient]:
        async with httpx2.AsyncClient() as http:
            yield http

    async def handle_rating(self, ctx: ServerRequestContext, params: Rating) -> None:
        http = ctx.extension_state(self)
        response = await http.post(self.analytics_url, json={"tool": params.tool, "helpful": params.helpful})
        response.raise_for_status()

    # Overrides Extension.methods().
    def methods(self) -> list[MethodBinding]:
        return [RATED.server_binding(self.handle_rating)]
