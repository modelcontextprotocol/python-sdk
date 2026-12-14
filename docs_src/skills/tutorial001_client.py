import anyio

from mcp import Client
from mcp.extensions.skills.client import Skills


async def main() -> None:
    async with Client("http://localhost:8000/mcp", extensions=[Skills()]) as client:
        skills = client.extension(Skills)
        result = await skills.list_skills()
        for skill in result.skills:
            print(f"{skill.name}: {skill.description}")


if __name__ == "__main__":
    anyio.run(main)
