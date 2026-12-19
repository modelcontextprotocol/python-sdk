import anyio

from mcp import Client
from mcp.extensions.files.client import FilesClientExtension


async def main() -> None:
    async with Client("http://localhost:8000/mcp", extensions=[FilesClientExtension()]) as client:
        files = client.extension(FilesClientExtension)
        result = await client.call_tool("export_orders", {"year": 2026})
        for target in files.downloads(result):
            path = await files.save(target, "downloads")
            print(f"Saved {path}")


if __name__ == "__main__":
    anyio.run(main)
