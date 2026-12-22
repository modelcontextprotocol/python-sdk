"""Multi round-trip requests against the low-level Server, driven through the public Client API."""

import mcp_types as types
import pytest
from inline_snapshot import snapshot
from mcp_types import CallToolResult, ElicitResult, InputRequiredResult, TextContent

from mcp.client import ClientRequestContext
from mcp.server import Server, ServerRequestContext
from tests.interaction._connect import Connect
from tests.interaction._requirements import requirement

pytestmark = pytest.mark.anyio


@requirement("mrtr:tools-call:basic")
async def test_a_tool_can_ask_several_questions_and_get_all_the_answers_on_the_retry(connect: Connect) -> None:
    """Each answer comes back under its question's key, along with the tool's own state. Spec-mandated."""
    answers = {"Deploy?": ElicitResult(action="accept", content={}), "Announce?": ElicitResult(action="decline")}

    def confirm(message: str) -> types.ElicitRequest:
        schema: types.ElicitRequestedSchema = {"type": "object", "properties": {}}
        return types.ElicitRequest(params=types.ElicitRequestFormParams(message=message, requested_schema=schema))

    async def list_tools(
        ctx: ServerRequestContext, params: types.PaginatedRequestParams | None
    ) -> types.ListToolsResult:
        return types.ListToolsResult(tools=[types.Tool(name="deploy", input_schema={"type": "object"})])

    async def call_tool(
        ctx: ServerRequestContext, params: types.CallToolRequestParams
    ) -> CallToolResult | InputRequiredResult:
        assert params.name == "deploy"
        if params.input_responses is None:
            return InputRequiredResult(
                input_requests={"go": confirm("Deploy?"), "tell": confirm("Announce?")}, request_state="build-7"
            )
        assert params.input_responses == {"go": answers["Deploy?"], "tell": answers["Announce?"]}
        return CallToolResult(content=[TextContent(text=f"deployed {params.request_state}")])

    server = Server("deployer", on_list_tools=list_tools, on_call_tool=call_tool)

    async def elicit(context: ClientRequestContext, params: types.ElicitRequestParams) -> ElicitResult:
        return answers[params.message]

    async with connect(server, elicitation_callback=elicit) as client:
        result = await client.call_tool("deploy")

    assert result.content == snapshot([TextContent(text="deployed build-7")])
