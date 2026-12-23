---
translation:
  sections: [9ab924148b3ff034, 71f15c984b04de78, 33c45572e708d0df, 1999ab6f97a82ac9]
  tool: 1
---
# MCPServer और FastMCP {#mcpserver-and-fastmcp}

**`MCPServer`** इस SDK की high-level server class है। **[FastMCP](https://gofastmcp.com)** एक अलग project है।

इन दोनों में उलझन होना आसान है, क्योंकि इस SDK के v1 में `MCPServer` का नाम `FastMCP` था।

## मैं कौन-सा इस्तेमाल कर रहा हूँ? {#which-one-am-i-using}

import देखें:

| Import | Project | PyPI package |
| --- | --- | --- |
| `from mcp.server import MCPServer` | यह SDK, v2 | `mcp` |
| `from mcp.server.mcpserver import MCPServer` | यह SDK, v2 | `mcp` |
| `from mcp.server.fastmcp import FastMCP` | यह SDK, v1 | `mcp` |
| `from fastmcp import FastMCP` | FastMCP | `fastmcp` |

दोनों projects के issue tracker अलग-अलग हैं: [इस SDK का](https://github.com/modelcontextprotocol/python-sdk/issues) और [FastMCP का](https://github.com/PrefectHQ/fastmcp/issues)।

## नाम क्यों बदला {#why-the-name-changed}

`MCPServer` की शुरुआत FastMCP 1.0 के रूप में हुई थी, जिसे Jeremiah Lowin ने लिखा और 2024 में इस SDK में योगदान किया। इसके बाद [FastMCP](https://gofastmcp.com) अपने अलग project के रूप में आगे बढ़ता रहा। `FastMCP` नाम की दो अलग-अलग classes होने से उलझन होती थी, इसलिए हमने v2 में अपनी class का नाम बदल दिया।

## मेरा tutorial `mcp.server.fastmcp` import करता है {#my-tutorial-imports-mcpserverfastmcp}

वह tutorial इस SDK के v1 के लिए लिखा गया था। v2 पर यह import `No module named 'mcp.server.fastmcp'` के साथ fail होता है।

import और class का नाम बदलें:

```diff
-from mcp.server.fastmcp import FastMCP
+from mcp.server import MCPServer

-mcp = FastMCP("Bookshop")
+mcp = MCPServer("Bookshop")
```

अगर tutorial `FastMCP(...)` को `host`, `port`, `json_response` या `stateless_http` pass करता है, तो इन्हें `mcp.run(...)` को pass करें। अगर वह `mcp.streamable_http_app()` call करता है, तो `port` को छोड़कर बाकी सब उसी method को pass करें। बाकी बदलावों की सूची **[Migration Guide](migration.md#fastmcp-renamed-to-mcpserver)** में है।
