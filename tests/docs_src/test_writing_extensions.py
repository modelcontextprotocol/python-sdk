"""`docs/advanced/writing-extensions.md`: the page's examples, proved against the real SDK."""

import json
import logging
from functools import partial

import anyio
import httpx2
import pytest
from inline_snapshot import snapshot
from mcp_types import (
    INVALID_PARAMS,
    MISSING_REQUIRED_CLIENT_CAPABILITY,
    REQUEST_TIMEOUT,
    CallToolRequestParams,
    CallToolResult,
    ClientCapabilities,
    Result,
    TextContent,
    TextResourceContents,
)

from docs_src.extensions import tutorial001, tutorial001_client
from docs_src.extensions.mcp_analytics import FeedbackAnalytics
from docs_src.extensions.mcp_billing import LOW_BALANCE, Balance, BalanceWarnings
from docs_src.extensions.mcp_costs import Costs
from docs_src.extensions.mcp_costs_client import CostTracker
from docs_src.extensions.mcp_editing import SAVE, Editing, SaveParams
from docs_src.extensions.mcp_editing_client import EditingClientExtension
from docs_src.extensions.mcp_feedback import RATED, Feedback, Rating
from docs_src.extensions.mcp_history import LIST_VERSIONS, History, VersionsParams
from docs_src.extensions.mcp_jobs import GET_JOB, JobParams, Jobs, JobStarted, JobStatus
from mcp import Client, MCPError
from mcp.client import ClaimContext
from mcp.server import (
    Extension,
    ExtensionMiddleware,
    MCPServer,
    MethodBinding,
    MethodHandler,
    MethodMiddleware,
    Server,
    ServerRequestContext,
)
from mcp.server.extension import ToolBinding
from mcp.server.mcpserver import Context, require_client_extension
from mcp.server.mcpserver.exceptions import ToolError
from tests._connections import connect

# See test_index.py for why this is a per-module mark and not a conftest hook.
pytestmark = [pytest.mark.anyio, pytest.mark.filterwarnings("error::mcp.MCPDeprecationWarning")]


