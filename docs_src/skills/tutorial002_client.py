from mcp import Client
from mcp.extensions.skills.client import ClientSkills
from mcp.extensions.skills.types import Skill


class SkillReader:
    def __init__(self, client: Client, skills: list[Skill]) -> None:
        self.api = client.extension(ClientSkills)
        self.entries = {skill.uri: skill for skill in skills}

    async def read_skill(self, uri: str, path: str = "SKILL.md") -> str:
        """Read a skill. `uri` is its SKILL.md URI. Pass `path` to read another of its files."""
        if uri not in self.entries:
            self.entries[uri] = (await self.api.get_skill(uri)).skill
        file = await self.api.read_file(self.entries[uri], path)
        return f"From the Bookshop MCP server:\n\n{file.text}"
