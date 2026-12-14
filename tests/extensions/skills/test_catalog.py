"""`SkillCatalog`: loading skills, and serving them from either server."""

import base64
import hashlib
import sys
from collections.abc import AsyncIterator, Mapping
from pathlib import Path
from typing import Any

import anyio.to_thread
import pytest
import yaml
from inline_snapshot import snapshot
from mcp_types import INVALID_PARAMS, BlobResourceContents, Resource, TextResourceContents

from mcp import Client, MCPError
from mcp.extensions.skills.catalog import SkillCatalog
from mcp.extensions.skills.client import Skills as ClientSkills
from mcp.extensions.skills.server import Skills
from mcp.extensions.skills.types import MAX_RESOURCES_PER_SKILL, MAX_TOTAL_SIZE, Skill, SkillResource
from mcp.server import MCPServer, Server

pytestmark = pytest.mark.anyio


def skill_md(name: str = "refunds", extra: str = "") -> bytes:
    return f"---\nname: {name}\ndescription: About {name}.\n{extra}\n---\nInstructions.\n".encode()


def write(root: Path, files: Mapping[str, bytes]) -> Path:
    for path, content in files.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_bytes(content)
    return root


def load_error(files: Mapping[str, bytes]) -> str:
    with pytest.raises(ValueError) as exc_info:
        SkillCatalog(files)
    return str(exc_info.value)


def manifests(catalog: SkillCatalog) -> dict[str, list[str]]:
    return {s.uri: [r.uri for r in s.resources] for s in catalog.skills.values() if s.resources != "dynamic"}


def link(path: Path, target: Path) -> None:
    try:
        path.symlink_to(target, target_is_directory=target.is_dir())
    except OSError:  # pragma: lax no cover
        pytest.skip("creating symlinks is not permitted")


FILES = {
    "shop/refunds/SKILL.md": b"\xef\xbb\xbf" + skill_md().replace(b"\n", b"\r\n"),
    "shop/refunds/assets/logo.png": b"\x89PNG\xff",
    "shop/refunds/assets/zeros": b"\0\0",
    "shop/refunds/notes": "Café".encode(),
}


@pytest.fixture(params=["mcpserver", "lowlevel"])
def server(request: pytest.FixtureRequest, tmp_path: Path) -> MCPServer | Server:
    write(tmp_path, FILES)
    if request.param == "mcpserver":
        return MCPServer("shop", extensions=[Skills(str(tmp_path))])
    catalog = SkillCatalog(tmp_path)
    server = Server("shop", on_list_resources=catalog.list_resources, on_read_resource=catalog.read_resource)
    skills = Skills(catalog)
    server.extensions[skills.identifier] = skills.settings()
    for binding in skills.methods():
        server.add_request_handler(binding.method, binding.params_type, binding.handler)
    return server


@pytest.fixture(params=["auto", "legacy"])
async def client(request: pytest.FixtureRequest, server: MCPServer | Server) -> AsyncIterator[Client]:
    async with Client(server, extensions=[ClientSkills()], mode=request.param) as client:
        yield client


async def test_an_entry_has_the_frontmatter_and_the_digest_of_every_file(client: Client) -> None:
    """Spec-mandated: list and get return the same complete entry."""
    expected = Skill(
        uri="skill://shop/refunds/SKILL.md",
        frontmatter={"name": "refunds", "description": "About refunds."},
        resources=[
            SkillResource(uri=f"skill://{path}", digest=f"sha256:{hashlib.sha256(data).hexdigest()}", size=len(data))
            for path, data in FILES.items()
        ],
    )
    skills = client.extension(ClientSkills)
    assert (await skills.list_skills()).skills == [expected]
    assert (await skills.get_skill(expected.uri)).skill == expected


async def test_files_are_served_byte_for_byte_as_they_were_when_loaded(client: Client, tmp_path: Path) -> None:
    """Spec-mandated: the bytes match the digest, despite a BOM, CRLF line endings or a later edit."""
    await anyio.to_thread.run_sync(write, tmp_path, dict.fromkeys(FILES, b"edited"))
    [text] = (await client.read_resource("skill://shop/refunds/SKILL.md")).contents
    [blob] = (await client.read_resource("skill://shop/refunds/assets/logo.png")).contents
    assert isinstance(text, TextResourceContents)
    assert isinstance(blob, BlobResourceContents)
    assert (text.mime_type, text.text.encode()) == ("text/markdown", FILES["shop/refunds/SKILL.md"])
    assert (blob.mime_type, base64.b64decode(blob.blob)) == ("image/png", FILES["shop/refunds/assets/logo.png"])


