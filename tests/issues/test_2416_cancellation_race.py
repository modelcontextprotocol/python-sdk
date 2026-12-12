"""A request is answered once, whichever of its result and its cancellation comes first."""

import anyio
import pytest
from inline_snapshot import snapshot

from mcp import ClientSession, McpError, ServerSession, types
from mcp.server.fastmcp import Context, FastMCP
from mcp.shared.memory import create_connected_server_and_client_session
from mcp.shared.session import RequestResponder
from mcp.types import ErrorData

pytestmark = pytest.mark.anyio

IncomingMessage = RequestResponder[types.ServerRequest, types.ClientResult] | types.ServerNotification | Exception


class Inbox:
    """Records what the client didn't ask for. A second response to a request shows up as an exception."""

    def __init__(self) -> None:
        self.messages: list[IncomingMessage] = []

    async def __call__(self, message: IncomingMessage) -> None:
        self.messages.append(message)


async def cancel(client: ClientSession, request_id: types.RequestId) -> None:
    """Send a cancellation and wait for the server to act on it."""
    params = types.CancelledNotificationParams(requestId=request_id)
    await client.send_notification(types.ClientNotification(types.CancelledNotification(params=params)))
    await anyio.wait_all_tasks_blocked()


@pytest.mark.parametrize("cancellations", [1, 2])
async def test_tool_that_finishes_after_cancellation_has_its_result_dropped(cancellations: int) -> None:
    """The spec requires this race to be handled gracefully, so the server keeps serving.

    The call's only answer is one "Request cancelled" error, which is SDK-defined.
    """
    server = FastMCP()
    request_ids: list[types.RequestId] = []
    started = anyio.Event()
    release = anyio.Event()
    finished = anyio.Event()

    @server.tool()
    async def work(ctx: Context[ServerSession, None]) -> str:
        request_ids.append(ctx.request_context.request_id)
        started.set()
        # Shielded, like the wait inside `anyio.to_thread.run_sync`.
        with anyio.fail_after(5, shield=True):
            await release.wait()
        finished.set()
        return "done"

    async def cancel_then_release(client: ClientSession) -> None:
        await started.wait()
        for _ in range(cancellations):
            await cancel(client, request_ids[0])
        release.set()
        await finished.wait()

    inbox = Inbox()
    with anyio.fail_after(5):
        async with create_connected_server_and_client_session(server, message_handler=inbox) as client:
            async with anyio.create_task_group() as tg:
                tg.start_soon(cancel_then_release, client)
                with pytest.raises(McpError) as exc_info:
                    await client.call_tool("work")
                assert exc_info.value.error == snapshot(ErrorData(code=0, message="Request cancelled"))

            assert await client.send_ping() == types.EmptyResult()
            assert inbox.messages == []


async def test_cancellation_is_ignored_while_the_result_is_waiting_to_be_written() -> None:
    """The spec says to ignore a cancellation for a completed request.

    The result is the call's only answer, and the server keeps serving.
    """
    server = FastMCP()
    request_ids: list[types.RequestId] = []
    finished = anyio.Event()
    resume_reading = anyio.Event()

    @server.tool()
    async def work(ctx: Context[ServerSession, None]) -> str:
        request_ids.append(ctx.request_context.request_id)
        # The first log stalls the client and the second fills the one-message buffer, so the result has to wait.
        await ctx.info("first")
        await ctx.info("second")
        finished.set()
        return "done"

    async def stall(params: types.LoggingMessageNotificationParams) -> None:
        await resume_reading.wait()

    async def cancel_then_resume(client: ClientSession) -> None:
        await finished.wait()
        await anyio.wait_all_tasks_blocked()
        await cancel(client, request_ids[0])
        resume_reading.set()

    inbox = Inbox()
    with anyio.fail_after(5):
        async with create_connected_server_and_client_session(
            server, logging_callback=stall, message_handler=inbox
        ) as client:
            async with anyio.create_task_group() as tg:
                tg.start_soon(cancel_then_resume, client)
                result = await client.call_tool("work")
                assert result.content == [types.TextContent(type="text", text="done")]

            assert await client.send_ping() == types.EmptyResult()
            assert [message for message in inbox.messages if isinstance(message, Exception)] == []
