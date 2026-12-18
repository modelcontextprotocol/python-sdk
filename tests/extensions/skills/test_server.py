"""Tests for the Skills extension (`io.modelcontextprotocol/skills`, SEP-2640).

`mcp.extensions.skills.types`'s validators are unit-tested in `test_types.py`; this
file covers this module's own wiring: request dispatch, capability advertisement, the
`skills/get`/`resources/directory/read` URI checks the extension performs itself before
calling the handler, and the cache fields on each protocol version.
"""

from typing import Any

import pytest
from inline_snapshot import snapshot
from mcp_types import INTERNAL_ERROR, INVALID_PARAMS, METHOD_NOT_FOUND, Request, Resource, TextResourceContents
from pydantic import BaseModel, ConfigDict

from mcp import Method
from mcp.client.client import Client
from mcp.extensions.skills.client import SkillsClientExtension
from mcp.extensions.skills.server import Skills
from mcp.extensions.skills.types import (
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
    SkillResource,
)
from mcp.server.context import ServerRequestContext
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.resources import TextResource
from mcp.shared.exceptions import MCPError
from mcp.shared.uri_template import DEFAULT_MAX_URI_LENGTH

pytestmark = pytest.mark.anyio


class _RawResult(BaseModel):
    """Captures every wire field, typed, so assertions can inspect fields our own
    `ListSkillsResult` model doesn't declare being absent (there are none) or present."""

    model_config = ConfigDict(extra="allow")


_DIGEST = "sha256:" + "a" * 64
_SKILL_URI = "skill://git-workflow/SKILL.md"


def _git_workflow_skill() -> Skill:
    return Skill(
        uri=_SKILL_URI,
        frontmatter={"name": "git-workflow", "description": "Follow this team's Git conventions"},
        resources=[SkillResource(uri=_SKILL_URI, digest=_DIGEST, size=10)],
    )


async def _list_skills(ctx: ServerRequestContext[Any, Any], params: ListSkillsRequestParams) -> ListSkillsResult:
    return ListSkillsResult(skills=[_git_workflow_skill()])


async def _get_skill(ctx: ServerRequestContext[Any, Any], params: GetSkillRequestParams) -> GetSkillResult:
    if params.uri != _SKILL_URI:
        raise MCPError(code=INVALID_PARAMS, message="unknown skill")
    return GetSkillResult(skill=_git_workflow_skill())


async def _read_directory(
    ctx: ServerRequestContext[Any, Any], params: ReadResourceDirectoryRequestParams
) -> ReadResourceDirectoryResult:
    return ReadResourceDirectoryResult(
        resources=[Resource(uri="skill://git-workflow/references", name="references", mime_type="inode/directory")]
    )


def _raw(method: Method[Any, Any]) -> Method[Any, _RawResult]:
    return Method(method.name, method.params_type, _RawResult)


def _server(*, with_directory_read: bool = False) -> MCPServer:
    return MCPServer(
        "catalog",
        extensions=[
            Skills(
                list_skills=_list_skills,
                get_skill=_get_skill,
                read_directory=_read_directory if with_directory_read else None,
            )
        ],
    )


async def test_skills_list_returns_the_handlers_skills() -> None:
    async with Client(_server(), mode="2026-07-28") as client:
        result = await client.request(LIST_SKILLS, ListSkillsRequestParams())
    assert [s.uri for s in result.skills] == [_SKILL_URI]


async def test_skills_list_may_return_an_empty_result() -> None:
    """SEP-2640 Enumeration: the result MAY be empty."""

    async def empty(ctx: ServerRequestContext[Any, Any], params: ListSkillsRequestParams) -> ListSkillsResult:
        return ListSkillsResult(skills=[])

    server = MCPServer("catalog", extensions=[Skills(list_skills=empty, get_skill=_get_skill)])
    async with Client(server, mode="2026-07-28") as client:
        result = await client.request(LIST_SKILLS, ListSkillsRequestParams())
    assert result.skills == []


