---
translation:
  sections: [91b80dbbd2aa1aa1]
  tool: 1
---
# 进阶 {#advanced}

其他各节涵盖了普通服务器或客户端需要的一切。这一节是在 `MCPServer` 的便利层碍事时才用得上的变通手段：

* **[底层 Server](low-level-server.md)**：`MCPServer` 构建于其上的类。手写模式、`on_*` 处理函数、没有任何替你做的检查，还有你自己的自定义 JSON-RPC 方法。
* **[分页](pagination.md)**：用底层 `Server` 分页返回长列表。
* **[中间件](middleware.md)**：在每个请求和通知前后运行你自己的代码。
* **[请求头参数](header-parameters.md)**：让网关根据工具调用的某个参数来路由这次调用。

有几样东西你可能理所当然地想在这里找，但它们其实放在实际用到它们的地方：

* **MCP Apps**、**Skills** 和**编写扩展**在 **[扩展](extensions.md)** 下。
* **授权**在 **[运行与部署](../run/index.md)** 下，因为服务器是在部署的地方加以保护的。
* **OAuth**、**身份断言**、连接**多个服务器**以及响应**缓存**都在 **[客户端](../client/index.md)** 下。
* **多轮往返（multi-round-trip）请求**和**订阅**在 **[在处理函数内部](../handlers/index.md)** 下，因为两者都是处理函数**做**的事。
* **URI 模板**在 **[服务器](../servers/index.md)** 下，挨着资源。
* **[协议版本](../protocol-versions.md)** 和 **[已弃用功能](../deprecated.md)** 在 **快速开始** 下。

如果不确定自己需不需要这一节，那就是不需要。
