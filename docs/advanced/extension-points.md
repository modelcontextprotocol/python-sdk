# Extension points

An **extension point** is a public API that lets a separate package add behaviour to a client or a
server. [SEP-3371](https://github.com/modelcontextprotocol/modelcontextprotocol/pull/3371) defines
three: registration, custom methods and middleware.

The SDK implements SEP-3371 for both the client and the server role, with
[some differences](#differences-from-the-sep). For examples, see **[Using extensions](extensions.md)** and
**[Writing an extension](writing-extensions.md)**.

| | Server | Client |
| --- | --- | --- |
| **Registration** | | |
| Enable an extension | `MCPServer(extensions=...)`, `apply_extensions()` | `Client(extensions=...)` |
| Declare its capability | `identifier`, `settings()` | `identifier`, `settings()` |
| Declare dependencies | `requires_extensions`, `requires_capabilities` | `requires_extensions`, `requires_capabilities` |
| List registered extensions | `server.extensions`, `on_extensions_registered()` | `client.extensions`, `on_extensions_registered()` |
| Read the peer's capabilities | `client_capabilities` on `ctx.session` | `client.server_capabilities` |
| **Custom methods** | | |
| Handle | `Method.server_binding()` in `methods()`, `Server.add_method()` | `Method.client_binding()` in `notifications()` |
| Send | `ctx.session.notify()` | `client.request()`, `client.notify()` |
| **Middleware** | | |
| Add from an application | `MCPServer(middleware=...)`, `server.middleware` | `Client(middleware=...)` |
| Add from an extension | `middleware_layers()` | `middleware_layers()` |
| Wrap the client's messages | `MethodMiddleware`, `async (ctx, call_next)` | `async (message, call_next)` |
| Wrap the server's notifications | `OutgoingMiddleware` | `NotificationFilter` |

## Provisional APIs

A **provisional** API may change in a 2.x minor release. Middleware is provisional. These APIs are also
provisional until SEP-3371 has the status Final:

* `Method`, `client.request()`, `client.notify()`, `ctx.session.notify()` and any other call that takes a
  `Method`.
* `apply_extensions`, `ResourceProvider`, `MCPServer.extensions`, `ctx.extension_state()`, `ctx.with_meta()`
  and `client.extension()`.
* An extension's `extension_lifespan`, `requires_extensions`, `requires_capabilities` and `on_extensions_registered`.

Some of them have a stable alternative:

| To | Use |
| --- | --- |
| Handle a custom request | `MethodBinding(name, params_type, handler)`, returned from `methods()` |
| Send a custom request | `client.session.send_request()` with a `Request` subclass |
| Handle a custom notification on the client | A `NotificationBinding`, returned from `notifications()` |
| Run code before and after a tool call on the server | An override of `Extension.intercept_tool_call()` |

On the server, `ctx` has two more provisional members, which the SEP doesn't define:

* `await ctx.get_tool(name)` returns a tool as the `tools/list` handler describes it, or `None`.
* `ctx.request_state_ttl` is how many seconds a `requestState` in the result stays valid, or `None` if no
  `RequestStateBoundary` protects it.

## Middleware order

On both sides, the application's middleware runs first, in list order. Each extension's middleware
follows, in the order of `extensions=[...]` and then the order of its own list. Results, errors and
the server's notifications pass through in reverse. Dependencies don't affect the order.

When the client sends a request:

1. The client checks its cache, serializes the params, and adds its own `_meta` entries, including
   the trace context.
2. The application's middleware runs.
3. The extensions' middleware runs.
4. The client adds the request ID, progress token and HTTP headers, and sends the request.
5. The result returns through the middleware, and then the client validates it.

When the server receives a request:

1. The transport checks authorization and parses the JSON-RPC message.
2. The SDK's built-in middleware runs, and then the application's.
3. The server finds the handler and validates the params.
4. The extensions' middleware runs.
5. `intercept_tool_call` hooks or resource providers run, and then the handler.
6. The result returns through the extensions' middleware. The server then validates and
   serializes it, and returns it through the application's middleware.

To run your own middleware between two extensions, subclass the first extension and return
`[*super().middleware_layers(), your_middleware]` from `middleware_layers()`.

The messages on one request's response stream stay in order. The server handles separate requests
and notifications concurrently, so their handlers can start in any order.

## Differences from the SEP

These are the differences most likely to affect your extension:

* If a tool name or resource URI is already registered, `MCPServer` logs a warning and keeps the
  first instead of raising an error. Give your tools and resources a prefix.
* A `NotificationFilter` is synchronous and has no `call_next`. To `await` something when a custom
  notification arrives, use `Method.client_binding()`.
* Client middleware doesn't see the `notifications/cancelled` that the SDK sends. To clean up after a
  cancelled request, put `call_next` in a `try`/`finally`.
* In core requests and results, the SDK drops `_meta` entries whose value is `null`. Treat a missing
  entry and `null` the same way.
