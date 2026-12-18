"""Pluggable extension interface for MCP servers (SEP-2133, SEP-3371).

An extension is a self-contained, opt-in bundle of MCP behaviour, identified by
a reverse-DNS string (e.g. `io.modelcontextprotocol/ui`). It is passed to
`MCPServer(extensions=[...])` or to `apply_extensions`, and the server applies a
*closed* set of contribution kinds: tools, resources, custom methods, middleware, a lifespan,
and one `tools/call` interceptor. The server never hands itself to an extension; the
extension declares what it adds, and the server consumes it.

The shape follows the httpx2 `Transport`/`Auth` pattern: a narrow base class whose
methods have sensible defaults, so an extension overrides only what it needs. A
purely additive extension (Apps) overrides `tools`/`resources`; an interceptive
one overrides `methods`/`intercept_tool_call`.

This module lives at the `mcp.server` tier (not `mcp.server.mcpserver`) so the
base class itself never drags in the composition tier that consumes it;
extensions remain importable without constructing an `MCPServer`.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable, Mapping, Sequence
from contextlib import AbstractAsyncContextManager, nullcontext
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, cast

from mcp_types import CallToolRequestParams, InputRequiredResult, ReadResourceRequestParams, ReadResourceResult
from mcp_types import Resource as MCPResource
from mcp_types.methods import MONOLITH_NOTIFICATIONS, MONOLITH_REQUESTS
from pydantic import BaseModel

from mcp.server.context import CallNext, HandlerResult, ServerRequestContext

# Re-exported from `mcp.shared.extension` (shared with the client surface) for existing importers.
from mcp.shared.extension import validate_extension_identifier as validate_extension_identifier

if TYPE_CHECKING:
    from mcp.server.mcpserver.resources import Resource

RequestHandler = Callable[[ServerRequestContext[Any, Any], Any], Awaitable[HandlerResult]]

HandleNext = Callable[[ServerRequestContext[Any, Any]], Awaitable[dict[str, Any]]]
"""Runs the remaining `ExtensionMiddleware` and the handler.