async def test_skills_list_defaults_to_private_cache_scope_on_the_2026_07_28_wire() -> None:
    """SDK-defined: an unset cache scope stays private, as on core cacheable results."""
    async with Client(_server(), mode="2026-07-28") as client:
        raw = await client.request(_raw(LIST_SKILLS), ListSkillsRequestParams())
    extra = raw.model_extra or {}
    assert extra["cacheScope"] == "private"
    assert extra["ttlMs"] == 0


async def test_skills_list_omits_cache_fields_on_a_legacy_wire() -> None:
    """SEP-2549: results have no `ttlMs` or `cacheScope` before 2026-07-28."""
    async with Client(_server(), mode="legacy") as client:
        raw = await client.request(_raw(LIST_SKILLS), ListSkillsRequestParams())
    extra = raw.model_extra or {}
    assert "cacheScope" not in extra
    assert "ttlMs" not in extra


async def test_skills_list_handler_setting_cache_scope_explicitly_is_not_overridden() -> None:
    async def public_list(ctx: ServerRequestContext[Any, Any], params: ListSkillsRequestParams) -> ListSkillsResult:
        return ListSkillsResult(skills=[_git_workflow_skill()], cache_scope="public")

    server = MCPServer("catalog", extensions=[Skills(list_skills=public_list, get_skill=_get_skill)])
    async with Client(server, mode="2026-07-28") as client:
        raw = await client.request(_raw(LIST_SKILLS), ListSkillsRequestParams())
    extra = raw.model_extra or {}
    assert extra["cacheScope"] == "public"


async def test_skills_list_with_a_ttl_stays_private_when_scope_is_unset() -> None:
    """SDK-defined: a fresh user-specific listing must not become shareable by default."""

    async def private_list(ctx: ServerRequestContext[Any, Any], params: ListSkillsRequestParams) -> ListSkillsResult:
        return ListSkillsResult(skills=[_git_workflow_skill()], ttl_ms=60_000)

    server = MCPServer("catalog", extensions=[Skills(list_skills=private_list, get_skill=_get_skill)])
    async with Client(server, mode="2026-07-28") as client:
        raw = await client.request(_raw(LIST_SKILLS), ListSkillsRequestParams())
    extra = raw.model_extra or {}
    assert (extra["ttlMs"], extra["cacheScope"]) == (60_000, "private")


async def test_skills_list_rejects_a_handler_result_with_an_invalid_skill() -> None:
    """SDK-defined: a `list_skills` handler bug (a non-conformant skill entry) is caught
    before it reaches the client, as an Internal error — the fault is the server's, not the
    caller's params — rather than a silently non-conformant listing."""

    async def bad_list(ctx: ServerRequestContext[Any, Any], params: ListSkillsRequestParams) -> ListSkillsResult:
        return ListSkillsResult(
            skills=[Skill(uri=_SKILL_URI, frontmatter={"name": "git-workflow", "description": "d"}, resources=[])]
        )

    server = MCPServer("catalog", extensions=[Skills(list_skills=bad_list, get_skill=_get_skill)])
    async with Client(server) as client:
        with pytest.raises(MCPError) as exc_info:
            await client.request(LIST_SKILLS, ListSkillsRequestParams())
    assert exc_info.value.code == INTERNAL_ERROR


async def test_skills_list_rejects_a_skill_mutated_after_the_result_is_built() -> None:
    """SDK-defined: the value models validate on construction but stay mutable. A handler that
    builds a valid result and then mutates a skill in place must not slip a non-conformant
    listing past the server — the outbound payload is re-validated, so this is an Internal error."""

    async def mutating_list(ctx: ServerRequestContext[Any, Any], params: ListSkillsRequestParams) -> ListSkillsResult:
        result = ListSkillsResult(skills=[_git_workflow_skill()])
        result.skills[0].frontmatter["name"] = "not the uri name"
        return result

    server = MCPServer("catalog", extensions=[Skills(list_skills=mutating_list, get_skill=_get_skill)])
    async with Client(server) as client:
        with pytest.raises(MCPError) as exc_info:
            await client.request(LIST_SKILLS, ListSkillsRequestParams())
    assert exc_info.value.code == INTERNAL_ERROR


