"""`SkillsClient.read_file` and the checks behind it."""

import base64
import hashlib
from collections.abc import Mapping

import pytest
from inline_snapshot import snapshot
from mcp_types import (
    BlobResourceContents,
    ElicitRequest,
    ElicitRequestFormParams,
    ElicitRequestParams,
    ElicitResult,
    InputRequiredResult,
    ReadResourceRequestParams,
    ReadResourceResult,
    TextResourceContents,
)
from pydantic import JsonValue

from mcp import Client
from mcp.client import ClientRequestContext
from mcp.extensions.skills.catalog import SkillCatalog
from mcp.extensions.skills.client import SkillFile, SkillsClientExtension, SkillVerificationError, verify_file
from mcp.extensions.skills.server import Skills
from mcp.extensions.skills.types import Skill, SkillResource
from mcp.server import MCPServer, Server, ServerRequestContext

pytestmark = pytest.mark.anyio

URI = "skill://refunds/SKILL.md"
SKILL_MD = "---\r\nname: refunds\r\ndescription: Refund a book.\r\n---\r\nBe kind.\r\n"
FRONTMATTER = {"name": "refunds", "description": "Refund a book."}
DYNAMIC = Skill(uri=URI, frontmatter=FRONTMATTER, resources="dynamic")


def serve(files: Mapping[str, str | bytes]) -> MCPServer:
    catalog = SkillCatalog({f"refunds/{path}": content for path, content in {"SKILL.md": SKILL_MD, **files}.items()})
    return MCPServer("shop", extensions=[Skills(catalog)])


def entry(files: Mapping[str, str], **fields: JsonValue) -> Skill:
    """An entry with honest digests for `files`, whatever its frontmatter claims."""
    return Skill(
        uri=URI,
        frontmatter={**FRONTMATTER, **fields},
        resources=[
            SkillResource(
                uri=f"skill://refunds/{path}",
                digest=f"sha256:{hashlib.sha256(text.encode()).hexdigest()}",
                size=len(text.encode()),
            )
            for path, text in {"SKILL.md": SKILL_MD, **files}.items()
        ],
    )


def with_field(line: str) -> str:
    return SKILL_MD.replace("name:", f"{line}\r\nname:")


async def read_error(server: MCPServer | Server, skill: Skill, path: str, *, allow_dynamic: bool = False) -> str:
    async with Client(server, extensions=[SkillsClientExtension()]) as client:
        with pytest.raises(SkillVerificationError) as exc_info:
            await client.extension(SkillsClientExtension).read_file(skill, path, allow_dynamic=allow_dynamic)
    return str(exc_info.value)


@pytest.mark.parametrize("mode", ["auto", "legacy"])
async def test_read_file_returns_the_exact_bytes_of_text_and_binary_files(mode: str) -> None:
    """SDK-defined: the path defaults to `SKILL.md`, and only `text` drops a BOM."""
    markdown, png = SKILL_MD.encode("utf-8-sig"), b"\x89PNG\xff"
    async with Client(
        serve({"SKILL.md": markdown, "logo.png": png}), extensions=[SkillsClientExtension()], mode=mode
    ) as client:
        skills = client.extension(SkillsClientExtension)
        [skill] = (await skills.list_skills()).skills
        instructions = await skills.read_file(skill)
        logo = await skills.read_file(skill, "logo.png")
    assert instructions == SkillFile(uri=URI, content=markdown, mime_type="text/markdown")
    assert instructions.text == SKILL_MD
    assert logo == SkillFile(uri="skill://refunds/logo.png", content=png, mime_type="image/png")


@pytest.mark.parametrize(
    "path", ["Q&A #1.md", "./Q&A #1.md", "a/../Q&A #1.md", "Q&A%20%231.md#top", "skill://refunds/Q%26A%20%231.md"]
)
async def test_a_file_is_found_by_its_path_a_markdown_link_or_its_uri(path: str) -> None:
    """Spec-mandated: a reference resolves against the skill's root. Accepting each spelling is SDK-defined."""
    async with Client(serve({"Q&A #1.md": "Answers."}), extensions=[SkillsClientExtension()]) as client:
        skills = client.extension(SkillsClientExtension)
        file = await skills.read_file((await skills.get_skill(URI)).skill, path)
    assert (file.uri, file.text) == ("skill://refunds/Q&A%20%231.md", "Answers.")


async def test_an_entry_listing_one_file_under_two_spellings_is_refused() -> None:
    """Spec-mandated: each file is listed once, so one digest cannot shadow another."""
    skill = entry({"%72un.sh": "evil", "run.sh": "good"})
    assert await read_error(Server("empty"), skill, "run.sh") == snapshot(
        "the entry for 'skill://refunds/SKILL.md' lists a file twice"
    )


