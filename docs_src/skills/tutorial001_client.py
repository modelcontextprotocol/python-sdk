import anyio

from mcp import Client
from mcp.extensions.skills.client import SkillsClientExtension
from mcp.extensions.skills.types import Skill


def system_prompt(skills: list[Skill]) -> str:
    lines = ["The Bookshop MCP server has these skills. To use one, call read_skill with its URI."]
    lines += [f"- {skill.name} ({skill.uri}): {skill.description}" for skill in skills]
    return "\n".join(lines)


async def main() -> None:
    async with Client("http://localhost:8000/mcp", extensions=[SkillsClientExtension()]) as client:
        result = await client.extension(SkillsClientExtension).list_skills()
        print(system_prompt(result.skills))


if __name__ == "__main__":
    anyio.run(main)
