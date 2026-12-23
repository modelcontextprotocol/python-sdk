---
translation:
  sections: [9ab924148b3ff034, 71f15c984b04de78, 33c45572e708d0df, 1999ab6f97a82ac9]
  tool: 1
---
# MCPServer y FastMCP {#mcpserver-and-fastmcp}

**`MCPServer`** es la clase de servidor de alto nivel de este SDK. **[FastMCP](https://gofastmcp.com)** es un proyecto aparte.

Es fácil confundirlos, porque `MCPServer` se llamaba `FastMCP` en la v1 de este SDK.

## ¿Cuál estoy usando? {#which-one-am-i-using}

Mira la importación:

| Importación | Proyecto | Paquete de PyPI |
| --- | --- | --- |
| `from mcp.server import MCPServer` | Este SDK, v2 | `mcp` |
| `from mcp.server.mcpserver import MCPServer` | Este SDK, v2 | `mcp` |
| `from mcp.server.fastmcp import FastMCP` | Este SDK, v1 | `mcp` |
| `from fastmcp import FastMCP` | FastMCP | `fastmcp` |

Los dos proyectos tienen gestores de incidencias separados: [el de este SDK](https://github.com/modelcontextprotocol/python-sdk/issues) y [el de FastMCP](https://github.com/PrefectHQ/fastmcp/issues).

## Por qué cambió el nombre {#why-the-name-changed}

`MCPServer` empezó como FastMCP 1.0, que Jeremiah Lowin escribió y aportó a este SDK en 2024. Después, [FastMCP](https://gofastmcp.com) siguió su camino como proyecto propio. Tener dos clases distintas llamadas `FastMCP` resultaba confuso, así que en v2 renombramos la nuestra.

## Mi tutorial importa `mcp.server.fastmcp` {#my-tutorial-imports-mcpserverfastmcp}

Ese tutorial se escribió para la v1 de este SDK. En v2, la importación falla con `No module named 'mcp.server.fastmcp'`.

Cambia la importación y el nombre de la clase:

```diff
-from mcp.server.fastmcp import FastMCP
+from mcp.server import MCPServer

-mcp = FastMCP("Bookshop")
+mcp = MCPServer("Bookshop")
```

Si el tutorial pasa `host`, `port`, `json_response` o `stateless_http` a `FastMCP(...)`, pásalos a `mcp.run(...)` en su lugar. Si llama a `mcp.streamable_http_app()`, pasa todos menos `port` a ese método. La **[guía de migración](migration.md#fastmcp-renamed-to-mcpserver)** enumera los demás cambios.
