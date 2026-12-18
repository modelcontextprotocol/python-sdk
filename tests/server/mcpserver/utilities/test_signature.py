import functools
import inspect
from collections.abc import Callable

import pytest
from inline_snapshot import snapshot
from mcp_types import TextContent

from mcp import Client, MCPDeprecationWarning
from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.resources import Resource, ResourceTemplate

pytestmark = [pytest.mark.anyio, pytest.mark.filterwarnings("error::mcp.MCPDeprecationWarning")]


def test_tool_warns_once_naming_every_parameter_that_cannot_be_passed():
    """SDK-defined: the warning points at the registering code, and covers `Context`, which is passed by name too."""
    mcp = MCPServer("srv")

    with pytest.warns(MCPDeprecationWarning) as caught:

        @mcp.tool()
        def search(ctx: Context, query: str, /, genre: str, *tags: str, limit: int, **filters: str) -> str:
            raise NotImplementedError

    (warning,) = caught
    assert warning.filename == __file__
    assert str(warning.message) == snapshot(
        "Tool 'search' has parameters that cannot be passed by name: ctx (positional-only), query "
        "(positional-only), *tags, **filters. This is deprecated and will raise InvalidSignature in 3.0. Replace "
        "them with ordinary named parameters or, if they come from a decorator, have it use functools.wraps."
    )


def test_prompt_warns_about_parameters_that_cannot_be_passed():
    """SDK-defined: a prompt's arguments come from its signature, so it follows the same rule as a tool."""
    mcp = MCPServer("srv")

    with pytest.warns(MCPDeprecationWarning) as caught:

        @mcp.prompt()
        def review(title: str, /, *args: str, **kwargs: str) -> str:
            raise NotImplementedError

    (warning,) = caught
    assert warning.filename == __file__
    assert str(warning.message) == snapshot(
        "Prompt 'review' has parameters that cannot be passed by name: title (positional-only), *args, **kwargs. "
        "This is deprecated and will raise InvalidSignature in 3.0. Replace them with ordinary named parameters or, "
        "if they come from a decorator, have it use functools.wraps."
    )


def test_resource_template_warns_about_parameters_that_cannot_be_passed():
    """SDK-defined: URI variables are passed by name, so positional-only parameters and `*args` never get them."""
    mcp = MCPServer("srv")

    with pytest.warns(MCPDeprecationWarning) as caught:

        @mcp.resource("books://{shelf}/files{/path*}")
        def book(shelf: str, /, *path: str) -> str:
            raise NotImplementedError

    (warning,) = caught
    assert warning.filename == __file__
    assert str(warning.message) == snapshot(
        "Resource template 'books://{shelf}/files{/path*}' has parameters that cannot be passed by name: shelf "
        "(positional-only), *path. This is deprecated and will raise InvalidSignature in 3.0. Replace them with "
        "ordinary named parameters or, if they come from a decorator, have it use functools.wraps."
    )


async def test_resource_template_collects_uri_variables_in_kwargs_without_warning():
    """SDK-defined: `**kwargs` works on a template. It is built directly, as the decorator wants each variable named."""

    def book(**variables: str) -> str:
        return variables["title"]

    template = ResourceTemplate.from_function(book, "books://{title}")
    title = "dune"

    resource = await template.create_resource(f"books://{title}", {"title": title}, Context())

    assert isinstance(resource, Resource)
    assert await resource.read() == title


async def test_tool_that_warns_is_still_listed_and_callable():
    """Pins a known gap (#3514): until 3.0, `**kwargs` is published as one required argument that clients can fill."""

    def search(**kwargs: str) -> str:
        return repr(kwargs)

    mcp = MCPServer("srv")
    with pytest.warns(MCPDeprecationWarning):
        mcp.add_tool(search)
    arguments = {"kwargs": "dune"}

    async with Client(mcp) as client:
        (tool,) = (await client.list_tools()).tools
        result = await client.call_tool("search", arguments)

    assert tool.input_schema == snapshot(
        {"type": "object", "properties": {"kwargs": {"type": "string"}}, "required": ["kwargs"]}
    )
    assert result.content == [TextContent(text=repr(arguments))]


def copy_signature(wrapper: Callable[..., str], wrapped: Callable[..., str]) -> None:
    setattr(wrapper, "__signature__", inspect.signature(wrapped))


@pytest.mark.parametrize("describe", [functools.update_wrapper, copy_signature])
async def test_wrapper_that_declares_named_parameters_works_without_warning(describe: Callable[..., object]):
    """SDK-defined: `functools.wraps` and `__signature__` are the documented fixes for a `*args, **kwargs` wrapper."""

    def echo(title: str) -> str:
        return title

    def wrapper(*args: str, **kwargs: str) -> str:
        return echo(*args, **kwargs)

    describe(wrapper, echo)
    mcp = MCPServer("srv")
    mcp.add_tool(wrapper, name="echo")
    title = "Dune"

    async with Client(mcp) as client:
        result = await client.call_tool("echo", {"title": title})

    assert result.content == [TextContent(text=title)]
