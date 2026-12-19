"""A tool that takes a text file and returns it compressed, with the file transfer extension."""

import gzip
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from tempfile import TemporaryDirectory
from typing import Annotated

import anyio.to_thread
from starlette.applications import Starlette

from mcp.extensions.files.server import FileInput, FileInputDescriptor, Files, LocalFileStore
from mcp.server import MCPServer
from stories._hosting import NO_DNS_REBIND, run_app_from_args

TEXT_FILE = FileInputDescriptor(accept=["text/*"], max_size=1_000_000)


def build_app() -> Starlette:
    directory = TemporaryDirectory()

    @asynccontextmanager
    async def lifespan(server: MCPServer) -> AsyncIterator[None]:
        yield
        await anyio.to_thread.run_sync(directory.cleanup)

    store = LocalFileStore(directory.name)
    # The client sends a file of up to 100 bytes in the call, and uploads a larger one.
    files = Files(store, max_inline_bytes=100)
    mcp = MCPServer("file-transfer-example", lifespan=lifespan, extensions=[files])
    mcp.custom_route("/mcp/files/{key}", methods=["GET", "PUT"])(store.handle)

    @mcp.tool()
    async def compress(document: Annotated[FileInput, TEXT_FILE]) -> str:
        """Compress a text file with gzip."""
        compressed = gzip.compress(await files.read(document))
        target = await store.publish(compressed, name=f"{document.name}.gz", mime_type="application/gzip")
        files.add_download(target)
        return f"Compressed {document.size} bytes to {len(compressed)}."

    return mcp.streamable_http_app(transport_security=NO_DNS_REBIND)


if __name__ == "__main__":
    run_app_from_args(build_app)
