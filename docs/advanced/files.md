# File transfer

With the **file transfer** extension, tools take files from the client and return files to it. The bytes don't go
through the model's context.

A small file travels inside the tool call. For a larger one, the server answers the call with a **target**, which
tells the client where and how to send this one file over HTTP. The client uploads the file and calls the tool
again, and then the tool runs.

!!! warning
    The extension (`io.modelcontextprotocol/files`) is a
    [draft](https://github.com/modelcontextprotocol/experimental-ext-file-uploads/blob/de5d3fb/specification/draft/file-uploads.md)
    and can still change. This API is **provisional** and may change with it in a 2.x minor release.

It needs protocol version `2026-07-28` or later, and both the server and the client have to
[enable the extension](extensions.md).

## Receiving a file

```python title="server.py" hl_lines="6-9 11 15 17"
--8<-- "docs_src/files/tutorial001.py"
```

* A `FileInput` parameter takes a file. The client fills in its name, media type and size, and `files.read()`
  returns its bytes.
* `FileInputDescriptor` says which files the tool accepts. The server checks this before the client uploads
  anything. Without `max_size`, a file can have any size.
* `LocalFileStore` keeps uploaded files in a directory. Don't use that directory for anything else. The route must
  be below the server's MCP endpoint, here `/mcp`, because that is where the client sends the files.

Clients that don't have the extension don't see the tool, because they couldn't fill in its argument.

For a file that is too large for memory, iterate over `files.stream(document)` instead. In a plain `def` tool, call
`anyio.from_thread.run(files.read, document)`.

Before the tool runs, the SDK has checked the size of every file, and its digest if the client sent one. If you set
`accept`, it has also checked that the content of a PDF, ZIP, gzip, GIF, JPEG or PNG file starts as that format
requires. Check the rest yourself: the name, the type and the content all come from the client. Never use `name` as
a path.

### Choosing what to upload

The client sends files inside the call as long as they have 1 MiB or less in total. Change that limit with
`Files(store, max_inline_bytes=...)`. Over HTTP, stay below 3 MiB: the server refuses requests of more than 4 MiB,
and a file in the call takes up a third more than its size.

With `max_inline_bytes=0`, the client uploads every file. With `Files()` and no store, the server takes only files
that fit in the call.

### Refusing a file before the upload

To check something else before the client uploads, such as a quota, pass a function that returns the reason to
refuse the call, or `None`:

```python
async def check_quota(
    ctx: ServerRequestContext, params: CallToolRequestParams
) -> str | None:
    return "Your storage is full." if await storage_is_full() else None


files = Files(store, check=check_quota)
```

The SDK validates the tool's other arguments after the upload. If a wrong one should stop the upload, check
`params.arguments` in this function.

### Running a tool once {#running-once}

A client calls the tool twice for an upload: first to get the targets, and again when the files are there. If it
repeats the second call, the SDK refuses it, because the tool may have run already. If your tool is safe to run
twice, say so with `@mcp.tool(annotations=ToolAnnotations(idempotent_hint=True))`, and the SDK runs it again.

An upload is a **[multi-round-trip request](../handlers/multi-round-trip.md)**, and its `requestState` expires after
10 minutes. The client has half of that time to start the upload. If your tool then asks the user a question, the
answer has to arrive within the same 10 minutes. For large files, pass a longer `ttl`:

```python
security = RequestStateSecurity.ephemeral(ttl=3600)
mcp = MCPServer("Notes", extensions=[files], request_state_security=security)
```

### Several processes or machines

If several processes on one machine share the directory, give each `LocalFileStore` the same `secret`, and
[share the keys for `requestState`](../run/deploy.md#requeststate-across-workers).

For several machines, or to have clients upload straight to an object store, write a class with the five methods of
`FileStore` and pass it to `Files`. With an object store:

* `create_upload` chooses a key, and returns it with a pre-signed `PUT` URL that allows one write of the declared
  size.
* `size` reads the object's size.
* `stream` reads the object.
* `claim` creates an object named after the token, if it doesn't exist yet. This makes the tool run once.
* `is_claimed` checks that this object exists.

### On stdio

Files inside the call work as they do over HTTP. For uploads, a server on stdio has no MCP endpoint that the route
could be below, so serve `store.handle` at an `https` URL and pass that URL:
`LocalFileStore("uploads", base_url="https://files.example.com/notes")`.

### On the low-level Server

Put `"x-mcp-file": {}` on the argument's object in the input schema yourself, and call
`apply_extensions(server, [files])`. For uploads, also add a `RequestStateBoundary` to `server.middleware`, which an
`MCPServer` has by default.

## Sending a file

```python title="client.py" hl_lines="8-11"
--8<-- "docs_src/files/tutorial001_client.py"
```

* `attach` takes a path or bytes, and returns the value for the tool's argument. It sends nothing yet.
* `call_tool` sends the file inside the call, or uploads it and calls the tool again. You get the tool's result
  either way.
* If an upload fails, the result has `is_error=True` and says that the tool did not run. If the server answers the
  second call with a protocol error, or not in time, the result says that the tool may have run.
* `call_tool` can also raise after an upload, for example after a [network error](../client/index.md#network-errors).
  The tool may have run then too.
* The client never repeats an upload, or a call that may have run.
* A transfer can take any amount of time. To limit it, call the tool inside `anyio.fail_after()`.

!!! warning "Ask the user first"
    Before you call the tool, get the user's approval to send this file to this server. The server decides where the
    file goes, and it can name any public address. To send files only to servers that you know, pass their origins as
    `allowed_origins=["https://files.example.com"]`, with `only_allowed_origins=True`, to `FilesClientExtension`.
    This still allows targets that the server gives as a path below its own URL.

The extension adds [middleware](../client/middleware.md#caching), so the client's cache is off by default. You can turn
it on with `cache=CacheConfig()`.

### Tools with files and the model {#the-model}

A model can't write a file argument, so don't show it a tool for which `has_file_input(tool.input_schema)` is true.
Show it a copy of the tool that takes something the model knows, such as the name of a file that the user picked.
Then replace the name with the attached file before you call the tool. `has_file_input` is in
`mcp.extensions.files.client`.

### Targets on the MCP server {#targets-on-the-server}

If you gave `Client` a URL, the extension uses it for targets on the MCP server. If you gave it a transport, or a URL
that redirects, pass the server's URL too: `FilesClientExtension(server_url="https://notes.example.com/mcp")`.

A server can ask for the access token that you send on MCP requests. The client refuses, unless you pass a function that
takes the server's URL and returns the `Authorization` header. If you [sign in with
`BrowserAuth`](../client/oauth.md#signing-in-with-a-browser), get the token from there:

```python
auth = BrowserAuth("Notes Agent")


async def get_authorization(server_url: str) -> str:
    return f"Bearer {await auth.for_server(server_url).get_access_token()}"


files = FilesClientExtension(authorization=get_authorization)
client = Client("https://notes.example.com/mcp", auth=auth, extensions=[files])
```

The token only ever goes to the MCP server itself.

## Returning a file

```python title="server.py" hl_lines="15-17"
--8<-- "docs_src/files/tutorial002.py"
```

* `store.publish()` copies the bytes, or the file at a path, into the store. Clients can start to download it for the
  next 10 minutes. Change that with `lifetime`.
* `files.add_download()` adds the target to the result's `_meta`, which the host doesn't show to the model.
* The model sees only what the tool returns, so describe the file there. Don't return the target itself: it is a
  secret.

A client can have the extension and still not accept downloads. `add_download` then raises an error, so check
`files.can_download` if your tool can also answer without a file. If it can't, name the tool in
`Files(store, download_tools=["export_orders"])`, and the SDK refuses the call before the tool runs.

## Downloading a file

```python title="client.py" hl_lines="11-12"
--8<-- "docs_src/files/tutorial002_client.py"
```

* `files.downloads(result)` returns the targets in a result. Most results have none.
* `files.save(target, directory)` fetches one into a directory that exists, and checks its size and digest. It turns
  the server's name into a safe one and never replaces a file. If a check fails, it leaves nothing behind.

!!! warning "Don't trust the file"
    The server chose everything in a target, so look at `name` and `size` before you save it, and limit how many files
    you fetch. The content can attack the program that opens it, or contain instructions for the model. Use a
    directory from which nothing runs or loads settings.

## Where the client connects to {#addresses}

Except for paths below the MCP server's own URL, the client connects only to public addresses over `https`. It doesn't
follow redirects. Two arguments of `FilesClientExtension` change where it connects:

* `allowed_origins` also permits servers with a private address, and `http` on the machine that the client runs on. An
  MCP server that uses `http` on another machine needs it too.
* The client ignores the proxy environment variables. To use a proxy, pass
  `transport=httpx2.AsyncHTTPTransport(proxy="http://proxy.internal:3128")`. The proxy then has to refuse private
  addresses, because the client can't check them.

## Testing

A test can connect [in memory](../get-started/testing.md). It needs no upload, because its file fits in the call:

```python
async def test_count_words() -> None:
    async with Client(mcp, extensions=[FilesClientExtension()]) as client:
        files = client.extension(FilesClientExtension)
        document = await files.attach(b"three short words", name="notes.txt")
        result = await client.call_tool("count_words", {"document": document})
    assert result.structured_content == {"result": "notes.txt has 3 words."}
```

To test an upload as well, attach a larger file, give the store a URL, and give the client a transport that leads to
your app:

```python
store = LocalFileStore(tmp_path, base_url="https://notes.test/mcp/files")
transport = httpx2.ASGITransport(mcp.streamable_http_app())
client = Client(mcp, extensions=[FilesClientExtension(transport=transport)])
```

## Logging

At the `DEBUG` level, the SDK's HTTP and SSE transports log whole messages. With this extension, those contain files,
targets and `requestState`, so don't use that level in production.

## What the SDK doesn't do

The SDK implements the client and the server. It doesn't implement the draft's gateways and relays, doesn't split or
resume transfers, and doesn't combine uploads with the Tasks extension.
