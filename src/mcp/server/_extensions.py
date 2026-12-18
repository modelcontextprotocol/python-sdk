"""Turning extensions into the handlers and handler wrappers of a `Server`."""

from __future__ import annotations

from collections.abc import AsyncIterator, Mapping, Sequence
from contextlib import AsyncExitStack, asynccontextmanager
from copy import deepcopy
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any, cast

import mcp_types as types
from pydantic import BaseModel

from mcp.server._lifespan import combine_state
from mcp.server._results import with_cache_hint
from mcp.server.context import HandlerResult, ServerRequestContext
from mcp.server.extension import Extension, ExtensionMiddleware, MethodBinding, RequestHandler
from mcp.server.lowlevel.server import Server
from mcp.shared._extensions import start_extensions
from mcp.shared._middleware import changed_entries, check_method_unchanged, dump_payload, dump_result, meta_of
from mcp.shared.exceptions import MCPError
from mcp.shared.extension import validate_extension_identifier

if TYPE_CHECKING:
    from mcp._method import Method

_Context = ServerRequestContext[Any, Any]


@dataclass(frozen=True, kw_only=True)
class DeclaredBinding(MethodBinding):
    """What `Method.server_binding` returns."""

    declaration: Method[Any, Any]


def register_extensions(server: Server[Any], extensions: Sequence[Extension]) -> None:
    """Register settings, methods, middleware and lifespans. The caller serves tools and resources."""
    wrappers = server._handler_wrappers  # pyright: ignore[reportPrivateUsage]
    if any(isinstance(wrapper, _Startup) for wrapper in wrappers):
        # The middleware of a second call would not wrap the resources and interceptors of the first.
        raise RuntimeError("This server already has extensions; pass all of them to one apply_extensions call")
    if not extensions:
        return
    settings = dict(server.extensions)
    bindings: dict[str, MethodBinding] = {}
    middleware: list[ExtensionMiddleware] = []
    for extension in extensions:
        validate_extension_identifier(getattr(extension, "identifier", None), owner=type(extension).__name__)
        if extension.identifier in settings:
            raise ValueError(f"Extension {extension.identifier!r} is already registered")
        for binding in extension.methods():
            method = binding.method
            if method in bindings or server.get_request_handler(method) or server.get_notification_handler(method):
                raise ValueError(
                    f"Extension {extension.identifier!r} binds method {method!r}, which is already "
                    "registered; extension methods are additive and cannot replace another handler"
                )
            bindings[method] = binding
        settings[extension.identifier] = extension.settings()
        middleware += extension.middleware_layers()

    # Nothing below can fail, so `server` gets all of the extensions or none of them.
    server.extensions.update(settings)
    for binding in bindings.values():
        if isinstance(binding, DeclaredBinding):
            server.add_method(binding.declaration, binding.handler)
        else:
            server.add_request_handler(binding.method, binding.params_type, binding.handler)
    startup = _Startup(server, extensions)
    server.lifespan = startup.lifespan
    wrappers.extend([startup, _VersionCheck(bindings), *(_Layer(server, entry) for entry in middleware)])


class _Startup:
    """Starts the extensions inside the application's lifespan, which may add a required capability."""

    def __init__(self, server: Server[Any], extensions: Sequence[Extension]) -> None:
        self._server = server
        self._extensions = extensions
        self._application_lifespan = server.lifespan
        self._started = False

    @asynccontextmanager
    async def lifespan(self, server: Server[Any]) -> AsyncIterator[Any]:
        async with AsyncExitStack() as stack:
            lifespan_context = await stack.enter_async_context(self._application_lifespan(server))
            self._start()
            states = [
                (extension, await stack.enter_async_context(extension.extension_lifespan()))
                for extension in self._extensions
                if type(extension).extension_lifespan is not Extension.extension_lifespan
            ]
            yield combine_state(lifespan_context, states)

    async def __call__(self, handler: RequestHandler, ctx: _Context, params: BaseModel) -> HandlerResult:
        # `serve_one` and `serve_loop` can serve a server without entering its lifespan.
        self._start()
        return await handler(ctx, params)

    def _start(self) -> None:
        if not self._started:
            capabilities = {name for name, value in self._server.get_capabilities() if value is not None}
            start_extensions(self._extensions, self._server.extensions, capabilities)
            self._started = True


@dataclass
class _VersionCheck:
    """Hides each custom method on the protocol versions that its binding excludes."""

    bindings: Mapping[str, MethodBinding]

    async def __call__(self, handler: RequestHandler, ctx: _Context, params: BaseModel) -> HandlerResult:
        binding = self.bindings.get(ctx.method)
        if binding and binding.protocol_versions and ctx.protocol_version not in binding.protocol_versions:
            if ctx.request_id is None:
                return None
            raise MCPError(code=types.METHOD_NOT_FOUND, message="Method not found", data=ctx.method)
        return await handler(ctx, params)


@dataclass
class _Layer:
    """Runs one entry of `Extension.middleware_layers`, giving it its own copy of the params and the result."""

    server: Server[Any]
    middleware: ExtensionMiddleware

    async def __call__(self, handler: RequestHandler, ctx: _Context, params: BaseModel) -> HandlerResult:
        async def call_next(next_ctx: _Context) -> dict[str, Any]:
            check_method_unchanged(ctx.method, next_ctx.method)
            next_params = params.model_validate(next_ctx.params or {}, by_name=False)
            result = await handler(_update_meta(next_ctx, ctx.params), next_params)
            return {} if ctx.request_id is None else deepcopy(result_dict(self.server, ctx.method, result))

        result = await self.middleware(replace(ctx, params=copy_containers(ctx.params)), call_next)
        return dump_payload(with_cache_hint(result, self.server.cache_hints.get(ctx.method)))


def _update_meta(ctx: _Context, old_params: Mapping[str, Any] | None) -> _Context:
    """Apply to `ctx.meta` the differences between the `_meta` of `old_params` and of `ctx.params`."""
    # Copy only the changed entries, so the client's values don't overwrite what earlier middleware set.
    changed = changed_entries(meta_of(old_params), meta_of(ctx.params))
    return replace(ctx, meta=ctx.with_meta(changed).meta) if changed else ctx


def result_dict(server: Server[Any], method: str, result: HandlerResult) -> dict[str, Any]:
    """Convert a result to a dict. Apply cache hints first, because only a model records which fields were set."""
    result = with_cache_hint(result, server.cache_hints.get(method))
    return dump_payload(result) if server.get_method(method) else dump_result(result)


def copy_containers(value: Any) -> Any:
    """Copy nested mappings and lists, but not other objects, which application middleware may have added."""
    if isinstance(value, Mapping):
        return {key: copy_containers(item) for key, item in cast(Mapping[Any, Any], value).items()}
    if isinstance(value, list):
        return [copy_containers(item) for item in cast(list[Any], value)]
    return value
