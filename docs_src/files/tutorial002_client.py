import anyio

from mcp import Client
from mcp.client.extensions.files import Files


async def main() -> None:
    async with Client("http://localhost:8000/mcp", extensions=[Files()]) as client:
        files = client.extension(Files)
        result = await client.call_tool("export_orders", {"year": 2026})
        for target in files.downloads(result):
            path = await files.save(target, "downloads")
            print(f"Saved {path}")


if __name__ == "__main__":
    anyio.run(main)
