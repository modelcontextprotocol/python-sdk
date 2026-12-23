---
translation:
  sections: [9ab924148b3ff034, 71f15c984b04de78, 33c45572e708d0df, 1999ab6f97a82ac9]
  tool: 1
---
# MCPServer і FastMCP {#mcpserver-and-fastmcp}

**`MCPServer`** — це високорівневий клас сервера в цьому SDK. **[FastMCP](https://gofastmcp.com)** — окремий проєкт.

Їх легко сплутати, бо у v1 цього SDK клас `MCPServer` називався `FastMCP`.

## Який із них я використовую? {#which-one-am-i-using}

Подивіться на імпорт:

| Імпорт | Проєкт | Пакет PyPI |
| --- | --- | --- |
| `from mcp.server import MCPServer` | Цей SDK, v2 | `mcp` |
| `from mcp.server.mcpserver import MCPServer` | Цей SDK, v2 | `mcp` |
| `from mcp.server.fastmcp import FastMCP` | Цей SDK, v1 | `mcp` |
| `from fastmcp import FastMCP` | FastMCP | `fastmcp` |

У цих двох проєктів окремі трекери задач: [у цього SDK](https://github.com/modelcontextprotocol/python-sdk/issues) та [у FastMCP](https://github.com/PrefectHQ/fastmcp/issues).

## Чому змінилася назва {#why-the-name-changed}

`MCPServer` починався як FastMCP 1.0 — його написав Jeremiah Lowin і 2024 року передав цьому SDK. Потім [FastMCP](https://gofastmcp.com) розвивався далі як окремий проєкт. Два різні класи з назвою `FastMCP` збивали з пантелику, тому у v2 ми перейменували свій.

## У моєму посібнику імпортується `mcp.server.fastmcp` {#my-tutorial-imports-mcpserverfastmcp}

Той посібник написано для v1 цього SDK. У v2 такий імпорт завершується помилкою `No module named 'mcp.server.fastmcp'`.

Змініть імпорт і назву класу:

```diff
-from mcp.server.fastmcp import FastMCP
+from mcp.server import MCPServer

-mcp = FastMCP("Bookshop")
+mcp = MCPServer("Bookshop")
```

Якщо в посібнику `host`, `port`, `json_response` або `stateless_http` передаються у `FastMCP(...)`, передайте їх натомість у `mcp.run(...)`. Якщо в ньому викликається `mcp.streamable_http_app()`, передайте в цей метод усі, крім `port`. Решту змін перелічено в **[посібнику з міграції](migration.md#fastmcp-renamed-to-mcpserver)**.