async def test_files_are_listed_as_resources_with_skill_md_named_after_its_skill(client: Client) -> None:
    """Spec-recommended: `SKILL.md` carries the skill's name and description."""
    assert (await client.list_resources()).resources == snapshot(
        [
            Resource(
                name="refunds",
                uri="skill://shop/refunds/SKILL.md",
                description="About refunds.",
                mime_type="text/markdown",
            ),
            Resource(name="logo.png", uri="skill://shop/refunds/assets/logo.png", mime_type="image/png"),
            Resource(name="zeros", uri="skill://shop/refunds/assets/zeros", mime_type="application/octet-stream"),
            Resource(name="notes", uri="skill://shop/refunds/notes", mime_type="text/plain"),
        ]
    )


async def test_every_folder_lists_its_direct_children(client: Client) -> None:
    """Spec-mandated: every level is a directory, including one that only groups skills."""
    listings = {
        uri: [(r.uri, r.mime_type) for r in (await client.extension(ClientSkills).read_directory(uri)).resources]
        for uri in ("skill://shop", "skill://shop/refunds", "skill://shop/refunds/assets")
    }
    assert listings == snapshot(
        {
            "skill://shop": [("skill://shop/refunds", "inode/directory")],
            "skill://shop/refunds": [
                ("skill://shop/refunds/SKILL.md", "text/markdown"),
                ("skill://shop/refunds/assets", "inode/directory"),
                ("skill://shop/refunds/notes", "text/plain"),
            ],
            "skill://shop/refunds/assets": [
                ("skill://shop/refunds/assets/logo.png", "image/png"),
                ("skill://shop/refunds/assets/zeros", "application/octet-stream"),
            ],
        }
    )


async def test_an_unknown_skill_directory_or_file_is_invalid_params(client: Client) -> None:
    """Spec-mandated, including when a file is read as a directory."""
    with pytest.raises(MCPError) as skill:
        await client.extension(ClientSkills).get_skill("skill://shop/SKILL.md")
    with pytest.raises(MCPError) as directory:
        await client.extension(ClientSkills).read_directory("skill://shop/refunds/notes")
    with pytest.raises(MCPError) as file:
        await client.read_resource("skill://shop/refunds/../secret")
    errors = [skill.value, directory.value, file.value]
    assert {error.code for error in errors} == {INVALID_PARAMS}
    assert [error.message for error in errors] == snapshot(
        [
            "Unknown skill: skill://shop/SKILL.md",
            "Unknown directory: skill://shop/refunds/notes",
            "Unknown resource: skill://shop/refunds/../secret",
        ]
    )


def test_hidden_files_and_files_outside_a_skill_are_not_served(tmp_path: Path) -> None:
    """SDK-defined: only the visible files of a skill are published."""
    ignored = ["README.md", "docs/a.md", ".old/SKILL.md", "refunds/.env", "refunds/__pycache__/a.pyc"]
    write(tmp_path, {"refunds/SKILL.md": skill_md(), **dict.fromkeys(ignored, b"")})
    assert list(SkillCatalog(tmp_path).resources) == ["skill://refunds/SKILL.md"]


def test_a_single_skill_folder_is_served_under_the_name_it_was_given(tmp_path: Path) -> None:
    """SDK-defined: the directory may itself be a skill, and may be a link."""
    link(tmp_path / "refunds", write(tmp_path / "v2", {"SKILL.md": skill_md()}))
    assert list(SkillCatalog(tmp_path / "refunds").skills) == ["skill://refunds/SKILL.md"]


@pytest.mark.parametrize("target", ["private", "private/key", "missing"])
def test_a_link_inside_a_skill_is_refused(tmp_path: Path, target: str) -> None:
    """SDK-defined: a link cannot publish a file from elsewhere."""
    write(tmp_path, {"skills/refunds/SKILL.md": skill_md(), "private/key": b"secret"})
    path = tmp_path / "skills/refunds/link"
    link(path, tmp_path / target)
    with pytest.raises(ValueError) as exc_info:
        Skills(tmp_path / "skills")
    assert str(exc_info.value) == f"{path} is a link; use SkillCatalog(..., follow_symlinks=True) to follow it"