async def test_skills_list_sends_skill_meta_as_underscore_meta() -> None:
    """ext-skills#157: a skill's optional metadata crosses the wire as `_meta`, not `meta`."""

    async def with_meta(ctx: ServerRequestContext[Any, Any], params: ListSkillsRequestParams) -> ListSkillsResult:
        skill = _git_workflow_skill().model_copy(update={"meta": {"example.com/owner": "platform"}})
        return ListSkillsResult(skills=[skill])

    server = MCPServer("catalog", extensions=[Skills(list_skills=with_meta, get_skill=_get_skill)])
    async with Client(server, mode="2026-07-28") as client:
        raw = await client.request(_raw(LIST_SKILLS), ListSkillsRequestParams())
    extra = raw.model_extra or {}
    assert extra["skills"][0]["_meta"] == {"example.com/owner": "platform"}


async def test_skills_get_returns_the_matching_skill() -> None:
    async with Client(_server()) as client:
        result = await client.request(GET_SKILL, GetSkillRequestParams(uri=_SKILL_URI))
    assert result.skill.uri == _SKILL_URI


async def test_skills_get_defaults_to_private_cache_scope_on_the_2026_07_28_wire() -> None:
    """SDK-defined: skills/get uses the same private cache default as skills/list."""
    async with Client(_server(), mode="2026-07-28") as client:
        raw = await client.request(_raw(GET_SKILL), GetSkillRequestParams(uri=_SKILL_URI))
    extra = raw.model_extra or {}
    assert extra["cacheScope"] == "private"
    assert extra["ttlMs"] == 0


async def test_skills_get_omits_cache_fields_on_a_legacy_wire() -> None:
    """SEP-2549: results have no `ttlMs` or `cacheScope` before 2026-07-28."""
    async with Client(_server(), mode="legacy") as client:
        raw = await client.request(_raw(GET_SKILL), GetSkillRequestParams(uri=_SKILL_URI))
    extra = raw.model_extra or {}
    assert "cacheScope" not in extra
    assert "ttlMs" not in extra


async def test_skills_get_answers_for_a_skill_absent_from_the_listing() -> None:
    """SEP-2640 Retrieval: a server MUST answer for every skill it serves, whether or not
    that skill appears in `skills/list`."""

    async def list_without_it(ctx: ServerRequestContext[Any, Any], params: ListSkillsRequestParams) -> ListSkillsResult:
        return ListSkillsResult(skills=[])

    server = MCPServer("catalog", extensions=[Skills(list_skills=list_without_it, get_skill=_get_skill)])
    async with Client(server) as client:
        listing = await client.request(LIST_SKILLS, ListSkillsRequestParams())
        result = await client.request(GET_SKILL, GetSkillRequestParams(uri=_SKILL_URI))
    assert listing.skills == []
    assert result.skill.uri == _SKILL_URI


async def test_skills_get_rejects_an_unknown_uri_with_invalid_params() -> None:
    """SEP-2640 Retrieval: an unknown skill URI MUST be rejected with -32602 (Invalid params)."""
    async with Client(_server()) as client:
        with pytest.raises(MCPError) as exc_info:
            await client.request(GET_SKILL, GetSkillRequestParams(uri="skill://other/SKILL.md"))
    assert exc_info.value.code == INVALID_PARAMS


async def test_skills_get_rejects_a_uri_that_does_not_end_in_skill_md() -> None:
    async with Client(_server()) as client:
        with pytest.raises(MCPError) as exc_info:
            await client.request(GET_SKILL, GetSkillRequestParams(uri="skill://git-workflow/README.md"))
    assert exc_info.value.code == INVALID_PARAMS


