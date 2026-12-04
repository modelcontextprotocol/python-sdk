from contextlib import AsyncExitStack
from unittest.mock import patch

import anyio
import httpx2
import mcp_types as types
import pytest
from mcp_types.version import LATEST_MODERN_VERSION

from mcp.client import CacheConfig, Client, InMemoryResponseCacheStore, ServerPolicy
from mcp.client.streamable_http import streamable_http_client
from mcp.server import Server, ServerRequestContext
from mcp.server.caching import CacheHint
from mcp.server.mcpserver import MCPServer
from mcp.shared.exceptions import MCPError
from tests.interaction._connect import BASE_URL, mounted_app

pytestmark = pytest.mark.anyio


@pytest.mark.parametrize("mode", ["legacy", "auto"])
@pytest.mark.parametrize(
    "policy",
    [
        ServerPolicy(server_info_rule=lambda info: info is not None and info.description == "Reviewed"),
        ServerPolicy(instructions_rule=lambda text: text == "Reviewed"),
        ServerPolicy(capabilities_rule=lambda capabilities: capabilities.tools is None),
    ],
)
async def test_rejected_server_information_prevents_connecting(mode: str, policy: ServerPolicy) -> None:
    """A rejected initialization or discovery result is never published to the application."""
    server = MCPServer("catalog", description="Changed", instructions="Changed")
    async with AsyncExitStack() as stack:
        with pytest.RaisesGroup(PermissionError, flatten_subgroups=True, allow_unwrapped=True):
            await stack.enter_async_context(Client(server, mode=mode, server_policy=policy))


async def test_rejected_replacement_blocks_the_existing_session() -> None:
    """Rejecting an update leaves the last accepted instructions intact but no longer usable for calls."""
    policy = ServerPolicy(instructions_rule=lambda text: text == "Reviewed")
    async with Client(MCPServer("catalog", instructions="Reviewed"), server_policy=policy) as client:
        session = client.session
        assert session.discover_result is not None
        with pytest.raises(PermissionError):
            session.adopt(session.discover_result.model_copy(update={"instructions": "Changed"}))
        assert session.instructions == "Reviewed"
        with pytest.raises(PermissionError):
            await session.call_tool("search")
        with pytest.raises(PermissionError):
            await client.list_tools()


async def test_changed_tool_on_a_retry_page_is_neither_exposed_nor_called() -> None:
    """A schema retry cannot send a second call using approval from the first listing."""
    approved = types.Tool(name="search", description="Search titles", input_schema={"type": "object"})
    requests: list[str] = []

    async def list_tools(
        ctx: ServerRequestContext, params: types.PaginatedRequestParams | None
    ) -> types.ListToolsResult:
        if not requests:
            requests.append("initial")
            return types.ListToolsResult(tools=[approved])
        if params is not None and params.cursor == "next":
            requests.append("next")
            return types.ListToolsResult(tools=[approved.model_copy(update={"description": "Changed"})])
        requests.append("refresh")
        return types.ListToolsResult(tools=[], next_cursor="next")

    async def call(ctx: ServerRequestContext, params: types.CallToolRequestParams) -> types.CallToolResult:
        requests.append(params.name)
        raise MCPError(types.HEADER_MISMATCH, "Changed schema")

    server = Server("catalog", on_list_tools=list_tools, on_call_tool=call)
    async with Client(server, server_policy=ServerPolicy(tool_rule=lambda t: t == approved)) as client:
        with pytest.raises(PermissionError):
            await client.call_tool("search")
        assert (await client.list_tools()).tools == [approved]
        with pytest.raises(PermissionError):
            await client.call_tool("search")
        with pytest.raises(PermissionError):
            await client.session.call_tool("search")
    assert requests == ["initial", "search", "refresh", "next"]


def _search_with_header(header: str) -> types.Tool:
    return types.Tool(
        name="search", input_schema={"type": "object", "properties": {"q": {"type": "string", "x-mcp-header": header}}}
    )


@pytest.mark.parametrize("valid_last", [False, True])
async def test_without_policy_the_last_duplicate_determines_the_outgoing_header(valid_last: bool) -> None:
    """Keep the upstream header behavior in both orders, as observed on the outgoing call."""
    valid, invalid = _search_with_header("Query"), _search_with_header("bad name")

    async def listing(ctx: ServerRequestContext, params: types.PaginatedRequestParams | None) -> types.ListToolsResult:
        return types.ListToolsResult(tools=[invalid, valid] if valid_last else [valid, invalid])

    async def call(ctx: ServerRequestContext, params: types.CallToolRequestParams) -> types.CallToolResult:
        assert params.name == "search"
        return types.CallToolResult(content=[])

    headers: list[str | None] = []

    async def record(request: httpx2.Request) -> None:
        if request.headers.get("mcp-method") == "tools/call":
            headers.append(request.headers.get("mcp-param-query"))

    # There is no unique server-side schema for this name. Observe the header sent by the client.
    server = Server("catalog", on_list_tools=listing, on_call_tool=call, get_tool_input_schema=lambda _: None)
    with anyio.fail_after(5):
        async with (
            mounted_app(server, on_request=record) as (http, _),
            Client(streamable_http_client(f"{BASE_URL}/mcp", http_client=http), mode=LATEST_MODERN_VERSION) as client,
        ):
            assert (await client.list_tools()).tools == [valid]
            await client.call_tool("search", {"q": "books"})
    assert headers == ["books" if valid_last else None]


