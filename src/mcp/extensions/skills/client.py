"""Client-side Skills extension (SEP-2640).

Provisional: the extension is in Beta, so this API may change in a 2.x minor release.

`SkillsClientExtension` is an opt-in `ClientExtension` for talking
to a server that serves skills. Register it with `Client(extensions=[SkillsClientExtension()])`,
then call `client.extension(SkillsClientExtension)` to get a `SkillsClient` for that connection:

    async with Client("http://localhost:8000/mcp", extensions=[SkillsClientExtension()]) as client:
        result = await client.extension(SkillsClientExtension).list_skills()
        for skill in result.skills:
            print(skill.uri, skill.frontmatter["description"])
"""

from __future__ import annotations

import base64
import logging
from dataclasses import dataclass, field
from typing import Any, TypeVar

from mcp_types import (
    CacheableResult,
    PaginatedResult,
    ReadResourceResult,
    RequestParamsMeta,
    Resource,
    TextResourceContents,
)
from pydantic import ValidationError

from mcp import Method
from mcp.client.client import Client
from mcp.client.extension import ClientExtension
from mcp.extensions.skills._verification import SkillVerificationError, resolve_file, verify_file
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
    Skill,
    validate_directory_result,
)

__all__ = ["SkillFile", "SkillVerificationError", "SkillsClient", "SkillsClientExtension", "verify_file"]

logger = logging.getLogger(__name__)

_MAX_PAGES = 100

_PageT = TypeVar("_PageT", ListSkillsResult, ReadResourceDirectoryResult)


class _UncheckedPage(PaginatedResult, CacheableResult):
    skills: list[Any]


_LIST_UNCHECKED = Method(LIST_SKILLS.name, ListSkillsRequestParams, _UncheckedPage)


def _drop_invalid_skills(page: _UncheckedPage) -> ListSkillsResult:
    skills: list[Skill] = []
    first_error: ValidationError | None = None
    for entry in page.skills:
        try:
            skills.append(Skill.model_validate(entry, by_name=False))
        except ValidationError as exc:
            first_error = first_error or exc
    if first_error:
        logger.warning("Ignoring %d invalid skill(s). First error: %s", len(page.skills) - len(skills), first_error)
    return ListSkillsResult(skills=skills, **page.model_dump(exclude={"skills"}, exclude_unset=True))


def _merge_pages(pages: list[_PageT], **entries: list[Skill] | list[Resource]) -> _PageT:
    """Copy the first page with `entries`, the shortest `ttl_ms`, and a private `cache_scope` if any page has one."""
    merged = pages[0].model_copy(update={**entries, "next_cursor": None})
    # Assign a hint only where pages disagree, so one the server never sent stays out of `model_fields_set`.
    for page in pages[1:]:
        if page.ttl_ms < merged.ttl_ms:
            merged.ttl_ms = page.ttl_ms
        if page.cache_scope != merged.cache_scope:
            merged.cache_scope = "private"
    return merged


@dataclass(frozen=True, kw_only=True)
class SkillFile:
    """One of a skill's files, as returned by `SkillsClient.read_file`."""

    uri: str
    """The file's resource URI."""
    content: bytes = field(repr=False)
    """The file's bytes, whether the server sent text or a blob."""
    mime_type: str | None = None
    """The MIME type the server sent. It is not verified."""

    @property
    def text(self) -> str:
        """The content as UTF-8 text, without any byte order mark.

        Raises:
            UnicodeDecodeError: If the file is not UTF-8.
        """
        return self.content.decode("utf-8-sig")


def _decode_file(uri: str, result: ReadResourceResult) -> SkillFile:
    try:
        [item] = [item for item in result.contents if item.uri == uri]
        if isinstance(item, TextResourceContents):
            content = item.text.encode("utf-8")
        else:
            content = base64.b64decode("".join(item.blob.split()), validate=True)
    except ValueError as exc:
        raise SkillVerificationError(f"server did not return exactly one valid text or blob item for {uri!r}") from exc
    return SkillFile(uri=uri, content=content, mime_type=item.mime_type)


class SkillsClientExtension(ClientExtension):
    """The client-side Skills extension.

    Provisional: may change in a 2.x minor release.

    Pass an instance to `Client(extensions=[SkillsClientExtension()])` — this advertises
    `io.modelcontextprotocol/skills` under the client's capabilities — and call
    `client.extension(SkillsClientExtension)` once connected to get a `SkillsClient`.
    """

    identifier = EXTENSION_ID

    def bind(self, client: Client) -> SkillsClient:
        """Return a `SkillsClient` for `client`."""
        return SkillsClient(client)