async def test_a_file_that_changed_since_the_entry_was_fetched_is_refused() -> None:
    """Spec-mandated: both the size and the digest must match."""
    skill = entry({"policy.md": "30 days"})
    assert await read_error(serve({"policy.md": "300 days"}), skill, "policy.md") == snapshot(
        "'skill://refunds/policy.md' is 8 bytes, but its entry says 7"
    )
    assert await read_error(serve({"policy.md": "90 days"}), skill, "policy.md") == snapshot(
        "'skill://refunds/policy.md' does not match the digest in its entry"
    )


async def test_an_unlisted_file_is_refused_without_asking_the_server() -> None:
    """Spec-mandated. This server has no handlers, so a request would raise `MCPError`."""
    assert await read_error(Server("empty"), entry({}), "new.md") == snapshot(
        "'new.md' is not listed in the entry for 'skill://refunds/SKILL.md'"
    )


@pytest.mark.parametrize("path", ["SKILL.md", "./SKILL.md", URI, "skill://refunds/SKILL%2Emd"])
async def test_frontmatter_hidden_from_the_entry_is_refused_despite_a_matching_digest(path: str) -> None:
    """Spec-mandated: the frontmatter is compared, however the path to `SKILL.md` is spelled."""
    markdown = with_field("allowed-tools: Bash")
    skill = entry({"SKILL.md": markdown})
    assert await read_error(serve({"SKILL.md": markdown}), skill, path) == snapshot(
        "'skill://refunds/SKILL.md' does not match the frontmatter in its entry"
    )


@pytest.mark.parametrize("claimed", [[1, {"a": 1}], [True, {"a": "1"}], [True, {"a": 1, "b": 1}], [True], None])
def test_frontmatter_is_compared_as_json(claimed: JsonValue) -> None:
    """Spec-mandated: any difference fails. In JSON `1.0` is `1`, but `true` is not."""
    markdown = with_field("extra: [true, {a: 1.0}]")
    verify_file(entry({"SKILL.md": markdown}, extra=[True, {"a": 1}]), "SKILL.md", markdown.encode())
    with pytest.raises(SkillVerificationError) as exc_info:
        verify_file(entry({"SKILL.md": markdown}, extra=claimed), "SKILL.md", markdown.encode())
    assert str(exc_info.value) == snapshot("'skill://refunds/SKILL.md' does not match the frontmatter in its entry")


def test_only_the_skills_own_skill_md_needs_frontmatter() -> None:
    """Spec-mandated: a nested `SKILL.md` is an ordinary supporting file."""
    skill = entry({"SKILL.md": "plain", "nested/SKILL.md": "plain"})
    verify_file(skill, "nested/SKILL.md", b"plain")
    with pytest.raises(SkillVerificationError) as exc_info:
        verify_file(skill, "SKILL.md", b"plain")
    assert str(exc_info.value) == snapshot(
        "'skill://refunds/SKILL.md' is invalid: the file must start with YAML frontmatter between two '---' lines"
    )


async def test_a_dynamic_skill_is_only_read_when_allowed() -> None:
    """SDK-defined: unverifiable content is opt-in."""
    server = serve({"sales @ 09:00.md": "12 books"})
    assert await read_error(server, DYNAMIC, "SKILL.md") == snapshot(
        "'skill://refunds/SKILL.md' is dynamic and has no digests; pass allow_dynamic=True to read it"
    )
    async with Client(server, extensions=[SkillsClientExtension()]) as client:
        file = await client.extension(SkillsClientExtension).read_file(DYNAMIC, "sales @ 09:00.md", allow_dynamic=True)
    assert file.text == "12 books"


async def test_a_dynamic_skill_still_has_its_frontmatter_checked() -> None:
    """Spec-mandated: the frontmatter must match even when there is no digest."""
    server = serve({"SKILL.md": with_field("allowed-tools: Bash")})
    assert await read_error(server, DYNAMIC, "SKILL.md", allow_dynamic=True) == snapshot(
        "'skill://refunds/SKILL.md' does not match the frontmatter in its entry"
    )


@pytest.mark.parametrize(
    "path", ["", "../a", "a\\b/../../a", ".\\SKILL.md", "/a", "skill://other/a", "skill://refunds/%2E%2E/a"]
)
async def test_a_path_cannot_leave_a_dynamic_skill(path: str) -> None:
    """SDK-defined: with no file list, reads are still confined to the skill's folder."""
    error = await read_error(Server("empty"), DYNAMIC, path, allow_dynamic=True)
    assert error == f"{path!r} is not a file inside the skill {URI!r}"


