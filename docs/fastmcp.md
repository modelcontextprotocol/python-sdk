# MCPServer and FastMCP

**`MCPServer`** is the high-level server class in this SDK. **[FastMCP](https://gofastmcp.com)** is a separate project.

They are easy to confuse, because `MCPServer` was called `FastMCP` in v1 of this SDK.

## Which one am I using?

Check the import:

| Import | Project | PyPI package |
| --- | --- | --- |
| `from mcp.server import MCPServer` | This SDK, v2 | `mcp` |
| `from mcp.server.mcpserver import MCPServer` | This SDK, v2 | `mcp` |
| `from mcp.server.fastmcp import FastMCP` | This SDK, v1 | `mcp` |
| `from fastmcp import FastMCP` | FastMCP | `fastmcp` |

The two projects have separate issue trackers: [this SDK's](https://github.com/modelcontextprotocol/python-sdk/issues) and [FastMCP's](https://github.com/PrefectHQ/fastmcp/issues).

## Why the name changed

`MCPServer` started as FastMCP 1.0, which Jeremiah Lowin wrote and contributed to this SDK in 2024. [FastMCP](https://gofastmcp.com) then continued as its own project. Having two different classes called `FastMCP` was confusing, so we renamed ours in v2.

## My tutorial imports `mcp.server.fastmcp`

That tutorial was written for v1 of this SDK. On v2, the import fails with `No module named 'mcp.server.fastmcp'`.

Change the import and the class name:

```diff
-from mcp.server.fastmcp import FastMCP
+from mcp.server import MCPServer

-mcp = FastMCP("Bookshop")
+mcp = MCPServer("Bookshop")
```

If the tutorial passes `host`, `port`, `json_response` or `stateless_http` to `FastMCP(...)`, pass them to `mcp.run(...)` instead. If it calls `mcp.streamable_http_app()`, pass all except `port` to that method. The **[Migration Guide](migration.md#fastmcp-renamed-to-mcpserver)** lists the other changes.