async def test_skills_get_rejects_a_handler_that_returns_a_mismatched_uri() -> None:
    """SDK-defined: a `get_skill` handler bug (returning the wrong skill) is caught before
    it reaches the client, as an Internal error rather than a silently wrong answer."""

    async def wrong_skill(ctx: ServerRequestContext[Any, Any], params: GetSkillRequestParams) -> GetSkillResult:
        return GetSkillResult(skill=_git_workflow_skill())

    server = MCPServer("catalog", extensions=[Skills(list_skills=_list_skills, get_skill=wrong_skill)])
    async with Client(server) as client:
        with pytest.raises(MCPError) as exc_info:
            await client.request(GET_SKILL, GetSkillRequestParams(uri="skill://other/SKILL.md"))
    assert exc_info.value.code == INTERNAL_ERROR


async def test_skills_get_rejects_a_matching_but_non_conformant_skill() -> None:
    """SDK-defined: a `get_skill` handler bug (a non-conformant skill body, distinct from a
    URI mismatch) is caught the same way, as an Internal error."""

    async def bad_skill(ctx: ServerRequestContext[Any, Any], params: GetSkillRequestParams) -> GetSkillResult:
        return GetSkillResult(
            skill=Skill(uri=params.uri, frontmatter={"name": "git-workflow", "description": "d"}, resources=[])
        )

    server = MCPServer("catalog", extensions=[Skills(list_skills=_list_skills, get_skill=bad_skill)])
    async with Client(server) as client:
        with pytest.raises(MCPError) as exc_info:
            await client.request(GET_SKILL, GetSkillRequestParams(uri=_SKILL_URI))
    assert exc_info.value.code == INTERNAL_ERROR


async def test_skills_get_rejects_a_skill_mutated_after_the_result_is_built() -> None:
    """SDK-defined: as on `skills/list`, a handler that mutates the skill in place after building
    the result can't ship a non-conformant body — the re-validated outbound payload fails it as an
    Internal error."""

    async def mutating_get(ctx: ServerRequestContext[Any, Any], params: GetSkillRequestParams) -> GetSkillResult:
        result = GetSkillResult(skill=_git_workflow_skill())
        assert isinstance(result.skill.resources, list)
        result.skill.resources.clear()
        return result

    server = MCPServer("catalog", extensions=[Skills(list_skills=_list_skills, get_skill=mutating_get)])
    async with Client(server) as client:
        with pytest.raises(MCPError) as exc_info:
            await client.request(GET_SKILL, GetSkillRequestParams(uri=_SKILL_URI))
    assert exc_info.value.code == INTERNAL_ERROR


async def test_missing_uri_param_is_rejected_before_the_handler_runs() -> None:
    """SDK-defined: `uri` is a required field on `GetSkillRequestParams`, so an omitted param is
    rejected by params validation - the handler never sees it."""
    async with Client(_server()) as client:
        with pytest.raises(MCPError) as exc_info:
            await client.session.send_request(Request(method=GET_SKILL.name, params=None), GetSkillResult)
    assert exc_info.value.code == INVALID_PARAMS


async def test_directory_read_is_not_advertised_without_a_handler() -> None:
    async with Client(_server(with_directory_read=False)) as client:
        assert client.server_capabilities.extensions == {"io.modelcontextprotocol/skills": {}}


async def test_directory_read_is_advertised_when_a_handler_is_supplied() -> None:
    async with Client(_server(with_directory_read=True)) as client:
        assert client.server_capabilities.extensions == snapshot(
            {"io.modelcontextprotocol/skills": {"directoryRead": True}}
        )


async def test_directory_read_returns_the_handlers_children() -> None:
    async with Client(_server(with_directory_read=True)) as client:
        result = await client.request(
            READ_RESOURCE_DIRECTORY, ReadResourceDirectoryRequestParams(uri="skill://git-workflow")
        )
    assert [r.uri for r in result.resources] == ["skill://git-workflow/references"]


