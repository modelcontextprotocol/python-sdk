"""Listing and reading resources, shared by `MCPServer` and `apply_extensions`."""

import base64
import logging
from collections.abc import Awaitable, Iterable, Mapping
from dataclasses import dataclass
from typing import Any, TypeVar, cast

import mcp_types as types

from mcp.server._extensions import result_dict
from mcp.server._results import validation_error_as_internal
from mcp.server.context import HandlerResult, ServerRequestContext
from mcp.server.extension import RequestHandler, ResourceProvider
from mcp.server.lowlevel.helper_types import ReadResourceContents
from mcp.server.lowlevel.server import Server
from mcp.server.mcpserver.exceptions import ResourceError, ResourceNotFoundError, UnexpectedResourceError
from mcp.server.mcpserver.resources import Resource
from mcp.shared._middleware import dump_result
from mcp.shared.exceptions import MCPError

# Not `__name__`: failed reads go to the same logger as failed tool calls.
logger = logging.getLogger("mcp.server.mcpserver.server")

_T = TypeVar("_T")


@dataclass
class ProvidedResources:
    """A handler wrapper that lists and reads the resources of one `ResourceProvider`."""

    server: Server[Any]
    provider: ResourceProvider

    async def __call__(self, handler: RequestHandler, ctx: ServerRequestContext[Any], params: Any) -> HandlerResult:
        if ctx.method == "resources/list":
            page = result_dict(self.server, ctx.method, await handler(ctx, params))
            with validation_error_as_internal(ctx.method):
                resources = await self.provider.list_resources(ctx)
            # The resources can differ between users, and the spec requires the same scope on every page.
            return page if resources is None else _add_to_last_page(page, resources) | {"cacheScope": "private"}
        if ctx.method == "resources/read":
            read = crash_as_resource_error(params.uri, self.provider.read_resource(ctx, params))
            result = await resource_error_as_response(params.uri, read)
            if isinstance(result, types.ReadResourceResult):
                # Marks the scope as set, so that a public cache hint does not apply to one user's resource.
                return result.model_copy(update={"cache_scope": result.cache_scope})
            if result is not None:
                return result
        return await handler(ctx, params)


@dataclass
class StaticResources:
    """A handler wrapper that lists and reads `Extension.resources`."""

    server: Server[Any]
    resources: Mapping[str, Resource]

    async def __call__(self, handler: RequestHandler, ctx: ServerRequestContext[Any], params: Any) -> HandlerResult:
        if ctx.method == "resources/list":
            page = result_dict(self.server, ctx.method, await handler(ctx, params))
            return _add_to_last_page(page, map(describe_resource, self.resources.values()))
        if ctx.method == "resources/read" and (resource := self.resources.get(params.uri)):
            read = crash_as_resource_error(params.uri, read_contents(resource))
            return contents_to_result(params.uri, await resource_error_as_response(params.uri, read))
        return await handler(ctx, params)


def _add_to_last_page(page: dict[str, Any], resources: Iterable[types.Resource]) -> dict[str, Any]:
    """If `page` is the last one, return it with `resources` appended, replacing entries that have the same URI."""
    if page.get("nextCursor") is not None:
        return page
    added = {resource.uri: dump_result(resource) for resource in resources}
    return page | {"resources": [*(item for item in page["resources"] if item["uri"] not in added), *added.values()]}


async def crash_as_resource_error(uri: str, read: Awaitable[_T]) -> _T:
    """Await `read`. Wrap any exception other than `MCPError` and `ResourceError` in an `UnexpectedResourceError`."""
    try:
        return await read
    except (MCPError, ResourceError):
        raise
    except Exception as exc:
        raise UnexpectedResourceError(f"Error reading resource {uri}") from exc


async def resource_error_as_response(uri: str, read: Awaitable[_T]) -> _T:
    """Await `read`. Log a `ResourceError` and raise the `MCPError` that the client receives for it."""
    try:
        return await read
    except ResourceError as err:
        if isinstance(err, UnexpectedResourceError):
            logger.exception("Resource %r raised an unexpected exception", uri)
        else:
            logger.info("Resource %r failed: %r", uri, str(err))
        code = types.INVALID_PARAMS if isinstance(err, ResourceNotFoundError) else types.INTERNAL_ERROR
        raise MCPError(code=code, message=str(err), data={"uri": uri}) from err


async def read_contents(resource: Resource) -> list[ReadResourceContents]:
    """Return the contents of `resource`."""
    # Checked at runtime because a Resource subclass may not honour the annotation.
    content = cast(object, await resource.read())
    if not isinstance(content, str | bytes):
        raise TypeError(f"Resource.read() must return str or bytes, not {type(content).__name__}")
    return [ReadResourceContents(content=content, mime_type=resource.mime_type, meta=resource.meta)]


def describe_resource(resource: Resource) -> types.Resource:
    """Return the `resources/list` entry for `resource`."""
    return types.Resource(
        uri=resource.uri,
        name=resource.name or "",
        title=resource.title,
        description=resource.description,
        mime_type=resource.mime_type,
        icons=resource.icons,
        annotations=resource.annotations,
        _meta=resource.meta,
    )


def contents_to_result(uri: str, items: Iterable[ReadResourceContents]) -> types.ReadResourceResult:
    """Return the `resources/read` result for the contents of `uri`."""
    return types.ReadResourceResult(contents=[_encode(uri, item) for item in items])


def _encode(uri: str, item: ReadResourceContents) -> types.TextResourceContents | types.BlobResourceContents:
    mime_type = item.mime_type or ("application/octet-stream" if isinstance(item.content, bytes) else "text/plain")
    if isinstance(item.content, bytes):
        blob = base64.b64encode(item.content).decode()
        return types.BlobResourceContents(uri=uri, blob=blob, mime_type=mime_type, _meta=item.meta)
    return types.TextResourceContents(uri=uri, text=item.content, mime_type=mime_type, _meta=item.meta)


def result_to_contents(result: types.ReadResourceResult) -> list[ReadResourceContents]:
    """Return the decoded contents of a `resources/read` result."""
    return [_decode(item) for item in result.contents]


def _decode(item: types.TextResourceContents | types.BlobResourceContents) -> ReadResourceContents:
    content = item.text if isinstance(item, types.TextResourceContents) else base64.b64decode(item.blob)
    return ReadResourceContents(content=content, mime_type=item.mime_type, meta=item.meta)
