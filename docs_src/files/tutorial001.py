from typing import Annotated

from mcp.extensions.files.server import FileInput, FileInputDescriptor, Files, LocalFileStore
from mcp.server import MCPServer

store = LocalFileStore("uploads")
files = Files(store)
mcp = MCPServer("Notes", extensions=[files])
mcp.custom_route("/mcp/files/{key}", methods=["GET", "PUT"])(store.handle)

TEXT_FILE = FileInputDescriptor(accept=["text/*"], max_size=50_000_000)


@mcp.tool()
async def count_words(document: Annotated[FileInput, TEXT_FILE]) -> str:
    """Count the words in a text file."""
    text = (await files.read(document)).decode()
    return f"{document.name} has {len(text.split())} words."
