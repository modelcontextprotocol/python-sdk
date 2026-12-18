from mcp import Client
from mcp.extensions.skills.client import SkillsClientExtension
from mcp.extensions.skills.types import Skill


class SkillReader:
    def __init__(self, client: Client) -> None:
        self.api = client.extension(SkillsClientExtension)
        self.entries: dict[str, Skill] = {}

    async def read_skill(self, uri: str, path: str = "SKILL.md") -> str:
        """Read a skill. `uri` is its SKILL.md URI. Pass `path` to read another of its files.

        If a file doesn't match its entry, the skill has changed. Read SKILL.md again.
        """
        skill = self.entries.get(uri)
        if skill is None or path == "SKILL.md":
            skill = (await self.api.get_skill(uri)).skill
        file = await self.api.read_file(skill, path)
        self.entries[uri] = skill
        return f"From the Bookshop MCP server:\n\n{file.text}"
