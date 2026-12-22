---
translation:
  sections: [d3263b27556c70c3, 015d349b2dda83ce, 6e562895b0edf3a0, 23baab78107ff2e3, 79f5223a8739e511, 51848ceb46f5050b, 9a1b13e1f60d8a8a]
  tool: 1
---
# 使用扩展 {#using-extensions}

**扩展**为 MCP 添加可选功能。服务器和客户端都支持时，这项功能才会生效。

SDK 自带两个扩展，其他扩展可以作为 Python 包安装：

* **[Skills](skills.md)** 让服务器可以向智能体提供某项任务的指令，比如处理退款。
* **[MCP Apps](apps.md)** 让工具可以向用户展示交互式 HTML 界面。

扩展默认关闭。要启用某个扩展，在创建服务器或客户端时通过 `extensions=[...]` 传入即可。

本页的示例使用 Skills，它需要 `skills` 可选依赖：

```bash
uv add "mcp[cli,skills]"
```

## 在服务器上使用 {#using-an-extension}

创建扩展，并把它传给 `MCPServer`：

```python title="server.py" hl_lines="3 6"
--8<-- "docs_src/skills/tutorial001.py"
```

每个扩展都有自己的参数。`Skills` 的参数是存放技能的目录。在这个目录里创建一个技能：

```markdown title="skills/refunds/SKILL.md"
---
name: refunds
description: Handle a refund. Use when a customer wants to return a book.
---

Call `get_order`. If the book arrived in the last 30 days, call `request_refund`.
```

启用扩展会带来两个变化：

* 服务器会处理新的请求。例如，Skills 新增了一个请求，用来列出服务器的技能。
* 服务器会在自己的**能力**中列出这个扩展，客户端通过能力得知服务器支持什么。

不支持 Skills 的客户端仍然可以连接并调用工具。

## 在客户端上使用 {#using-a-client-extension}

客户端使用的类与服务器不同。Skills 对应的是 `SkillsClientExtension`：

```python title="client.py" hl_lines="4 8-10"
--8<-- "docs_src/extensions/skills_client.py"
```

* `extensions=[SkillsClientExtension()]` 启用扩展。客户端会告诉服务器自己支持 Skills。
* `client.extension(SkillsClientExtension)` 找到已启用的扩展，并返回负责发送该扩展请求的对象，这里是一个 `SkillsClient`。它只能在 `async with` 块内使用。
* `skills.list_skills()` 向服务器查询它有哪些技能。

启动服务器：

```console
uv run mcp run server.py --transport streamable-http
```

然后在另一个终端里运行 `uv run client.py`：

```text
refunds: Handle a refund. Use when a customer wants to return a book.
```

### 检查服务器是否支持某个扩展 {#checking-that-a-server-supports-an-extension}

每个扩展都有一个**标识符**，比如 `io.modelcontextprotocol/skills`。如果连接的服务器不由你控制，使用扩展之前先在服务器的能力中查找这个标识符：

```python
def supports_skills(client: Client) -> bool:
    extensions = client.server_capabilities.extensions or {}
    return "io.modelcontextprotocol/skills" in extensions
```

### 没有客户端类的扩展 {#extensions-without-a-client-class}

MCP Apps 没有客户端类，因为 HTML 由你自己的代码来显示。要告诉服务器你的客户端支持 MCP Apps，使用 `advertise()`。它接收标识符以及该扩展的规范所要求的各项设置，返回一个可以传给 `Client` 的扩展：

```python
from mcp import Client
from mcp.client import advertise

apps = advertise("io.modelcontextprotocol/ui", {"mimeTypes": ["text/html;profile=mcp-app"]})
client = Client("http://localhost:8000/mcp", extensions=[apps])
```

## 在底层 Server 上使用 {#on-the-low-level-server}

**[底层 Server](low-level-server.md)** 没有 `extensions` 参数。在服务器启动之前调用一次 `apply_extensions`，传入所有扩展：

```python title="server.py" hl_lines="7"
--8<-- "docs_src/skills/tutorial003.py"
```

会添加工具的扩展（比如 MCP Apps）只能在 `MCPServer` 上使用。

## 启用扩展之前 {#what-an-extension-cannot-do}

扩展在你的进程中运行。即使请求和结果已经由你自己的 **[中间件](middleware.md)** 检查过，扩展仍然可以读取和修改它们，所以只启用你信任的扩展。

`client.extension()` 和 `apply_extensions` 是[暂定的](extension-points.md#provisional-apis)，也就是说它们可能在 2.x 的次版本中发生变化。

## 编写自己的扩展 {#writing-your-own}

<span id="the-identifier"></span><span id="contributing-tools"></span><span id="serving-your-own-methods"></span>
<span id="the-client-side"></span><span id="intercepting-toolscall"></span><span id="extension-verbs"></span>
<span id="writing-a-client-extension"></span>
要为 MCP 添加自己的功能，参见 **[编写扩展](writing-extensions.md)**。

## 回顾 {#recap}

* 通过 `extensions=[...]` 把扩展传给 `MCPServer` 或 `Client`。使用底层 `Server` 时，调用 `apply_extensions`。
* `client.extension(...)` 返回负责发送扩展请求的对象。
* 通过 `client.server_capabilities.extensions` 可以得知服务器支持哪些扩展。
