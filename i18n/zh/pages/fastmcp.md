---
translation:
  sections: [9ab924148b3ff034, 71f15c984b04de78, 33c45572e708d0df, 1999ab6f97a82ac9]
  tool: 1
---
# MCPServer 与 FastMCP {#mcpserver-and-fastmcp}

**`MCPServer`** 是本 SDK 中的高层服务器类。**[FastMCP](https://gofastmcp.com)** 是另一个独立项目。

两者很容易混淆，因为在本 SDK 的 v1 中，`MCPServer` 就叫 `FastMCP`。

## 我用的是哪一个？ {#which-one-am-i-using}

看导入语句：

| 导入 | 项目 | PyPI 包 |
| --- | --- | --- |
| `from mcp.server import MCPServer` | 本 SDK，v2 | `mcp` |
| `from mcp.server.mcpserver import MCPServer` | 本 SDK，v2 | `mcp` |
| `from mcp.server.fastmcp import FastMCP` | 本 SDK，v1 | `mcp` |
| `from fastmcp import FastMCP` | FastMCP | `fastmcp` |

两个项目的 issue 跟踪器是分开的：[本 SDK 的](https://github.com/modelcontextprotocol/python-sdk/issues) 和 [FastMCP 的](https://github.com/PrefectHQ/fastmcp/issues)。

## 名字为什么变了 {#why-the-name-changed}

`MCPServer` 最早是 FastMCP 1.0，由 Jeremiah Lowin 编写，并于 2024 年贡献给本 SDK。此后 [FastMCP](https://gofastmcp.com) 作为独立项目继续发展。存在两个都叫 `FastMCP` 的类容易让人困惑，所以我们在 v2 中把自己的这个重新命名了。

## 我看的教程导入的是 `mcp.server.fastmcp` {#my-tutorial-imports-mcpserverfastmcp}

那篇教程是为本 SDK 的 v1 写的。在 v2 上，这个导入会失败，报 `No module named 'mcp.server.fastmcp'`。

改掉导入语句和类名：

```diff
-from mcp.server.fastmcp import FastMCP
+from mcp.server import MCPServer

-mcp = FastMCP("Bookshop")
+mcp = MCPServer("Bookshop")
```

如果教程把 `host`、`port`、`json_response` 或 `stateless_http` 传给了 `FastMCP(...)`，改成传给 `mcp.run(...)`。如果它调用了 `mcp.streamable_http_app()`，就把除 `port` 以外的参数都传给这个方法。其他变更列在 **[迁移指南](migration.md#fastmcp-renamed-to-mcpserver)** 中。
