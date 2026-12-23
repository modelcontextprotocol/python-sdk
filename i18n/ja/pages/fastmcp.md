---
translation:
  sections: [9ab924148b3ff034, 71f15c984b04de78, 33c45572e708d0df, 1999ab6f97a82ac9]
  tool: 1
---
# MCPServer と FastMCP {#mcpserver-and-fastmcp}

**`MCPServer`** は、この SDK の高レベルなサーバークラスです。**[FastMCP](https://gofastmcp.com)** は別のプロジェクトです。

この SDK の v1 では `MCPServer` が `FastMCP` という名前だったため、両者は混同しやすくなっています。

## どちらを使っているか {#which-one-am-i-using}

import 文を確認してください。

| import | プロジェクト | PyPI パッケージ |
| --- | --- | --- |
| `from mcp.server import MCPServer` | この SDK、v2 | `mcp` |
| `from mcp.server.mcpserver import MCPServer` | この SDK、v2 | `mcp` |
| `from mcp.server.fastmcp import FastMCP` | この SDK、v1 | `mcp` |
| `from fastmcp import FastMCP` | FastMCP | `fastmcp` |

2 つのプロジェクトは別々の issue トラッカーを持っています。[この SDK のもの](https://github.com/modelcontextprotocol/python-sdk/issues)と [FastMCP のもの](https://github.com/PrefectHQ/fastmcp/issues)です。

## 名前が変わった理由 {#why-the-name-changed}

`MCPServer` は FastMCP 1.0 として始まりました。これは Jeremiah Lowin が書き、2024 年にこの SDK へ寄贈したものです。その後 [FastMCP](https://gofastmcp.com) は独自のプロジェクトとして発展を続けました。`FastMCP` という同名のクラスが 2 つ存在するのは紛らわしいため、v2 でこちら側の名前を変更しました。

## チュートリアルが `mcp.server.fastmcp` を import している {#my-tutorial-imports-mcpserverfastmcp}

そのチュートリアルは、この SDK の v1 向けに書かれたものです。v2 では、その import は `No module named 'mcp.server.fastmcp'` というエラーで失敗します。

import とクラス名を次のように変更してください。

```diff
-from mcp.server.fastmcp import FastMCP
+from mcp.server import MCPServer

-mcp = FastMCP("Bookshop")
+mcp = MCPServer("Bookshop")
```

チュートリアルが `host`、`port`、`json_response`、`stateless_http` を `FastMCP(...)` に渡している場合は、代わりに `mcp.run(...)` に渡してください。`mcp.streamable_http_app()` を呼び出している場合は、`port` を除くすべてをそのメソッドに渡してください。その他の変更点は **[移行ガイド](migration.md#fastmcp-renamed-to-mcpserver)** にまとめられています。
