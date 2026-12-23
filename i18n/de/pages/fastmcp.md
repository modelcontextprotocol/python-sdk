---
translation:
  sections: [9ab924148b3ff034, 71f15c984b04de78, 33c45572e708d0df, 1999ab6f97a82ac9]
  tool: 1
---
# MCPServer und FastMCP {#mcpserver-and-fastmcp}

**`MCPServer`** ist die High-Level-Server-Klasse in diesem SDK. **[FastMCP](https://gofastmcp.com)** ist ein eigenständiges Projekt.

Die beiden lassen sich leicht verwechseln, denn `MCPServer` hieß in v1 dieses SDK noch `FastMCP`.

## Welches der beiden verwende ich? {#which-one-am-i-using}

Schau auf den Import:

| Import | Projekt | PyPI-Paket |
| --- | --- | --- |
| `from mcp.server import MCPServer` | Dieses SDK, v2 | `mcp` |
| `from mcp.server.mcpserver import MCPServer` | Dieses SDK, v2 | `mcp` |
| `from mcp.server.fastmcp import FastMCP` | Dieses SDK, v1 | `mcp` |
| `from fastmcp import FastMCP` | FastMCP | `fastmcp` |

Die beiden Projekte haben getrennte Issue-Tracker: [den dieses SDK](https://github.com/modelcontextprotocol/python-sdk/issues) und [den von FastMCP](https://github.com/PrefectHQ/fastmcp/issues).

## Warum sich der Name geändert hat {#why-the-name-changed}

`MCPServer` begann als FastMCP 1.0, das Jeremiah Lowin geschrieben und 2024 zu diesem SDK beigesteuert hat. [FastMCP](https://gofastmcp.com) lief danach als eigenes Projekt weiter. Zwei verschiedene Klassen namens `FastMCP` waren verwirrend, deshalb haben wir unsere in v2 umbenannt.

## Mein Tutorial importiert `mcp.server.fastmcp` {#my-tutorial-imports-mcpserverfastmcp}

Dieses Tutorial wurde für v1 dieses SDK geschrieben. Unter v2 schlägt der Import mit `No module named 'mcp.server.fastmcp'` fehl.

Ändere den Import und den Klassennamen:

```diff
-from mcp.server.fastmcp import FastMCP
+from mcp.server import MCPServer

-mcp = FastMCP("Bookshop")
+mcp = MCPServer("Bookshop")
```

Wenn das Tutorial `host`, `port`, `json_response` oder `stateless_http` an `FastMCP(...)` übergibt, übergib sie stattdessen an `mcp.run(...)`. Wenn es `mcp.streamable_http_app()` aufruft, übergib alle außer `port` an diese Methode. Der **[Migrationsleitfaden](migration.md#fastmcp-renamed-to-mcpserver)** listet die übrigen Änderungen auf.
