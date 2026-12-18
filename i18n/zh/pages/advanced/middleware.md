---
translation:
  sections: [0cca7ca283e95b40, 59b883c1363f6d63, 812b414557fb0c35, 6859e3451a3d025a, a7bfc888bd48be8f, dec1de370098f8d0, c26345c1fea6dad5, a71241e595dae604, e2e37abf718ac775]
  tool: 1
---
# 中间件 {#middleware}

**中间件**（middleware）是一个异步函数，它包裹服务器收到的每一条消息。

把它写成 `async (ctx, call_next)`，再追加到 `server.middleware` 里。要包裹单个方法并使用带类型的参数和结果，就[继承 `MethodMiddleware`](#showing-different-tools-to-different-users)。客户端的用法见 **[客户端中间件](../client/middleware.md)**。

!!! warning
    中间件列表在源码中标记为**临时性**（provisional）：它的签名和语义可能在某个 2.x 次版本中改变。

`MCPServer` 在构造时接收这个列表（`MCPServer(name, middleware=[...])`），并以 `mcp.middleware` 暴露出来；低层 `Server` 把同一个列表暴露为 `server.middleware`。部分示例用的是低层 `Server`；如果你还没见过 `Server(name, on_call_tool=...)`，先读 **[低层 Server](low-level-server.md)**。

## 一个计时中间件 {#a-timing-middleware}

一个服务器、一个工具、一个中间件，记录每条消息花了多长时间：

```python title="server.py" hl_lines="39-45 49"
--8<-- "docs_src/middleware/tutorial001.py"
```

* `ctx` 就是处理函数收到的那个 `ServerRequestContext`。`ctx.method` 是原始的方法字符串；`ctx.params` 是原始参数，**尚未**经过任何校验。
* `call_next(ctx)` 运行链条剩下的部分：校验、查找处理函数、你的处理函数。把它的返回值原样返回，响应就不会被改动。
* `try`/`finally` 是有意为之：抛出异常的处理函数照样会被计时，因为失败会以 `call_next` 抛出的异常的形式到达你的中间件。
* `server.middleware.append(...)` 完成注册。列表按从外到内的顺序执行，所以 `middleware[0]` 是离线路最近的那一个。

### 试一试 {#try-it}

连接一个客户端，列出工具，调用其中一个。日志里有**三**行：

```text
server/discover took 18.3 ms
tools/list took 0.1 ms
tools/call took 0.1 ms
```

你发了两次调用，却得到三行。第一行是 `server/discover`：客户端为建立连接而发送的请求，在你提出任何要求之前就发出了。

这正是关键所在。中间件包裹**每一条**入站消息：

* 连接建立：`server/discover`，或者旧版会话上的 `initialize` 和 `notifications/initialized`。
* 每一个到达服务器的请求和通知。对于通知，`ctx.request_id is None`，`call_next(ctx)` 返回 `None`，而你返回的任何东西都会被丢弃。（在 `2026-07-28` 的 Streamable HTTP 上，通知只有注册为 [`Method`](writing-extensions.md#sending-notifications) 才会到达服务器。）
* 甚至包括服务器没有处理函数的方法：`call_next` 会抛出 `MCPError(-32601, "Method not found")`，**穿过**你的中间件送往客户端。

## 并发上限 {#a-concurrency-cap}

中间件不是非得调用 `call_next(ctx)`。改为抛出一个 `MCPError`，这一条消息就会被**拒绝**：连接保持不断，下一条消息照常通过。

假设每次搜索都要占用连接池里的一个连接，而池里一共只有四个。这个中间件允许四个工具调用同时运行，第五个则拒绝：

```python title="server.py" hl_lines="15-16 40-55 59"
--8<-- "docs_src/middleware/tutorial002.py"
```

* 只统计 `tools/call`，所以服务器在拒绝工具调用的同时，仍然会响应 `server/discover` 和 `tools/list`。
* MCP 没有定义“服务器繁忙”错误码，所以 `SERVER_BUSY` 是这个服务器自己定义的。
* 拒绝能让客户端立刻知道服务器已经过载。如果更希望让调用方等待，就改用 `anyio.CapacityLimiter` 把 `call_next(ctx)` 包起来。

抛出的 `MCPError` 会交给客户端应用，而不是模型。如果想让模型读到这条消息，就改为返回一个带 `is_error=True` 的工具结果：这就是下面的**作答**。

## 向不同用户展示不同的工具 {#showing-different-tools-to-different-users}

假设顾客和员工使用同一个服务器，但只应让员工看到或调用 `restock`。

继承 `MethodMiddleware`，它为每个方法提供一个**钩子**，参数和结果都带类型。下面两个钩子会检查调用方的[访问令牌](../run/authorization.md#the-callers-identity)里有没有 `staff` 作用域：

```python title="server.py" hl_lines="18 25-28 36-39 42"
--8<-- "docs_src/middleware/tutorial004.py"
```

* 列表因用户而异，所以 `on_list_tools` 把 `cache_scope` 设为 `"private"`。这样[共享缓存](../client/caching.md)就不会把一个用户的列表返回给另一个用户。
* 客户端可以调用没有列出的工具，所以 `on_call_tool` 也要检查。它返回的是错误结果，因为 `ToolError` 只在工具内部有效。
* 在配置好 **[授权](../run/authorization.md)** 之前，调用方都没有令牌，所以每个人都只能看到 `search_books`。

提示词和资源也有钩子。任何钩子都可以修改 `params` 或结果、返回自己的结果，或者抛出 `MCPError` 来拒绝。

| 功能 | 钩子 |
| --- | --- |
| 工具 | `on_list_tools`、`on_call_tool` |
| 提示词 | `on_list_prompts`、`on_get_prompt` |
| 资源 | `on_list_resources`、`on_list_resource_templates`、`on_read_resource` |
| 补全 | `on_completion` |
| 订阅 | `on_subscriptions_listen` |

!!! warning
    要限制调用方能读取的 URI 或能传入的参数，就在处理函数里检查，因为 `MCPServer` 在中间件运行之后才解码这两者。拦截 `files://payroll.csv` 的钩子仍然会放行 `files://payroll%2Ecsv`。

## 限制工具结果的大小 {#limiting-the-size-of-tool-results}

一次宽泛的搜索，返回的文本就可能塞满模型的上下文窗口。要给所有工具设一个统一的上限，就在 `on_call_tool` 里检查结果：

```python title="server.py" hl_lines="14-20 23"
--8<-- "docs_src/middleware/tutorial005.py"
```

搜索 `Book` 会匹配全部 10,000 个书名，所以模型会收到这个错误，可以缩小查询范围再试。

之所以要做 `isinstance` 检查，是因为工具调用还可能返回 `InputRequiredResult`，或者来自扩展的 `Result`。`on_get_prompt` 和 `on_read_resource` 也需要类似的检查。

!!! warning
    如果是修改结果而不是整个替换，比如给电子邮件地址脱敏，那么 `content` 和 `structured_content` 都要改。两处都有工具的输出。

## 用户失去访问权限时停止通知 {#stopping-notifications-when-a-user-loses-access}

`subscriptions/listen` 流可能一开就是几个小时。如果只[在它打开时](../handlers/subscriptions.md#deciding-who-may-watch)检查权限，那么用户即使失去了某个资源的访问权限，仍会在该资源每次变化时收到通知。

要在每条通知发出之前检查，就添加一个 `OutgoingMiddleware`：

```python title="server.py" hl_lines="17-20 23"
--8<-- "docs_src/middleware/tutorial003.py"
```

配置好[授权](../run/authorization.md)，让令牌验证器把 `subject` 设为用户名，Alice 和 Bob 就都能订阅这份报告。把 Bob 从 `READERS` 中移除后，下一笔销售就只会通知 Alice。

* 服务器在返回请求结果之前发送的每一条消息，`check_access` 都会收到：订阅事件、进度更新和自定义通知。`message.context` 就是该请求的 `ctx`。
* `call_next(message)` 负责发送通知。不调用它而直接返回，就会丢弃这条通知，流仍然保持打开。
* `get_access_token()` 返回订阅方打开流时所用的令牌。它的作用域可能已经过时，所以 `can_read` 会查询用户当前的权限。

## 在中间件里能做什么 {#what-you-can-do-inside-one}

`(ctx, call_next)` 函数能做四件事。按你应当犹豫的程度递增排列：

* **观察。**计时、计数、记录日志。就是上面的计时中间件。
* **拒绝。**抛出一个 `MCPError` 来**代替**调用 `call_next(ctx)`，这一条消息就会以 JSON-RPC 错误作答。连接保持不断；下一条消息照常通过。就是上面的并发上限。服务器也是这样按调用方对 `subscriptions/listen` 设限的：订阅页面的 **[决定谁可以监听](../handlers/subscriptions.md#deciding-who-may-watch)** 一节有完整的讲解。
* **改写。**`ctx` 是一个 dataclass：`await call_next(dataclasses.replace(ctx, params=...))` 会把与客户端所发不同的参数交给链条剩下的部分。要修改 `_meta`，就改为传入 `ctx.with_meta({key: value})`；值为 `None` 时会移除对应的条目。永远不要改写 `initialize`：客户端拿到的结果是根据你改写后的参数构建的，但服务器提交连接状态时依据的是线路上的原始参数。两端可能在握手结束时对协商结果各执一词。
* **作答。**不调用 `call_next(ctx)` 而直接返回一个结果，它就会作为你的响应发给客户端。`call_next` 交给你的是最终的线路形式，而流水线从不修补你返回的内容，所以整个信封都由你负责：在 2026 年代的连接上，这包括 `serverInfo` 的 `_meta` 戳记——SDK 会给处理函数的结果加上它，但不会给你的结果加。

!!! check
    `initialize` 也是中间件包裹的对象之一，而且中间件是你能拿到的**唯一**钩子。试图用 `add_request_handler` 接管它，SDK 会拒绝：

    ```text
    ValueError: 'initialize' is handled by the server runner and cannot be overridden;
    use Server.middleware to observe or wrap initialization
    ```

!!! warning
    `initialize` 是内联处理的：在你的中间件链返回之前，服务器不会再读取任何入站消息。因此，在处理 `initialize` 期间等待一个服务器到客户端的请求（`ctx.session.send_request(...)`、一次征询（elicitation））会**让连接死锁**：你在等待的响应永远无法被读到。发后即忘的通知没有问题。

## 唯一一个默认启用的中间件 {#the-one-middleware-that-ships-on-by-default}

每个服务器的列表上都已经有一个中间件：为每条消息发出一个 OpenTelemetry span 的那个。你不用追加它，大多数时候也不用去想它。在你安装导出器之前它什么都不做，它有自己的页面：**[OpenTelemetry](../run/opentelemetry.md)**。

!!! info
    如果你写过 ASGI 中间件，这个形状你已经认识了。Starlette 的 `(scope, receive, send)` 变成了 `(ctx, call_next)`，而且它运行在传输**之后**，作用于解码后的消息而不是原始 HTTP 请求。两者可以组合：挂在 `streamable_http_app()` 上的 Starlette 中间件看到的是 HTTP；这里看到的是 MCP。

## 回顾 {#recap}

* 中间件是 `async (ctx, call_next) -> result`，以 `MCPServer(middleware=[...])` 传入（或追加到 `mcp.middleware`），在低层 `Server` 上则追加到 `server.middleware`。
* 它包裹**每一条**到达服务器的入站消息（`server/discover`、`initialize`、请求、通知、未知方法），按从外到内的顺序执行。
* 继承 `MethodMiddleware` 即可包裹单个方法，并使用带类型的参数和结果。
* 用 `ctx.request_id is None` 区分通知和请求。
* 抛出异常而不调用 `call_next` 即可拒绝一条消息；连接不受影响。
* `OutgoingMiddleware(fn)` 包裹处理函数在返回结果之前发送的消息。
* 来自扩展的中间件运行在你的中间件内层。**[中间件顺序](extension-points.md#middleware-order)** 列出了每一步。
* SDK 自己的 OpenTelemetry 追踪也是一个中间件，已经在列表上了。见 **[OpenTelemetry](../run/opentelemetry.md)**。
* 中间件是临时性的：它可能在某个 2.x 次版本中改变。

包裹请求的东西就这些了。**[授权](../run/authorization.md)** 决定的则是请求究竟能不能运行。
