from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx2

from mcp import Method
from mcp.server import Extension, MethodBinding, ServerRequestContext
from mcp.types import NotificationParams


class Rating(NotificationParams):
    tool: str
    helpful: bool


RATED = Method("com.example/feedback/rated", Rating)


class Feedback(Extension):
    identifier = "com.example/feedback"

    def __init__(self, analytics_url: str) -> None:
        self.analytics_url = analytics_url

    @asynccontextmanager
    async def extension_lifespan(self) -> AsyncIterator[httpx2.AsyncClient]:
        async with httpx2.AsyncClient() as http:
            yield http

    def methods(self) -> list[MethodBinding]:
        return [RATED.server_binding(self.record)]

    async def record(self, ctx: ServerRequestContext, params: Rating) -> None:
        http = ctx.extension_state(self)
        response = await http.post(self.analytics_url, json={"tool": params.tool, "helpful": params.helpful})
        response.raise_for_status()