def test_follow_symlinks_serves_what_a_link_points_to_and_reports_a_broken_one(tmp_path: Path) -> None:
    """SDK-defined: links are opt-in, for layouts such as a Kubernetes volume."""
    write(tmp_path, {".data/refunds/SKILL.md": skill_md()})
    link(tmp_path / "refunds", tmp_path / ".data/refunds")
    assert SkillCatalog(tmp_path, follow_symlinks=True).files == {"refunds/SKILL.md": skill_md().decode()}

    broken = tmp_path / "refunds/broken"
    link(broken, tmp_path / "missing")
    with pytest.raises(ValueError) as exc_info:
        SkillCatalog(tmp_path, follow_symlinks=True)
    assert str(exc_info.value) == f"{broken} is not a regular file"


async def test_several_sources_are_served_together(tmp_path: Path) -> None:
    """SDK-defined: catalogs, directories and mappings can be mixed."""
    write(tmp_path, {"refunds/SKILL.md": skill_md()})
    catalog = SkillCatalog({"orders/SKILL.md": skill_md("orders")})
    skills = await anyio.to_thread.run_sync(Skills, catalog, tmp_path, {"gifts/SKILL.md": skill_md("gifts")})
    async with Client(MCPServer("shop", extensions=[skills]), extensions=[ClientSkills()]) as client:
        result = await client.extension(ClientSkills).list_skills()
    assert [skill.name for skill in result.skills] == ["orders", "refunds", "gifts"]


def test_the_same_skill_in_two_sources_fails_at_startup() -> None:
    """SDK-defined: one skill never silently replaces another."""
    with pytest.raises(ValueError) as exc_info:
        Skills({"refunds/SKILL.md": skill_md()}, {"refunds/SKILL.md": skill_md()})
    assert str(exc_info.value) == snapshot("refunds/SKILL.md is in more than one source")


def test_a_missing_or_empty_directory_fails_at_startup(tmp_path: Path) -> None:
    """SDK-defined: a wrong path is not mistaken for having no skills."""
    with pytest.raises(FileNotFoundError):
        Skills(tmp_path / "missing")
    with pytest.raises(ValueError) as exc_info:
        Skills(tmp_path)
    assert str(exc_info.value) == f"No SKILL.md found under {tmp_path}"


def test_a_nested_skill_has_its_own_entry_and_is_part_of_the_outer_one() -> None:
    """Spec-mandated: the listing is flat, and a manifest includes nested skills' files."""
    catalog = SkillCatalog({"refunds/SKILL.md": skill_md(), "refunds/gifts/SKILL.md": skill_md("gifts")})
    assert manifests(catalog) == snapshot(
        {
            "skill://refunds/SKILL.md": ["skill://refunds/SKILL.md", "skill://refunds/gifts/SKILL.md"],
            "skill://refunds/gifts/SKILL.md": ["skill://refunds/gifts/SKILL.md"],
        }
    )


def test_an_invalid_nested_skill_md_is_only_a_supporting_file(caplog: pytest.LogCaptureFixture) -> None:
    """SDK-defined: a skill can ship a `SKILL.md` template."""
    catalog = SkillCatalog({"refunds/SKILL.md": skill_md(), "refunds/template/SKILL.md": skill_md("your-name")})
    assert manifests(catalog) == snapshot(
        {"skill://refunds/SKILL.md": ["skill://refunds/SKILL.md", "skill://refunds/template/SKILL.md"]}
    )
    assert caplog.messages == snapshot(
        ["refunds/template/SKILL.md is served only as a file: name must be 'template', to match its folder"]
    )


async def test_file_names_are_escaped_only_where_a_uri_requires_it() -> None:
    """SDK-defined: a file with an awkward name is readable at its escaped URI."""
    catalog = SkillCatalog({"refunds/SKILL.md": skill_md(), "refunds/Q&A #1 100% é.md": "Answers."})
    async with Client(Server("shop", on_read_resource=catalog.read_resource)) as client:
        result = await client.read_resource("skill://refunds/Q&A%20%231%20100%25%20%C3%A9.md")
    assert result.contents == snapshot(
        [
            TextResourceContents(
                uri="skill://refunds/Q&A%20%231%20100%25%20%C3%A9.md", mime_type="text/markdown", text="Answers."
            )
        ]
    )


