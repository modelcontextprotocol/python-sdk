"""The Skills extension (`io.modelcontextprotocol/skills`, SEP-2640).

Provisional: the extension is in Beta, so this API may change in a 2.x minor release.

SEP-2640 defines a convention for serving Agent Skills over MCP using the
Resources primitive: a skill is a directory of files, conventionally exposed
under the `skill://` scheme, and enumerated and fetched through two required
methods (`skills/list`, `skills/get`) plus one optional one
(`resources/directory/read`). See
https://github.com/modelcontextprotocol/modelcontextprotocol/pull/2640.

To serve a directory of skills:

    mcp = MCPServer("Bookshop", extensions=[Skills(Path(__file__).parent / "skills")])
"""

from __future__ import annotations

import base64
import logging
from collections.abc import Awaitable, Callable, Mapping, Sequence
from typing import Any, TypeVar, overload
from urllib.parse import unquote

from mcp_types import (
    BlobResourceContents,
    ReadResourceRequestParams,
    ReadResourceResult,
    Resource,
    TextResourceContents,
)
from mcp_types.jsonrpc import INTERNAL_ERROR, INVALID_PARAMS

from mcp.extensions.skills.catalog import SkillCatalog, SkillDefinition, SkillSource
from mcp.extensions.skills.types import (
    EXTENSION_ID,
    GET_SKILL,
    LIST_SKILLS,
    READ_RESOURCE_DIRECTORY,
    GetSkillRequestParams,
    GetSkillResult,
    ListSkillsRequestParams,
    ListSkillsResult,
    ReadResourceDirectoryRequestParams,
    ReadResourceDirectoryResult,
    parse_directory_uri,
    skill_name_from_uri,
    validate_directory_result,
)
from mcp.server.context import ServerRequestContext
from mcp.server.extension import MethodBinding, ResourceBinding, ResourceProvider
from mcp.server.mcpserver.resources import BinaryResource, TextResource
from mcp.shared.exceptions import MCPError

__all__ = ["SkillDefinition", "Skills"]

logger = logging.getLogger(__name__)

ListSkillsHandler = Callable[[ServerRequestContext[Any, Any], ListSkillsRequestParams], Awaitable[ListSkillsResult]]
GetSkillHandler = Callable[[ServerRequestContext[Any, Any], GetSkillRequestParams], Awaitable[GetSkillResult]]
ReadDirectoryHandler = Callable[
    [ServerRequestContext[Any, Any], ReadResourceDirectoryRequestParams], Awaitable[ReadResourceDirectoryResult]
]
GetCatalog = Callable[[ServerRequestContext[Any, Any]], Awaitable[SkillCatalog]]
_T = TypeVar("_T")

_INVALID_RESULT = "Handler returned an invalid result"


