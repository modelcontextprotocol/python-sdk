---
translation:
  sections: [e81da19630149750, 8ecdd311dd3a1cb2, 32662ab4ec7acd30, 683a41491a442156, a07f3f5b151ab746, bf6e476b712930c0, 6de30c69c075f6ce]
  tool: 1
---
# MCP Python SDK {#mcp-python-sdk}

**用于构建 MCP 服务器和客户端的官方 Python SDK。**

!!! info "本文档对应 v2"
    从 v1 过来？参见 **[v2 新特性](whats-new.md)**、**[迁移指南](migration.md)** 或 **[v1 文档](https://py.sdk.modelcontextprotocol.io/v1/)**。

## 什么是 MCP？ {#what-is-mcp}

[Model Context Protocol](https://modelcontextprotocol.io) 让你构建服务器，以安全、标准化的方式把数据和功能暴露给 LLM 应用。可以把它想成一套 Web API，只是专为 LLM 交互设计。用这个 SDK 可以：

* **构建 MCP 服务器**，向任意 MCP 宿主暴露工具、资源和提示词。
* **构建 MCP 客户端**，连接到任意 MCP 服务器。
* 支持每一种标准传输方式：stdio、Streamable HTTP 和 SSE。

## 功能 {#features}

* **从类型提示生成模式。** 把[工具](servers/tools.md)、[资源](servers/resources.md)和[提示词](servers/prompts.md)写成 Python 函数，SDK 会生成模式并校验参数。
* **适配任意 MCP 宿主。** [把服务器连接到](get-started/real-host.md) Claude、Cursor、VS Code 等宿主。你的服务器支持当前协议版本，也支持[更早的版本](run/legacy-clients.md)。
* **本地或远程。** 通过 stdio 或 Streamable HTTP [运行服务器](run/index.md)，或者[把它加入 FastAPI 或 Starlette 应用](run/asgi.md)。
* **带 OAuth 的客户端。** [连接到任意 MCP 服务器](client/index.md)。[OAuth 客户端](client/oauth.md)会替你获取、存储并刷新访问令牌。
* **可用于生产。** 要求[授权](run/authorization.md)，用 [OpenTelemetry](run/opentelemetry.md) 追踪请求，并[运行多个工作进程](run/deploy.md)。
* **扩展。** 用 [MCP Apps](advanced/apps.md) 添加交互式界面，提供 [Skills](advanced/skills.md)，或者[编写自己的扩展](advanced/writing-extensions.md)。
* **易于测试。** 在内存中[从 pytest 调用你的服务器](get-started/testing.md)，不需要子进程，也不需要端口。

这个 SDK 平均每天的下载量超过 1000 万次。使用它的项目包括 [Claude Agent SDK](https://github.com/anthropics/claude-agent-sdk-python)、[FastMCP](https://github.com/PrefectHQ/fastmcp)、[Google ADK](https://github.com/google/adk-python)、[OpenAI Agents SDK](https://github.com/openai/openai-agents-python) 和 [Strands Agents](https://github.com/strands-agents/harness-sdk)。

如果觉得这个 SDK 有用，欢迎[在 GitHub 上点个 star](https://github.com/modelcontextprotocol/python-sdk)。

## 环境要求 {#requirements}

需要 Python 3.11+。

## 安装 {#installation}

=== "uv"

    ```bash
    uv add "mcp[cli]"
    ```

=== "pip"

    ```bash
    pip install "mcp[cli]"
    ```

`[cli]` 附加项提供 `mcp` 命令，开发时会用到它。各个依赖的用途见 [安装](get-started/installation.md)。

## 示例 {#example}

### 创建 {#create-it}

创建一个文件 `server.py`：

```python title="server.py"
--8<-- "docs_src/index/tutorial001.py"
```

这就是一个完整的 MCP 服务器。

它暴露了一个 **工具** `add`，以及一个模板化的 **资源** `greeting://{name}`。

### 运行 {#run-it}

```console
uv run mcp dev server.py
```

这会启动你的服务器并打开 [MCP Inspector](https://github.com/modelcontextprotocol/inspector)，一个用来摆弄服务器的交互式界面。打开它打印出的 URL。

!!! note
    Inspector 是一个 Node.js 应用，所以 `mcp dev` 需要 `PATH` 里有 `npx`。

### 试一试 {#try-it}

在 Inspector 里进入 **Tools**，用 `a=1`、`b=2` 调用 `add`。

返回值是 `3`。✨

那个表单（一个给 `a` 的必填整数字段，另一个给 `b`）是 Inspector 根据你的类型提示生成的。Claude 也会这样做，其他所有 MCP 宿主也一样。

现在进入 **Resources**，读取 `greeting://World`：

```text
Hello, World!
```

### 回顾 {#recap}

回头再看看你 **没有** 写的东西：

* 没有 JSON Schema。`a: int, b: int` **就是** 模式。
* 没有请求解析，没有序列化，也没有校验代码。
* 完全没有协议处理。

你写了两个带类型提示和文档字符串的 Python 函数。剩下的由 SDK 完成。

## 下一步 {#where-to-go-next}

* **[快速开始](get-started/index.md)** 带你从安装一直走到一个可用、经过测试的服务器。
* 在构建一个 **使用** MCP 服务器的应用？从 **[客户端](client/index.md)** 开始。
* 已经有 FastAPI 或 Starlette 应用了？**[添加到现有应用](run/asgi.md)** 会把 MCP 服务器挂载到其中。
* 在找某条确切的错误信息？**[故障排查](troubleshooting.md)** 按报错原文逐字编排索引。
* 想知道 v2 改了什么？**[v2 新特性](whats-new.md)** 是一份五分钟导览。
* 从 v1 迁移？从 **[迁移指南](migration.md)** 开始。
* 想知道这个 SDK 和 FastMCP 是什么关系？参见 **[MCPServer 和 FastMCP](fastmcp.md)**。
* 在找某个确切的签名？**[API 参考](api/mcp/index.md)** 由源码生成。
* 借助 LLM 阅读？本文档也以 [llms.txt](https://llmstxt.org/) 格式发布：[llms.txt](https://py.sdk.modelcontextprotocol.io/llms.txt) 是各页面的索引，[llms-full.txt](https://py.sdk.modelcontextprotocol.io/llms-full.txt) 则把所有页面放在单个文件中。
