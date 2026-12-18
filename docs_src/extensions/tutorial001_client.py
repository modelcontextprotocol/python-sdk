import anyio
from mcp_editing.client import Editing

from mcp import Client


async def main() -> None:
    async with Client("http://localhost:8000/mcp", extensions=[Editing()]) as client:
        editor = client.extension(Editing)
        if editor.is_editable("shop://hours"):
            await editor.save("shop://hours", "Open 9 to 8.")

        result = await client.read_resource("shop://hours")
        print(result.contents[0])


if __name__ == "__main__":
    anyio.run(main)
