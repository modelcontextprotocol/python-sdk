# Writing an extension

An **extension** adds a feature that MCP doesn't have, such as a new kind of request. This page shows how to write
one. To enable an existing one, see **[Using extensions](extensions.md)**.

An extension works only if the **host** (the program the user is talking to, which runs the client) supports it too.
Most features don't need an extension:

| You want to | Use |
| --- | --- |
| Let the model do something | A **[tool](../servers/tools.md)** |
| Give the host something to read | A **[resource](../servers/resources.md)** |
| Log, limit or refuse requests | **[Server](middleware.md)** or **[client](../client/middleware.md)** middleware |
| Add a request, or extra data, that many servers and hosts agree on | An extension |

!!! warning
    Most of the APIs on this page are [provisional](extension-points.md#provisional-apis) and may change in a 2.x
    minor release.

## How an extension works

You write a subclass of `Extension` and **override** some of its methods. When someone passes your extension to
`MCPServer(extensions=[...])`, the SDK calls those methods to find out what to add to the server. You never call them
yourself.

The base class's versions add nothing, so override only the ones you need:

| Override | What you return | When the SDK calls it |
| --- | --- | --- |
| [`methods()`](#your-first-extension) | New requests and their handlers | When the server is created |
| [`settings()`](#sending-settings-to-clients) | A dict that clients can read | When the server is created |
| [`middleware_layers()`](#changing-existing-requests-and-results) | Middleware to add | When the server is created |
| [`tools()`, `resources()`](#adding-tools-and-fixed-resources) | Tools and resources to add | When the server is created |
| [`extension_lifespan()`](#sharing-an-http-client-or-a-database-pool) | An async context manager | When the server starts |

The client has its own base class, [`ClientExtension`](#writing-a-client-extension), which works the same way.

## Your first extension

Say your host displays resources, and you want to give it a Save button. MCP has a request that reads a resource, but
none that writes one. A tool doesn't fit, because the model could call it too.

So you add a new request, `com.example/editing/save`. MCP calls a request's name its **method**, which is where `Method`
and `methods()` get their names.

### Write the extension

```python title="mcp_editing.py" hl_lines="15 19 24-25 32-35"
--8<-- "docs_src/extensions/mcp_editing.py"
```

There are four parts:

1. **`SAVE` describes the request.** A `Method` holds the request's name, the Pydantic model for its params, and the
   Pydantic model for its result. The server and the client both use it.
2. **`identifier` is the extension's unique name.** Use a domain that you own, reversed, then a slash and a name. Start
   the name of each request with the identifier.
3. **`handle_save` is the handler**, the `async` function that the server calls when the request arrives. It receives
   a `ServerRequestContext` (a lower-level version of a tool's `Context`) and the params. It returns the result, or
   raises `MCPError` to respond with an error.
4. **`methods()` is the override that gives the server your handler.** `SAVE.server_binding(self.handle_save)` returns a
   `MethodBinding`, a dataclass that holds `SAVE` and `self.handle_save`. The server registers each `MethodBinding` that
   `methods()` returns. From then on, it calls `handle_save` whenever a `SAVE` request arrives.

### Add it to a server

```python title="server.py" hl_lines="1 7"
--8<-- "docs_src/extensions/tutorial001.py"
```

`MCPServer(...)` calls your `methods()` and registers the handler. It also adds your `identifier` to the server's
**capabilities**, which tell clients what the server supports.

### Send the request

Pass the `Method` and its params to `client.request()`. The client doesn't need `extensions=[...]` for this:

```python title="client.py" hl_lines="9"
--8<-- "docs_src/extensions/tutorial001_client.py"
```

Put the three files in one directory and start the server:

```console
uv run mcp run server.py --transport streamable-http
```

Then run `uv run client.py` in a second terminal:

```text
Saved. The previous text was: Open 9 to 5.
```

The client sent a `com.example/editing/save` request. The server validated the params against `SaveParams` and called
`handle_save`, and `client.request()` returned its `SaveResult`.

!!! warning
    Any connected client can send this request. On a real server, check
    [the caller's access token](../run/authorization.md#the-callers-identity) in the handler.

That is a complete extension. The rest of this page covers optional features, so read only the sections you need.

## Sending settings to clients

An extension's **settings** are a dict that the server sends to clients. Say the host needs to know which resources are
editable. To list them, override `settings()` in the [`Editing` class](#write-the-extension):

```python
# Overrides Extension.settings().
def settings(self) -> dict[str, list[str]]:
    return {"uris": list(self.documents)}
```

The SDK calls `settings()` once, and puts the dict in the server's capabilities under your identifier. A connected
client can read it:

```python
print(client.server_capabilities.extensions)
# {'com.example/editing': {'uris': ['shop://hours']}}
```

## Writing a client extension

`client.request()` can send your request without a `ClientExtension`. Write one to give developers a simpler API, to
tell servers that the client supports your feature, or to change what the client does.

Subclass `ClientExtension`, give it the same `identifier` as the server's class, and define the methods you need:

| Define | What you return | When the SDK calls it |
| --- | --- | --- |
| [`bind(client)`](#adding-a-client-api) | An object that sends your requests | On the first `client.extension()` |
| [`settings()`](#checking-that-a-client-has-your-extension) | A dict that servers can read | When the client is created |
| [`middleware_layers()`](#on-the-client) | Middleware to add | When the client is created |
| [`notifications()`](#from-the-server-to-the-client) | Notifications and their handlers | When the client is created |
| [`claims()`](#handling-a-new-type-of-tool-result) | New result types and their handlers | When the client is created |

### Adding a client API

Developers who use your extension would rather write `editor.save(uri, text)` than build a request. Put `save` in an
ordinary class, and return an instance of it from `bind()`:

```python title="mcp_editing_client.py" hl_lines="18-20"
--8<-- "docs_src/extensions/mcp_editing_client.py"
```

A host uses the extension like this:

```python
async def main() -> None:
    async with Client("http://localhost:8000/mcp", extensions=[EditingClientExtension()]) as client:
        editor = client.extension(EditingClientExtension)
        await editor.save("shop://hours", "Open 9 to 8.")
```

`client.extension(EditingClientExtension)` calls your `bind()` with the connected client, and returns what `bind()` returned: the
`Editor`.

There are two classes because `EditingClientExtension()` is created before the client exists, and `Editor` needs the client to
send requests.

### Checking that a client has your extension

A client sends the identifiers of its extensions to the server. This function returns `True` if yours is among them.
Call it from a request handler:

```python
from mcp.types import ClientCapabilities


def supports_editing(ctx: ServerRequestContext) -> bool:
    wanted = ClientCapabilities(extensions={"com.example/editing": {}})
    return ctx.session.check_client_capability(wanted)
```

To refuse clients that don't have it, call `require_client_extension(ctx, "com.example/editing")` instead, which raises
`MCPError` for those clients. Import it from `mcp.server.mcpserver`.

The dict from the client's `settings()` is in `ctx.session.client_capabilities.extensions`, under your identifier.

## Changing existing requests and results

`methods()` only adds new requests and notifications. To change a request that MCP already has, such as `tools/call`,
use **middleware**: code that runs before and after each request. Override `middleware_layers()` to return a list of
middleware, and the SDK adds it
[after the server's or client's own middleware](extension-points.md#middleware-order).

Say tools cost credits, and you want every server to report the cost in the same way, so that hosts can show users what
they have spent.

### On the server

This extension puts the cost in each result's `_meta`, the field that MCP provides for extra data:

```python title="mcp_costs.py" hl_lines="16-20 29-31"
--8<-- "docs_src/extensions/mcp_costs.py"
```

* `AddCost` is the **[middleware](middleware.md)**. Its base class, `MethodMiddleware`, has methods that you override
  for particular requests. The server calls `on_call_tool` for every tool call.
* `call_next(ctx, params)` runs the tool and returns its result. `result.meta` is the `_meta` field.
* `Costs` is the extension. It returns an `AddCost` from `middleware_layers()`, and the server installs it.
  `ExtensionMiddleware` is the type hint for the items in that list.

With `extensions=[Costs({"translate": 5})]`, a server reports 5 credits for each call to its `translate` tool.

If you only need to run code around tool calls, you can instead override
`Extension.intercept_tool_call(params, ctx, call_next)`, which isn't provisional. In it, `await call_next(ctx)` runs the
tool and returns its result.

### On the client

This extension adds up the costs:

```python title="mcp_costs_client.py" hl_lines="12-15 17-19"
--8<-- "docs_src/extensions/mcp_costs_client.py"
```

**[Client middleware](../client/middleware.md)** is a function, which can have any name. The client calls `add_to_total`
for each message that it sends. `call_next` sends the message and returns the result as a dict.

The host keeps the extension in a variable, so that it can read the total:

```python
async def main() -> None:
    costs = CostTracker()
    async with Client("http://localhost:8000/mcp", extensions=[costs]) as client:
        await client.call_tool("translate", {"title": "Dune"})
        await client.call_tool("translate", {"title": "Emma"})
    print(costs.total)  # 10
```

Adding client middleware [turns off the client's default cache](../client/middleware.md#caching).

## Sending notifications

A **notification** is a message that gets no response. To describe one, create a `Method` without a result model.

### From the client to the server

Your host has thumbs-up and thumbs-down buttons on each tool result, and server authors want those ratings. The server
handles a notification in the same way as a request, except that the handler returns nothing:

```python title="mcp_feedback.py" hl_lines="15 21-22"
--8<-- "docs_src/extensions/mcp_feedback.py"
```

The host sends it with `client.notify()`:

```python
async def on_thumbs_down(client: Client, tool: str) -> None:
    await client.notify(RATED, Rating(tool=tool, helpful=False))
```

### From the server to the client

A server wants to warn the user during a tool call that their credits are running out. To receive that notification,
override `notifications()` in a client extension:

```python title="mcp_billing.py" hl_lines="19-21"
--8<-- "docs_src/extensions/mcp_billing.py"
```

`LOW_BALANCE.client_binding(self.show_warning)` returns a `NotificationBinding`, a dataclass that holds the
notification's name, its params model and your handler. The client calls `show_warning` whenever that notification
arrives.

The server sends the notification with `ctx.session.notify()`, here from a tool:

```python
from mcp.server.mcpserver import Context


@mcp.tool()
async def translate(title: str, ctx: Context) -> str:
    """Translate a book."""
    await ctx.session.notify(LOW_BALANCE, Balance(credits=3))
    return f"Translated {title}."
```

A server that [runs with `json_response=True`](../run/index.md) drops these notifications.

## Sharing an HTTP client or a database pool

To share one HTTP client or database pool between your handlers, override `extension_lifespan()`. The code before `yield`
runs when the server starts, and the rest runs when the server stops.

This version of the [ratings extension](#from-the-client-to-the-server) posts each rating to an analytics service:

```python title="mcp_analytics.py" hl_lines="16-20 23"
--8<-- "docs_src/extensions/mcp_analytics.py"
```

`ctx.extension_state(self)` returns the value that you yielded. Don't store that value on `self`, because some transports
run `extension_lifespan()` separately for each MCP client.

## Adding tools and fixed resources

An extension doesn't have access to the `MCPServer`, so it can't use `@mcp.tool()`. Override `tools()` instead. To let
the model check a price before it spends credits, add this to the [`Costs` class](#on-the-server):

```python
def get_price(self, tool: str) -> int:
    """Look up how many credits a tool costs."""
    return self.prices.get(tool, 0)


# Overrides Extension.tools().
def tools(self) -> list[ToolBinding]:
    return [ToolBinding(self.get_price)]
```

A `ToolBinding` holds a function. The server adds that function as a tool, as `@mcp.tool()` would.

To add resources, override `resources()` and return a list of `ResourceBinding`. Each one holds a
**[resource](../servers/resources.md)** object, such as a `TextResource`. Import `ToolBinding` and `ResourceBinding` from
`mcp.server.extension`.

## Serving resources that change

The SDK calls `resources()` only once. If your extension creates resources while the server runs, subclass
`ResourceProvider` instead. It is an `Extension` with another method to override, `read_resource()`, which the server
calls each time a client reads a resource.

This extension lets a host show earlier versions of a resource. It adds a request that lists the URI of each version,
and the host reads a version with `client.read_resource()`:

```python title="mcp_history.py" hl_lines="19 39-45"
--8<-- "docs_src/extensions/mcp_history.py"
```

* Return `None` for a URI that isn't yours. The server then looks for the resource as usual.
* These resources don't appear in `client.list_resources()` unless you also override `list_resources()`.
* Any client can read them. If yours are private, check the caller in `read_resource()`.

## Handling a new type of tool result

Say a server responds to a slow tool call with a job ID instead of the tool's result, as the official
[Tasks extension](https://modelcontextprotocol.io/extensions/tasks/overview) does. You want `client.call_tool()` to wait
for the job and return the real result. This section covers only the client.

A result's `resultType` field says what type of result it is, and the client rejects a type that it doesn't know. To
**claim** a type, which means that your extension handles it, override `claims()` in a client extension:

```python title="mcp_jobs.py" hl_lines="11 38-40"
--8<-- "docs_src/extensions/mcp_jobs.py"
```

* A `ResultClaim` holds a result type, its model and a function to call. When a tool result has the type
  `com.example/job`, the client parses it as a `JobStarted` and passes it to `wait`.
* `wait` sends `GET_JOB` requests until the job finishes. `ctx.session.request()` works like `client.request()`, and
  `ctx.read_timeout_seconds` is the timeout that the host passed to `client.call_tool()`.
* `client.call_tool()` returns the result from `wait`.

New result types need protocol version 2026-07-28 or later.

## Declaring dependencies

If your extension needs a feature of MCP, or another extension, say so with two class attributes. This extension for
editing skills needs resources and the **[Skills](skills.md)** extension:

```python
class SkillEditing(Extension):
    identifier = "com.example/skill-editing"
    requires_capabilities = ["resources"]
    requires_extensions = ["io.modelcontextprotocol/skills"]
```

If the server is missing a dependency, it raises `RuntimeError` when it starts. On a `ClientExtension`, the same
attributes list what the client itself must have, such as `"elicitation"`.

## Publishing an extension

An extension is an ordinary Python package. Put the server and client classes in it, and declare the SDK versions that
it supports:

```toml title="pyproject.toml"
[project]
name = "mcp-editing"
version = "1.0.0"
dependencies = ["mcp>=2.4,<2.5"]
```

Allow only the minor versions that you have tested, because [provisional APIs](extension-points.md#provisional-apis) can
change between them.

You don't need to register your identifier anywhere. The `io.modelcontextprotocol/` prefix is reserved for
[official extensions](https://modelcontextprotocol.io/extensions/overview).

## Recap

* Subclass `Extension` for the server and `ClientExtension` for the client, and give both the same `identifier`.
* Override only what you need. The SDK calls your overrides to find out what to add.
* A `Method` describes a new request or notification. `server_binding()` pairs it with a handler in a `MethodBinding`,
  which you return from `methods()`.
* The client sends a request with `client.request()`, and a notification with `client.notify()`.