class SkillsClient:
    """Lists a connected server's skills and reads their files.

    Provisional: may change in a 2.x minor release.

    Obtain it from `client.extension(SkillsClientExtension)`. `list_skills`,
    `get_skill`, and `read_directory` check that the server advertises the
    extension and validate its response against the SEP-2640 conformance rules
    before returning; `list_skills` and `read_directory` also fetch every page.
    `read_file` downloads one of a skill's files and verifies it.
    """

    def __init__(self, client: Client) -> None:
        self._client = client

    def _require_extension(self, *, directory_read: bool = False) -> None:
        settings = (self._client.server_capabilities.extensions or {}).get(EXTENSION_ID)
        if settings is None:
            raise ValueError(f"server does not advertise the {EXTENSION_ID!r} extension")
        if directory_read and not settings.get("directoryRead"):
            raise ValueError(f"server does not advertise {EXTENSION_ID!r}'s directoryRead setting")

    async def list_skills(
        self, *, cursor: str | None = None, meta: RequestParamsMeta | None = None
    ) -> ListSkillsResult:
        """Fetch every page of `skills/list`. Invalid entries are left out, with a logged warning.

        If a skill appears on more than one page, only its first entry is kept. The result has the first
        page's `meta` and the shortest `ttl_ms`. Its `cache_scope` is `"private"` if any page's is.

        Raises:
            ValueError: If the server doesn't advertise the Skills extension, a page is malformed,
                it repeats a pagination cursor, or it has over 100 pages.
            MCPError: If the server returns an error response.
        """
        self._require_extension()
        pages: list[ListSkillsResult] = []
        skills: list[Skill] = []
        seen_cursors: set[str] = {cursor} if cursor is not None else set()
        seen_uris: set[str] = set()
        for _ in range(_MAX_PAGES):
            params = ListSkillsRequestParams(cursor=cursor, _meta=meta)
            page = _drop_invalid_skills(await self._client.request(_LIST_UNCHECKED, params))
            # A server stuck repeating its cursor is a loop; catch that before the content checks.
            if page.next_cursor is not None and page.next_cursor in seen_cursors:
                raise ValueError(f"server repeated skills/list pagination cursor {page.next_cursor!r}")
            # A catalog that changes between page fetches can legitimately repeat a skill across
            # pages; keep the first occurrence rather than treating it as an error.
            for skill in page.skills:
                if skill.uri not in seen_uris:
                    seen_uris.add(skill.uri)
                    skills.append(skill)
            pages.append(page)
            if page.next_cursor is None:
                return _merge_pages(pages, skills=skills)
            seen_cursors.add(page.next_cursor)
            cursor = page.next_cursor
        raise ValueError(f"skills/list has more than {_MAX_PAGES} pages")

    async def get_skill(self, uri: str, *, meta: RequestParamsMeta | None = None) -> GetSkillResult:
        """Call `skills/get` for `uri` and validate the result.

        Unlike `list_skills`, this succeeds for a skill absent from any listing —
        per SEP-2640, a server MUST answer `skills/get` for every skill it serves.

        Raises:
            ValueError: If the server doesn't advertise the Skills extension, its
                response names a different skill, or the skill is not conformant.
            MCPError: If the server returns an error response, such as `-32602`
                for a URI it does not serve.
        """
        self._require_extension()
        # Parsing `GetSkillResult` validates the skill, but can't check that it is the one requested.
        result = await self._client.request(GET_SKILL, GetSkillRequestParams(uri=uri, _meta=meta))
        if result.skill.uri != uri:
            raise ValueError(f"server returned skill {result.skill.uri!r} for requested {uri!r}")
        return result

    async def read_file(
        self,
        skill: Skill,
        path: str = "SKILL.md",
        *,
        allow_dynamic: bool = False,
        meta: RequestParamsMeta | None = None,
    ) -> SkillFile:
        """Download one of a skill's files and verify it against the skill's entry.

        Reading `SKILL.md` needs the `mcp[skills]` extra.

        Args:
            skill: The entry this server returned from `list_skills` or `get_skill`.
            path: The file's path within the skill, a link to it from `SKILL.md`, or its full URI.
            allow_dynamic: Accept a `"dynamic"` skill, whose files have no size or digest to check.
            meta: Additional metadata for the request.

        Raises:
            SkillVerificationError: If the entry doesn't list the file, or the file doesn't match it.
            MCPError: If the server returns an error response.
        """
        uri = resolve_file(skill, path, allow_dynamic=allow_dynamic)
        # A cached response could be older than the entry, and would then fail verification.
        result = await self._client.read_resource(uri, meta=meta, cache_mode="bypass")
        file = _decode_file(uri, result)
        verify_file(skill, path, file.content, allow_dynamic=allow_dynamic)
        return file

    async def read_directory(
        self, uri: str, *, cursor: str | None = None, meta: RequestParamsMeta | None = None
    ) -> ReadResourceDirectoryResult:
        """Fetch every page of `resources/directory/read` for `uri`.

        If a resource appears on more than one page, only the first is kept. The result has the first
        page's `meta` and the shortest `ttl_ms`. Its `cache_scope` is `"private"` if any page's is.

        Raises:
            ValueError: If the server doesn't advertise the `directoryRead` setting, its response
                is not a valid child listing of `uri`, it repeats a pagination cursor, or it has over 100 pages.
            MCPError: If the server returns an error response.
        """
        self._require_extension(directory_read=True)
        pages: list[ReadResourceDirectoryResult] = []
        resources: list[Resource] = []
        seen_cursors: set[str] = {cursor} if cursor is not None else set()
        seen_uris: set[str] = set()
        for _ in range(_MAX_PAGES):
            params = ReadResourceDirectoryRequestParams(uri=uri, cursor=cursor, _meta=meta)
            page = await self._client.request(READ_RESOURCE_DIRECTORY, params)
            # A server stuck repeating its cursor is a loop; catch that before the content checks.
            if page.next_cursor is not None and page.next_cursor in seen_cursors:
                raise ValueError(f"server repeated resources/directory/read pagination cursor {page.next_cursor!r}")
            validate_directory_result(uri, page)
            # A changing directory can legitimately repeat a child across pages; keep the first.
            for resource in page.resources:
                if resource.uri not in seen_uris:
                    seen_uris.add(resource.uri)
                    resources.append(resource)
            pages.append(page)
            if page.next_cursor is None:
                return _merge_pages(pages, resources=resources)
            seen_cursors.add(page.next_cursor)
            cursor = page.next_cursor
        raise ValueError(f"resources/directory/read has more than {_MAX_PAGES} pages")
