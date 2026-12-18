"""Preparing what a handler returns."""

from __future__ import annotations

import logging
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from typing import TYPE_CHECKING, Any

from mcp_types import INTERNAL_ERROR, CacheableResult
from mcp_types.methods import is_input_required
from mcp_types.version import MODERN_PROTOCOL_VERSIONS
from pydantic import BaseModel, ValidationError

from mcp.server.caching import CacheHint, apply_cache_hint
from mcp.server.context import HandlerResult, ServerRequestContext
from mcp.shared._middleware import dump_payload
from mcp.shared.exceptions import MCPError

if TYPE_CHECKING:
    from mcp._method import Method
    from mcp.server.lowlevel.server import RequestHandler

logger = logging.getLogger(__name__)


def with_cache_hint(result: HandlerResult, hint: CacheHint | None) -> HandlerResult:
    """Fill the cache fields that `result` leaves unset. An `input_required` result never gets them."""
    if hint is None:
        return result
    if isinstance(result, CacheableResult):
        return apply_cache_hint(result, hint)
    if isinstance(result, Mapping) and not is_input_required(result):
        return {"ttlMs": hint.ttl_ms, "cacheScope": hint.scope, **result}
    return result


async def check_method_result(
    methods: Mapping[str, Method[Any, Any]],
    handler: RequestHandler[Any, Any],
    ctx: ServerRequestContext[Any],
    params: BaseModel,
) -> HandlerResult:
    """A handler wrapper that validates and serializes the results of `methods`, as the runner does for core ones."""
    method = methods.get(ctx.method)
    if method is None or method.result_type is None:
        return await handler(ctx, params)
    with validation_error_as_internal(ctx.method):
        result = dump_payload(await handler(ctx, params))
        model = method.result_type.model_validate(result, by_name=False)
    if is_input_required(result):
        raise TypeError(f"{ctx.method!r} is a custom method, so it cannot return an InputRequiredResult")
    if isinstance(model, CacheableResult) and ctx.protocol_version not in MODERN_PROTOCOL_VERSIONS:
        return {key: value for key, value in result.items() if key not in ("ttlMs", "cacheScope")}
    return result


@contextmanager
def validation_error_as_internal(method: str) -> Iterator[None]:
    """Report a `ValidationError` as `INTERNAL_ERROR`, not `INVALID_PARAMS`: the params were already validated."""
    try:
        yield
    except ValidationError:
        logger.exception("handler for %r returned an invalid result", method)
        raise MCPError(code=INTERNAL_ERROR, message="Handler returned an invalid result") from None