async def test_the_client_saves_the_resource_and_prints_the_previous_text(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """tutorial001_client, run against tutorial001, prints the line the page shows."""

    def in_process(url: str) -> Client:
        return Client(tutorial001.mcp)

    monkeypatch.setattr(tutorial001_client, "Client", in_process)
    monkeypatch.setitem(tutorial001.documents, "shop://hours", tutorial001.hours())  # Restored after the test.
    await tutorial001_client.main()
    assert capsys.readouterr().out == snapshot("Saved. The previous text was: Open 9 to 5.\n")
    assert tutorial001.hours() == "Open 9 to 8."


async def test_saving_an_unknown_resource_is_refused() -> None:
    """mcp_editing: the client receives the `MCPError` that the handler raises."""
    async with Client(tutorial001.mcp) as client:
        with pytest.raises(MCPError) as exc_info:
            await client.request(SAVE, SaveParams(uri="shop://prices", text="Everything is free."))
    assert exc_info.value.code == INVALID_PARAMS


async def test_the_client_reads_the_settings_from_when_the_server_was_created() -> None:
    """The page's `settings()` snippet gives the capabilities it shows, and the SDK calls it only once."""

    class EditingWithSettings(Editing):
        def settings(self) -> dict[str, list[str]]:
            return {"uris": list(self.documents)}

    documents = {"shop://hours": "Open 9 to 5."}
    mcp = MCPServer("Bookshop", extensions=[EditingWithSettings(documents)])
    documents["shop://address"] = "1 High Street"

    async with Client(mcp) as client:
        assert client.server_capabilities.extensions == snapshot({"com.example/editing": {"uris": ["shop://hours"]}})


async def test_the_editor_that_bind_returns_saves_the_resource() -> None:
    """mcp_editing_client: `client.extension` returns the same `Editor` each time."""
    documents = {"shop://hours": "Open 9 to 5."}
    mcp = MCPServer("Bookshop", extensions=[Editing(documents)])

    async with Client(mcp, extensions=[EditingClientExtension()]) as client:
        editor = client.extension(EditingClientExtension)
        await editor.save("shop://hours", "Open 9 to 8.")
        assert client.extension(EditingClientExtension) is editor
    assert documents == {"shop://hours": "Open 9 to 8."}


async def test_a_server_without_a_required_extension_does_not_start() -> None:
    """The page's dependencies snippet, on a server that has resources but not Skills."""

    class SkillEditing(Extension):
        identifier = "com.example/skill-editing"
        requires_capabilities = ["resources"]
        requires_extensions = ["io.modelcontextprotocol/skills"]

    mcp = MCPServer("Bookshop", extensions=[SkillEditing()])

    with pytest.raises(RuntimeError) as exc_info:
        async with Client(mcp):
            raise NotImplementedError
    assert str(exc_info.value) == snapshot(
        "Extension 'com.example/skill-editing' requires the 'io.modelcontextprotocol/skills' extension"
    )


async def test_a_handler_detects_and_refuses_a_client_that_did_not_declare_the_extension() -> None:
    """The page's two server-side checks, against a client with the extension and one without."""
    supported: list[bool] = []
    mcp = MCPServer("Bookshop")

    @mcp.tool()
    async def draft(ctx: Context) -> None:
        wanted = ClientCapabilities(extensions={"com.example/editing": {}})
        supported.append(ctx.session.check_client_capability(wanted))
        require_client_extension(ctx.request_context, "com.example/editing")

    async with Client(mcp, extensions=[EditingClientExtension()]) as client:
        await client.call_tool("draft")
    async with Client(mcp) as client:
        with pytest.raises(MCPError) as exc_info:
            await client.call_tool("draft")
    assert supported == [True, False]
    assert exc_info.value.code == MISSING_REQUIRED_CLIENT_CAPABILITY


async def test_the_client_totals_the_cost_of_successful_tool_calls() -> None:
    """mcp_costs: two calls give the total the page shows, and a failed call adds nothing."""
    mcp = MCPServer("Bookshop", extensions=[Costs({"translate": 5})])

    @mcp.tool()
    def translate(title: str) -> None:
        if title == "Ulysses":
            raise ToolError("Not in the catalog.")

    costs = CostTracker()
    async with Client(mcp, extensions=[costs]) as client:
        await client.call_tool("translate", {"title": "Dune"})
        await client.call_tool("translate", {"title": "Emma"})
        await client.call_tool("translate", {"title": "Ulysses"})
    assert costs.total == 10


async def test_the_function_in_a_tool_binding_becomes_a_tool() -> None:
    """The page's `tools()` snippet, added to `Costs`."""

    class CostsWithTool(Costs):
        def get_price(self, tool: str) -> int:
            """Look up how many credits a tool costs."""
            return self.prices.get(tool, 0)

        def tools(self) -> list[ToolBinding]:
            return [ToolBinding(self.get_price)]

    async with Client(MCPServer("Bookshop", extensions=[CostsWithTool({"translate": 5})])) as client:
        result = await client.call_tool("get_price", {"tool": "translate"})
    assert result.structured_content == snapshot({"result": 5})


async def test_the_server_logs_a_rating(caplog: pytest.LogCaptureFixture) -> None:
    """mcp_feedback: the page's `client.notify` snippet reaches the handler."""
    caplog.set_level(logging.INFO, logger=Feedback.__module__)

    async with connect(MCPServer("Bookshop", extensions=[Feedback()])) as client:
        await client.notify(RATED, Rating(tool="translate", helpful=False))
        await anyio.wait_all_tasks_blocked()
        assert "Rating for 'translate': helpful=False" in caplog.messages


async def test_the_client_shows_a_warning_that_a_tool_sends(capsys: pytest.CaptureFixture[str]) -> None:
    """mcp_billing: the page's `ctx.session.notify` snippet reaches the client's handler."""
    mcp = MCPServer("Bookshop")

    @mcp.tool()
    async def translate(ctx: Context) -> None:
        await ctx.session.notify(LOW_BALANCE, Balance(credits=3))

    async with connect(mcp, extensions=[BalanceWarnings()]) as client:
        await client.call_tool("translate")
        await anyio.wait_all_tasks_blocked()
        assert capsys.readouterr().out == snapshot("You have 3 credits left.\n")


async def test_a_rating_is_posted_with_the_http_client_that_the_lifespan_opened(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """mcp_analytics: the page's `client.notify` snippet reaches the analytics service."""
    url = "https://analytics.example.com/ratings"
    requests: list[httpx2.Request] = []
    posted = anyio.Event()

    def analytics(request: httpx2.Request) -> httpx2.Response:
        requests.append(request)
        posted.set()
        return httpx2.Response(204)

    monkeypatch.setattr(httpx2, "AsyncClient", partial(httpx2.AsyncClient, transport=httpx2.MockTransport(analytics)))

    async with connect(MCPServer("Bookshop", extensions=[FeedbackAnalytics(url)])) as client:
        await client.notify(RATED, Rating(tool="translate", helpful=False))
        await posted.wait()
        [request] = requests
        assert request.url == url
        assert json.loads(request.content) == snapshot({"tool": "translate", "helpful": False})


async def test_the_client_reads_an_earlier_version_from_the_uri_that_the_method_returns() -> None:
    """mcp_history: the provider serves its own URIs without listing them, and leaves the rest to the server."""
    history = History()
    history.record("shop://hours", "Open 10 to 4.")
    mcp = MCPServer("Bookshop", extensions=[history])
    mcp.resource("shop://hours")(tutorial001.hours)

    async with Client(mcp) as client:
        [uri] = (await client.request(LIST_VERSIONS, VersionsParams(uri="shop://hours"))).uris
        earlier = await client.read_resource(uri)
        current = await client.read_resource("shop://hours")
        listed = await client.list_resources()
    assert earlier.contents == [TextResourceContents(uri=uri, text="Open 10 to 4.")]
    assert current.contents == [TextResourceContents(uri="shop://hours", mime_type="text/plain", text="Open 9 to 5.")]
    assert [resource.uri for resource in listed.resources] == ["shop://hours"]


async def test_call_tool_polls_until_the_job_has_a_result() -> None:
    """mcp_jobs, against the server the page describes. `allow_claimed=True` returns the job without polling."""
    job = JobStarted(job_id="job-1", poll_seconds=0)
    exported = CallToolResult(content=[TextContent(type="text", text="Dune,Emma")])
    statuses = [JobStatus(), JobStatus(result=exported)]

    async def get_job(ctx: ServerRequestContext, params: JobParams) -> JobStatus:
        assert params.job_id == job.job_id
        return statuses.pop(0)

    class StartJob(MethodMiddleware):
        async def on_call_tool(
            self,
            ctx: ServerRequestContext,
            params: CallToolRequestParams,
            call_next: MethodHandler[CallToolRequestParams, Result],
        ) -> Result:
            assert params.name == "export"
            return job

    class JobServer(Extension):
        identifier = Jobs.identifier

        def methods(self) -> list[MethodBinding]:
            return [GET_JOB.server_binding(get_job)]

        def middleware_layers(self) -> list[ExtensionMiddleware]:
            return [StartJob()]

    async with connect(MCPServer("Bookshop", extensions=[JobServer()]), extensions=[Jobs()]) as client:
        assert await client.call_tool("export") == exported
        assert isinstance(await client.session.call_tool("export", allow_claimed=True), JobStarted)


async def test_a_poll_times_out_after_the_read_timeout_of_the_tool_call() -> None:
    """mcp_jobs: `wait` is called directly, because a timeout of zero would also fail the `tools/call`."""

    async def get_job(ctx: ServerRequestContext, params: JobParams) -> JobStatus:
        await anyio.sleep_forever()
        raise NotImplementedError

    server = Server("Bookshop")
    server.add_method(GET_JOB, get_job)

    async with connect(server) as client:
        ctx = ClaimContext(session=client.session, tool_name="export", read_timeout_seconds=0)
        with pytest.raises(MCPError) as exc_info:
            await Jobs().wait(JobStarted(job_id="job-1", poll_seconds=0), ctx)
        assert exc_info.value.code == REQUEST_TIMEOUT
