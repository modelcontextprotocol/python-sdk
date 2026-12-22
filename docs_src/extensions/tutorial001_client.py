import anyio
from mcp_editing import SAVE, SaveParams

from mcp import Client


async def main() -> None:
    async with Client("http://localhost:8000/mcp") as client:
        result = await client.request(SAVE, SaveParams(uri="shop://hours", text="Open 9 to 8."))
        print(f"Saved. The previous text was: {result.previous_text}")


if __name__ == "__main__":
    anyio.run(main)
