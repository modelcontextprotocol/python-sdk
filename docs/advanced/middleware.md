# Middleware

A **middleware** is one async function that wraps every message your server receives.

You write it as `async (ctx, call_next)` and append it to `server.middleware`.
To wrap one method with typed params and results, [subclass `MethodMiddleware`](#showing-different-tools-to-different-users).
For clients, see **[Client middleware](../client/middleware.md)**.

!!! warning
    The middleware list is marked **provisional** in the source: its signature and semantics may
    change in a 2.x minor release.

`MCPServer` takes the list at construction (`MCPServer(name, middleware=[...])`) and exposes it as
`mcp.middleware`; the low-level `Server` exposes the same list as `server.middleware`. Some of the
examples use the low-level `Server`; if `Server(name, on_call_tool=...)` is new to you, read
**[The low-level Server](low-level-server.md)** first.

## A timing middleware

One server, one tool, one middleware that logs how long each message took:

```python title="server.py" hl_lines="39-45 49"
--8<-- "docs_src/middleware/tutorial001.py"
```

* `ctx` is the same `ServerRequestContext` your handlers receive. `ctx.method` is the raw
  method string; `ctx.params` are the raw params, **before** any validation.
* `call_next(ctx)` runs the rest of the chain: validation, the handler lookup, your handler.
  Return what it returned and the response is untouched.
* The `try`/`finally` is deliberate: a handler that raises is still timed, because the failure
  reaches your middleware as the exception out of `call_next`.
* `server.middleware.append(...)` registers it. The list runs outermost-first, so
  `middleware[0]` is the one closest to the wire.

### Try it

Connect a client, list the tools, call one. Your log has **three** lines:

```text
server/discover took 18.3 ms
tools/list took 0.1 ms
tools/call took 0.1 ms
```

You made two calls and got three lines. The first is `server/discover`: the request the
client sent to set the connection up, before you asked for anything.

That is the point. Middleware wraps **every** inbound message:

* The connection setup: `server/discover`, or `initialize` and `notifications/initialized`
  on a legacy session.
* Every request and every notification that reaches the server. For a notification,
  `ctx.request_id is None`, `call_next(ctx)` returns `None`, and whatever you return is discarded.
  (Over Streamable HTTP on `2026-07-28`, a notification reaches the server only if it is registered
  as a [`Method`](writing-extensions.md#sending-notifications).)
* Even a method the server has no handler for: `call_next` raises the
  `MCPError(-32601, "Method not found")` *through* your middleware on its way to the client.

## A concurrency cap

A middleware doesn't have to call `call_next(ctx)`. Raise an `MCPError` instead and that one
message is **refused**: the connection stays up and the next message goes through.

Say every search holds a connection from a pool of four. This middleware lets four tool calls run
at once and refuses the fifth:

```python title="server.py" hl_lines="15-16 40-55 59"
--8<-- "docs_src/middleware/tutorial002.py"
```

* Only `tools/call` is counted, so the server keeps answering `server/discover` and `tools/list`
  while it refuses tool calls.
* MCP defines no "server busy" error code, so `SERVER_BUSY` is this server's own.
* Refusing tells the client straight away that the server is overloaded. If you'd rather make
  callers wait, hold an `anyio.CapacityLimiter` around `call_next(ctx)` instead.

A raised `MCPError` goes to the client application, not to the model. If the model should read the
message, return a tool result with `is_error=True` instead: that is **Answer**, below.

## Showing different tools to different users

Say customers and staff use the same server, but only staff should see or call `restock`.

Subclass `MethodMiddleware`, which has a **hook** for each method, with typed params and results. These
two hooks look for the `staff` scope in the caller's
[access token](../run/authorization.md#the-callers-identity):

```python title="server.py" hl_lines="18 25-28 36-39 42"
--8<-- "docs_src/middleware/tutorial004.py"
```

* The list differs between users, so `on_list_tools` sets `cache_scope` to `"private"`. That stops a
  [shared cache](../client/caching.md) from serving one user's list to another.
* A client can call a tool that isn't listed, so `on_call_tool` checks too. It returns an error result,
  because `ToolError` works only inside a tool.
* Until you set up **[Authorization](../run/authorization.md)**, no caller has a token, so everyone
  sees only `search_books`.

Prompts and resources have hooks too. Any hook can edit `params` or the result, return its own result,
or raise `MCPError` to refuse.

| Feature | Hooks |
| --- | --- |
| Tools | `on_list_tools`, `on_call_tool` |
| Prompts | `on_list_prompts`, `on_get_prompt` |
| Resources | `on_list_resources`, `on_list_resource_templates`, `on_read_resource` |
| Completions | `on_completion` |
| Subscriptions | `on_subscriptions_listen` |

!!! warning
    To restrict the URIs a caller can read or the arguments they can pass, check them in the handler, because
    `MCPServer` decodes both after middleware runs. A hook that blocks `files://payroll.csv` still allows `files://payroll%2Ecsv`.

## Limiting the size of tool results

One broad search can return enough text to fill the model's context window. To set one limit for all
your tools, check the result in `on_call_tool`:

```python title="server.py" hl_lines="14-20 23"
--8<-- "docs_src/middleware/tutorial005.py"
```

A search for `Book` matches all 10,000 titles, so the model gets the error and can try a narrower query.

The `isinstance` check is there because a tool call can also return an `InputRequiredResult`, or a
`Result` from an extension. `on_get_prompt` and `on_read_resource` need a similar check.

!!! warning
    If you edit a result instead of replacing it, for example to redact email addresses, change both
    `content` and `structured_content`. The tool's output is in both.

## Stopping notifications when a user loses access

A `subscriptions/listen` stream can stay open for hours. If you check permissions only
[when it opens](../handlers/subscriptions.md#deciding-who-may-watch), a user who loses access to a
resource is still told each time it changes.

To check before each notification is sent, add an `OutgoingMiddleware`:

```python title="server.py" hl_lines="17-20 23"
--8<-- "docs_src/middleware/tutorial003.py"
```

Set up [authorization](../run/authorization.md) with a token verifier that sets `subject` to the user's name,
and Alice and Bob can both subscribe to the report.
Remove Bob from `READERS` and only Alice is notified of the next sale.

* `check_access` receives each message the server sends before a request's result: subscription
  events, progress updates and custom notifications. `message.context` is that request's `ctx`.
* `call_next(message)` sends the notification. Returning without calling it drops the notification, and
  the stream stays open.
* `get_access_token()` returns the token that the subscriber opened the stream with. Its scopes may be
  out of date, so `can_read` looks up the user's current permissions.

## What you can do inside one

A `(ctx, call_next)` function can do four things. In increasing order of how much you should hesitate:

* **Observe.** Time it, count it, log it. The timing middleware above.
* **Refuse.** Raise an `MCPError` *instead of* calling `call_next(ctx)` and that one message is
  answered with a JSON-RPC error. The connection stays up; the next message goes through. The
  concurrency cap above. It is also how a server gates `subscriptions/listen` per caller:
  **[Deciding who may watch](../handlers/subscriptions.md#deciding-who-may-watch)** on the
  Subscriptions page walks through it.
* **Rewrite.** `ctx` is a dataclass: `await call_next(dataclasses.replace(ctx, params=...))`
  hands the rest of the chain different params than the client sent. To change `_meta`, pass
  `ctx.with_meta({key: value})` instead; a value of `None` removes the entry. Never rewrite
  `initialize`: the result the client gets back is built from your rewritten params, but the
  server commits its connection state from the original wire params. The two sides can finish
  the handshake disagreeing about what they negotiated.
* **Answer.** Return a result without calling `call_next(ctx)` and it goes to the client as
  your response. `call_next` hands you the finished wire form, and the pipeline never patches
  what you return, so the whole envelope is yours: on a 2026-era connection that includes the
  `serverInfo` `_meta` stamp, which the SDK adds to handler results but not to yours.

!!! check
    `initialize` is one of the things middleware wraps, and it is the *only* hook you get
    for it. Try to take it over with `add_request_handler` and the SDK refuses:

    ```text
    ValueError: 'initialize' is handled by the server runner and cannot be overridden;
    use Server.middleware to observe or wrap initialization
    ```

!!! warning
    `initialize` is handled inline: the server reads no further inbound messages until your
    middleware chain returns. Awaiting a server-to-client request (`ctx.session.send_request(...)`,
    an elicitation) while handling `initialize` therefore **deadlocks the connection**: the
    response you are waiting for can never be read. Fire-and-forget notifications are fine.

## The one middleware that ships on by default

One middleware is already on every server's list: the one that
emits an OpenTelemetry span for every message. You don't append it, and most of the time you
don't think about it. It is a no-op until you install an exporter, and it has its own page:
**[OpenTelemetry](../run/opentelemetry.md)**.

!!! info
    If you have written ASGI middleware, you already know this shape. Starlette's
    `(scope, receive, send)` became `(ctx, call_next)`, and it runs *after* the transport, on
    the decoded message instead of the raw HTTP request. The two compose: Starlette middleware
    on `streamable_http_app()` sees HTTP; this sees MCP.

## Recap

* A middleware is `async (ctx, call_next) -> result`, passed as `MCPServer(middleware=[...])` (or
  appended to `mcp.middleware`), and appended to `server.middleware` on the low-level `Server`.
* It wraps **every** inbound message that reaches the server (`server/discover`, `initialize`,
  requests, notifications, unknown methods) and runs outermost-first.
* Subclass `MethodMiddleware` to wrap one method with typed params and results.
* `ctx.request_id is None` is how you tell a notification from a request.
* Raise instead of calling `call_next` to refuse one message; the connection survives.
* `OutgoingMiddleware(fn)` wraps the messages a handler sends before its result.
* Middleware from extensions runs inside yours. **[Middleware order](extension-points.md#middleware-order)**
  lists every step.
* The SDK's own OpenTelemetry tracing is a middleware too, already on the list. See
  **[OpenTelemetry](../run/opentelemetry.md)**.
* Middleware is provisional: it may change in a 2.x minor release.

That is everything that wraps a request. **[Authorization](../run/authorization.md)** is what decides whether the request
gets to run at all.
