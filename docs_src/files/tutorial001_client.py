import anyio

from mcp import Client
from mcp.extensions.files.client import FilesClientExtension


async def main() -> None:
    async with Client("http://localhost:8000/mcp", extensions=[FilesClientExtension()]) as client:
        files = client.extension(FilesClientExtension)
        document = await files.attach("notes.txt")
        result = await client.call_tool("count_words", {"document": document})
        print(result.content[0])


if __name__ == "__main__":
    anyio.run(main)