class Skills(ResourceProvider):
    """The Skills extension: serve `skills/list`, `skills/get`, and directory reads.

    Pass the directories or `SkillDefinition` objects to serve. `Skills(*sources)` is short
    for `Skills(SkillCatalog(*sources))`, so it takes the same sources and raises the same errors.

    To choose the skills for each request, pass `get_catalog`, an async function that takes the
    request context and returns a `SkillCatalog`. The server calls it for the three methods above,
    for `resources/list`, and for `resources/read` of a `skill://` URI.

    Or pass handlers, and register the files as resources yourself. In that case
    `list_skills` and `get_skill` are required; a server MUST answer both per
    SEP-2640, whether or not a skill appears in the listing. `read_directory`
    is optional — supplying it advertises the `directoryRead` capability
    setting and serves `resources/directory/read`; omitting it advertises
    neither. Handlers run on every request. `list_skills` may return a partial or
    empty list, for example when there are too many skills to list.

    In a handler, raise `MCPError` to return a specific error to the
    caller (e.g. `INVALID_PARAMS` from `get_skill` for a URI it doesn't serve).
    If a handler's result doesn't conform to SEP-2640, the caller gets `INTERNAL_ERROR`.
    """

    identifier = EXTENSION_ID

    @overload
    def __init__(self, source: SkillSource, /, *sources: SkillSource) -> None: ...

    @overload
    def __init__(self, *, get_catalog: GetCatalog) -> None: ...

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
        get_catalog: GetCatalog | None = None,
        list_skills: ListSkillsHandler | None = None,
        get_skill: GetSkillHandler | None = None,
        read_directory: ReadDirectoryHandler | None = None,
    ) -> None:
        if sum(map(bool, (sources, get_catalog, list_skills or get_skill or read_directory))) != 1:
            raise TypeError("Skills() takes exactly one of: sources (such as a directory), get_catalog, or handlers")
        # With `sources`, `resources()` registers the files.
        # With `get_catalog`, `list_resources` and `read_resource` serve them.
        self._get_catalog = get_catalog
        self._resources: list[ResourceBinding] = []
        if sources:
            first, *rest = sources
            catalog = first if isinstance(first, SkillCatalog) and not rest else SkillCatalog(*sources)
            self._resources = [_resource_binding(catalog, uri) for uri in catalog.resources]
            get_catalog = _always(catalog)
        if get_catalog is not None:
            handlers = _CatalogHandlers(get_catalog)
            list_skills, get_skill, read_directory = handlers.list_skills, handlers.get_skill, handlers.read_directory
        elif list_skills is None or get_skill is None:
            raise TypeError("Skills() needs both list_skills and get_skill")
        self._list_skills = list_skills
        self._get_skill = get_skill
        self._read_directory = read_directory

    def settings(self) -> dict[str, Any]:
        return {"directoryRead": True} if self._read_directory is not None else {}

    def resources(self) -> Sequence[ResourceBinding]:
        return self._resources

    def methods(self) -> Sequence[MethodBinding]:
        bindings = [LIST_SKILLS.server_binding(self._list_skills), GET_SKILL.server_binding(self._handle_get)]
        if self._read_directory is not None:
            bindings.append(READ_RESOURCE_DIRECTORY.server_binding(self._handle_read_directory))
        return bindings

    async def list_resources(self, ctx: ServerRequestContext[Any, Any]) -> Sequence[Resource] | None:
        if self._get_catalog is None:
            return None
        catalog = await self._get_catalog(ctx)
        return list(catalog.resources.values())

    async def read_resource(
        self, ctx: ServerRequestContext[Any, Any], params: ReadResourceRequestParams
    ) -> ReadResourceResult | None:
        if self._get_catalog is None or not params.uri.startswith("skill://"):
            return None
        catalog = await self._get_catalog(ctx)
        if params.uri not in catalog.resources:
            return None
        return ReadResourceResult(contents=[_resource_contents(catalog, params.uri)])

    async def _handle_get(self, ctx: ServerRequestContext[Any, Any], params: GetSkillRequestParams) -> GetSkillResult:
        _require_skill_md_uri(params.uri)
        result = await self._get_skill(ctx, params)
        if result.skill.uri != params.uri:
            logger.error("get_skill returned %r for %r", result.skill.uri, params.uri)
            raise MCPError(code=INTERNAL_ERROR, message=_INVALID_RESULT)
        return result

    async def _handle_read_directory(
        self, ctx: ServerRequestContext[Any, Any], params: ReadResourceDirectoryRequestParams
    ) -> ReadResourceDirectoryResult:
        assert self._read_directory is not None
        _require_directory_uri(params.uri)
        result = await self._read_directory(ctx, params)
        try:
            validate_directory_result(params.uri, result)
        except ValueError:
            logger.exception("read_directory returned an invalid result")
            raise MCPError(code=INTERNAL_ERROR, message=_INVALID_RESULT) from None
        return result


class _CatalogHandlers:
    def __init__(self, get_catalog: GetCatalog) -> None:
        self._get_catalog = get_catalog

    async def list_skills(
        self, ctx: ServerRequestContext[Any, Any], params: ListSkillsRequestParams
    ) -> ListSkillsResult:
        catalog = await self._get_catalog(ctx)
        return ListSkillsResult(skills=list(catalog.skills.values()))

    async def get_skill(self, ctx: ServerRequestContext[Any, Any], params: GetSkillRequestParams) -> GetSkillResult:
        catalog = await self._get_catalog(ctx)
        return GetSkillResult(skill=_lookup(catalog.skills, "skill", params.uri))

    async def read_directory(
        self, ctx: ServerRequestContext[Any, Any], params: ReadResourceDirectoryRequestParams
    ) -> ReadResourceDirectoryResult:
        catalog = await self._get_catalog(ctx)
        return ReadResourceDirectoryResult(resources=list(_lookup(catalog.directories, "directory", params.uri)))


def _always(catalog: SkillCatalog) -> GetCatalog:
    async def get_catalog(ctx: ServerRequestContext[Any, Any]) -> SkillCatalog:
        return catalog

    return get_catalog


def _file_content(catalog: SkillCatalog, uri: str) -> str | bytes:
    return catalog.files[unquote(uri.removeprefix("skill://"))]


def _resource_binding(catalog: SkillCatalog, uri: str) -> ResourceBinding:
    content = _file_content(catalog, uri)
    fields = catalog.resources[uri].model_dump(include={"uri", "name", "description", "mime_type"})
    if isinstance(content, str):
        return ResourceBinding(TextResource(text=content, **fields))
    return ResourceBinding(BinaryResource(data=content, **fields))


def _resource_contents(catalog: SkillCatalog, uri: str) -> TextResourceContents | BlobResourceContents:
    content = _file_content(catalog, uri)
    mime_type = catalog.resources[uri].mime_type
    if isinstance(content, str):
        return TextResourceContents(uri=uri, mime_type=mime_type, text=content)
    return BlobResourceContents(uri=uri, mime_type=mime_type, blob=base64.b64encode(content).decode())


def _lookup(items: Mapping[str, _T], kind: str, uri: str) -> _T:
    if uri not in items:
        raise MCPError(code=INVALID_PARAMS, message=f"Unknown {kind}: {uri}", data={"uri": uri})
    return items[uri]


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
