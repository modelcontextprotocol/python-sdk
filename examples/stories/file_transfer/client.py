"""Give a tool a file, and save the file that the tool returns."""

import gzip
from tempfile import TemporaryDirectory

from mcp.client import Client
from mcp.extensions.files.client import FilesClientExtension, has_file_input
from stories._harness import Target, run_client

MCP_URL = "http://127.0.0.1:8000/mcp"
TEXT = b"Hello, world!\n" * 100


async def main(target: Target, *, mode: str = "auto") -> None:
    # If `target` is a transport, `FilesClientExtension` needs to know the server's URL.
    async with Client(target, mode=mode, extensions=[FilesClientExtension(server_url=MCP_URL)]) as client:
        files = client.extension(FilesClientExtension)

        # A model can't fill in a file argument. This finds the tools that have one.
        [tool] = (await client.list_tools()).tools
        assert has_file_input(tool.input_schema), tool

        # TEXT is too large for the call, so `call_tool` uploads it and then calls the tool again.
        document = await files.attach(TEXT, name="notes.txt")
        result = await client.call_tool("compress", {"document": document})
        assert not result.is_error, result

        [download] = files.downloads(result)
        assert download.name == "notes.txt.gz", download
        with TemporaryDirectory() as directory:
            path = await files.save(download, directory)
            assert gzip.decompress(path.read_bytes()) == TEXT

        # The server refuses a file of another type before the client uploads it.
        picture = await files.attach(TEXT, name="notes.png")
        refused = await client.call_tool("compress", {"document": picture})
        assert refused.is_error, refused


if __name__ == "__main__":
    run_client(main)
