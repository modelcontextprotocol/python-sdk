---
translation:
  sections: [9ab924148b3ff034, 71f15c984b04de78, 33c45572e708d0df, 1999ab6f97a82ac9]
  tool: 1
---
# MCPServer e FastMCP {#mcpserver-and-fastmcp}

**`MCPServer`** é a classe de servidor de alto nível deste SDK. **[FastMCP](https://gofastmcp.com)** é um projeto separado.

É fácil confundir os dois, porque o `MCPServer` se chamava `FastMCP` na v1 deste SDK.

## Qual deles estou usando? {#which-one-am-i-using}

Olhe o import:

| Import | Projeto | Pacote no PyPI |
| --- | --- | --- |
| `from mcp.server import MCPServer` | Este SDK, v2 | `mcp` |
| `from mcp.server.mcpserver import MCPServer` | Este SDK, v2 | `mcp` |
| `from mcp.server.fastmcp import FastMCP` | Este SDK, v1 | `mcp` |
| `from fastmcp import FastMCP` | FastMCP | `fastmcp` |

Os dois projetos têm issue trackers separados: [o deste SDK](https://github.com/modelcontextprotocol/python-sdk/issues) e [o do FastMCP](https://github.com/PrefectHQ/fastmcp/issues).

## Por que o nome mudou {#why-the-name-changed}

O `MCPServer` começou como FastMCP 1.0, que Jeremiah Lowin escreveu e contribuiu para este SDK em 2024. Depois disso, o [FastMCP](https://gofastmcp.com) seguiu como projeto próprio. Ter duas classes diferentes chamadas `FastMCP` era confuso, então renomeamos a nossa na v2.

## Meu tutorial importa `mcp.server.fastmcp` {#my-tutorial-imports-mcpserverfastmcp}

Esse tutorial foi escrito para a v1 deste SDK. Na v2, o import falha com `No module named 'mcp.server.fastmcp'`.

Mude o import e o nome da classe:

```diff
-from mcp.server.fastmcp import FastMCP
+from mcp.server import MCPServer

-mcp = FastMCP("Bookshop")
+mcp = MCPServer("Bookshop")
```

Se o tutorial passa `host`, `port`, `json_response` ou `stateless_http` para `FastMCP(...)`, passe esses argumentos para `mcp.run(...)`. Se ele chama `mcp.streamable_http_app()`, passe todos, menos `port`, para esse método. O **[Guia de migração](migration.md#fastmcp-renamed-to-mcpserver)** lista as outras mudanças.