async def test_directory_read_defaults_to_private_cache_scope_on_the_2026_07_28_wire() -> None:
    """ext-skills#157: `resources/directory/read` results carry SEP-2549's cache fields too."""
    async with Client(_server(with_directory_read=True), mode="2026-07-28") as client:
        raw = await client.request(
            _raw(READ_RESOURCE_DIRECTORY), ReadResourceDirectoryRequestParams(uri="skill://git-workflow")
        )
    extra = raw.model_extra or {}
    assert (extra["ttlMs"], extra["cacheScope"]) == (0, "private")


async def test_directory_read_omits_cache_fields_on_a_legacy_wire() -> None:
    """SEP-2549: results have no `ttlMs` or `cacheScope` before 2026-07-28."""
    async with Client(_server(with_directory_read=True), mode="legacy") as client:
        raw = await client.request(
            _raw(READ_RESOURCE_DIRECTORY), ReadResourceDirectoryRequestParams(uri="skill://git-workflow")
        )
    extra = raw.model_extra or {}
    assert "cacheScope" not in extra
    assert "ttlMs" not in extra


async def test_directory_read_is_not_registered_without_a_handler() -> None:
    """SDK-defined: omitting `read_directory` doesn't just skip the capability ad - the
    method itself isn't registered, so calling it anyway is Method not found."""
    async with Client(_server(with_directory_read=False)) as client:
        with pytest.raises(MCPError) as exc_info:
            await client.request(
                READ_RESOURCE_DIRECTORY, ReadResourceDirectoryRequestParams(uri="skill://git-workflow")
            )
    assert exc_info.value.code == METHOD_NOT_FOUND


async def test_directory_read_rejects_a_trailing_slash_uri() -> None:
    """SEP-2640 Directory resources: directory URIs are written without a trailing slash."""
    async with Client(_server(with_directory_read=True)) as client:
        with pytest.raises(MCPError) as exc_info:
            await client.request(
                READ_RESOURCE_DIRECTORY, ReadResourceDirectoryRequestParams(uri="skill://git-workflow/")
            )
    assert exc_info.value.code == INVALID_PARAMS


async def test_directory_read_reports_a_handler_that_fails_to_build_its_result_as_internal_error() -> None:
    """SDK-defined, as for `skills/list`: a `read_directory` handler whose result fails validation while
    it is built is a server fault, an Internal error, not the caller's Invalid params."""

    async def bad_directory(
        ctx: ServerRequestContext[Any, Any], params: ReadResourceDirectoryRequestParams
    ) -> ReadResourceDirectoryResult:
        assert params.uri == "skill://git-workflow"
        return ReadResourceDirectoryResult(resources=[], ttl_ms=-1)

    server = MCPServer(
        "catalog", extensions=[Skills(list_skills=_list_skills, get_skill=_get_skill, read_directory=bad_directory)]
    )
    async with Client(server, extensions=[SkillsClientExtension()]) as client:
        with pytest.raises(MCPError) as exc_info:
            await client.extension(SkillsClientExtension).read_directory("skill://git-workflow")
    assert exc_info.value.code == INTERNAL_ERROR
    assert exc_info.value.message == snapshot("Handler returned an invalid result")


async def test_directory_read_rejects_a_result_mutated_after_it_is_built() -> None:
    """SDK-defined, as for `skills/list`: the outbound payload is re-validated, so a handler that mutates
    its result into an invalid state is an Internal error rather than a non-conformant result on the wire."""

    async def mutating_directory(
        ctx: ServerRequestContext[Any, Any], params: ReadResourceDirectoryRequestParams
    ) -> ReadResourceDirectoryResult:
        assert params.uri == "skill://git-workflow"
        result = ReadResourceDirectoryResult(resources=[])
        result.ttl_ms = -1
        return result

    server = MCPServer(
        "catalog",
        extensions=[Skills(list_skills=_list_skills, get_skill=_get_skill, read_directory=mutating_directory)],
    )
    async with Client(server, extensions=[SkillsClientExtension()]) as client:
        with pytest.raises(MCPError) as exc_info:
            await client.extension(SkillsClientExtension).read_directory("skill://git-workflow")
    assert exc_info.value.code == INTERNAL_ERROR
    assert exc_info.value.message == snapshot("Handler returned an invalid result")


