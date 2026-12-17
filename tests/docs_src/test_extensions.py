"""`docs/advanced/extensions.md`: the page's examples, proved against the real SDK."""

import json
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC
from functools import partial

import anyio
import httpx2
import pytest
from inline_snapshot import snapshot
from mcp_types import (
    INVALID_PARAMS,
    INVALID_REQUEST,
    MISSING_REQUIRED_CLIENT_CAPABILITY,
    REQUEST_TIMEOUT,
    CallToolRequestParams,
    CallToolResult,
    ClientCapabilities,
    ListResourcesResult,
    PaginatedRequestParams,
    Result,
    TextContent,
    TextResourceContents,
)

from docs_src.extensions import tutorial001, tutorial001_client
from docs_src.extensions.mcp_costs import Costs, CostTracker
from docs_src.extensions.mcp_editing import client as editing_client
from docs_src.extensions.mcp_editing.protocol import EXTENSION_ID, SAVE, SaveParams
from docs_src.extensions.mcp_editing.server import Editing
from docs_src.extensions.mcp_feedback import RATED, Feedback, Rating
from docs_src.extensions.mcp_history import LIST_VERSIONS, History, VersionsParams
from docs_src.extensions.mcp_jobs import GET_JOB, JobParams, Jobs, JobStarted, JobStatus
from mcp import Client, MCPError
from mcp.client import ClaimContext, advertise
from mcp.server import (
    Extension,
    ExtensionMiddleware,
    MCPServer,
    MethodBinding,
    MethodHandler,
    MethodMiddleware,
    Server,
    ServerRequestContext,
    apply_extensions,
)
from mcp.server.auth.middleware.auth_context import auth_context_var
from mcp.server.auth.middleware.bearer_auth import AuthenticatedUser
from mcp.server.auth.provider import AccessToken
from mcp.server.mcpserver import Context, require_client_extension
from mcp.server.mcpserver.exceptions import ToolError
from tests._connections import connect

# See test_index.py for why this is a per-module mark and not a conftest hook.
pytestmark = [pytest.mark.anyio, pytest.mark.filterwarnings("error::mcp.MCPDeprecationWarning")]


@pytest.fixture(autouse=True)
def restore_shop(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(tutorial001, "shop", dict(tutorial001.shop))


@contextmanager
def signed_in(*scopes: str) -> Iterator[None]:
    reset = auth_context_var.set(AuthenticatedUser(AccessToken(token="token", client_id="host", scopes=list(scopes))))
    try:
        yield
    finally:
        auth_context_var.reset(reset)


async def test_the_client_saves_the_resource_and_prints_the_new_text(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """tutorial001_client, run against tutorial001, prints the line the page shows."""

    def in_process(url: str, extensions: list[editing_client.Editing]) -> Client:
        return Client(tutorial001.mcp, extensions=extensions)

    monkeypatch.setattr(tutorial001_client, "Client", in_process)
    await tutorial001_client.main()
    assert capsys.readouterr().out == snapshot(
        "uri='shop://hours' mime_type='text/plain' meta=None text='Open 9 to 8.'\n"
    )


async def test_a_client_with_no_extension_calls_the_custom_method() -> None:
    """The page's `client.request` snippet needs only the `Method`, and returns a validated result."""
    async with Client(tutorial001.mcp) as client:
        result = await client.request(SAVE, SaveParams(uri="shop://hours", text="Open 9 to 8."))
    assert result.saved_at.tzinfo == UTC
    assert tutorial001.hours() == "Open 9 to 8."


async def test_only_the_resources_in_the_settings_can_be_saved() -> None:
    """mcp_editing: the client learns the URIs from `settings()`, and the server refuses any other."""
    async with Client(tutorial001.mcp, extensions=[editing_client.Editing()]) as client:
        assert client.server_capabilities.extensions == snapshot({"com.example/editing": {"uris": ["shop://hours"]}})
        editor = client.extension(editing_client.Editing)
        assert not editor.is_editable("shop://prices")
        with pytest.raises(MCPError) as exc_info:
            await editor.save("shop://prices", "Everything is free.")
    assert exc_info.value.code == INVALID_PARAMS


async def test_a_caller_without_the_required_scope_cannot_save() -> None:
    """mcp_editing: the handler refuses a caller with no token, and one whose token has other scopes."""
    editing = Editing({"shop://hours": tutorial001.save_hours}, required_scope="shop:write")
    params = SaveParams(uri="shop://hours", text="Closed.")

    async with Client(MCPServer("Bookshop", extensions=[editing])) as client:
        with pytest.raises(MCPError) as anonymous:
            await client.request(SAVE, params)
        with signed_in("shop:read"), pytest.raises(MCPError) as reader:
            await client.request(SAVE, params)
    assert anonymous.value.code == reader.value.code == INVALID_REQUEST
    assert tutorial001.hours() == "Open 9 to 5."


async def test_nothing_can_be_saved_on_a_server_without_the_extension() -> None:
    """mcp_editing: `is_editable` is false, not an error, when the server declares no extensions."""
    async with Client(MCPServer("Bookshop"), extensions=[editing_client.Editing()]) as client:
        assert not client.extension(editing_client.Editing).is_editable("shop://hours")


async def test_a_low_level_server_handles_the_method_of_an_applied_extension() -> None:
    """The page's `apply_extensions` snippet: `Editing` works unchanged on a `Server`."""

    async def list_resources(ctx: ServerRequestContext, params: PaginatedRequestParams | None) -> ListResourcesResult:
        raise NotImplementedError

    server = Server("Bookshop", on_list_resources=list_resources)
    apply_extensions(server, [Editing({"shop://hours": tutorial001.save_hours}, required_scope="shop:write")])

    async with Client(server) as client:
        with signed_in("shop:write"):
            await client.request(SAVE, SaveParams(uri="shop://hours", text="Closed."))
    assert tutorial001.hours() == "Closed."


async def test_a_server_without_resources_does_not_start() -> None:
    """mcp_editing: `requires_capabilities` fails at startup with the message the page shows."""
    server = Server("Bookshop")
    apply_extensions(server, [Editing({}, required_scope=None)])

    with pytest.raises(RuntimeError) as exc_info:
        async with Client(server):
            raise NotImplementedError
    assert str(exc_info.value) == snapshot("Extension 'com.example/editing' requires the 'resources' capability")


async def test_a_handler_detects_and_refuses_a_client_that_did_not_declare_the_extension() -> None:
    """The page's two server-side checks, against a client with `advertise()` and one without."""
    supported: list[bool] = []
    mcp = MCPServer("Bookshop")

    @mcp.tool()
    async def draft(ctx: Context) -> None:
        supported.append(ctx.session.check_client_capability(ClientCapabilities(extensions={EXTENSION_ID: {}})))
        require_client_extension(ctx.request_context, EXTENSION_ID)

    async with Client(mcp, extensions=[advertise(EXTENSION_ID)]) as client:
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


async def test_a_rating_is_posted_with_the_http_client_that_the_lifespan_opened(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """mcp_feedback: the page's `client.notify` snippet reaches the analytics service."""
    url = "https://analytics.example.com/ratings"
    requests: list[httpx2.Request] = []
    posted = anyio.Event()

    def analytics(request: httpx2.Request) -> httpx2.Response:
        requests.append(request)
        posted.set()
        return httpx2.Response(204)

    monkeypatch.setattr(httpx2, "AsyncClient", partial(httpx2.AsyncClient, transport=httpx2.MockTransport(analytics)))

    async with connect(MCPServer("Bookshop", extensions=[Feedback(url)])) as client:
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
