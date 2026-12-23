---
translation:
  sections: [9ab924148b3ff034, 71f15c984b04de78, 33c45572e708d0df, 1999ab6f97a82ac9]
  tool: 1
---
# MCPServer и FastMCP {#mcpserver-and-fastmcp}

**`MCPServer`** — высокоуровневый класс сервера в этом SDK. **[FastMCP](https://gofastmcp.com)** — отдельный проект.

Их легко перепутать: в v1 этого SDK класс `MCPServer` назывался `FastMCP`.

## Какой из них я использую? {#which-one-am-i-using}

Посмотрите на импорт:

| Импорт | Проект | Пакет на PyPI |
| --- | --- | --- |
| `from mcp.server import MCPServer` | Этот SDK, v2 | `mcp` |
| `from mcp.server.mcpserver import MCPServer` | Этот SDK, v2 | `mcp` |
| `from mcp.server.fastmcp import FastMCP` | Этот SDK, v1 | `mcp` |
| `from fastmcp import FastMCP` | FastMCP | `fastmcp` |

У проектов отдельные трекеры задач: [у этого SDK](https://github.com/modelcontextprotocol/python-sdk/issues) и [у FastMCP](https://github.com/PrefectHQ/fastmcp/issues).

## Почему изменилось название {#why-the-name-changed}

`MCPServer` начинался как FastMCP 1.0 — его написал Jeremiah Lowin и в 2024 году передал этому SDK. Затем [FastMCP](https://gofastmcp.com) продолжил развиваться как самостоятельный проект. Два разных класса с именем `FastMCP` вводили в заблуждение, поэтому в v2 мы переименовали свой.

## В моём руководстве импортируется `mcp.server.fastmcp` {#my-tutorial-imports-mcpserverfastmcp}

Это руководство написано для v1 этого SDK. В v2 импорт завершается ошибкой `No module named 'mcp.server.fastmcp'`.

Измените импорт и имя класса:

```diff
-from mcp.server.fastmcp import FastMCP
+from mcp.server import MCPServer

-mcp = FastMCP("Bookshop")
+mcp = MCPServer("Bookshop")
```

Если в руководстве параметры `host`, `port`, `json_response` или `stateless_http` передаются в `FastMCP(...)`, передайте их вместо этого в `mcp.run(...)`. Если вызывается `mcp.streamable_http_app()`, передайте в этот метод все параметры, кроме `port`. Остальные изменения перечислены в **[руководстве по миграции](migration.md#fastmcp-renamed-to-mcpserver)**.
