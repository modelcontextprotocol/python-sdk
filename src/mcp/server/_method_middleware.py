"""Server middleware with a typed hook for each method."""

import inspect
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import replace
from typing import Any, TypeVar

from mcp_types import (
    CORE_RESULT_TYPES,
    CallToolRequestParams,
    CallToolResult,
    CompleteRequestParams,
    CompleteResult,
    GetPromptRequestParams,
    GetPromptResult,
    InputRequiredResult,
    ListPromptsResult,
    ListResourcesResult,
    ListResourceTemplatesResult,
    ListToolsResult,
    PaginatedRequestParams,
    ReadResourceRequestParams,
    ReadResourceResult,
    RequestParams,
    Result,
    SubscriptionsListenRequestParams,
    SubscriptionsListenResult,
)
from mcp_types.methods import INPUT_REQUIRED_METHODS, is_input_required, serialize_server_result
from mcp_types.version import MODERN_PROTOCOL_VERSIONS
from pydantic import ConfigDict

from mcp.server._extensions import copy_containers
from mcp.server._results import validation_error_as_internal
from mcp.server.context import CallNext, HandlerResult, ServerRequestContext
from mcp.shared._middleware import changed_entries, dump_payload, dump_result, merge_entries, meta_of

_ParamsT = TypeVar("_ParamsT", bound=RequestParams)
_ResultT = TypeVar("_ResultT", bound=Result)

MethodHandler = Callable[[ServerRequestContext[Any], _ParamsT], Awaitable[_ResultT]]
"""The `call_next` of a `MethodMiddleware` hook: `async (ctx, params) -> result`. Provisional."""

_HOOKS: dict[str, tuple[str, type[RequestParams], type[Result]]] = {
    "tools/list": ("on_list_tools", PaginatedRequestParams, ListToolsResult),
    "tools/call": ("on_call_tool", CallToolRequestParams, CallToolResult),
    "prompts/list": ("on_list_prompts", PaginatedRequestParams, ListPromptsResult),
    "prompts/get": ("on_get_prompt", GetPromptRequestParams, GetPromptResult),
    "resources/list": ("on_list_resources", PaginatedRequestParams, ListResourcesResult),
    "resources/templates/list": ("on_list_resource_templates", PaginatedRequestParams, ListResourceTemplatesResult),
    "resources/read": ("on_read_resource", ReadResourceRequestParams, ReadResourceResult),
    "completion/complete": ("on_completion", CompleteRequestParams, CompleteResult),
    "subscriptions/listen": ("on_subscriptions_listen", SubscriptionsListenRequestParams, SubscriptionsListenResult),
}


