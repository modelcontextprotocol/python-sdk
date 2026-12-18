"""Extensions on a low-level `Server`, which has no tool or resource managers to add them to."""

from collections.abc import Sequence
from functools import partial
from typing import Any

import mcp_types as types
from pydantic import BaseModel

from mcp.server._extensions import register_extensions
from mcp.server.context import HandlerResult, ServerRequestContext
from mcp.server.extension import Extension, RequestHandler, ResourceProvider, compose_tool_call_handler
from mcp.server.lowlevel.server import Server
from mcp.server.mcpserver._resources import ProvidedResources, StaticResources
from mcp.server.mcpserver.resources import Resource
from mcp.shared.exceptions import MCPError

_Context = ServerRequestContext[Any, Any]


def apply_extensions(server: Server[Any], extensions: Sequence[Extension]) -> None:
    """Register `extensions` on a low-level `Server`. Call it once, before the server starts.

    This adds a handler for each custom method, fills `server.extensions`, runs the extensions' middleware
    around every handler, and wraps `server.lifespan` to check dependencies and run the extensions' lifespans.
    If an extension has resources, this also adds any missing `resources/list`,
    `resources/templates/list` and `resources/read` handlers.

    If you enter `server.lifespan` yourself, pass what it yields unchanged as `lifespan_state`. It holds
    the extensions' state as well as the application's.

    If any extension cannot be registered, the server is left unchanged.

    Provisional: may change in a 2.x minor release.

    Raises:
        TypeError: An extension contributes `tools()`, which only `MCPServer` can run.
        ValueError: An identifier, method name or resource URI is registered twice.
    """
    extensions = list(extensions)
    resources: dict[str, Resource] = {}
    for extension in extensions:
        if extension.tools():
            raise TypeError(f"Extension {extension.identifier!r} contributes tools, so it needs an MCPServer")
        for binding in extension.resources():
            if binding.resource.uri in resources:
                raise ValueError(f"Extensions contribute the resource {binding.resource.uri!r} more than once")
            resources[binding.resource.uri] = binding.resource

    register_extensions(server, extensions)
    providers = [extension for extension in extensions if isinstance(extension, ResourceProvider)]
    wrappers = server._handler_wrappers  # pyright: ignore[reportPrivateUsage]
    wrappers.extend(ProvidedResources(server, provider) for provider in providers)
    if resources:
        wrappers.append(StaticResources(server, resources))
    if providers or resources:
        _add_missing_resource_handlers(server)
    if extensions:
        wrappers.append(partial(_intercept_tool_calls, extensions))


async def _intercept_tool_calls(
    extensions: Sequence[Extension], handler: RequestHandler, ctx: _Context, params: BaseModel
) -> HandlerResult:
    if ctx.method == "tools/call":
        handler = compose_tool_call_handler(extensions, handler)
    return await handler(ctx, params)


def _add_missing_resource_handlers(server: Server[Any]) -> None:
    async def list_resources(ctx: _Context, params: types.PaginatedRequestParams) -> HandlerResult:
        return types.ListResourcesResult(resources=[])

    async def list_templates(ctx: _Context, params: types.PaginatedRequestParams) -> HandlerResult:
        return types.ListResourceTemplatesResult(resource_templates=[])

    async def read_resource(ctx: _Context, params: types.ReadResourceRequestParams) -> HandlerResult:
        raise MCPError(code=types.INVALID_PARAMS, message=f"Unknown resource: {params.uri}", data={"uri": params.uri})

    defaults: list[tuple[str, type[BaseModel], RequestHandler]] = [
        ("resources/list", types.PaginatedRequestParams, list_resources),
        ("resources/templates/list", types.PaginatedRequestParams, list_templates),
        ("resources/read", types.ReadResourceRequestParams, read_resource),
    ]
    for method, params_type, handler in defaults:
        if server.get_request_handler(method) is None:
            server.add_request_handler(method, params_type, handler)