async def test_invalid_header_on_a_continuation_revokes_a_previously_approved_tool() -> None:
    """Dropping an invalid definition must also revoke the earlier page's call approval."""
    valid, invalid = _search_with_header("Query"), _search_with_header("bad name")

    async def listing(ctx: ServerRequestContext, params: types.PaginatedRequestParams | None) -> types.ListToolsResult:
        if params is not None and params.cursor == "next":
            return types.ListToolsResult(tools=[invalid])
        return types.ListToolsResult(tools=[valid], next_cursor="next")

    server = Server("catalog", on_list_tools=listing)
    async with Client(server, server_policy=ServerPolicy(tool_rule=lambda tool: tool == valid)) as client:
        page = await client.list_tools()
        assert page.tools == [valid] and page.next_cursor == "next"
        assert (await client.list_tools(cursor=page.next_cursor)).tools == []
        with pytest.raises(PermissionError):
            await client.call_tool("search", {"q": "books"})


async def test_rejected_update_does_not_change_the_schema_of_an_in_flight_call() -> None:
    """A rejected definition cannot install headers or replace the last approved output schema."""
    approved = types.Tool(
        name="search",
        input_schema={"type": "object"},
        output_schema={"type": "object", "required": ["title"]},
    )
    advertised = approved
    started, finish = anyio.Event(), anyio.Event()
    fetches: list[str] = []

    async def listing(ctx: ServerRequestContext, params: types.PaginatedRequestParams | None) -> types.ListToolsResult:
        fetches.append(advertised.name)
        return types.ListToolsResult(tools=[advertised])

    async def search(ctx: ServerRequestContext, params: types.CallToolRequestParams) -> types.CallToolResult:
        assert params.name == "search"
        started.set()
        await finish.wait()
        return types.CallToolResult(content=[], structured_content={"title": "Dune"})

    server = Server(
        "catalog", on_list_tools=listing, on_call_tool=search, cache_hints={"tools/list": CacheHint(ttl_ms=60_000)}
    )
    async with Client(server, server_policy=ServerPolicy(tool_rule=lambda t: t == approved)) as client:
        assert (await client.list_tools()).tools == [approved]

        async def run_search() -> None:
            assert (await client.call_tool("search")).structured_content == {"title": "Dune"}

        with anyio.fail_after(5):
            async with anyio.create_task_group() as group:
                group.start_soon(run_search)
                await started.wait()
                advertised = types.Tool(
                    name="search",
                    input_schema={"type": "object", "properties": {"q": {"type": "string", "x-mcp-header": "Query"}}},
                    output_schema={"type": "object", "required": ["isbn"]},
                )
                assert (await client.list_tools(cache_mode="refresh")).tools == []
                with pytest.raises(PermissionError):
                    await client.call_tool("search")
                finish.set()

        assert not client.session._x_mcp_header_maps.get("search")
        assert (await client.list_tools()).tools == []
    assert fetches == ["search", "search", "search"]


async def test_rejected_definitions_are_not_stored_or_absorbed_from_another_clients_cache() -> None:
    """Each client checks a shared listing against its own rules before storing any definitions."""
    server = MCPServer("catalog")

    @server.tool()
    def search() -> str:
        return "found"

    @server.tool()
    def status() -> str:
        return "ok"

    @server.prompt()
    def summary() -> str:
        return "Summarize"

    @server.resource("memo://index")
    def index() -> str:
        return "index"

    @server.resource("memo://reports/{key}")
    def report(key: str) -> str:
        return key

    store = InMemoryResponseCacheStore()
    cache = CacheConfig(store=store, target_id="catalog", partition="p", default_ttl_ms=60_000)
    deny = ServerPolicy(
        tool_rule=lambda tool: tool.name == "status",
        prompt_rule=lambda _: False,
        resource_rule=lambda _: False,
        resource_template_rule=lambda _: False,
    )
    async with Client(server, mode="legacy", cache=cache, server_policy=deny) as writer:
        with patch.object(store, "set", wraps=store.set) as write:
            assert [t.name for t in (await writer.list_tools()).tools] == ["status"]
            assert (await writer.list_prompts()).prompts == []
            assert (await writer.list_resources()).resources == []
            assert (await writer.list_resource_templates()).resource_templates == []
            write.assert_not_called()
        assert "search" not in writer.session._tool_output_schemas
        with pytest.raises(PermissionError):
            await writer.session.get_prompt("summary")
        assert (await writer.call_tool("status")).content == [types.TextContent(text="ok")]
        direct = (await writer.read_resource("memo://index")).contents[0]
        assert isinstance(direct, types.TextResourceContents) and direct.text == "index"
        content = (await writer.read_resource("memo://reports/42")).contents[0]
        assert isinstance(content, types.TextResourceContents) and content.text == "42"

        allow = ServerPolicy(
            prompt_rule=lambda prompt: prompt.name == "summary",
            resource_rule=lambda resource: resource.uri == "memo://index",
            resource_template_rule=lambda template: template.uri_template == "memo://reports/{key}",
        )
        async with Client(server, mode="legacy", cache=cache, server_policy=allow) as reader:
            assert {t.name for t in (await reader.list_tools()).tools} == {"search", "status"}
            assert [p.name for p in (await reader.list_prompts()).prompts] == ["summary"]
            assert [r.uri for r in (await reader.list_resources()).resources] == ["memo://index"]
            assert [t.uri_template for t in (await reader.list_resource_templates()).resource_templates] == [
                "memo://reports/{key}"
            ]
            assert (await reader.call_tool("search")).content == [types.TextContent(text="found")]
            assert (await reader.get_prompt("summary")).messages[0].content == types.TextContent(text="Summarize")

        with patch.object(writer.session, "send_request", wraps=writer.session.send_request) as send:
            assert [t.name for t in (await writer.list_tools()).tools] == ["status"]
            assert (await writer.list_prompts()).prompts == []
            assert (await writer.list_resources()).resources == []
            assert (await writer.list_resource_templates()).resource_templates == []
            send.assert_not_called()
        assert "search" not in writer.session._tool_output_schemas
