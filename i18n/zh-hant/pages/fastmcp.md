---
translation:
  sections: [9ab924148b3ff034, 71f15c984b04de78, 33c45572e708d0df, 1999ab6f97a82ac9]
  tool: 1
---
# MCPServer 與 FastMCP {#mcpserver-and-fastmcp}

**`MCPServer`** 是這個 SDK 裡的高階伺服器類別。**[FastMCP](https://gofastmcp.com)** 則是另一個獨立的專案。

兩者很容易搞混，因為在這個 SDK 的 v1 裡，`MCPServer` 就叫做 `FastMCP`。

## 我用的是哪一個？ {#which-one-am-i-using}

看 import 就知道：

| 匯入 | 專案 | PyPI 套件 |
| --- | --- | --- |
| `from mcp.server import MCPServer` | 這個 SDK，v2 | `mcp` |
| `from mcp.server.mcpserver import MCPServer` | 這個 SDK，v2 | `mcp` |
| `from mcp.server.fastmcp import FastMCP` | 這個 SDK，v1 | `mcp` |
| `from fastmcp import FastMCP` | FastMCP | `fastmcp` |

兩個專案有各自的 issue tracker：[這個 SDK 的](https://github.com/modelcontextprotocol/python-sdk/issues)和 [FastMCP 的](https://github.com/PrefectHQ/fastmcp/issues)。

## 名稱為什麼改了 {#why-the-name-changed}

`MCPServer` 一開始是 FastMCP 1.0，由 Jeremiah Lowin 撰寫，並在 2024 年貢獻給這個 SDK。之後 [FastMCP](https://gofastmcp.com) 以獨立專案的形式繼續發展。同時存在兩個叫 `FastMCP` 的類別很容易混淆，所以我們在 v2 把自己的那個改了名。

## 我的教學文章 import 的是 `mcp.server.fastmcp` {#my-tutorial-imports-mcpserverfastmcp}

那份教學是為這個 SDK 的 v1 寫的。在 v2 上，這樣 import 會失敗，並出現 `No module named 'mcp.server.fastmcp'`。

把 import 和類別名稱改掉：

```diff
-from mcp.server.fastmcp import FastMCP
+from mcp.server import MCPServer

-mcp = FastMCP("Bookshop")
+mcp = MCPServer("Bookshop")
```

如果教學裡把 `host`、`port`、`json_response` 或 `stateless_http` 傳給 `FastMCP(...)`，改成傳給 `mcp.run(...)`。如果它呼叫的是 `mcp.streamable_http_app()`，除了 `port` 以外全部傳給這個方法。其他變更列在 **[遷移指南](migration.md#fastmcp-renamed-to-mcpserver)**。
