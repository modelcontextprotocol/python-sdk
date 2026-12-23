---
translation:
  sections: [9ab924148b3ff034, 71f15c984b04de78, 33c45572e708d0df, 1999ab6f97a82ac9]
  tool: 1
---
# MCPServer와 FastMCP {#mcpserver-and-fastmcp}

**`MCPServer`**는 이 SDK의 고수준 서버 클래스입니다. **[FastMCP](https://gofastmcp.com)**는 별도의 프로젝트입니다.

이 SDK의 v1에서는 `MCPServer`가 `FastMCP`라는 이름이었기 때문에 둘을 혼동하기 쉽습니다.

## 지금 사용 중인 쪽 확인하기 {#which-one-am-i-using}

import 문을 확인하세요.

| import 문 | 프로젝트 | PyPI 패키지 |
| --- | --- | --- |
| `from mcp.server import MCPServer` | 이 SDK, v2 | `mcp` |
| `from mcp.server.mcpserver import MCPServer` | 이 SDK, v2 | `mcp` |
| `from mcp.server.fastmcp import FastMCP` | 이 SDK, v1 | `mcp` |
| `from fastmcp import FastMCP` | FastMCP | `fastmcp` |

두 프로젝트는 각각 별도의 이슈 트래커를 사용합니다. [이 SDK의 트래커](https://github.com/modelcontextprotocol/python-sdk/issues)와 [FastMCP의 트래커](https://github.com/PrefectHQ/fastmcp/issues)가 따로 있습니다.

## 이름이 바뀐 이유 {#why-the-name-changed}

`MCPServer`는 Jeremiah Lowin이 작성해 2024년에 이 SDK에 기여한 FastMCP 1.0에서 출발했습니다. 이후 [FastMCP](https://gofastmcp.com)는 독자적인 프로젝트로 이어졌습니다. `FastMCP`라는 이름의 클래스가 둘이 되면서 혼란스러웠기 때문에, v2에서 이 SDK의 클래스 이름을 바꿨습니다.

## 튜토리얼이 `mcp.server.fastmcp`를 import하는 경우 {#my-tutorial-imports-mcpserverfastmcp}

그 튜토리얼은 이 SDK의 v1을 기준으로 작성된 것입니다. v2에서는 이 import가 `No module named 'mcp.server.fastmcp'` 오류로 실패합니다.

import 문과 클래스 이름을 바꾸세요.

```diff
-from mcp.server.fastmcp import FastMCP
+from mcp.server import MCPServer

-mcp = FastMCP("Bookshop")
+mcp = MCPServer("Bookshop")
```

튜토리얼이 `FastMCP(...)`에 `host`, `port`, `json_response`, `stateless_http`를 전달한다면, 대신 `mcp.run(...)`에 전달하세요. `mcp.streamable_http_app()`을 호출한다면 `port`를 제외한 나머지를 이 메서드에 전달하세요. 나머지 변경 사항은 **[마이그레이션 가이드](migration.md#fastmcp-renamed-to-mcpserver)**에 정리되어 있습니다.
