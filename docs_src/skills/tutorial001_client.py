import anyio

from mcp import Client
from mcp.extensions.skills.client import Skills


async def main() -> None:
    async with Client("http://localhost:8000/mcp", extensions=[Skills()]) as client:
        catalog = client.extension(Skills)
        listing = await catalog.list_skills()
        for skill in listing.skills:
            print(skill.uri, skill.frontmatter["description"])

        result = await catalog.get_skill("skill://git-workflow/SKILL.md")
        print(result.skill.resources)


if __name__ == "__main__":
    anyio.run(main)