Returns the result as a dict with wire names, or `{}` for a notification. Provisional.
"""

ExtensionMiddleware = Callable[[ServerRequestContext[Any, Any], HandleNext], Awaitable[HandlerResult]]
"""An entry in `Extension.middleware_layers`. Provisional."""


@dataclass(frozen=True)
class ToolBinding:
    """A tool an extension contributes, plus the `_meta` to stamp on it."""

    fn: Callable[..., Any]
    meta: dict[str, Any] | None = None
    kwargs: dict[str, Any] = field(default_factory=lambda: {})


@dataclass(frozen=True)
class ResourceBinding:
    """A pre-built resource an extension contributes."""

    resource: Resource


@dataclass(frozen=True)
class MethodBinding:
    """A new request method an extension serves, e.g. `tasks/get`.

    To validate results too, or to handle a notification, create the binding with `Method.server_binding`.

    `params_type` validates incoming params before `handler` runs; it should
    subclass `RequestParams` so `_meta` parses uniformly. `protocol_versions`,
    when set, restricts the method to those wire versions - a request for the
    method at any other version is rejected as `METHOD_NOT_FOUND`, mirroring the
    spec's `(method, version)` boundary table. `None` (the default) admits the
    method at every version.

    Extension methods are additive: `method` must not name a spec-defined
    request or notification (`tools/list`, `completion/complete`, ...) — those handlers
    belong to the server, and an extension binding one would silently shadow or
    be shadowed by it. Both constraints are enforced at construction. To
    re-provide a spec method the 2026 revision removed (e.g. `logging/setLevel`
    for legacy clients), use the lowlevel `Server.add_request_handler` API
    instead — the runner's per-version surface gate would never route such a
    method to an extension handler anyway.
    """

    method: str
    params_type: type[BaseModel]
    handler: RequestHandler
    protocol_versions: frozenset[str] | None = None

    def __post_init__(self) -> None:
        if self.method in MONOLITH_REQUESTS or self.method in MONOLITH_NOTIFICATIONS:
            raise ValueError(
                f"MethodBinding cannot bind spec method {self.method!r}; extension methods are "
                "additive — use Extension.intercept_tool_call or Server.middleware to wrap core behaviour"
            )
        if self.protocol_versions is not None and not self.protocol_versions:
            raise ValueError(
                f"MethodBinding for {self.method!r} has an empty protocol_versions set, so it could "
                "never be served; use None to admit every version"
            )


class Extension:
    """Base class for an opt-in MCP extension. Override only the methods you need.

    Subclass and set `identifier`, then override the contribution methods that
    apply. Every method has a default, so a minimal extension overrides nothing
    but `identifier` and one of `tools`/`resources`/`methods`. `identifier` is
    enforced at subclass-definition time.

    Set `requires_extensions` and `requires_capabilities` on the class or the instance.
    If a dependency is missing, the server raises `RuntimeError` when it starts.
    Both attributes, `middleware_layers`, `extension_lifespan` and `on_extensions_registered` are provisional:
    they may change in a 2.x minor release.
    """

    #: Reverse-DNS extension identifier, advertised under `ServerCapabilities.extensions`.
    identifier: str

    # Not annotated, so that they don't become fields of an extension that is also a pydantic model.
    requires_extensions = cast(Sequence[str], ())
    """The identifiers of the other extensions that this extension needs."""

    requires_capabilities = cast(Sequence[str], ())
    """The server capabilities that this extension needs, such as `"completions"`.

    An `MCPServer` always has `"tools"`, `"resources"` and `"prompts"`.
    """

    def __init_subclass__(cls, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        # Validate a class-level `identifier` at definition time. A subclass may
        # instead assign `identifier` in `__init__` (per-instance ids); that case
        # is validated when the extension is applied, since no class attribute
        # exists to inspect here.
        identifier = cls.__dict__.get("identifier")
        if identifier is not None:
            validate_extension_identifier(identifier, owner=cls.__name__)

    def settings(self) -> dict[str, Any]:
        """Per-extension settings advertised at `capabilities.extensions[identifier]`.

        An empty dict (the default) advertises the extension with no settings.
        """
        return {}

    def tools(self) -> Sequence[ToolBinding]:
        """Tools this extension contributes (additive)."""
        return ()

    def resources(self) -> Sequence[ResourceBinding]:
        """Resources this extension contributes (additive)."""
        return ()

    def methods(self) -> Sequence[MethodBinding]:
        """Custom requests and notifications this extension handles. See `Method.server_binding`."""
        return ()

    def middleware_layers(self) -> Sequence[ExtensionMiddleware]:
        """Middleware this extension adds, outermost first.

        A request first passes through the middleware of the application and of earlier extensions.
        This middleware receives only messages that have a known method and valid params, never `initialize`,
        and it cannot change `ctx.method`. What it returns is validated and serialized like a handler's result.

        An entry is a `MethodMiddleware`, an `OutgoingMiddleware` or an `async (ctx, call_next: HandleNext)` function.
        """
        return ()

    def on_extensions_registered(self, extensions: Mapping[str, Mapping[str, Any]]) -> None:
        """Called once when the server starts. Raise an exception to stop it from starting.

        Args:
            extensions: The settings of every extension on the server, by identifier.
        """

    def extension_lifespan(self) -> AbstractAsyncContextManager[Any]:
        """A context manager that stays open while the server runs, for background tasks and connections.

        The server enters the application's lifespan, checks dependencies, and then enters each extension's
        lifespan in order. It exits them in reverse order. With the SSE transport or an in-process client,
        the server does this for each connection, so several lifespans can be open at the same time.

        Yield what you open instead of storing it on `self`. A handler gets the value for its own connection
        from `ctx.extension_state(self)`. An unhandled exception in a background task stops the server.
        """
        return nullcontext()

    async def intercept_tool_call(
        self,
        params: CallToolRequestParams,
        ctx: ServerRequestContext[Any, Any],
        call_next: CallNext,
    ) -> HandlerResult:
        """Wrap `tools/call`. Default: pass through unchanged.

        Override to short-circuit (return a result without calling `call_next`)
        or to observe the call. `params` is the validated `tools/call` params;
        `call_next(ctx)` runs the rest of the chain and the real handler, and
        returns the handler's domain result. Interceptors run at the handler
        layer: whatever they return is serialized like any handler result,
        including the 2026-era `serverInfo` `_meta` stamp. The `params` this
        interceptor received is what the wrapped handler is invoked with -
        passing a rewritten context through `call_next` adjusts what the
        handler observes on `ctx`, not the tool invocation. Wire-level request
        rewriting belongs to `Server.middleware`, above params validation.
        """
        return await call_next(ctx)


class ResourceProvider(Extension, ABC):
    """An `Extension` whose resources depend on the request.

    The server serves these resources and the application's. If both have the same URI, it uses the provider's.
    `MCPServer.list_resources` does not include these resources.

    Check access in the provider, because `Context.read_resource` runs no middleware.

    Provisional: may change in a 2.x minor release.
    """

    async def list_resources(self, ctx: ServerRequestContext[Any, Any]) -> Sequence[MCPResource] | None:
        """Return the resources to add to the last page of `resources/list`. Called for every page.

        If you return a list, even an empty one, the server sets the page's cache scope to `"private"`, because
        the list can differ between users. Return `None` only if this provider never lists resources.
        """
        return None

    @abstractmethod
    async def read_resource(
        self, ctx: ServerRequestContext[Any, Any], params: ReadResourceRequestParams
    ) -> ReadResourceResult | InputRequiredResult | None:
        """Read `params.uri`, or return `None` to leave it to later providers and then the application.

        The cache scope is `"private"` unless the result sets `cache_scope`, whatever the server's cache hints say.
        Raise `ResourceNotFoundError`, `ResourceError` or `MCPError` to respond with an error.
        """


def compose_tool_call_handler(extensions: Sequence[Extension], handler: RequestHandler) -> RequestHandler:
    """Fold every extension's `intercept_tool_call` around the `tools/call` handler.

    The returned handler nests the interceptors (first extension outermost) and
    replaces the plain `tools/call` registration. Interception happens at the
    handler layer, below the runner's outbound envelope pass, so a
    short-circuiting interceptor's result is sieved and stamped exactly like
    the wrapped handler's would be.
    """

    async def wrapped(ctx: ServerRequestContext[Any, Any], params: CallToolRequestParams) -> HandlerResult:
        async def innermost(inner_ctx: ServerRequestContext[Any, Any]) -> HandlerResult:
            return await handler(inner_ctx, params)

        chain: CallNext = innermost
        for extension in reversed(extensions):
            chain = _bind_interceptor(extension, params, chain)
        return await chain(ctx)

    return wrapped


def _bind_interceptor(extension: Extension, params: CallToolRequestParams, call_next: CallNext) -> CallNext:
    async def call(ctx: ServerRequestContext[Any, Any]) -> HandlerResult:
        return await extension.intercept_tool_call(params, ctx, call_next)

    return call
