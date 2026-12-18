import logging

from mcp import Method
from mcp.server import Extension, MethodBinding, ServerRequestContext
from mcp.types import NotificationParams

logger = logging.getLogger(__name__)


class Rating(NotificationParams):
    tool: str
    helpful: bool


RATED = Method("com.example/feedback/rated", Rating)


class Feedback(Extension):
    identifier = "com.example/feedback"

    async def handle_rating(self, ctx: ServerRequestContext, params: Rating) -> None:
        logger.info("Rating for %r: helpful=%s", params.tool, params.helpful)

    # Overrides Extension.methods().
    def methods(self) -> list[MethodBinding]:
        return [RATED.server_binding(self.handle_rating)]
