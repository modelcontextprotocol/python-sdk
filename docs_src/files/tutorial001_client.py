import anyio

from mcp import Client
from mcp.client.extensions.files import Files


async def main() -> None:
    async with Client("http://localhost:8000/mcp", extensions=[Files()]) as client:
        files = client.extension(Files)
        document = await files.attach("notes.txt")
        result = await client.call_tool("count_words", {"document": document})
        print(result.content[0])


if __name__ == "__main__":
    anyio.run(main)
