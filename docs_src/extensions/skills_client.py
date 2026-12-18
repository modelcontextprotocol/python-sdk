import anyio

from mcp import Client
from mcp.extensions.skills.client import SkillsClientExtension


async def main() -> None:
    async with Client("http://localhost:8000/mcp", extensions=[SkillsClientExtension()]) as client:
        skills = client.extension(SkillsClientExtension)
        result = await skills.list_skills()
        for skill in result.skills:
            print(f"{skill.name}: {skill.description}")


if __name__ == "__main__":
    anyio.run(main)
