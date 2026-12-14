import anyio

from mcp import Client


async def save_status(status: str) -> None:
    await anyio.sleep(0.1)  # Stands in for a database write.
    print(status)


async def run_import(client: Client, urls: list[str]) -> None:
    lock = anyio.Lock()

    async def on_progress(progress: float, total: float | None, message: str | None) -> None:
        async with lock:
            await save_status(f"{progress}/{total}")

    await client.call_tool("import_catalog", {"urls": urls}, progress_callback=on_progress)
    async with lock:
        await save_status("Done")


async def main() -> None:
    async with Client("http://localhost:8000/mcp") as client:
        await run_import(client, ["https://example.com/a.json", "https://example.com/b.json"])


if __name__ == "__main__":
    anyio.run(main)