async def test_directory_read_rejects_a_handler_result_with_a_grandchild() -> None:
    """SDK-defined: a `read_directory` handler bug (a non-direct child) is a server fault,
    surfaced as an Internal error, not the caller's Invalid params."""

    async def bad_directory(
        ctx: ServerRequestContext[Any, Any], params: ReadResourceDirectoryRequestParams
    ) -> ReadResourceDirectoryResult:
        return ReadResourceDirectoryResult(resources=[Resource(uri="skill://git-workflow/a/b/c.md", name="c.md")])

    server = MCPServer(
        "catalog", extensions=[Skills(list_skills=_list_skills, get_skill=_get_skill, read_directory=bad_directory)]
    )
    async with Client(server) as client:
        with pytest.raises(MCPError) as exc_info:
            await client.request(
                READ_RESOURCE_DIRECTORY, ReadResourceDirectoryRequestParams(uri="skill://git-workflow")
            )
    assert exc_info.value.code == INTERNAL_ERROR


def _uri_of_length(length: int, suffix: str) -> str:
    return "skill://".ljust(length - len(suffix), "a") + suffix


async def test_get_skill_rejects_a_uri_over_the_length_limit_without_repeating_it() -> None:
    """SDK-defined: a URI at the limit reaches the handler, and one character more does not."""
    async with Client(_server(), extensions=[SkillsClientExtension()]) as client:
        skills = client.extension(SkillsClientExtension)
        with pytest.raises(MCPError) as at_limit:
            await skills.get_skill(_uri_of_length(DEFAULT_MAX_URI_LENGTH, "/pdf/SKILL.md"))
        with pytest.raises(MCPError) as over_limit:
            await skills.get_skill(_uri_of_length(DEFAULT_MAX_URI_LENGTH + 1, "/pdf/SKILL.md"))
    assert at_limit.value.message == "unknown skill"
    assert over_limit.value.code == INVALID_PARAMS
    assert over_limit.value.message == snapshot("skill URI is longer than 65536 characters")


@pytest.mark.parametrize("suffix", ["/templates", "/templates/"])
async def test_read_directory_rejects_a_uri_over_the_length_limit_without_repeating_it(suffix: str) -> None:
    """SDK-defined: the length is checked first, even when the URI is also malformed."""
    async with Client(_server(with_directory_read=True), extensions=[SkillsClientExtension()]) as client:
        with pytest.raises(MCPError) as exc_info:
            await client.extension(SkillsClientExtension).read_directory(
                _uri_of_length(DEFAULT_MAX_URI_LENGTH + 1, suffix)
            )
    assert exc_info.value.code == INVALID_PARAMS
    assert exc_info.value.message == snapshot("directory URI is longer than 65536 characters")


async def test_with_handlers_the_application_serves_the_skill_files() -> None:
    """SDK-defined: `Skills` adds no resources when it is given handlers."""
    server = _server()
    server.add_resource(TextResource(uri=_SKILL_URI, name="git-workflow", text="Instructions."))
    async with Client(server) as client:
        listing = await client.list_resources()
        result = await client.read_resource(_SKILL_URI)
    assert [resource.uri for resource in listing.resources] == [_SKILL_URI]
    assert result.contents == snapshot(
        [TextResourceContents(uri="skill://git-workflow/SKILL.md", mime_type="text/plain", text="Instructions.")]
    )
