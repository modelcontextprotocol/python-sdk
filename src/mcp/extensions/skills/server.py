"""The Skills extension (`io.modelcontextprotocol/skills`, SEP-2640).

Provisional: the extension is in Beta, so this API may change in a 2.x minor release.

SEP-2640 defines a convention for serving Agent Skills over MCP using the
Resources primitive: a skill is a directory of files, conventionally exposed
under the `skill://` scheme, and enumerated and fetched through two required
methods (`skills/list`, `skills/get`) plus one optional one
(`resources/directory/read`). See
https://github.com/modelcontextprotocol/modelcontextprotocol/pull/2640.

To serve a folder of skills:

    mcp = MCPServer("Bookshop", extensions=[Skills(Path(__file__).parent / "skills")])
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Sequence
from typing import Any, TypeVar, overload

from mcp_types import CacheableResult, Resource
from mcp_types.jsonrpc import INTERNAL_ERROR, INVALID_PARAMS
from mcp_types.version import MODERN_PROTOCOL_VERSIONS
from pydantic import ValidationError

from mcp.extensions.skills.catalog import SkillCatalog, SkillSource
from mcp.extensions.skills.types import (
    EXTENSION_ID,
    METHOD_GET,
    METHOD_LIST,
    METHOD_READ_DIRECTORY,
    GetSkillParams,
    GetSkillResult,
    ListSkillsParams,
    ListSkillsResult,
    ReadDirectoryParams,
    ReadDirectoryResult,
    parse_directory_uri,
    skill_name_from_uri,
    validate_directory_result,
)
from mcp.server.context import HandlerResult, ServerRequestContext
from mcp.server.extension import Extension, MethodBinding, ResourceBinding
from mcp.server.mcpserver.resources import BinaryResource, TextResource
from mcp.shared.exceptions import MCPError

__all__ = ["Skills"]

ListSkillsHandler = Callable[[ServerRequestContext[Any, Any], ListSkillsParams], Awaitable[ListSkillsResult]]
GetSkillHandler = Callable[[ServerRequestContext[Any, Any], GetSkillParams], Awaitable[GetSkillResult]]
ReadDirectoryHandler = Callable[[ServerRequestContext[Any, Any], ReadDirectoryParams], Awaitable[ReadDirectoryResult]]
_ParamsT = TypeVar("_ParamsT")
_ResultT = TypeVar("_ResultT", bound=CacheableResult)

_INVALID_RESULT = "Handler returned an invalid result"


class Skills(Extension):
    """The Skills extension: serve `skills/list`, `skills/get`, and directory reads.

    Pass one or more directories to serve their skills and files. `Skills(*sources)` is short
    for `Skills(SkillCatalog(*sources))`, so it takes any source a `SkillCatalog` does.

    Or pass handlers, and register the files as resources yourself. In that case
    `list_skills` and `get_skill` are required; a server MUST answer both per
    SEP-2640, whether or not a skill appears in the listing. `read_directory`
    is optional — supplying it advertises the `directoryRead` capability
    setting and serves `resources/directory/read`; omitting it advertises
    neither. Handlers run per request, so a catalog that changes over time
    (or is too large to enumerate) can return a partial or empty listing.

    Handler error contract: raise `MCPError` to return a specific error to the
    caller (e.g. `INVALID_PARAMS` from `get_skill` for a URI it doesn't serve).
    A result that isn't SEP-2640 conformant is caught here and reported as
    `INTERNAL_ERROR` — a server fault, not the caller's bad params.
    """

    identifier = EXTENSION_ID

    @overload
    def __init__(self, *sources: SkillSource) -> None: ...

    @overload
    def __init__(
        self,
        *,
        list_skills: ListSkillsHandler,
        get_skill: GetSkillHandler,
        read_directory: ReadDirectoryHandler | None = None,
    ) -> None: ...

    def __init__(
        self,
        *sources: SkillSource,
        list_skills: ListSkillsHandler | None = None,
        get_skill: GetSkillHandler | None = None,
        read_directory: ReadDirectoryHandler | None = None,
    ) -> None:
        self._resources: list[ResourceBinding] = []
        if sources:
            if list_skills or get_skill or read_directory:
                raise TypeError("Skills() takes sources or handlers, but not both")
            first, *rest = sources
            catalog = first if isinstance(first, SkillCatalog) and not rest else SkillCatalog(*sources)
            list_skills, get_skill, read_directory = catalog.list_skills, catalog.get_skill, catalog.read_directory
            self._resources = list(map(_bind, catalog.resources.values(), catalog.files.values()))
        elif list_skills is None or get_skill is None:
            raise TypeError("Skills() needs a directory of skills, or both list_skills and get_skill")
        self._list_skills = list_skills
        self._get_skill = get_skill
        self._read_directory = read_directory

    def settings(self) -> dict[str, Any]:
        return {"directoryRead": True} if self._read_directory is not None else {}

    def resources(self) -> Sequence[ResourceBinding]:
        return self._resources

    def methods(self) -> Sequence[MethodBinding]:
        bindings = [
            MethodBinding(METHOD_LIST, ListSkillsParams, self._handle_list),
            MethodBinding(METHOD_GET, GetSkillParams, self._handle_get),
        ]
        if self._read_directory is not None:
            bindings.append(MethodBinding(METHOD_READ_DIRECTORY, ReadDirectoryParams, self._handle_read_directory))
        return bindings

    async def _handle_list(self, ctx: ServerRequestContext[Any, Any], params: ListSkillsParams) -> HandlerResult:
        result = await _checked(ListSkillsResult, self._list_skills, ctx, params)
        return _finalize_cacheable(result, ctx.protocol_version)

    async def _handle_get(self, ctx: ServerRequestContext[Any, Any], params: GetSkillParams) -> HandlerResult:
        _require_skill_md_uri(params.uri)
        result = await _checked(GetSkillResult, self._get_skill, ctx, params)
        if result.skill.uri != params.uri:
            raise MCPError(code=INTERNAL_ERROR, message=_INVALID_RESULT)
        return _finalize_cacheable(result, ctx.protocol_version)

    async def _handle_read_directory(
        self, ctx: ServerRequestContext[Any, Any], params: ReadDirectoryParams
    ) -> HandlerResult:
        assert self._read_directory is not None
        _require_directory_uri(params.uri)
        result = await _checked(ReadDirectoryResult, self._read_directory, ctx, params)
        try:
            validate_directory_result(params.uri, result)
        except ValueError:
            raise MCPError(code=INTERNAL_ERROR, message=_INVALID_RESULT) from None
        return _finalize_cacheable(result, ctx.protocol_version)


def _bind(resource: Resource, content: str | bytes) -> ResourceBinding:
    fields = resource.model_dump(include={"uri", "name", "description", "mime_type"})
    if isinstance(content, str):
        return ResourceBinding(TextResource(text=content, **fields))
    return ResourceBinding(BinaryResource(data=content, **fields))


async def _checked(
    result_type: type[_ResultT],
    handler: Callable[[ServerRequestContext[Any, Any], _ParamsT], Awaitable[_ResultT]],
    ctx: ServerRequestContext[Any, Any],
    params: _ParamsT,
) -> _ResultT:
    """Call a handler and re-validate its result, reporting a non-conformant one as `INTERNAL_ERROR`.

    The result models validate on construction, so a handler that builds a bad one raises
    `ValidationError` here: a server fault, not the framework's default Invalid params for a bad
    request body. They also stay mutable, so the outbound payload is re-validated too.
    """
    try:
        result = await handler(ctx, params)
        result_type.model_validate(result.model_dump())
    except ValidationError:
        raise MCPError(code=INTERNAL_ERROR, message=_INVALID_RESULT) from None
    return result


def _require_skill_md_uri(uri: str) -> None:
    try:
        skill_name_from_uri(uri)
    except ValueError as exc:
        raise MCPError(code=INVALID_PARAMS, message=str(exc)) from exc


def _require_directory_uri(uri: str) -> None:
    try:
        parse_directory_uri(uri)
    except ValueError as exc:
        raise MCPError(code=INVALID_PARAMS, message=str(exc)) from exc


def _finalize_cacheable(result: CacheableResult, protocol_version: str) -> HandlerResult:
    """Gate SEP-2549's `ttlMs`/`cacheScope` to protocol version 2026-07-28+.

    `skills/list`, `skills/get` and `resources/directory/read` are extension methods, so — unlike a core spec
    method — the runner's per-version surface sieve never runs on their results;
    nothing else strips these fields for a legacy connection. `CacheableResult`
    defaults to `cache_scope="private"`, keeping user-specific entries out of shared caches.
    """
    if protocol_version in MODERN_PROTOCOL_VERSIONS:
        return result
    dumped = result.model_dump(by_alias=True, mode="json", exclude_none=True)
    dumped.pop("ttlMs", None)
    dumped.pop("cacheScope", None)
    return dumped
