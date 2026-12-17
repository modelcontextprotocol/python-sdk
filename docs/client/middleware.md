# Client middleware

A **client middleware** is an async function that wraps the requests and notifications your `Client` sends. Use one to log, approve or retry every call, including the calls that an agent framework makes with your client.

It works on MCP messages, so it is the same on every transport. To set HTTP headers, see **[Client transports](transports.md#bring-your-own-httpx2asyncclient)**. For servers, see **[Middleware](../advanced/middleware.md)**.

!!! warning
    Middleware is **provisional**: it may change in a 2.x minor release.

## Sending a conversation ID with every request

Say you want your server's logs to show which conversation each request came from. Instead of passing `meta=` to every call, add the ID in a middleware:

```python title="client.py" hl_lines="12-14 18-19"
--8<-- "docs_src/client_middleware/tutorial001.py"
```

* `message.with_meta(...)` returns a copy of the message with those `_meta` entries set. A tool on the server reads them from `ctx.request_context.meta`.
* `call_next(message)` sends the message and returns the result as a `dict`. If the server responds with an error, `call_next` raises `MCPError`.
* Middleware sees the context variables of the task that made the call, so concurrent conversations each send their own ID.

A value of `None` removes an entry. That also works for entries the SDK adds, such as a `traceparent` that you don't want to send to a third-party server.

## Asking the user before a tool runs

When a model chooses which tools to call, the user should be able to say no. This middleware lets searches through and asks about every other tool:

```python title="client.py" hl_lines="19-25 29"
--8<-- "docs_src/client_middleware/tutorial002.py"
```

```text
Run 'order_book' with {'title': 'Dune'}? [y/N]
```

* `message` has the `method` and the `params`, with field names as they are on the wire.
* If the user declines, `ask_first` doesn't call `call_next`, so the server never receives the request. `call_tool` returns the error result, which tells the model what happened.
* To let the user edit the arguments, pass `dataclasses.replace(message, params=...)` to `call_next`.
* Each round of a [multi-round-trip request](../handlers/multi-round-trip.md) goes through middleware, so the user is asked once per round.

## Retrying after a network error

Over Streamable HTTP, a request can fail because the connection was dropped or refused. To send it again, call `call_next` again:

```python title="client.py" hl_lines="18-25 30"
--8<-- "docs_src/client_middleware/tutorial003.py"
```

* Pass [`keep_open_on_network_error=True`](index.md#network-errors). Without it, a network error can close the whole client before the middleware gets to retry.
* Retry only requests that are safe to repeat. The server may have run the tool before the connection dropped, so retrying `order_book` could order two books.
* Don't retry `subscriptions/listen`, because the subscriber wouldn't know that it missed events.

The first middleware in the list is the outermost: it sees the request first and the result last. With `middleware=[ask_first, retry]`, a retry doesn't ask the user again. **[Middleware order](../advanced/extension-points.md#middleware-order)** lists every step.

## Caching

A call served from the **[cache](caching.md)** runs no middleware. So the cache is off by default if you or an extension add a middleware function.

To turn the cache on, pass `cache=CacheConfig()`. That is safe with `retry`, but not with a middleware that makes identical calls return different results. If one adds the current user, for example, one user can get another user's cached result.

## Filtering notifications from the server

To read the notifications your client *receives*, use a **[callback](callbacks.md)**. To change or drop them before any callback, subscription or the cache sees them, add `NotificationFilter(fn)` to the `middleware` list. A filter leaves the cache on.

`fn` is a plain `def` that takes the `message`. Return the message, or a changed copy, to deliver it. Return `None` to drop it.

## Recap

* A client middleware is `async (message, call_next) -> result`, passed as `Client(middleware=[...])`.
* `message.with_meta(...)` adds, changes and removes `_meta` entries.
* Return your own result to stop a request from being sent. Call `call_next` again to retry one.
* A client with a middleware function caches only if you pass a `CacheConfig`.
* `NotificationFilter(fn)` changes or drops notifications from the server.
