import functools
import inspect
from collections.abc import Callable
from typing import Annotated

import mcp_types as types
import pytest
from inline_snapshot import snapshot
from pydantic import Field, validate_call

from mcp import Client
from mcp.server.mcpserver import Context, MCPServer, Resolve
from mcp.server.mcpserver.exceptions import InvalidSignature
from mcp.server.mcpserver.tools.base import Tool
from mcp.shared.exceptions import MCPError


def test_context_detected_in_union_annotation():
    def my_tool(x: int, ctx: Context | None) -> str:
        raise NotImplementedError

    tool = Tool.from_function(my_tool)
    assert tool.context_kwarg == "ctx"


@pytest.mark.anyio
async def test_mcperror_raised_from_a_tool_surfaces_as_a_top_level_jsonrpc_error_with_code_and_data_intact():
    """SDK-defined: ``MCPError`` carries JSON-RPC ``ErrorData(code, message, data)``
    and means "respond with a protocol error". The tool wrapper re-raises it so
    the kernel writes a top-level JSON-RPC error - ``code`` and ``data`` survive
    the round-trip rather than being flattened into ``CallToolResult(isError=True)``."""
    mcp = MCPServer(name="srv")

    @mcp.tool()
    async def needs_sampling() -> str:
        raise MCPError(
            types.MISSING_REQUIRED_CLIENT_CAPABILITY,
            "sampling capability required",
            data={"requiredCapabilities": ["sampling"]},
        )

    async with Client(mcp) as client:
        with pytest.raises(MCPError) as exc_info:
            await client.call_tool("needs_sampling", {})

    assert exc_info.value.error.code == types.MISSING_REQUIRED_CLIENT_CAPABILITY
    assert exc_info.value.error.data == {"requiredCapabilities": ["sampling"]}


@pytest.mark.anyio
async def test_non_mcperror_exception_raised_from_a_tool_is_wrapped_as_an_is_error_result():
    """SDK-defined: ordinary exceptions from a tool body are execution failures
    the LLM should see, so they become ``CallToolResult(isError=True)`` rather
    than a protocol-level JSON-RPC error. Pins the other arm of the same branch."""
    mcp = MCPServer(name="srv")

    @mcp.tool()
    async def boom() -> str:
        raise RuntimeError("execution failure")

    async with Client(mcp) as client:
        result = await client.call_tool("boom", {})

    assert isinstance(result, types.CallToolResult)
    assert result.is_error is True


def echo_sender(from_: Annotated[str, Field(alias="from")]) -> str:
    return from_


async def echo_sender_async(*, from_: str = Field(alias="from")) -> str:
    return from_


class EchoSender:
    __name__ = "echo_sender"

    def __call__(self, from_: Annotated[str, Field(alias="from")]) -> str:
        return from_


@pytest.mark.anyio
@pytest.mark.parametrize(
    "fn",
    [
        pytest.param(echo_sender, id="function"),
        pytest.param(echo_sender_async, id="async-keyword-only"),
        pytest.param(EchoSender(), id="callable-object"),
        pytest.param(EchoSender().__call__, id="bound-method"),
        pytest.param(functools.update_wrapper(functools.partial(echo_sender), echo_sender), id="partial"),
        pytest.param(validate_call(echo_sender), id="validate-call"),
    ],
)
async def test_argument_sent_under_its_alias_reaches_the_parameter(fn: Callable[..., object]):
    """SDK-defined: the schema publishes a parameter's alias, so a call that uses the alias runs the tool."""
    mcp = MCPServer(name="srv")
    mcp.add_tool(fn, name="echo")
    sender = "alice"

    async with Client(mcp) as client:
        result = await client.call_tool("echo", {"from": sender})

    assert result.content == [types.TextContent(text=sender)]


@pytest.mark.anyio
async def test_each_argument_reaches_its_own_parameter_when_aliases_overlap_other_names():
    """SDK-defined: an alias may be another parameter's name, rename a name pydantic reserves, or be left unsent."""
    mcp = MCPServer(name="srv")

    @mcp.tool()
    def route(
        origin: Annotated[str, Field(alias="source")],
        source: Annotated[str, Field(alias="via")],
        target: str,
        schema: str = Field(alias="schemaName"),
        max_hops: Annotated[int, Field(alias="maxHops")] = 3,
    ) -> str:
        return f"{origin=} {source=} {target=} {schema=} {max_hops=}"

    async with Client(mcp) as client:
        result = await client.call_tool("route", {"source": "a", "via": "b", "target": "c", "schemaName": "d"})

    assert result.content == snapshot(
        [types.TextContent(text="origin='a' source='b' target='c' schema='d' max_hops=3")]
    )


