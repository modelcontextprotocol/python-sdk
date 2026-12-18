"""Tests for the client-side Skills extension (SEP-2640, `mcp.extensions.skills.client`)."""

import hashlib
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any, NoReturn

import anyio
import pytest
from inline_snapshot import snapshot
from mcp_types import INVALID_PARAMS, ErrorData, RequestParamsMeta, Resource
from pydantic import ValidationError

from mcp.client.client import Client
from mcp.extensions.skills.client import SkillsClient, SkillsClientExtension
from mcp.extensions.skills.server import Skills
from mcp.extensions.skills.types import (
    EXTENSION_ID,
    GET_SKILL,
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
from mcp.server.extension import Extension, MethodBinding
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.resources import TextResource
from mcp.shared.exceptions import MCPError

pytestmark = pytest.mark.anyio

_SKILL_URI = "skill://git-workflow/SKILL.md"
_SKILL_CONTENT = "# git-workflow\n"
_SKILL_DIGEST = f"sha256:{hashlib.sha256(_SKILL_CONTENT.encode()).hexdigest()}"


def _skill() -> Skill:
    return Skill(
        uri=_SKILL_URI,
        frontmatter={"name": "git-workflow", "description": "d"},
        resources=[SkillResource(uri=_SKILL_URI, digest=_SKILL_DIGEST, size=len(_SKILL_CONTENT))],
    )


async def _get_skill(ctx: ServerRequestContext[Any, Any], params: GetSkillRequestParams) -> GetSkillResult:
    if params.uri != _SKILL_URI:
        raise MCPError(code=INVALID_PARAMS, message="unknown skill")
    return GetSkillResult(skill=_skill())


def _paginated_list_handler() -> Any:
    """A `list_skills` handler serving two skills across two pages, by URI order."""
    pages = {
        None: ([_skill()], "page-2"),
        "page-2": (
            [
                Skill(
                    uri="skill://other/SKILL.md", frontmatter={"name": "other", "description": "d"}, resources="dynamic"
                )
            ],
            None,
        ),
    }

    async def handler(ctx: ServerRequestContext[Any, Any], params: ListSkillsRequestParams) -> ListSkillsResult:
        skills, next_cursor = pages[params.cursor]
        return ListSkillsResult(skills=skills, next_cursor=next_cursor)

    return handler


def _repeating_cursor_list_handler() -> Any:
    async def handler(ctx: ServerRequestContext[Any, Any], params: ListSkillsRequestParams) -> ListSkillsResult:
        return ListSkillsResult(skills=[_skill()], next_cursor="same-cursor-forever")

    return handler


class _NonConformantGetSkill(Extension):
    """A server that advertises the extension but answers `skills/get` with the wrong skill -
    the case the SDK's own `Skills` extension already rules out server-side, so this
    exercises `mcp.extensions.skills.client.SkillsClient.get_skill`'s own defense-in-depth check."""

    identifier = EXTENSION_ID

    def methods(self) -> Any:
        async def handler(ctx: ServerRequestContext[Any, Any], params: GetSkillRequestParams) -> GetSkillResult:
            return GetSkillResult(skill=_skill())

        return [MethodBinding(GET_SKILL.name, GetSkillRequestParams, handler)]


def _repeating_cursor_directory_handler() -> Any:
    async def handler(
        ctx: ServerRequestContext[Any, Any], params: ReadResourceDirectoryRequestParams
    ) -> ReadResourceDirectoryResult:
        return ReadResourceDirectoryResult(
            resources=[Resource(uri="skill://git-workflow/references/A.md", name="A.md")],
            next_cursor="same-cursor-forever",
        )

    return handler


def _paginated_directory_handler() -> Any:
    pages = {
        None: (
            [Resource(uri="skill://git-workflow/references/A.md", name="A.md")],
            "page-2",
        ),
        "page-2": (
            [Resource(uri="skill://git-workflow/references/B.md", name="B.md")],
            None,
        ),
    }

    async def handler(
        ctx: ServerRequestContext[Any, Any], params: ReadResourceDirectoryRequestParams
    ) -> ReadResourceDirectoryResult:
        resources, next_cursor = pages[params.cursor]
        return ReadResourceDirectoryResult(resources=resources, next_cursor=next_cursor)

    return handler


def _server(*, with_directory_read: bool = False) -> MCPServer:
    server = MCPServer(
        "catalog",
        extensions=[
            Skills(
                list_skills=_paginated_list_handler(),
                get_skill=_get_skill,
                read_directory=_paginated_directory_handler() if with_directory_read else None,
            )
        ],
    )
    server.add_resource(TextResource(uri=_SKILL_URI, name="SKILL.md", text=_SKILL_CONTENT))
    return server


@asynccontextmanager
async def _skills(server: MCPServer) -> AsyncIterator[SkillsClient]:
    """Register the `SkillsClientExtension` extension, connect, and yield the bound verbs."""
    extension = SkillsClientExtension()
    async with Client(server, extensions=[extension]) as client:
        yield client.extension(SkillsClientExtension)


async def test_list_skills_follows_next_cursor_to_completion() -> None:
    async with _skills(_server()) as skills:
        result = await skills.list_skills()
    assert [s.uri for s in result.skills] == [_SKILL_URI, "skill://other/SKILL.md"]


async def test_list_skills_raises_on_a_server_that_repeats_its_cursor() -> None:
    server = MCPServer(
        "catalog", extensions=[Skills(list_skills=_repeating_cursor_list_handler(), get_skill=_get_skill)]
    )
    async with _skills(server) as skills:
        with pytest.raises(ValueError, match="repeated"):
            await skills.list_skills()


async def test_list_skills_collapses_a_skill_repeated_across_pages() -> None:
    """A catalog that changes between page fetches can surface the same skill on two pages; the
    client returns it once (first occurrence) rather than failing or duplicating it."""

    async def handler(ctx: ServerRequestContext[Any, Any], params: ListSkillsRequestParams) -> ListSkillsResult:
        if params.cursor is None:
            return ListSkillsResult(skills=[_skill()], next_cursor="page-2")
        return ListSkillsResult(skills=[_skill()], next_cursor=None)

    server = MCPServer("catalog", extensions=[Skills(list_skills=handler, get_skill=_get_skill)])
    async with _skills(server) as skills:
        result = await skills.list_skills()
    assert [s.uri for s in result.skills] == [_SKILL_URI]


async def test_list_skills_requires_the_extension_to_be_advertised() -> None:
    """No `Skills` extension at all: the server never advertises `io.modelcontextprotocol/skills`."""
    async with _skills(MCPServer("plain")) as skills:
        with pytest.raises(ValueError, match="does not advertise"):
            await skills.list_skills()


async def test_get_skill_returns_the_matching_entry() -> None:
    async with _skills(_server()) as skills:
        result = await skills.get_skill(_SKILL_URI)
    assert result.skill.uri == _SKILL_URI


async def test_list_and_get_skill_preserve_skill_meta() -> None:
    """ext-skills#157: a skill's optional `_meta` survives server -> wire -> client on both methods."""
    meta = {"example.com/owner": "platform"}
    skill_with_meta = Skill(
        uri=_SKILL_URI,
        frontmatter={"name": "git-workflow", "description": "d"},
        resources=[SkillResource(uri=_SKILL_URI, digest=_SKILL_DIGEST, size=len(_SKILL_CONTENT))],
        _meta=meta,
    )

    async def list_skills(ctx: ServerRequestContext[Any, Any], params: ListSkillsRequestParams) -> ListSkillsResult:
        return ListSkillsResult(skills=[skill_with_meta])

    async def get_skill(ctx: ServerRequestContext[Any, Any], params: GetSkillRequestParams) -> GetSkillResult:
        return GetSkillResult(skill=skill_with_meta)

    server = MCPServer("catalog", extensions=[Skills(list_skills=list_skills, get_skill=get_skill)])
    async with _skills(server) as skills:
        listed = await skills.list_skills()
        fetched = await skills.get_skill(_SKILL_URI)
    assert [s.meta for s in listed.skills] == [meta]
    assert fetched.skill.meta == meta


async def test_get_skill_propagates_the_servers_unknown_skill_error() -> None:
    async with _skills(_server()) as skills:
        with pytest.raises(MCPError) as exc_info:
            await skills.get_skill("skill://missing/SKILL.md")
    assert exc_info.value.code == INVALID_PARAMS


async def test_read_directory_follows_next_cursor_to_completion() -> None:
    async with _skills(_server(with_directory_read=True)) as skills:
        result = await skills.read_directory("skill://git-workflow/references")
    assert [r.uri for r in result.resources] == [
        "skill://git-workflow/references/A.md",
        "skill://git-workflow/references/B.md",
    ]


async def test_read_directory_accepts_distinct_children_with_the_same_name() -> None:
    """SEP-2640 Directory Listing: child identity comes from URI, not Resource.name."""

    async def handler(
        ctx: ServerRequestContext[Any, Any], params: ReadResourceDirectoryRequestParams
    ) -> ReadResourceDirectoryResult:
        return ReadResourceDirectoryResult(
            resources=[
                Resource(uri="skill://git-workflow/references/a.md", name="example"),
                Resource(uri="skill://git-workflow/references/b.md", name="example"),
            ]
        )

    server = MCPServer(
        "catalog",
        extensions=[Skills(list_skills=_paginated_list_handler(), get_skill=_get_skill, read_directory=handler)],
    )
    async with _skills(server) as skills:
        result = await skills.read_directory("skill://git-workflow/references")
    assert [resource.uri for resource in result.resources] == [
        "skill://git-workflow/references/a.md",
        "skill://git-workflow/references/b.md",
    ]


async def test_read_directory_requires_the_directory_read_setting() -> None:
    """The extension is advertised, but without `directoryRead: true`."""
    async with _skills(_server(with_directory_read=False)) as skills:
        with pytest.raises(ValueError, match="directoryRead"):
            await skills.read_directory("skill://git-workflow/references")


async def test_read_directory_raises_on_a_server_that_repeats_its_cursor() -> None:
    server = MCPServer(
        "catalog",
        extensions=[
            Skills(
                list_skills=_paginated_list_handler(),
                get_skill=_get_skill,
                read_directory=_repeating_cursor_directory_handler(),
            )
        ],
    )
    async with _skills(server) as skills:
        with pytest.raises(ValueError, match="repeated"):
            await skills.read_directory("skill://git-workflow/references")


async def test_read_directory_collapses_a_child_repeated_across_pages() -> None:
    """A changing directory can surface the same child on two pages; the client returns it once."""
    child = Resource(uri="skill://git-workflow/references/A.md", name="A.md")

    async def handler(
        ctx: ServerRequestContext[Any, Any], params: ReadResourceDirectoryRequestParams
    ) -> ReadResourceDirectoryResult:
        if params.cursor is None:
            return ReadResourceDirectoryResult(resources=[child], next_cursor="page-2")
        return ReadResourceDirectoryResult(resources=[child], next_cursor=None)

    server = MCPServer(
        "catalog",
        extensions=[Skills(list_skills=_paginated_list_handler(), get_skill=_get_skill, read_directory=handler)],
    )
    async with _skills(server) as skills:
        result = await skills.read_directory("skill://git-workflow/references")
    assert [r.uri for r in result.resources] == ["skill://git-workflow/references/A.md"]


async def test_get_skill_rejects_a_mismatched_uri_from_a_non_conformant_server() -> None:
    server = MCPServer("catalog", extensions=[_NonConformantGetSkill()])
    async with _skills(server) as skills:
        with pytest.raises(ValueError, match="returned skill"):
            await skills.get_skill("skill://other/SKILL.md")


async def test_get_skill_round_trips_a_dynamic_skill() -> None:
    """SEP-2640 Resources: the `"dynamic"` marker survives the full server -> wire -> client
    path — validated on both ends — with the union type intact, not coerced to a list or null."""
    dynamic = Skill(
        uri="skill://generated/SKILL.md",
        frontmatter={"name": "generated", "description": "instructions generated on demand"},
        resources="dynamic",
    )

    async def get_dynamic(ctx: ServerRequestContext[Any, Any], params: GetSkillRequestParams) -> GetSkillResult:
        # The server's own _handle_get already enforces the requested-uri match; this test only
        # ever asks for `dynamic.uri`, so the handler just returns it.
        return GetSkillResult(skill=dynamic)

    server = MCPServer("catalog", extensions=[Skills(list_skills=_paginated_list_handler(), get_skill=get_dynamic)])
    async with _skills(server) as skills:
        result = await skills.get_skill(dynamic.uri)
    assert result.skill.resources == "dynamic"
    assert result.skill.frontmatter["name"] == "generated"


async def test_list_skills_starts_from_a_caller_supplied_cursor() -> None:
    """A host resuming from a saved cursor: `list_skills` begins at that cursor rather than the
    top, so only the pages after it come back (here, page 1's skill is skipped)."""
    async with _skills(_server()) as skills:
        result = await skills.list_skills(cursor="page-2")
    assert [s.uri for s in result.skills] == ["skill://other/SKILL.md"]


async def test_list_skills_detects_a_server_repeating_the_caller_supplied_cursor() -> None:
    """The starting cursor seeds the seen-cursor set: a server that hands back the very cursor
    the caller resumed from is caught as a repeat on the first page, not chased a second time."""
    calls = 0

    async def handler(ctx: ServerRequestContext[Any, Any], params: ListSkillsRequestParams) -> ListSkillsResult:
        nonlocal calls
        calls += 1
        return ListSkillsResult(skills=[_skill()], next_cursor="resume-here")

    server = MCPServer("catalog", extensions=[Skills(list_skills=handler, get_skill=_get_skill)])
    async with _skills(server) as skills:
        with pytest.raises(ValueError, match="repeated"):
            await skills.list_skills(cursor="resume-here")
    assert calls == 1


async def test_list_skills_threads_request_meta_onto_every_page() -> None:
    """A caller-supplied `_meta` rides along with each page request, not just the first."""
    seen_meta: list[Any] = []

    async def handler(ctx: ServerRequestContext[Any, Any], params: ListSkillsRequestParams) -> ListSkillsResult:
        seen_meta.append(params.meta)
        if params.cursor is None:
            return ListSkillsResult(skills=[_skill()], next_cursor="page-2")
        return ListSkillsResult(
            skills=[
                Skill(
                    uri="skill://other/SKILL.md", frontmatter={"name": "other", "description": "d"}, resources="dynamic"
                )
            ],
            next_cursor=None,
        )

    server = MCPServer("catalog", extensions=[Skills(list_skills=handler, get_skill=_get_skill)])
    async with _skills(server) as skills:
        await skills.list_skills(meta={"progress_token": "t"})
    # `_meta` crosses the wire camelCase (`progressToken`), but the server deserializes it back
    # through the meta model, which exposes the known field snake_case as `progress_token`; the
    # transport also enriches `_meta` with its own keys. What matters is the caller's token
    # reaching the server on both the first page and the cursor-following second one.
    assert len(seen_meta) == 2
    assert all(m is not None and m.get("progress_token") == "t" for m in seen_meta)


@pytest.mark.parametrize(
    ("template", "reason"),
    [
        ("skill://acme/../{}", "contains a traversal segment"),
        ("skill://acme/%2e%2E/{}", "contains a traversal segment"),
        ("skill://acme/..%5Cprivate/{}", "contains a traversal segment"),
        ("skill://../{}", "contains a traversal segment"),
        ("skill://user@..:80/{}", "contains a traversal segment"),
        ("skill://acme//etc/{}", "contains an empty segment"),
        ("skill://%2Fetc/{}", "contains an empty segment"),
        ("skill://acme/{}%2F", "contains an empty segment"),
        ("skill://acme/{}\n", "is not a valid absolute resource URI"),
        (" skill://acme/{}", "is not a valid absolute resource URI"),
        ("skill://acme/{}?", "is not a valid absolute resource URI"),
        ("skill://acme/{}#", "is not a valid absolute resource URI"),
    ],
)
async def test_server_refuses_a_malformed_uri_before_any_handler_runs(template: str, reason: str) -> None:
    """SDK-defined: `skills/get` and `resources/directory/read` both answer Invalid params."""
    skill_uri = template.format("pdf/SKILL.md")
    directory_uri = template.format("pdf")

    async def unreachable(ctx: ServerRequestContext, params: object) -> NoReturn:
        raise NotImplementedError

    extension = Skills(list_skills=unreachable, get_skill=unreachable, read_directory=unreachable)

    async with _skills(MCPServer("catalog", extensions=[extension])) as skills:
        with pytest.raises(MCPError) as get:
            await skills.get_skill(skill_uri)
        with pytest.raises(MCPError) as read:
            await skills.read_directory(directory_uri)

    assert get.value.error == ErrorData(code=INVALID_PARAMS, message=f"skill URI {skill_uri!r} {reason}")
    assert read.value.error == ErrorData(code=INVALID_PARAMS, message=f"directory URI {directory_uri!r} {reason}")


@pytest.mark.parametrize(
    ("name", "reason"),
    [
        ("%2e", "contains a traversal segment"),
        ("%2e%2e", "contains a traversal segment"),
        ("..%2Fsecret.md", "contains a traversal segment"),
        (r"..\secret.md", "contains a traversal segment"),
        ("%2Fetc%2Fpasswd", "contains an empty segment"),
        ("notes%2F", "contains an empty segment"),
        ("notes.md?", "is not a valid absolute resource URI"),
        ("notes.md#", "is not a valid absolute resource URI"),
    ],
)
async def test_client_refuses_a_malformed_file_uri_in_a_manifest_or_directory(name: str, reason: str) -> None:
    """SEP-2640: a listed file lies within its skill or directory. The server extension is
    hand-written because the SDK's own would refuse to send these results."""
    root = "skill://git-workflow"
    uri = f"{root}/{name}"

    async def get_skill(ctx: ServerRequestContext, params: GetSkillRequestParams) -> dict[str, Any]:
        assert params.uri == _SKILL_URI
        skill = _skill().model_dump(exclude_none=True)
        skill["resources"].append({"uri": uri, "digest": _SKILL_DIGEST, "size": 1})
        return {"skill": skill}

    async def read_directory(
        ctx: ServerRequestContext, params: ReadResourceDirectoryRequestParams
    ) -> ReadResourceDirectoryResult:
        assert params.uri == root
        return ReadResourceDirectoryResult(resources=[Resource(uri=uri, name=name)])

    class UncheckedSkills(Extension):
        identifier = EXTENSION_ID

        def settings(self) -> dict[str, Any]:
            return {"directoryRead": True}

        def methods(self) -> list[MethodBinding]:
            return [
                MethodBinding(GET_SKILL.name, GetSkillRequestParams, get_skill),
                MethodBinding(READ_RESOURCE_DIRECTORY.name, ReadResourceDirectoryRequestParams, read_directory),
            ]

    async with _skills(MCPServer("catalog", extensions=[UncheckedSkills()])) as skills:
        with pytest.raises(ValidationError) as get:
            await skills.get_skill(_SKILL_URI)
        with pytest.raises(ValueError) as read:
            await skills.read_directory(root)

    # Pydantic wraps the SDK's message in its own text.
    assert f"resource URI {uri!r} {reason}" in str(get.value)
    assert str(read.value) == f"directory {root!r} child {uri!r} {reason}"


@pytest.mark.parametrize("root", ["skill://pdf", "file:///skills/pdf", "file:///C:/skills/pdf"])
async def test_file_names_that_only_resemble_a_malformed_uri_reach_the_client(root: str) -> None:
    """SDK-defined: only whole segments count, decoded once, and an empty authority is not an empty segment."""
    names = [".hidden", "...", "v1..2.md", "why%3F.md", "a%5Cb.md", "%252e%252e"]
    files = [Resource(uri=f"{root}/{name}", name=name) for name in names]

    async def read_directory(
        ctx: ServerRequestContext, params: ReadResourceDirectoryRequestParams
    ) -> ReadResourceDirectoryResult:
        assert params.uri == root
        return ReadResourceDirectoryResult(resources=files)

    extension = Skills(list_skills=_paginated_list_handler(), get_skill=_get_skill, read_directory=read_directory)

    async with _skills(MCPServer("catalog", extensions=[extension])) as skills:
        result = await skills.read_directory(root)
    assert result.resources == files


async def test_get_skill_returns_the_servers_cache_hints_and_meta() -> None:
    """SDK-defined: the caller's `meta` reaches the handler, and the fields beside the skill reach the caller."""
    trace, ttl_ms = "abc", 60_000

    async def get_skill(ctx: ServerRequestContext, params: GetSkillRequestParams) -> GetSkillResult:
        assert params.uri == _SKILL_URI
        assert params.meta is not None
        return GetSkillResult(
            skill=_skill(), ttl_ms=ttl_ms, cache_scope="public", _meta={"echo": params.meta.get("trace")}
        )

    extension = Skills(list_skills=_paginated_list_handler(), get_skill=get_skill)

    async with _skills(MCPServer("catalog", extensions=[extension])) as skills:
        result = await skills.get_skill(_SKILL_URI, meta={"trace": trace})

    assert result.meta is not None
    assert (result.ttl_ms, result.cache_scope, result.meta["echo"]) == (ttl_ms, "public", trace)


async def test_list_skills_keeps_the_first_pages_meta_and_the_strictest_cache_hints() -> None:
    """SDK-defined: a combined listing is no more cacheable than any page, even from a server that
    breaks the spec by varying `cacheScope` between pages."""
    pages = {
        None: ListSkillsResult(skills=[], ttl_ms=3000, cache_scope="public", next_cursor="2", _meta={"page": 1}),
        "2": ListSkillsResult(skills=[], ttl_ms=1000, cache_scope="private", next_cursor="3"),
        "3": ListSkillsResult(skills=[], ttl_ms=2000, cache_scope="public", _meta={"page": 3}),
    }

    async def list_skills(ctx: ServerRequestContext, params: ListSkillsRequestParams) -> ListSkillsResult:
        return pages[params.cursor]

    extension = Skills(list_skills=list_skills, get_skill=_get_skill)

    async with _skills(MCPServer("catalog", extensions=[extension])) as skills:
        result = await skills.list_skills()

    assert result.model_dump() == snapshot(
        {
            "meta": {"page": 1, "io.modelcontextprotocol/serverInfo": {"name": "catalog", "version": ""}},
            "ttl_ms": 1000,
            "cache_scope": "private",
            "next_cursor": None,
            "skills": [],
        }
    )


async def test_read_directory_combines_the_pages_after_a_cursor_and_sends_meta_with_each() -> None:
    """SDK-defined: public pages combine into one public result with the shortest `ttl_ms`."""
    root, trace = "skill://git-workflow", "abc"
    pages = {
        "2": ReadResourceDirectoryResult(resources=[], ttl_ms=2000, cache_scope="public", next_cursor="3"),
        "3": ReadResourceDirectoryResult(resources=[], ttl_ms=1000, cache_scope="public"),
    }
    seen: list[RequestParamsMeta] = []

    async def read_directory(
        ctx: ServerRequestContext, params: ReadResourceDirectoryRequestParams
    ) -> ReadResourceDirectoryResult:
        assert params.uri == root
        assert params.cursor is not None and params.meta is not None
        seen.append(params.meta)
        return pages[params.cursor]

    extension = Skills(list_skills=_paginated_list_handler(), get_skill=_get_skill, read_directory=read_directory)

    async with _skills(MCPServer("catalog", extensions=[extension])) as skills:
        result = await skills.read_directory(root, cursor="2", meta={"trace": trace})

    assert [meta.get("trace") for meta in seen] == [trace, trace]
    assert result.model_dump() == snapshot(
        {
            "meta": {"io.modelcontextprotocol/serverInfo": {"name": "catalog", "version": ""}},
            "ttl_ms": 1000,
            "cache_scope": "public",
            "next_cursor": None,
            "resources": [],
        }
    )


async def test_combined_listings_leave_the_cache_hints_unset_when_the_server_sent_none() -> None:
    """SDK-defined: `model_fields_set` tells "the server said 0" from "the server said nothing", as on core results."""
    async with Client(_server(with_directory_read=True), mode="legacy", extensions=[SkillsClientExtension()]) as client:
        skills = client.extension(SkillsClientExtension)
        listing = await skills.list_skills()
        directory = await skills.read_directory("skill://git-workflow/references")

    assert listing.model_fields_set == snapshot({"next_cursor", "skills"})
    assert directory.model_fields_set == snapshot({"next_cursor", "resources"})


async def test_listing_raises_when_the_server_keeps_returning_new_cursors() -> None:
    """SDK-defined: `list_skills` and `read_directory` fetch a limited number of pages."""

    async def list_skills(ctx: ServerRequestContext, params: ListSkillsRequestParams) -> ListSkillsResult:
        return ListSkillsResult(skills=[], next_cursor=str(int(params.cursor or 0) + 1))

    async def read_directory(
        ctx: ServerRequestContext, params: ReadResourceDirectoryRequestParams
    ) -> ReadResourceDirectoryResult:
        return ReadResourceDirectoryResult(resources=[], next_cursor=str(int(params.cursor or 0) + 1))

    extension = Skills(list_skills=list_skills, get_skill=_get_skill, read_directory=read_directory)
    async with Client(MCPServer("catalog", extensions=[extension]), extensions=[SkillsClientExtension()]) as client:
        skills = client.extension(SkillsClientExtension)
        with anyio.fail_after(5), pytest.raises(ValueError) as listing:
            await skills.list_skills()
        with anyio.fail_after(5), pytest.raises(ValueError) as directory:
            await skills.read_directory("skill://git-workflow")
    assert str(listing.value) == snapshot("skills/list has more than 100 pages")
    assert str(directory.value) == snapshot("resources/directory/read has more than 100 pages")


async def test_list_skills_leaves_out_invalid_entries_and_logs_a_warning(caplog: pytest.LogCaptureFixture) -> None:
    """Spec-mandated: an invalid entry must not be loaded. Keeping the valid ones is SDK-defined."""

    async def list_skills(ctx: ServerRequestContext, params: ListSkillsRequestParams) -> dict[str, Any]:
        no_description = {"uri": "skill://bad/SKILL.md", "frontmatter": {"name": "bad"}, "resources": "dynamic"}
        return {"skills": [no_description, _skill().model_dump(by_alias=True), None]}

    class UncheckedSkills(Extension):
        identifier = EXTENSION_ID

        def methods(self) -> list[MethodBinding]:
            return [MethodBinding("skills/list", ListSkillsRequestParams, list_skills)]

    async with _skills(MCPServer("catalog", extensions=[UncheckedSkills()])) as skills:
        result = await skills.list_skills()
    assert result.skills == [_skill()]
    [warning] = [record for record in caplog.records if record.name == "mcp.extensions.skills.client"]
    assert warning.levelname == "WARNING"
    assert "skill://bad/SKILL.md" in warning.getMessage()
