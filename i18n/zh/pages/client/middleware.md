---
translation:
  sections: [a44904076ac54679, b82249c9c882e37a, a7422f48bdb124b6, 0dd44fa998d6fb6d, 2b0059a0560667d5, 64a2f2f450577faa, 6c1e542cf5e91956]
  tool: 1
---
# 客户端中间件 {#client-middleware}

**客户端中间件** 是一个异步函数，用来包装 `Client` 发出的请求和通知。可以用它记录、批准或重试每一次调用，包括智能体框架通过你的客户端发起的调用。

它处理的是 MCP 消息，所以在所有传输方式上都一样。要设置 HTTP 请求头，参见 **[客户端传输方式](transports.md#bring-your-own-httpx2asyncclient)**。服务器端的用法参见 **[中间件](../advanced/middleware.md)**。

!!! warning
    中间件是 **暂定** 功能：可能会在 2.x 的次要版本中变动。

## 随每个请求发送对话 ID {#sending-a-conversation-id-with-every-request}

假设你想在服务器日志里看到每个请求来自哪个对话。不必每次调用都传 `meta=`，在中间件里加上这个 ID 即可：

```python title="client.py" hl_lines="12-14 18-19"
--8<-- "docs_src/client_middleware/tutorial001.py"
```

* `message.with_meta(...)` 返回消息的副本，其中已设置好这些 `_meta` 条目。服务器上的工具从 `ctx.request_context.meta` 读取它们。
* `call_next(message)` 发送消息，并以 `dict` 形式返回结果。如果服务器返回错误，`call_next` 会抛出 `MCPError`。
* 中间件能看到调用方任务的上下文变量，所以并发的对话会各自发送自己的 ID。

把值设为 `None` 会移除对应条目。这对 SDK 添加的条目同样有效，比如你不想发给第三方服务器的 `traceparent`。

## 在工具运行前询问用户 {#asking-the-user-before-a-tool-runs}

由模型决定调用哪些工具时，用户应该能够拒绝。下面这个中间件直接放行搜索，其他工具则一律先询问：

```python title="client.py" hl_lines="19-25 29"
--8<-- "docs_src/client_middleware/tutorial002.py"
```

```text
Run 'order_book' with {'title': 'Dune'}? [y/N]
```

* `message` 包含 `method` 和 `params`，字段名与线路上的一致。
* 如果用户拒绝，`ask_first` 就不调用 `call_next`，服务器也就不会收到这个请求。`call_tool` 返回错误结果，模型由此得知发生了什么。
* 要让用户修改参数，把 `dataclasses.replace(message, params=...)` 传给 `call_next`。
* [多轮往返（multi-round-trip）请求](../handlers/multi-round-trip.md) 的每一轮都会经过中间件，所以每轮都会询问用户一次。

## 网络出错后重试 {#retrying-after-a-network-error}

使用 Streamable HTTP 时，请求可能因连接断开或被拒绝而失败。要重新发送，再调用一次 `call_next` 即可：

```python title="client.py" hl_lines="18-25 30"
--8<-- "docs_src/client_middleware/tutorial003.py"
```

* 传入 [`keep_open_on_network_error=True`](index.md#network-errors)。否则，中间件还没来得及重试，网络错误就可能导致整个客户端关闭。
* 只重试可以安全重复的请求。连接断开前，服务器可能已经运行了工具，所以重试 `order_book` 可能会订购两本书。
* 不要重试 `subscriptions/listen`，因为订阅方不会知道自己漏掉了事件。

列表中的第一个中间件在最外层：它最先看到请求，最后看到结果。使用 `middleware=[ask_first, retry]` 时，重试不会再次询问用户。**[中间件顺序](../advanced/extension-points.md#middleware-order)** 列出了每一步。

## 缓存 {#caching}

命中 **[缓存](caching.md)** 的调用不会运行任何中间件。所以只要你或某个扩展添加了中间件，缓存就默认关闭。

要开启缓存，传入 `cache=CacheConfig()`。搭配 `retry` 时这样做是安全的，但如果中间件会让相同的调用返回不同的结果，就不安全了。比如某个中间件会附加当前用户的信息，那么一个用户就可能拿到另一个用户的缓存结果。

## 过滤来自服务器的通知 {#filtering-notifications-from-the-server}

要读取客户端 **收到** 的通知，使用 **[回调](callbacks.md)**。要在通知到达任何回调、订阅或缓存之前修改或丢弃它们，把 `NotificationFilter(fn)` 加入 `middleware` 列表。

`fn` 是一个普通的 `def` 函数，接收 `message`。返回原消息或修改后的副本，消息就会送达。返回 `None` 则丢弃消息。

## 回顾 {#recap}

* 客户端中间件的形式是 `async (message, call_next) -> result`，通过 `Client(middleware=[...])` 传入。
* `message.with_meta(...)` 用来添加、修改和移除 `_meta` 条目。
* 自行返回结果即可阻止请求发出。再次调用 `call_next` 即可重试请求。
* 带中间件的客户端只有在传入 `CacheConfig` 时才会缓存。
* `NotificationFilter(fn)` 用来修改或丢弃来自服务器的通知。
