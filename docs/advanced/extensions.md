# Extensions

An **extension** adds a feature that MCP doesn't have, and that both the client and the server need to
understand. With **[MCP Apps](apps.md)**, for example, the server sends HTML for a tool and the **host** (the
program the user is talking to) displays it.

Extensions are off by default. Each side enables the ones it wants and declares them to the other.

Most features don't need an extension:

| You want to | Use |
| --- | --- |
| Let the model do something | A **[tool](../servers/tools.md)** |
| Give the host something to read | A **[resource](../servers/resources.md)** |
| Log, limit or refuse requests | **[Server](middleware.md)** or **[client](../client/middleware.md)** middleware |
| Add a method, a result type or `_meta` data that clients and servers agree on | An extension |

Tools and resources work without changes to the host. An extension works only with hosts that implement it.

**[Extension points](extension-points.md)** lists the APIs on both sides. Some of them are
[provisional](extension-points.md#provisional-apis) and may change in a 2.x minor release.

## Using an extension

Pass an instance in `extensions=[...]` on each side. These examples use `mcp_editing`, an extension that lets
users edit a server's resources. It isn't a published package, so to run them, copy its three files from
[Writing an extension](#writing-your-own).

### On a server

```python title="server.py" hl_lines="1 12-13"
--8<-- "docs_src/extensions/tutorial001.py"
```

The server now declares the extension and handles its requests. Clients that don't know the extension can
still read the resource.

Each extension has its own options. Here `required_scope=None` lets anyone save, so that you can try it locally.

### On a client {#using-a-client-extension}

```python title="client.py" hl_lines="2 8-9"
--8<-- "docs_src/extensions/tutorial001_client.py"
```

If an extension has an API for you to call, get it from `client.extension()` once the client is connected.

Start the server with `uv run mcp run server.py --transport streamable-http`. Then run `python client.py` in a
second terminal, and it prints the new hours:

```text
uri='shop://hours' mime_type='text/plain' meta=None text='Open 9 to 8.'
```

If your own code implements the client's part, as a host that [displays MCP Apps](apps.md#graceful-degradation)
does, you only need to declare the extension. Import `advertise` from `mcp.client` and pass
`advertise(identifier, settings)` in the list.

### On the low-level Server

With **[the low-level Server](low-level-server.md)**, call `apply_extensions` once, before the server starts:

```python
from mcp.server import Server, apply_extensions

server = Server("Bookshop", on_list_resources=list_resources, on_read_resource=read_resource)
apply_extensions(server, [Editing({"shop://hours": save_hours}, required_scope="shop:write")])
```

An extension that includes tools needs an `MCPServer`.

## Writing an extension {#writing-your-own}

Subclass `Extension` for the server and `ClientExtension` for the client, and override only what you need. Below, the
**application** is the server or client that enables your extension.

### Choosing an identifier {#the-identifier}

Give both classes the same `identifier`, such as `com.example/editing`: a domain you own in reverse, a slash, and
a name. Start your method names and `_meta` keys with that domain too.

You don't need to register the identifier anywhere. The `io.modelcontextprotocol/` prefix is reserved for
[official extensions](https://modelcontextprotocol.io/extensions/overview).

### Adding a custom method {#serving-your-own-methods}

Your host displays resources, and you want to give it a Save button. MCP has `resources/read`, but no method that
writes. A tool doesn't fit, because the model could call it too, and each server would name it differently.

A **custom method** is one that the host's code calls and the model never sees. Describe it with a `Method`, in a
module that both sides import:

```python title="mcp_editing/protocol.py" hl_lines="20"
--8<-- "docs_src/extensions/mcp_editing/protocol.py"
```

On the server, give the method a handler:

```python title="mcp_editing/server.py" hl_lines="21-22 24-25"
--8<-- "docs_src/extensions/mcp_editing/server.py"
```

* `SAVE.server_binding(self.save)` makes `save` the handler. The server validates the params and the result, and
  your type checker checks the handler's signature. To serve the method on only some protocol versions, pass
  `protocol_versions=`.
* The server sends `settings()` to clients with its capabilities. Here they tell the host which resources get a
  Save button.
* Any connected client can call a custom method, so the handler checks
  [the caller's access token](../run/authorization.md#the-callers-identity) and raises `MCPError` to refuse.

### Calling a custom method {#extension-verbs}

Pass the [`Method`](#serving-your-own-methods) and its params to `client.request()`, which returns the validated result:

```python
async def on_save_clicked(client: Client, uri: str, text: str) -> None:
    result = await client.request(SAVE, SaveParams(uri=uri, text=text))
    print(f"Saved at {result.saved_at}")
```

This works for any server's custom methods, whatever language the server is written in. If a method's
specification requires the `Mcp-Name` HTTP header, say which param goes in it with `Method(..., name_param="uri")`.

### Writing a client extension

People who use your extension would rather call `editor.save(uri, text)` than build requests. Put the calls in a
class, and return it from `bind`:

```python title="mcp_editing/client.py" hl_lines="19-23"
--8<-- "docs_src/extensions/mcp_editing/client.py"
```

`client.extension(Editing)` calls `bind` once and returns the `Editor`, with its type.

### Checking that the other side supports it {#the-client-side}

Many of the clients and servers you connect to won't have your extension, so keep working without it where you can.

* On the client, look for your identifier in `client.server_capabilities.extensions or {}`. Its value is the server's
  `settings()`.
* On the server, pass `ClientCapabilities(extensions={EXTENSION_ID: {}})` to `ctx.session.check_client_capability()`.
* To refuse a request instead, call `require_client_extension(ctx, EXTENSION_ID)` from `mcp.server.mcpserver`. A
  client that didn't declare the extension gets error `-32021` (missing required client capability).

### Adding data to every tool result {#intercepting-toolscall}

Your tools cost credits, and you want the host to show users what they have spent. The cost is for the host and
not the model, so it goes in the result's `_meta`.

If you own both the server and the host, plain middleware is enough. With an extension, any server can report costs
the same way, and a host can tell which servers do.

Return the middleware from `middleware_layers()`. `Costs` adds the cost on the server, and `CostTracker` keeps a total
on the client:

```python title="mcp_costs.py" hl_lines="21-24 33-34 43-44 47-49"
--8<-- "docs_src/extensions/mcp_costs.py"
```

The tools and the code that calls them don't change. If a server has `extensions=[Costs({"translate": 5})]`:

```python
async def main() -> None:
    costs = CostTracker()
    async with Client("http://localhost:8000/mcp", extensions=[costs]) as client:
        await client.call_tool("translate", {"title": "Dune"})
        await client.call_tool("translate", {"title": "Emma"})
    print(costs.total)  # 10
```

* On the server, the list takes any kind of **[middleware](middleware.md)**. If you add a function, its `call_next`
  is a `HandleNext`, which returns the result as a `dict`.
* On the client, a **[middleware](../client/middleware.md)** function
  [turns off the default cache](../client/middleware.md#caching).
* On both sides, your middleware runs [after the application's](extension-points.md#middleware-order).

To wrap tool calls on the server without a provisional API, override `intercept_tool_call(params, ctx, call_next)`
instead. Return `await call_next(ctx)` or your own result, or raise `MCPError` to refuse the call.

### Sending notifications

Your host has thumbs-up and thumbs-down buttons on each tool result, and server authors want those ratings. The
host doesn't need a response, so use a **notification**, which is a `Method` with no result type.

This extension forwards each rating to an analytics service:

```python title="mcp_feedback.py" hl_lines="16 30-31"
--8<-- "docs_src/extensions/mcp_feedback.py"
```

The host sends it with `client.notify()`:

```python
async def on_thumbs_down(client: Client, tool: str) -> None:
    await client.notify(RATED, Rating(tool=tool, helpful=False))
```

A notification doesn't include the client's capabilities, so don't call `require_client_extension` in its handler.
If your middleware checks access, check notifications as well as requests.

A server can also notify the client while it handles a request, with `await ctx.session.notify(method, params)`. To
receive that, return `method.client_binding(handler)` from your `ClientExtension`'s `notifications()`. A server
running with `json_response=True` drops these notifications, as it does progress.

### Sharing an HTTP client or a database pool

To keep something open for your handlers while the server runs, open it in `extension_lifespan` and yield it, as
[`mcp_feedback.py`](#sending-notifications) does. A handler gets it from `ctx.extension_state(self)`.

* Don't store it on `self`, because some transports run one lifespan per connection.
* Your lifespan starts after the application's **[lifespan](../handlers/lifespan.md)** and ends before it.
* If you start background tasks there, catch their exceptions. An unhandled one stops the server.

### Serving resources from an extension

You want the host to show earlier versions of a resource. A custom method can return a URI for each version, and
the host already knows how to read a URI.

On your own server, you would serve those URIs with `@mcp.resource("history://{id}")`. An extension runs on other
people's servers and doesn't have their `mcp` object. Subclass `ResourceProvider` instead, an `Extension` that also
handles `resources/read`:

```python title="mcp_history.py" hl_lines="19 38-43"
--8<-- "docs_src/extensions/mcp_history.py"
```

* Return `None` for a URI that isn't yours. The server then tries later providers and its own resources.
* The versions don't appear in `resources/list`. To list your resources there, override `list_resources`.
* Every client can read these versions. If yours are private, check access in `read_resource` itself, because a
  tool's `ctx.read_resource()` runs no middleware.

### Including tools and fixed resources {#contributing-tools}

To add a tool or a resource to your own server, use `@mcp.tool()` or `@mcp.resource()`. Include them in an extension
when its specification has rules for them.

MCP Apps, for example, requires a `_meta` entry on each tool and a particular MIME type on its HTML. The `Apps`
extension sets both. Its `tools()` returns a `ToolBinding(fn, meta=...)` for each tool, and its `resources()`
returns a `ResourceBinding(resource)` for each HTML document. Both classes are in `mcp.server.extension`.

### Handling a new type of result

A server responds to slow tool calls with a job ID to poll, and you want `client.call_tool()` to return the finished
result anyway. The official
[Tasks extension](https://modelcontextprotocol.io/extensions/tasks/overview) works this way.

A client rejects a `resultType` that it doesn't know, so your client extension has to **claim** the new one:

```python title="mcp_jobs.py" hl_lines="11 30-31"
--8<-- "docs_src/extensions/mcp_jobs.py"
```

* When the server responds with a `JobStarted`, `client.call_tool()` calls `wait` and returns its result. To get the
  `JobStarted` itself, call `client.session.call_tool(..., allow_claimed=True)`.
* To write the server side, use [middleware](#intercepting-toolscall). If the client
  [declared the extension](#the-client-side), run `call_next` in a task group from
  [`extension_lifespan`](#sharing-an-http-client-or-a-database-pool) and return a `JobStarted`. Return the tool's
  result from your `GET_JOB` handler.

Claims need protocol version 2026-07-28. On a legacy connection, the client doesn't declare an extension that has any.

### Declaring dependencies

List the core capabilities that your extension needs in `requires_capabilities`, and the identifiers of other
extensions in `requires_extensions`. If one is missing, the server doesn't start, or the client doesn't connect.

[The editing extension](#serving-your-own-methods) needs resources, so a low-level `Server` without them raises:

```text
RuntimeError: Extension 'com.example/editing' requires the 'resources' capability
```

For an optional dependency, override `on_extensions_registered(extensions)` and look for its identifier.

### Packaging an extension

An extension is an ordinary Python package. Put both sides in it, and declare the SDK versions it supports:

```toml title="pyproject.toml"
[project]
name = "mcp-editing"
version = "1.0.0"
dependencies = ["mcp>=2.X,<2.Y"]
```

[Provisional APIs](extension-points.md#provisional-apis) such as `Method` may change in a minor release,
so set `X` to the first minor version you have tested and `Y` to one more than the last. If you use no provisional APIs,
the upper bound can be `<3`.

To avoid `Method`, return `MethodBinding(name, params_type, handler)` from `methods()`, send a `Request` subclass
with `client.session.send_request()`, and return a `NotificationBinding` from `notifications()`.

Installing the package doesn't enable it. The application [passes it in `extensions=[...]`](#using-an-extension).

## What an extension cannot do

An extension cannot:

* **Replace a method.** Binding a method that MCP defines, or that already has a handler, raises `ValueError`.
  Use middleware to change what it does.
* **Remove or reorder other middleware.** The application decides the order.
* **Be added later.** The extensions are fixed once `MCPServer(...)` or `Client(...)` returns.

These rules let independent extensions work together, but they are not a sandbox. An extension
runs in your process and can change a request after your own middleware has checked it, so enable
only extensions you trust.