def test_a_skill_over_either_limit_is_served_with_a_warning(caplog: pytest.LogCaptureFixture) -> None:
    """SDK-defined: the spec only requires hosts to accept 512 files and 16 MiB."""
    big = {"big/SKILL.md": skill_md("big"), "big/data": bytes(MAX_TOTAL_SIZE - len(skill_md("big")))}
    many = {"many/SKILL.md": skill_md("many"), **{f"many/{n}": b"" for n in range(1, MAX_RESOURCES_PER_SKILL)}}
    at_limit = SkillCatalog(big, many)
    assert caplog.messages == []
    assert len(SkillCatalog(at_limit, {"big/extra": b"x", "many/extra": b""}).skills) == 2
    assert caplog.messages == snapshot(
        [
            "Skill big is over 512 files or 16 MiB, so hosts may refuse to load it",
            "Skill many is over 512 files or 16 MiB, so hosts may refuse to load it",
        ]
    )


def test_frontmatter_values_are_typed_as_yaml_1_2() -> None:
    """SDK-defined, to agree with the TypeScript SDK: `yes`, dates and `1:30` stay strings."""
    extra = """
strings: [yes, off, 2026-01-01, 1:30, 1_000, "1", 'true']
numbers: [1, -010, 0o10, 0x1F, 1.5, 1e3]
constants: [true, False, null, ~]
empty:
1: {true: nested}
folded: >-
  one
  --- two
"""
    [skill] = SkillCatalog({"refunds/SKILL.md": skill_md(extra=extra)}).skills.values()
    assert skill.frontmatter == snapshot(
        {
            "name": "refunds",
            "description": "About refunds.",
            "strings": ["yes", "off", "2026-01-01", "1:30", "1_000", "1", "true"],
            "numbers": [1, -10, 8, 31, 1.5, 1000.0],
            "constants": [True, False, None, None],
            "empty": None,
            "1": {"true": "nested"},
            "folded": "one --- two",
        }
    )


def test_an_invalid_skill_fails_at_startup_naming_the_file_and_the_problem() -> None:
    """Spec-mandated that only valid skills are served; failing at startup is SDK-defined."""
    cases = {
        "no frontmatter": b"Instructions.",
        "not a mapping": b"---\n- a\n---\n",
        "line separator": skill_md(extra="# comment\u2028hidden: field"),
        "lone carriage return": skill_md(extra="# comment\rhidden: field"),
        "second BOM": skill_md(extra="\ufeff#hidden: field"),
        "wrong name": skill_md("returns"),
        "metadata": skill_md(extra="compatibility: git\nmetadata: {version: 1.0}"),
        "compatibility": skill_md(extra="compatibility: [git]"),
        "repeated key": skill_md(extra="name: refunds"),
        "list as key": skill_md(extra="[a]: b"),
        "alias": skill_md(extra="a: &a [1]\nb: *a"),
        "tag": skill_md(extra="a: !!binary aGk="),
        "infinity": skill_md(extra="a: .inf"),
        "overflow": skill_md(extra="a: 1e999"),
        "too deep": skill_md(extra="a: " + "[" * 40 + "]" * 40),
        "too long": skill_md(extra="a: " + "b" * 65_536),
    }
    assert {case: load_error({"refunds/SKILL.md": content}) for case, content in cases.items()} == snapshot(
        {
            "no frontmatter": "refunds/SKILL.md: the file must start with YAML frontmatter between two '---' lines",
            "not a mapping": "refunds/SKILL.md: frontmatter must be a YAML mapping",
            "line separator": "refunds/SKILL.md: frontmatter cannot contain '\\u2028'",
            "lone carriage return": "refunds/SKILL.md: frontmatter cannot contain '\\r'",
            "second BOM": "refunds/SKILL.md: frontmatter cannot contain '\\ufeff'",
            "wrong name": "refunds/SKILL.md: name must be 'refunds', to match its folder",
            "metadata": "refunds/SKILL.md: metadata must map names to strings; put numbers and booleans in quotes",
            "compatibility": "refunds/SKILL.md: compatibility must be a string of 1 to 500 characters",
            "repeated key": "refunds/SKILL.md: frontmatter key 'name' must be a unique string",
            "list as key": "refunds/SKILL.md: frontmatter key ['a'] must be a unique string",
            "alias": "refunds/SKILL.md: frontmatter cannot use YAML aliases or tags",
            "tag": "refunds/SKILL.md: frontmatter cannot use YAML aliases or tags",
            "infinity": "refunds/SKILL.md: frontmatter value .inf is not a JSON number; put it in quotes",
            "overflow": "refunds/SKILL.md: frontmatter value 1e999 is not a JSON number; put it in quotes",
            "too deep": "refunds/SKILL.md: frontmatter is nested too deeply",
            "too long": "refunds/SKILL.md: frontmatter is longer than 65536 characters",
        }
    )