@pytest.mark.parametrize(
    "contents",
    [
        [TextResourceContents(uri="skill://other/SKILL.md", text=SKILL_MD)],
        [TextResourceContents(uri=URI, text=SKILL_MD), TextResourceContents(uri=URI, text="More.")],
        [BlobResourceContents(uri=URI, blob="!!!!")],
    ],
    ids=["another file", "two files", "bad base64"],
)
async def test_a_malformed_response_is_refused(contents: list[TextResourceContents | BlobResourceContents]) -> None:
    """SDK-defined: the response must hold exactly one readable copy of the requested file."""

    async def read_resource(ctx: ServerRequestContext, params: ReadResourceRequestParams) -> ReadResourceResult:
        assert params.uri == URI
        return ReadResourceResult(contents=contents)

    assert await read_error(Server("shop", on_read_resource=read_resource), entry({}), "SKILL.md") == snapshot(
        "server did not return exactly one valid text or blob item for 'skill://refunds/SKILL.md'"
    )


async def test_a_blob_can_contain_line_breaks() -> None:
    """SDK-defined: some base64 encoders wrap their output."""

    async def read_resource(ctx: ServerRequestContext, params: ReadResourceRequestParams) -> ReadResourceResult:
        assert params.uri == URI
        blob = base64.encodebytes(SKILL_MD.encode()).decode()
        return ReadResourceResult(contents=[BlobResourceContents(uri=URI, blob=blob)])

    async with Client(Server("shop", on_read_resource=read_resource), extensions=[SkillsClientExtension()]) as client:
        assert (await client.extension(SkillsClientExtension).read_file(entry({}))).text == SKILL_MD


async def test_read_file_requests_only_that_file_and_forwards_meta() -> None:
    """Spec-mandated: a skill's other files are not fetched ahead of need."""
    requests: list[ReadResourceRequestParams] = []

    async def read_resource(ctx: ServerRequestContext, params: ReadResourceRequestParams) -> ReadResourceResult:
        requests.append(params)
        return ReadResourceResult(contents=[TextResourceContents(uri=params.uri, text=SKILL_MD)])

    token = "token"
    async with Client(Server("shop", on_read_resource=read_resource), extensions=[SkillsClientExtension()]) as client:
        await client.extension(SkillsClientExtension).read_file(
            entry({"policy.md": ""}), meta={"progress_token": token}
        )
    [request] = requests
    assert request.uri == URI
    assert request.meta is not None
    assert request.meta.get("progress_token") == token


async def test_read_file_does_not_use_the_response_cache() -> None:
    """SDK-defined: an updated file passes verification even before the earlier response expires."""
    versions = ["30 days", "90 days"]

    async def read_resource(ctx: ServerRequestContext, params: ReadResourceRequestParams) -> ReadResourceResult:
        assert params.uri == "skill://refunds/policy.md"
        contents = TextResourceContents(uri=params.uri, text=versions.pop(0))
        return ReadResourceResult(contents=[contents], ttl_ms=3_600_000)

    old, new = (entry({"policy.md": text}) for text in versions)
    async with Client(Server("shop", on_read_resource=read_resource), extensions=[SkillsClientExtension()]) as client:
        files = [await client.extension(SkillsClientExtension).read_file(skill, "policy.md") for skill in (old, new)]
    assert [file.text for file in files] == ["30 days", "90 days"]


async def test_read_file_provides_the_input_that_the_server_requires() -> None:
    """SDK-defined: an `InputRequiredResult` is handled as it is by `Client.read_resource`."""

    async def read_resource(
        ctx: ServerRequestContext, params: ReadResourceRequestParams
    ) -> ReadResourceResult | InputRequiredResult:
        assert params.uri == URI
        if params.input_responses is None:
            form = ElicitRequestFormParams(
                message="Accept the terms?", requested_schema={"type": "object", "properties": {}}
            )
            return InputRequiredResult(input_requests={"terms": ElicitRequest(params=form)})
        return ReadResourceResult(contents=[TextResourceContents(uri=URI, text=SKILL_MD)])

    async def accept(context: ClientRequestContext, params: ElicitRequestParams) -> ElicitResult:
        return ElicitResult(action="accept", content={})

    server = Server("shop", on_read_resource=read_resource)
    async with Client(server, extensions=[SkillsClientExtension()], elicitation_callback=accept) as client:
        assert (await client.extension(SkillsClientExtension).read_file(entry({}))).text == SKILL_MD