class MethodMiddleware:
    """Server middleware with typed params and results. Override the hooks that you need.

    Add an instance to `MCPServer(middleware=...)`, `Server.middleware` or `Extension.middleware_layers`.

    A hook can edit the params and the result in place, return a result without calling `call_next`,
    or raise `MCPError` to refuse the request.

    Defining an `on_*` method that is not a hook raises `TypeError`, because it would never run.

    Provisional: may change in a 2.x minor release.
    """

    def __init_subclass__(cls, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        for name, value in vars(cls).items():
            is_override = any(hasattr(base, name) for base in cls.__bases__)
            if name.startswith("on_") and inspect.isfunction(value) and not is_override:
                hooks = ", ".join(hook for hook, _, _ in _HOOKS.values())
                raise TypeError(
                    f"{cls.__name__}.{name} is not a hook. The hooks are {hooks}. "
                    "To wrap any other method, or every message, use an async (ctx, call_next) function."
                )

    async def __call__(self, ctx: ServerRequestContext[Any], call_next: CallNext) -> HandlerResult:
        if ctx.method not in _HOOKS or ctx.request_id is None:
            return await call_next(ctx)
        hook, params_type, result_type = _HOOKS[ctx.method]
        if getattr(type(self), hook) is getattr(MethodMiddleware, hook):
            return await call_next(ctx)

        params = params_type.model_validate(copy_containers(ctx.params or {}), by_name=False)
        original = params.model_dump(by_alias=True, exclude_none=True)

        async def handler(ctx: ServerRequestContext[Any], params: RequestParams) -> Result:
            ctx = _update_params(ctx, original, params.model_dump(by_alias=True, exclude_none=True))
            return _parse_result(ctx.method, result_type, dump_result(await call_next(ctx)))

        return _serialize_result(ctx, await getattr(self, hook)(ctx, params, handler))

    async def on_list_tools(
        self,
        ctx: ServerRequestContext[Any],
        params: PaginatedRequestParams,
        call_next: MethodHandler[PaginatedRequestParams, ListToolsResult],
    ) -> ListToolsResult:
        """Wrap `tools/list`."""
        return await call_next(ctx, params)

    async def on_call_tool(
        self,
        ctx: ServerRequestContext[Any],
        params: CallToolRequestParams,
        call_next: MethodHandler[CallToolRequestParams, Result],
    ) -> Result:
        """Wrap `tools/call`. Check `isinstance(result, CallToolResult)` before you read the result."""
        return await call_next(ctx, params)

    async def on_list_prompts(
        self,
        ctx: ServerRequestContext[Any],
        params: PaginatedRequestParams,
        call_next: MethodHandler[PaginatedRequestParams, ListPromptsResult],
    ) -> ListPromptsResult:
        """Wrap `prompts/list`."""
        return await call_next(ctx, params)

    async def on_get_prompt(
        self,
        ctx: ServerRequestContext[Any],
        params: GetPromptRequestParams,
        call_next: MethodHandler[GetPromptRequestParams, Result],
    ) -> Result:
        """Wrap `prompts/get`. Check `isinstance(result, GetPromptResult)` before you read the result."""
        return await call_next(ctx, params)

    async def on_list_resources(
        self,
        ctx: ServerRequestContext[Any],
        params: PaginatedRequestParams,
        call_next: MethodHandler[PaginatedRequestParams, ListResourcesResult],
    ) -> ListResourcesResult:
        """Wrap `resources/list`."""
        return await call_next(ctx, params)

    async def on_list_resource_templates(
        self,
        ctx: ServerRequestContext[Any],
        params: PaginatedRequestParams,
        call_next: MethodHandler[PaginatedRequestParams, ListResourceTemplatesResult],
    ) -> ListResourceTemplatesResult:
        """Wrap `resources/templates/list`."""
        return await call_next(ctx, params)

    async def on_read_resource(
        self,
        ctx: ServerRequestContext[Any],
        params: ReadResourceRequestParams,
        call_next: MethodHandler[ReadResourceRequestParams, Result],
    ) -> Result:
        """Wrap `resources/read`. Check `isinstance(result, ReadResourceResult)` before you read the result."""
        return await call_next(ctx, params)

    async def on_completion(
        self,
        ctx: ServerRequestContext[Any],
        params: CompleteRequestParams,
        call_next: MethodHandler[CompleteRequestParams, CompleteResult],
    ) -> CompleteResult:
        """Wrap `completion/complete`."""
        return await call_next(ctx, params)

    async def on_subscriptions_listen(
        self,
        ctx: ServerRequestContext[Any],
        params: SubscriptionsListenRequestParams,
        call_next: MethodHandler[SubscriptionsListenRequestParams, SubscriptionsListenResult],
    ) -> SubscriptionsListenResult:
        """Wrap `subscriptions/listen`. `call_next` returns when the stream ends."""
        return await call_next(ctx, params)


class _ExtensionResult(Result):
    """A result whose `resultType` an extension defines."""

    model_config = ConfigDict(extra="allow")

    result_type: str


def _parse_result(method: str, result_type: type[Result], data: dict[str, Any]) -> Result:
    if method in INPUT_REQUIRED_METHODS and data.get("resultType", "complete") != "complete":
        result_type = InputRequiredResult if is_input_required(data) else _ExtensionResult
    with validation_error_as_internal(method):
        return result_type.model_validate(copy_containers(data), by_name=False)


def _serialize_result(ctx: ServerRequestContext[Any], result: Result) -> dict[str, Any]:
    """Fit `result` to the protocol version, because the server sends what `Server.middleware` returns unchanged."""
    data = dump_payload(result)
    if ctx.protocol_version in MODERN_PROTOCOL_VERSIONS and data.get("resultType", "complete") not in CORE_RESULT_TYPES:
        return data
    with validation_error_as_internal(ctx.method):
        return serialize_server_result(ctx.method, ctx.protocol_version, data)


def _update_params(
    ctx: ServerRequestContext[Any], old: Mapping[str, Any], new: Mapping[str, Any]
) -> ServerRequestContext[Any]:
    """Apply only a hook's changes to `ctx`, so that params which the model doesn't declare are kept."""
    changed = changed_entries(old, new)
    # Params that a hook creates without `_meta` keep the request's.
    if changed.pop("_meta", None) is not None:
        ctx = ctx.with_meta(changed_entries(meta_of(old), meta_of(new)))
    return replace(ctx, params=merge_entries(ctx.params or {}, changed)) if changed else ctx
