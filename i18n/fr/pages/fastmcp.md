---
translation:
  sections: [9ab924148b3ff034, 71f15c984b04de78, 33c45572e708d0df, 1999ab6f97a82ac9]
  tool: 1
---
# MCPServer et FastMCP {#mcpserver-and-fastmcp}

**`MCPServer`** est la classe serveur de haut niveau de ce SDK. **[FastMCP](https://gofastmcp.com)** est un projet distinct.

Il est facile de les confondre, car `MCPServer` s’appelait `FastMCP` dans la v1 de ce SDK.

## Lequel est-ce que j’utilise ? {#which-one-am-i-using}

Vérifiez l’import :

| Import | Projet | Paquet PyPI |
| --- | --- | --- |
| `from mcp.server import MCPServer` | Ce SDK, v2 | `mcp` |
| `from mcp.server.mcpserver import MCPServer` | Ce SDK, v2 | `mcp` |
| `from mcp.server.fastmcp import FastMCP` | Ce SDK, v1 | `mcp` |
| `from fastmcp import FastMCP` | FastMCP | `fastmcp` |

Les deux projets ont des outils de suivi de tickets distincts : [celui de ce SDK](https://github.com/modelcontextprotocol/python-sdk/issues) et [celui de FastMCP](https://github.com/PrefectHQ/fastmcp/issues).

## Pourquoi le nom a changé {#why-the-name-changed}

`MCPServer` a commencé sous le nom de FastMCP 1.0, que Jeremiah Lowin a écrit et intégré à ce SDK en 2024. [FastMCP](https://gofastmcp.com) a ensuite poursuivi son chemin comme projet à part entière. Avoir deux classes différentes nommées `FastMCP` prêtait à confusion ; nous avons donc renommé la nôtre en v2.

## Mon tutoriel importe `mcp.server.fastmcp` {#my-tutorial-imports-mcpserverfastmcp}

Ce tutoriel a été écrit pour la v1 de ce SDK. En v2, l’import échoue avec `No module named 'mcp.server.fastmcp'`.

Modifiez l’import et le nom de la classe :

```diff
-from mcp.server.fastmcp import FastMCP
+from mcp.server import MCPServer

-mcp = FastMCP("Bookshop")
+mcp = MCPServer("Bookshop")
```

Si le tutoriel transmet `host`, `port`, `json_response` ou `stateless_http` à `FastMCP(...)`, transmettez-les plutôt à `mcp.run(...)`. S’il appelle `mcp.streamable_http_app()`, transmettez-les tous sauf `port` à cette méthode. Le **[Guide de migration](migration.md#fastmcp-renamed-to-mcpserver)** répertorie les autres changements.