def test_a_skill_without_a_description_fails_at_startup() -> None:
    """Spec-mandated: a description is required. The error is one line, not a pydantic report."""
    assert load_error({"refunds/SKILL.md": b"---\nname: refunds\n---\n"}) == snapshot(
        "refunds/SKILL.md: skill 'skill://refunds/SKILL.md' frontmatter description must contain 1 to 1024 characters"
    )


def test_an_escaped_surrogate_fails_at_startup_with_or_without_libyaml(monkeypatch: pytest.MonkeyPatch) -> None:
    """SDK-defined: a value that could not be sent never reaches a listing."""
    files = {"refunds/SKILL.md": skill_md(extra=r'icon: "\ud83d"')}
    # The rest of the message is PyYAML's or Python's.
    assert load_error(files).startswith("refunds/SKILL.md: frontmatter is not valid YAML: ")
    monkeypatch.delattr(yaml, "CBaseLoader", raising=False)
    assert load_error(files).startswith("refunds/SKILL.md: frontmatter is not valid YAML: ")


def test_valid_optional_fields_pass_through() -> None:
    """Spec-mandated: the entry carries every field the author wrote."""
    content = skill_md(extra="compatibility: Needs git\nmetadata: {version: '1.0'}")
    [skill] = SkillCatalog({"refunds/SKILL.md": content}).skills.values()
    assert skill.frontmatter == snapshot(
        {
            "name": "refunds",
            "description": "About refunds.",
            "compatibility": "Needs git",
            "metadata": {"version": "1.0"},
        }
    )


def test_a_yaml_syntax_error_reports_the_line_in_the_file() -> None:
    """SDK-defined: line numbers count the opening `---`."""
    error = load_error({"refunds/SKILL.md": skill_md(extra="when: asked: twice")})
    # The rest of the message is PyYAML's.
    assert error.startswith("refunds/SKILL.md: frontmatter is not valid YAML: ")
    assert "line 4" in error


def test_an_in_memory_file_must_be_inside_a_skill() -> None:
    """SDK-defined: a mistyped path is an error, not a missing file."""
    paths = ["SKILL.md", "/refunds/a.md", "refunds/../a.md", "refund/a.md"]
    assert [load_error({"refunds/SKILL.md": skill_md(), path: b""}) for path in paths] == snapshot(
        [
            "'SKILL.md' must be a relative path like 'my-skill/SKILL.md'",
            "'/refunds/a.md' must be a relative path like 'my-skill/SKILL.md'",
            "'refunds/../a.md' must be a relative path like 'my-skill/SKILL.md'",
            "refund/a.md is not in a folder with a SKILL.md",
        ]
    )


def test_skills_takes_either_a_catalog_or_handlers() -> None:
    """SDK-defined, for callers without a type checker."""
    catalog = SkillCatalog({})
    handlers: dict[str, Any] = {"list_skills": catalog.list_skills}
    with pytest.raises(TypeError) as both:
        Skills(catalog, **handlers)
    with pytest.raises(TypeError) as neither:
        Skills(**handlers)
    assert str(both.value) == snapshot("Skills() takes sources or handlers, but not both")
    assert str(neither.value) == snapshot("Skills() needs a directory of skills, or both list_skills and get_skill")


def test_loading_a_skill_without_pyyaml_names_the_extra(monkeypatch: pytest.MonkeyPatch) -> None:
    """SDK-defined: the error says what to install."""
    monkeypatch.setitem(sys.modules, "yaml", None)
    monkeypatch.delitem(sys.modules, "mcp.extensions.skills._frontmatter", raising=False)
    with pytest.raises(ImportError) as exc_info:
        SkillCatalog({"refunds/SKILL.md": skill_md()})
    assert str(exc_info.value) == snapshot("Reading SKILL.md needs PyYAML. Install it with: pip install 'mcp[skills]'")
