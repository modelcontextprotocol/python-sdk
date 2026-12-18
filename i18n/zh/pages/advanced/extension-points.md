---
translation:
  sections: [3915ee81a7a7cafa, 42288e2fbd9043b3, d42ec9bbba09d71b, 82cfd88f5a321655]
  tool: 1
---
# 扩展点 {#extension-points}

**扩展点**是一种公开 API，让独立的包可以为客户端或服务器添加行为。[SEP-3371](https://github.com/modelcontextprotocol/modelcontextprotocol/pull/3371) 定义了三个扩展点：注册、自定义方法和中间件。

SDK 为客户端和服务器两种角色都实现了 SEP-3371，但有 [一些差异](#differences-from-the-sep)。示例见 **[使用扩展](extensions.md)** 和 **[编写扩展](writing-extensions.md)**。

| | 服务器 | 客户端 |
| --- | --- | --- |
| **注册** | | |
| 启用扩展 | `MCPServer(extensions=...)`、`apply_extensions()` | `Client(extensions=...)` |
| 声明扩展的能力 | `identifier`、`settings()` | `identifier`、`settings()` |
| 声明依赖 | `requires_extensions`、`requires_capabilities` | `requires_extensions`、`requires_capabilities` |
| 列出已注册的扩展 | `server.extensions`、`on_extensions_registered()` | `client.extensions`、`on_extensions_registered()` |
| 读取对端的能力 | `ctx.session` 上的 `client_capabilities` | `client.server_capabilities` |
| **自定义方法** | | |
| 处理 | `methods()` 中的 `Method.server_binding()`、`Server.add_method()` | `notifications()` 中的 `Method.client_binding()` |
| 发送 | `ctx.session.notify()` | `client.request()`、`client.notify()` |
| **中间件** | | |
| 由应用添加 | `MCPServer(middleware=...)`、`server.middleware` | `Client(middleware=...)` |
| 由扩展添加 | `middleware_layers()` | `middleware_layers()` |
| 包装客户端的消息 | `MethodMiddleware`、`async (ctx, call_next)` | `async (message, call_next)` |
| 包装服务器的通知 | `OutgoingMiddleware` | `NotificationFilter` |

## 暂定 API {#provisional-apis}

**暂定** API 可能在 2.x 的次版本中发生变化。中间件属于暂定 API。在 SEP-3371 进入 Final 状态之前，以下 API 也是暂定的：

* `Method`、`client.request()`、`client.notify()`、`ctx.session.notify()`，以及其他所有接受 `Method` 的调用。
* `apply_extensions`、`ResourceProvider`、`MCPServer.extensions`、`ctx.extension_state()`、`ctx.with_meta()` 和 `client.extension()`。
* 扩展的 `extension_lifespan`、`requires_extensions`、`requires_capabilities` 和 `on_extensions_registered`。

其中一部分有稳定的替代方案：

| 目的 | 做法 |
| --- | --- |
| 处理自定义请求 | 从 `methods()` 返回 `MethodBinding(name, params_type, handler)` |
| 发送自定义请求 | 调用 `client.session.send_request()`，配合 `Request` 子类使用 |
| 在客户端处理自定义通知 | 从 `notifications()` 返回 `NotificationBinding` |
| 在服务器端的工具调用前后运行代码 | 重写 `Extension.intercept_tool_call()` |

## 中间件顺序 {#middleware-order}

无论在哪一端，都先按列表顺序运行应用的中间件。随后是各个扩展的中间件：扩展之间按 `extensions=[...]` 的顺序，扩展内部按各自列表的顺序。结果、错误和服务器的通知则按相反的顺序经过中间件。依赖不影响顺序。

客户端发送请求时：

1. 客户端检查缓存，序列化参数，并添加自己的 `_meta` 条目，其中包括追踪上下文。
2. 运行应用的中间件。
3. 运行扩展的中间件。
4. 客户端添加请求 ID、进度令牌和 HTTP 头，然后发送请求。
5. 结果经中间件返回，再由客户端校验。

服务器收到请求时：

1. 传输层检查授权并解析 JSON-RPC 消息。
2. 先运行 SDK 内置的中间件，再运行应用的中间件。
3. 服务器找到处理函数并校验参数。
4. 运行扩展的中间件。
5. 先运行 `intercept_tool_call` 钩子或资源提供者，再运行处理函数。
6. 结果经扩展的中间件返回。随后服务器校验并序列化结果，再经应用的中间件返回。

要在两个扩展之间运行自己的中间件，可以继承前一个扩展，并从 `middleware_layers()` 返回 `[*super().middleware_layers(), your_middleware]`。

同一个请求的响应流中，消息保持有序。服务器会并发处理不同的请求和通知，所以对应的处理函数可能以任意顺序开始执行。

## 与 SEP 的差异 {#differences-from-the-sep}

下面这些差异最有可能影响你的扩展：

* 如果工具名称或资源 URI 已经注册过，`MCPServer` 不会抛出错误，而是记录一条警告并保留先注册的那个。请给工具和资源加上前缀。
* `NotificationFilter` 是同步的，也没有 `call_next`。要在自定义通知到达时 `await` 某个操作，使用 `Method.client_binding()`。
* 客户端中间件看不到 SDK 发送的 `notifications/cancelled`。要在请求取消后做清理，把 `call_next` 放进 `try`/`finally`。
* 在核心请求和结果中，SDK 会丢弃值为 `null` 的 `_meta` 条目。把条目缺失和值为 `null` 当作同一种情况处理。
