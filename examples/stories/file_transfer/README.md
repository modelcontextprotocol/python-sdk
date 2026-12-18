# file_transfer

A tool takes a file from the client and returns another one. The client uploads and
downloads them over HTTP, outside of the tool call, with the file transfer extension
(`io.modelcontextprotocol/files`).

## Run it

```bash
# HTTP only: the client self-hosts the server on :8000, runs, then tears it down
uv run python -m stories.file_transfer.client --http
```

The text that the client sends is made up in `client.py`, and nothing leaves your machine.

## What to look at

- `server.py` `document: Annotated[FileInput, TEXT_FILE]`: the parameter takes a file,
  and `TEXT_FILE` says which ones. The server checks that before the upload.
- `server.py` `mcp.custom_route(...)(store.handle)`: the route for uploads and
  downloads is below the MCP endpoint.
- `server.py` `files.add_download(...)`: the result's `_meta` carries the target, and
  its text tells the model about the file.
- `client.py` `client.call_tool("compress", ...)`: one call. The SDK answers the
  server's upload request and calls the tool again.
- `client.py` `files.save(...)`: checks the size and the digest, and deletes the file
  if one is wrong.

## Spec

[File transfer extension (draft)](https://github.com/modelcontextprotocol/experimental-ext-file-uploads/blob/0608027/specification/draft/file-uploads.md)
· [SEP-2133 — extensions capability](https://github.com/modelcontextprotocol/modelcontextprotocol/issues/2133)

## See also

`mrtr/` (the round-trip that an upload uses) · `extensions/` (writing your own
extension) · [File transfer](../../../docs/advanced/files.md) in the docs.
