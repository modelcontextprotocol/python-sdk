---
translation:
  sections: [9ab924148b3ff034, 71f15c984b04de78, 33c45572e708d0df, 1999ab6f97a82ac9]
  tool: 1
---
# MCPServer ve FastMCP {#mcpserver-and-fastmcp}

**`MCPServer`**, bu SDK'daki üst düzey sunucu sınıfıdır. **[FastMCP](https://gofastmcp.com)** ise ayrı bir projedir.

İkisi kolayca karıştırılır, çünkü bu SDK'nın v1 sürümünde `MCPServer`'ın adı `FastMCP`'ydi.

## Hangisini kullanıyorum? {#which-one-am-i-using}

İçe aktarma satırına bakın:

| İçe aktarma | Proje | PyPI paketi |
| --- | --- | --- |
| `from mcp.server import MCPServer` | Bu SDK, v2 | `mcp` |
| `from mcp.server.mcpserver import MCPServer` | Bu SDK, v2 | `mcp` |
| `from mcp.server.fastmcp import FastMCP` | Bu SDK, v1 | `mcp` |
| `from fastmcp import FastMCP` | FastMCP | `fastmcp` |

İki projenin ayrı sorun takip sistemleri var: [bu SDK'nınki](https://github.com/modelcontextprotocol/python-sdk/issues) ve [FastMCP'ninki](https://github.com/PrefectHQ/fastmcp/issues).

## Adın değişme nedeni {#why-the-name-changed}

`MCPServer`, Jeremiah Lowin'in 2024'te yazıp bu SDK'ya kazandırdığı FastMCP 1.0 olarak başladı. [FastMCP](https://gofastmcp.com) daha sonra kendi başına bir proje olarak yoluna devam etti. `FastMCP` adında iki farklı sınıf olması kafa karıştırıcıydı, bu yüzden v2'de bizimkini yeniden adlandırdık.

## Eğitimim `mcp.server.fastmcp` modülünü içe aktarıyor {#my-tutorial-imports-mcpserverfastmcp}

O eğitim bu SDK'nın v1 sürümü için yazıldı. v2'de içe aktarma `No module named 'mcp.server.fastmcp'` hatasıyla başarısız olur.

İçe aktarmayı ve sınıf adını değiştirin:

```diff
-from mcp.server.fastmcp import FastMCP
+from mcp.server import MCPServer

-mcp = FastMCP("Bookshop")
+mcp = MCPServer("Bookshop")
```

Eğitim `FastMCP(...)` çağrısına `host`, `port`, `json_response` veya `stateless_http` geçiriyorsa, bunları `mcp.run(...)` çağrısına geçirin. `mcp.streamable_http_app()` çağırıyorsa, `port` dışındaki tümünü bu metoda geçirin. Diğer değişiklikler **[Geçiş rehberi](migration.md#fastmcp-renamed-to-mcpserver)** sayfasında listelenir.
