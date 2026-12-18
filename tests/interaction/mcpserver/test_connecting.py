"""Connecting to an MCPServer without a handshake, and what a tool sees of each request."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated

import pytest
from inline_snapshot import snapshot
from mcp_types import Implementation, TextContent, ToolsCapability
from pydantic import Field

from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from mcp.server.mcpserver import Context, MCPServer
from tests.interaction._connect import BASE_URL, Connect, connect_over_streamable_http, mounted_app
from tests.interaction._requirements import requirement

pytestmark = pytest.mark.anyio


@requirement("lifecycle:discover:server-description")
async def test_a_default_client_learns_about_the_server_when_it_connects() -> None:
    """Discovery gives the client the server's identity, instructions and capabilities. Spec-mandated."""
    mcp = MCPServer("library", version="1.2.3", instructions="Search before you borrow.")

    async with Client(mcp) as client:
        assert client.protocol_version == "2026-07-28"
        assert client.server_info == snapshot(Implementation(name="library", version="1.2.3"))
        assert client.instructions == mcp.instructions
        assert client.server_capabilities.tools == snapshot(ToolsCapability(list_changed=True))


@requirement("lifecycle:stateless:client-identity")
async def test_a_tool_sees_which_client_is_calling(connect: Connect) -> None:
    """Each request carries its own client's identity. Spec-recommended."""
    mcp = MCPServer("greeter")

    @mcp.tool()
    def greet(ctx: Context) -> str:
        assert ctx.session.client_params is not None
        return f"Hello, {ctx.session.client_params.client_info.name}"

    async with (
        connect(mcp, client_info=Implementation(name="editor", version="1")) as editor,
        connect(mcp, client_info=Implementation(name="terminal", version="1")) as terminal,
    ):
        assert (await editor.call_tool("greet")).content == snapshot([TextContent(text="Hello, editor")])
        assert (await terminal.call_tool("greet")).content == snapshot([TextContent(text="Hello, terminal")])


@requirement("hosting:http:dual-era")
@pytest.mark.parametrize("json_response", [False, True])
async def test_one_endpoint_serves_a_2025_client_and_a_2026_client_at_once(json_response: bool) -> None:
    """The same tool answers each client at that client's version. Spec-permitted."""
    mcp = MCPServer("dual-era")

    @mcp.tool()
    def version(ctx: Context) -> str:
        return ctx.request_context.protocol_version

    async with (
        mounted_app(mcp, json_response=json_response) as (http, _),
        Client(streamable_http_client(f"{BASE_URL}/mcp", http_client=http), mode="legacy") as old,
        Client(streamable_http_client(f"{BASE_URL}/mcp", http_client=http), mode="2026-07-28") as new,
    ):
        assert (await new.call_tool("version")).content == snapshot([TextContent(text="2026-07-28")])
        assert (await old.call_tool("version")).content == snapshot([TextContent(text="2025-11-25")])


@requirement("mcpserver:tool:header-parameter")
async def test_a_tool_argument_can_be_mirrored_into_an_http_header() -> None:
    """An argument marked `x-mcp-header` also travels as a header that a gateway can route on. Spec-mandated."""
    mcp = MCPServer("regional")

    @mcp.tool()
    def query(region: Annotated[str, Field(json_schema_extra={"x-mcp-header": "Region"})], ctx: Context) -> str:
        assert ctx.headers is not None
        return ctx.headers["mcp-param-region"]

    region = "eu-west"
    async with connect_over_streamable_http(mcp, spec_version="2026-07-28") as client:
        await client.list_tools()
        result = await client.call_tool("query", {"region": region})

    assert result.content == [TextContent(text=region)]


@requirement("lifecycle:stateless:caller-meta-preserved")
async def test_a_tool_sees_the_meta_its_caller_sent(connect: Connect) -> None:
    """The caller's own keys arrive alongside the protocol's. Spec-mandated."""
    tenant = "acme"
    mcp = MCPServer("tenants")

    @mcp.tool()
    def whose(ctx: Context) -> str:
        assert ctx.request_context.meta is not None
        return str(ctx.request_context.meta.get("com.example/tenant"))

    async with connect(mcp) as client:
        result = await client.call_tool("whose", meta={"com.example/tenant": tenant})

    assert result.content == [TextContent(text=tenant)]


@requirement("lifecycle:stateless:lifespan")
async def test_calls_share_the_servers_lifespan_state(connect: Connect) -> None:
    """The lifespan outlives each request even though there is no session. SDK-defined."""

    @asynccontextmanager
    async def lifespan(server: MCPServer[list[str]]) -> AsyncIterator[list[str]]:
        yield []

    mcp = MCPServer("notes", lifespan=lifespan)

    @mcp.tool()
    def remember(note: str, ctx: Context[list[str]]) -> str:
        notes = ctx.request_context.lifespan_context
        notes.append(note)
        return ", ".join(notes)

    async with connect(mcp) as client:
        await client.call_tool("remember", {"note": "milk"})
        result = await client.call_tool("remember", {"note": "eggs"})

    assert result.content == snapshot([TextContent(text="milk, eggs")])