@pytest.mark.anyio
async def test_resolver_takes_an_aliased_argument_by_its_alias():
    """SDK-defined: resolvers match arguments by their published name, while the tool gets its own parameter name."""
    mcp = MCPServer(name="srv")

    def shout(sender: str) -> str:
        return sender.upper()

    @mcp.tool()
    def greet(name: Annotated[str, Field(alias="sender")], loud: Annotated[str, Resolve(shout)]) -> str:
        return f"{name} {loud}"

    async with Client(mcp) as client:
        result = await client.call_tool("greet", {"sender": "alice"})

    assert result.content == snapshot([types.TextContent(text="alice ALICE")])


@pytest.mark.anyio
async def test_generated_tool_that_takes_kwargs_receives_the_alias():
    """SDK-defined: a `**kwargs` function described by `__signature__` gets arguments under their published names."""

    def forward(**kwargs: str) -> str:
        return repr(kwargs)

    setattr(forward, "__signature__", inspect.signature(echo_sender))
    mcp = MCPServer(name="srv")
    mcp.add_tool(forward)
    arguments = {"from": "alice"}

    async with Client(mcp) as client:
        result = await client.call_tool("forward", arguments)

    assert result.content == [types.TextContent(text=repr(arguments))]


@pytest.mark.anyio
async def test_validation_alias_reaches_the_parameter_through_a_forwarding_decorator():
    """SDK-defined: `validation_alias` is the documented way to rename an argument of a decorated tool."""

    def echo(from_: Annotated[str, Field(validation_alias="from")]) -> str:
        return from_

    @functools.wraps(echo)
    def wrapper(**kwargs: str) -> str:
        return echo(**kwargs)

    mcp = MCPServer(name="srv")
    mcp.add_tool(wrapper)
    sender = "alice"

    async with Client(mcp) as client:
        (tool,) = (await client.list_tools()).tools
        result = await client.call_tool("echo", {"from": sender})

    assert tool.input_schema["properties"] == snapshot({"from": {"type": "string"}})
    assert result.content == [types.TextContent(text=sender)]


def array_header(tags: Annotated[list[str], Field(json_schema_extra={"x-mcp-header": "Tags"})]) -> str:
    raise NotImplementedError


def number_header(ratio: Annotated[float, Field(json_schema_extra={"x-mcp-header": "Ratio"})]) -> str:
    raise NotImplementedError


def optional_header(region: Annotated[str | None, Field(json_schema_extra={"x-mcp-header": "Region"})] = None) -> str:
    raise NotImplementedError


def non_token_header(region: Annotated[str, Field(json_schema_extra={"x-mcp-header": "Region Name"})]) -> str:
    raise NotImplementedError


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("fn", "message"),
    [
        pytest.param(
            array_header,
            snapshot(
                "Tool 'array_header' has an invalid x-mcp-header annotation: "
                "property 'tags': x-mcp-header is only permitted on integer/string/boolean properties (got 'array')"
            ),
            id="array",
        ),
        pytest.param(
            number_header,
            snapshot(
                "Tool 'number_header' has an invalid x-mcp-header annotation: "
                "property 'ratio': x-mcp-header is only permitted on integer/string/boolean properties (got 'number')"
            ),
            id="number",
        ),
        pytest.param(
            optional_header,
            snapshot(
                "Tool 'optional_header' has an invalid x-mcp-header annotation: "
                "property 'region': x-mcp-header is only permitted on integer/string/boolean properties "
                "(the type keyword is NoneType, not a string)"
            ),
            id="optional",
        ),
        pytest.param(
            non_token_header,
            snapshot(
                "Tool 'non_token_header' has an invalid x-mcp-header annotation: "
                "property 'region': x-mcp-header 'Region Name' is not an RFC 9110 token"
            ),
            id="non-token-name",
        ),
    ],
)
async def test_tool_with_an_invalid_x_mcp_header_annotation_is_rejected_at_registration(
    fn: Callable[..., str], message: str
):
    """SDK-defined: the spec has 2026-07-28 clients exclude such a tool, so registration
    refuses it with an error naming the tool and the reason, and nothing is registered."""
    mcp = MCPServer(name="srv")

    with pytest.raises(InvalidSignature) as exc_info:
        mcp.add_tool(fn)

    assert str(exc_info.value) == message
    assert await mcp.list_tools() == []


@pytest.mark.anyio
async def test_tool_with_valid_x_mcp_header_annotations_is_registered():
    """SDK-defined: string, integer and boolean parameters may carry `x-mcp-header`,
    so a tool that annotates one of each registers."""
    mcp = MCPServer(name="srv")

    @mcp.tool()
    def fetch(
        region: Annotated[str, Field(json_schema_extra={"x-mcp-header": "Region"})],
        shard: Annotated[int, Field(json_schema_extra={"x-mcp-header": "Shard"})],
        dry_run: Annotated[bool, Field(json_schema_extra={"x-mcp-header": "Dry-Run"})],
    ) -> str:
        raise NotImplementedError

    assert [tool.name for tool in await mcp.list_tools()] == ["fetch"]
