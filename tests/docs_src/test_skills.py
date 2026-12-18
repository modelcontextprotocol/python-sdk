"""`docs/advanced/skills.md`: every claim the page makes, proved against the real SDK."""

import json

import pytest
from inline_snapshot import snapshot
from mcp_types import INVALID_PARAMS, TextResourceContents

from docs_src.skills import tutorial001, tutorial001_client, tutorial002, tutorial002_client, tutorial003, tutorial004
from mcp import Client
from mcp.extensions.skills.catalog import SkillCatalog
from mcp.extensions.skills.client import SkillsClientExtension, SkillVerificationError
from mcp.extensions.skills.server import Skills
from mcp.server import MCPServer, Server, ServerRequestContext
from mcp.server.auth.middleware.auth_context import auth_context_var
from mcp.server.auth.middleware.bearer_auth import AuthenticatedUser
from mcp.server.auth.provider import AccessToken
from mcp.shared.exceptions import MCPError

pytestmark = pytest.mark.anyio


@pytest.mark.parametrize("server", [tutorial001.mcp, tutorial003.server], ids=["mcpserver", "lowlevel"])
async def test_the_folder_is_listed_as_a_skill_and_its_files_are_resources(server: MCPServer | Server) -> None:
    """tutorial001 and tutorial003: both servers publish the `skills` folder."""
    async with Client(server, extensions=[SkillsClientExtension()]) as client:
        [skill] = (await client.extension(SkillsClientExtension).list_skills()).skills
        [policy] = (await client.read_resource("skill://refunds/references/policy.md")).contents
    assert tutorial001_client.system_prompt([skill]) == snapshot("""\
The Bookshop MCP server has these skills. To use one, call read_skill with its URI.
- refunds (skill://refunds/SKILL.md): Handle a refund. Use when a customer wants to return a book.\
""")
    assert isinstance(policy, TextResourceContents)
    assert policy.text.strip() == snapshot("Books can be returned within 30 days of delivery.")


async def test_the_refunds_skill_mentions_the_servers_tools() -> None:
    """tutorial001 and tutorial002_client: `read_skill` returns instructions for the tools that the server has."""
    async with Client(tutorial001.mcp, extensions=[SkillsClientExtension()]) as client:
        [skill] = (await client.extension(SkillsClientExtension).list_skills()).skills
        instructions = await tutorial002_client.SkillReader(client).read_skill(skill.uri)
        tools = (await client.list_tools()).tools
    assert [tool.name for tool in tools if tool.name in instructions] == ["get_order", "request_refund"]


async def test_read_skill_fetches_an_entry_that_it_does_not_have() -> None:
    """tutorial002_client: the model can read a supporting file without reading `SKILL.md` first."""
    async with Client(tutorial001.mcp, extensions=[SkillsClientExtension()]) as client:
        reader = tutorial002_client.SkillReader(client)
        policy = await reader.read_skill("skill://refunds/SKILL.md", "references/policy.md")
    assert policy.splitlines() == snapshot(
        ["From the Bookshop MCP server:", "", "Books can be returned within 30 days of delivery."]
    )


async def test_read_skill_picks_up_a_changed_skill_when_skill_md_is_read_again() -> None:
    """tutorial002_client: a changed file fails verification until the model reads `SKILL.md` again."""
    uri = "skill://refunds/SKILL.md"
    files = {"refunds/SKILL.md": "---\nname: refunds\ndescription: Refunds.\n---\n", "refunds/policy.md": "30 days"}

    async def get_catalog(ctx: ServerRequestContext) -> SkillCatalog:
        return SkillCatalog(files)

    server = MCPServer("Bookshop", extensions=[Skills(get_catalog=get_catalog)])
    async with Client(server, extensions=[SkillsClientExtension()]) as client:
        reader = tutorial002_client.SkillReader(client)
        await reader.read_skill(uri)
        files["refunds/policy.md"] = "60 days"
        with pytest.raises(SkillVerificationError) as stale:
            await reader.read_skill(uri, "policy.md")
        assert str(stale.value) == snapshot("'skill://refunds/policy.md' does not match the digest in its entry")
        await reader.read_skill(uri)
        policy = await reader.read_skill(uri, "policy.md")
    assert policy.endswith(files["refunds/policy.md"])


async def test_a_generated_skill_serves_the_current_schema() -> None:
    """tutorial002: the schema file comes from the `Book` class."""
    async with Client(tutorial002.mcp) as client:
        [schema] = (await client.read_resource("skill://stock-import/book.schema.json")).contents
    assert isinstance(schema, TextResourceContents)
    assert json.loads(schema.text) == tutorial002.Book.model_json_schema()


async def test_a_caller_without_the_scope_cannot_list_get_or_read_a_staff_skill() -> None:
    """tutorial004: the files have the same check as the listing."""
    async with Client(tutorial004.mcp, extensions=[SkillsClientExtension()]) as client:
        listing = await client.extension(SkillsClientExtension).list_skills()
        with pytest.raises(MCPError) as get:
            await client.extension(SkillsClientExtension).get_skill("skill://discounts/SKILL.md")
        with pytest.raises(MCPError) as read:
            await client.read_resource("skill://discounts/SKILL.md")
    assert [skill.name for skill in listing.skills] == ["refunds"]
    assert get.value.code == read.value.code == INVALID_PARAMS


async def test_a_caller_with_the_scope_also_gets_the_staff_skill() -> None:
    """tutorial004: the catalog is chosen from the request's access token."""
    previous = auth_context_var.set(AuthenticatedUser(AccessToken(token="t", client_id="till", scopes=["staff"])))
    try:
        async with Client(tutorial004.mcp, extensions=[SkillsClientExtension()]) as client:
            listing = await client.extension(SkillsClientExtension).list_skills()
            result = await client.extension(SkillsClientExtension).get_skill("skill://discounts/SKILL.md")
            [file] = (await client.read_resource(result.skill.uri)).contents
    finally:
        auth_context_var.reset(previous)
    assert [skill.name for skill in listing.skills] == ["refunds", "discounts"]
    assert isinstance(file, TextResourceContents)
    assert result.skill.description in file.text


@pytest.mark.parametrize("server", [tutorial001.mcp, tutorial002.mcp, tutorial003.server, tutorial004.mcp])
async def test_every_server_on_the_page_passes_verification(server: MCPServer | Server) -> None:
    """tutorial001 to tutorial004: without a path, `read_file` returns the verified `SKILL.md`."""
    async with Client(server, extensions=[SkillsClientExtension()]) as client:
        skills = client.extension(SkillsClientExtension)
        [skill] = (await skills.list_skills()).skills
        instructions = await skills.read_file(skill)
    assert instructions.uri == skill.uri
    assert skill.description in instructions.text
