import logging

import anyio
from anyio.abc import TaskStatus

from mcp import Client

logger = logging.getLogger(__name__)


async def keep_open(client: Client, close: anyio.Event, *, task_status: TaskStatus[None]) -> None:
    connected = False
    try:
        async with client:
            connected = True
            task_status.started()
            await close.wait()
    except ExceptionGroup:
        if not connected:
            raise
        logger.exception("Lost the connection")


async def main() -> None:
    first = Client("http://localhost:8000/mcp")
    second = Client("http://localhost:8000/mcp")
    close_first = anyio.Event()
    close_second = anyio.Event()

    async with anyio.create_task_group() as tg:
        await tg.start(keep_open, first, close_first)
        await tg.start(keep_open, second, close_second)

        await first.call_tool("forecast", {"city": "London"})
        close_first.set()

        await second.call_tool("forecast", {"city": "Cairo"})
        close_second.set()


if __name__ == "__main__":
    anyio.run(main)
