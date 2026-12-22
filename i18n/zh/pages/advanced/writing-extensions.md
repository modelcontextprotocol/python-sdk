---
translation:
  sections: [2467763d5c1fe5f1, 6846b4ff55185c2b, 2df3fddd59cb6482, d9b83c73a342726c, f8f071199d8e912d, 106db03ce4844544, c57e35de58b660e3, c2a5c28dc7042b60, 68258173e450a061, c1c5b2037b15ebcd, 67ff79c54c6663c7, 5f181fec18761bd0, 59765abbae95f912, ad754ae768a84e7e]
  tool: 1
---
# 编写扩展 {#writing-an-extension}

**扩展** 用来添加 MCP 没有的功能，比如一种新的请求。本页介绍如何编写扩展。要启用现成的扩展，参见 **[使用扩展](extensions.md)**。

扩展只有在 **宿主**（与用户对话的程序，客户端就由它运行）也支持时才起作用。大多数功能都不需要扩展：

| 想做什么 | 用什么 |
| --- | --- |
| 让模型做某件事 | **[工具](../servers/tools.md)** |
| 给宿主提供可读取的内容 | **[资源](../servers/resources.md)** |
| 记录、限制或拒绝请求 | **[服务器](middleware.md)** 或 **[客户端](../client/middleware.md)** 中间件 |
| 添加由众多服务器和宿主共同约定的请求或额外数据 | 扩展 |

!!! warning
    本页的大多数 API 都是 [暂定的](extension-points.md#provisional-apis)，可能会在 2.x 的次版本中变动。

## 扩展的工作原理 {#how-an-extension-works}

编写一个 `Extension` 的子类，并 **重写** 其中的一些方法。有人把你的扩展传给 `MCPServer(extensions=[...])` 时，SDK 会调用这些方法，确定要向服务器添加什么。这些方法完全不用你自己调用。

基类的实现不添加任何内容，所以只重写需要的方法即可：

| 重写的方法 | 返回内容 | SDK 何时调用 |
| --- | --- | --- |
| [`methods()`](#your-first-extension) | 新请求及其处理函数 | 创建服务器时 |
| [`settings()`](#sending-settings-to-clients) | 客户端可以读取的字典 | 创建服务器时 |
| [`middleware_layers()`](#changing-existing-requests-and-results) | 要添加的中间件 | 创建服务器时 |
| [`tools()`、`resources()`](#adding-tools-and-fixed-resources) | 要添加的工具和资源 | 创建服务器时 |
| [`extension_lifespan()`](#sharing-an-http-client-or-a-database-pool) | 异步上下文管理器 | 服务器启动时 |

客户端有自己的基类 [`ClientExtension`](#writing-a-client-extension)，工作方式相同。

## 第一个扩展 {#your-first-extension}

假设你的宿主会显示资源，现在想给它加一个“保存”按钮。MCP 有读取资源的请求，却没有写入资源的请求。用工具也不合适，因为模型同样能调用它。

于是添加一个新请求 `com.example/editing/save`。MCP 把请求的名称叫作 **方法**，`Method` 和 `methods()` 就由此得名。

### 编写这个扩展 {#write-the-extension}

```python title="mcp_editing.py" hl_lines="15 19 24-25 32-35"
--8<-- "docs_src/extensions/mcp_editing.py"
```

一共有四个部分：

1. **`SAVE` 描述请求。** `Method` 包含请求的名称、参数的 Pydantic 模型和结果的 Pydantic 模型。服务器和客户端都会用到它。
2. **`identifier` 是扩展的唯一名称。** 把自己拥有的域名倒过来写，后面接上斜杠和一个名称。每个请求的名称都以这个标识符开头。
3. **`handle_save` 是处理函数**，也就是请求到达时服务器调用的 `async` 函数。它接收 `ServerRequestContext`（工具所用 `Context` 的底层版本）和参数，然后返回结果，或者抛出 `MCPError` 来返回错误响应。
4. **重写的 `methods()` 负责把处理函数交给服务器。** `SAVE.server_binding(self.handle_save)` 返回 `MethodBinding`，这是一个包含 `SAVE` 和 `self.handle_save` 的数据类。服务器会注册 `methods()` 返回的每个 `MethodBinding`。此后每当有 `SAVE` 请求到达，服务器就会调用 `handle_save`。

### 添加到服务器 {#add-it-to-a-server}

```python title="server.py" hl_lines="1 7"
--8<-- "docs_src/extensions/tutorial001.py"
```

`MCPServer(...)` 会调用你的 `methods()` 并注册处理函数，还会把 `identifier` 加入服务器的 **能力**，客户端由此得知服务器支持什么。

### 发送请求 {#send-the-request}

把 `Method` 及其参数传给 `client.request()`。客户端不需要为此设置 `extensions=[...]`：

```python title="client.py" hl_lines="9"
--8<-- "docs_src/extensions/tutorial001_client.py"
```

把这三个文件放在同一个目录下，启动服务器：

```console
uv run mcp run server.py --transport streamable-http
```

然后在另一个终端里运行 `uv run client.py`：

```text
Saved. The previous text was: Open 9 to 5.
```

客户端发送了一个 `com.example/editing/save` 请求。服务器按 `SaveParams` 校验参数并调用 `handle_save`，随后 `client.request()` 返回了该函数给出的 `SaveResult`。

!!! warning
    任何已连接的客户端都能发送这个请求。在实际使用的服务器上，要在处理函数里检查 [调用方的访问令牌](../run/authorization.md#the-callers-identity)。

这就是一个完整的扩展。本页其余部分介绍的都是可选功能，按需阅读即可。

## 向客户端发送设置 {#sending-settings-to-clients}

扩展的 **设置** 是服务器发给客户端的一个字典。假设宿主需要知道哪些资源可以编辑。要列出这些资源，在 [`Editing` 类](#write-the-extension) 中重写 `settings()`：

```python
# Overrides Extension.settings().
def settings(self) -> dict[str, list[str]]:
    return {"uris": list(self.documents)}
```

SDK 会调用一次 `settings()`，并以你的标识符为键，把这个字典放进服务器的能力中。已连接的客户端可以读取它：

```python
print(client.server_capabilities.extensions)
# {'com.example/editing': {'uris': ['shop://hours']}}
```

## 编写客户端扩展 {#writing-a-client-extension}

没有 `ClientExtension`，`client.request()` 也能发送你的请求。如果想给开发者提供更简单的 API、告诉服务器客户端支持你的功能，或者改变客户端的行为，就写一个客户端扩展。

继承 `ClientExtension`，使用与服务器端的类相同的 `identifier`，再定义需要的方法：

| 定义的方法 | 返回内容 | SDK 何时调用 |
| --- | --- | --- |
| [`bind(client)`](#adding-a-client-api) | 用来发送请求的对象 | 首次调用 `client.extension()` 时 |
| [`settings()`](#checking-that-a-client-has-your-extension) | 服务器可以读取的字典 | 创建客户端时 |
| [`middleware_layers()`](#on-the-client) | 要添加的中间件 | 创建客户端时 |
| [`notifications()`](#from-the-server-to-the-client) | 通知及其处理函数 | 创建客户端时 |
| [`claims()`](#handling-a-new-type-of-tool-result) | 新的结果类型及其处理函数 | 创建客户端时 |

### 添加客户端 API {#adding-a-client-api}

比起自己构造请求，使用扩展的开发者更愿意直接写 `editor.save(uri, text)`。把 `save` 放进一个普通的类，再从 `bind()` 返回这个类的实例：

```python title="mcp_editing_client.py" hl_lines="18-20"
--8<-- "docs_src/extensions/mcp_editing_client.py"
```

宿主这样使用该扩展：

```python
async def main() -> None:
    async with Client("http://localhost:8000/mcp", extensions=[EditingClientExtension()]) as client:
        editor = client.extension(EditingClientExtension)
        await editor.save("shop://hours", "Open 9 to 8.")
```

`client.extension(EditingClientExtension)` 会调用你的 `bind()` 并传入已连接的客户端，然后返回 `bind()` 的返回值，也就是 `Editor`。

之所以有两个类，是因为创建 `EditingClientExtension()` 时客户端还不存在，而 `Editor` 要靠客户端才能发送请求。

### 检查客户端是否有你的扩展 {#checking-that-a-client-has-your-extension}

客户端会把自己各个扩展的标识符发给服务器。如果其中有你的标识符，下面这个函数就返回 `True`。在请求处理函数中调用它：

```python
from mcp.types import ClientCapabilities


def supports_editing(ctx: ServerRequestContext) -> bool:
    wanted = ClientCapabilities(extensions={"com.example/editing": {}})
    return ctx.session.check_client_capability(wanted)
```

要拒绝没有该扩展的客户端，改为调用 `require_client_extension(ctx, "com.example/editing")`，它遇到这类客户端会抛出 `MCPError`。这个函数从 `mcp.server.mcpserver` 导入。

客户端的 `settings()` 返回的字典位于 `ctx.session.client_capabilities.extensions` 中，键就是你的标识符。

## 修改现有的请求和结果 {#changing-existing-requests-and-results}

`methods()` 只能添加新的请求和通知。要修改 MCP 已有的请求（比如 `tools/call`），就用 **中间件**，也就是在每个请求前后运行的代码。重写 `middleware_layers()`，返回一个中间件列表，SDK 会把它们添加到 [服务器或客户端自己的中间件之后](extension-points.md#middleware-order)。

假设调用工具要消耗积分，你希望所有服务器都用同一种方式报告费用，方便宿主向用户显示已经花了多少。

### 在服务器端 {#on-the-server}

这个扩展把费用放进每个结果的 `_meta`，这是 MCP 为额外数据提供的字段：

```python title="mcp_costs.py" hl_lines="16-20 29-31"
--8<-- "docs_src/extensions/mcp_costs.py"
```

* `AddCost` 是 **[中间件](middleware.md)**。它的基类 `MethodMiddleware` 提供了一些方法，可以针对特定请求重写。每次调用工具，服务器都会调用 `on_call_tool`。
* `call_next(ctx, params)` 运行工具并返回其结果。`result.meta` 就是 `_meta` 字段。
* `Costs` 是扩展。它从 `middleware_layers()` 返回一个 `AddCost`，由服务器安装。`ExtensionMiddleware` 是该列表中元素的类型提示。

设置 `extensions=[Costs({"translate": 5})]` 后，每调用一次 `translate` 工具，服务器都会报告 5 积分的费用。

如果只需要在工具调用前后运行代码，可以改为重写 `Extension.intercept_tool_call(params, ctx, call_next)`，它不是暂定 API。在这个方法里，`await call_next(ctx)` 运行工具并返回其结果。

### 在客户端 {#on-the-client}

这个扩展负责累加费用：

```python title="mcp_costs_client.py" hl_lines="12-15 17-19"
--8<-- "docs_src/extensions/mcp_costs_client.py"
```

**[客户端中间件](../client/middleware.md)** 是一个函数，名字可以任取。客户端每发送一条消息，都会调用 `add_to_total`。`call_next` 发送消息，并以字典形式返回结果。

宿主把扩展保存在变量里，以便读取总额：

```python
async def main() -> None:
    costs = CostTracker()
    async with Client("http://localhost:8000/mcp", extensions=[costs]) as client:
        await client.call_tool("translate", {"title": "Dune"})
        await client.call_tool("translate", {"title": "Emma"})
    print(costs.total)  # 10
```

添加客户端中间件会 [关闭客户端的默认缓存](../client/middleware.md#caching)。

## 发送通知 {#sending-notifications}

**通知** 是没有响应的消息。要描述一个通知，创建一个不带结果模型的 `Method`。

### 从客户端到服务器 {#from-the-client-to-the-server}

你的宿主给每个工具结果都配了“赞”和“踩”按钮，服务器作者想拿到这些评价。服务器处理通知的方式和处理请求一样，只是处理函数不返回任何内容：

```python title="mcp_feedback.py" hl_lines="15 21-22"
--8<-- "docs_src/extensions/mcp_feedback.py"
```

宿主用 `client.notify()` 发送这个通知：

```python
async def on_thumbs_down(client: Client, tool: str) -> None:
    await client.notify(RATED, Rating(tool=tool, helpful=False))
```

### 从服务器到客户端 {#from-the-server-to-the-client}

服务器想在工具调用期间提醒用户积分快用完了。要接收这个通知，在客户端扩展中重写 `notifications()`：

```python title="mcp_billing.py" hl_lines="19-21"
--8<-- "docs_src/extensions/mcp_billing.py"
```

`LOW_BALANCE.client_binding(self.show_warning)` 返回 `NotificationBinding`，这是一个数据类，包含通知的名称、参数模型和你的处理函数。每当这个通知到达，客户端就会调用 `show_warning`。

服务器用 `ctx.session.notify()` 发送通知，这里是在工具中发送的：

```python
from mcp.server.mcpserver import Context


@mcp.tool()
async def translate(title: str, ctx: Context) -> str:
    """Translate a book."""
    await ctx.session.notify(LOW_BALANCE, Balance(credits=3))
    return f"Translated {title}."
```

服务器如果 [以 `json_response=True` 运行](../run/index.md)，会丢弃这些通知。

## 共享 HTTP 客户端或数据库连接池 {#sharing-an-http-client-or-a-database-pool}

要在多个处理函数之间共享同一个 HTTP 客户端或数据库连接池，重写 `extension_lifespan()`。`yield` 之前的代码在服务器启动时运行，其余代码在服务器停止时运行。

这个版本的 [评价扩展](#from-the-client-to-the-server) 会把每条评价提交给分析服务：

```python title="mcp_analytics.py" hl_lines="16-20 23"
--8<-- "docs_src/extensions/mcp_analytics.py"
```

`ctx.extension_state(self)` 返回你 yield 出来的值。不要把这个值存到 `self` 上，因为有些传输方式会为每个 MCP 客户端单独运行 `extension_lifespan()`。

## 添加工具和固定资源 {#adding-tools-and-fixed-resources}

扩展访问不到 `MCPServer`，所以不能用 `@mcp.tool()`，要改为重写 `tools()`。想让模型在花积分之前先查询价格，就把下面的代码加到 [`Costs` 类](#on-the-server) 中：

```python
def get_price(self, tool: str) -> int:
    """Look up how many credits a tool costs."""
    return self.prices.get(tool, 0)


# Overrides Extension.tools().
def tools(self) -> list[ToolBinding]:
    return [ToolBinding(self.get_price)]
```

`ToolBinding` 包含一个函数。服务器会把这个函数添加为工具，效果和 `@mcp.tool()` 一样。

要添加资源，重写 `resources()` 并返回 `ResourceBinding` 列表。其中每一项都包含一个 **[资源](../servers/resources.md)** 对象，比如 `TextResource`。`ToolBinding` 和 `ResourceBinding` 从 `mcp.server.extension` 导入。

## 提供会变化的资源 {#serving-resources-that-change}

SDK 只调用一次 `resources()`。如果扩展会在服务器运行期间创建资源，就改为继承 `ResourceProvider`。它也是一种 `Extension`，只是多了一个供重写的方法 `read_resource()`。客户端每次读取资源，服务器都会调用这个方法。

下面这个扩展让宿主可以显示资源的历史版本。它添加了一个请求，用来列出各个版本的 URI，宿主再用 `client.read_resource()` 读取某个版本：

```python title="mcp_history.py" hl_lines="19 39-45"
--8<-- "docs_src/extensions/mcp_history.py"
```

* 遇到不属于你的 URI 就返回 `None`。服务器随后会照常查找该资源。
* 除非同时重写 `list_resources()`，否则这些资源不会出现在 `client.list_resources()` 中。
* 任何客户端都能读取这些资源。如果资源是私有的，要在 `read_resource()` 里检查调用方。

## 处理新的工具结果类型 {#handling-a-new-type-of-tool-result}

假设遇到耗时较长的工具调用，服务器返回的不是工具结果，而是一个作业 ID，官方的 [Tasks 扩展](https://modelcontextprotocol.io/extensions/tasks/overview) 就是这么做的。你希望 `client.call_tool()` 等作业完成后返回真正的结果。本节只介绍客户端部分。

结果的 `resultType` 字段表明它属于哪种类型，客户端会拒绝不认识的类型。要 **认领** 某个类型（即由你的扩展来处理它），在客户端扩展中重写 `claims()`：

```python title="mcp_jobs.py" hl_lines="11 38-40"
--8<-- "docs_src/extensions/mcp_jobs.py"
```

* `ResultClaim` 包含一个结果类型、对应的模型和要调用的函数。工具结果的类型为 `com.example/job` 时，客户端会把它解析为 `JobStarted`，再传给 `wait`。
* `wait` 不断发送 `GET_JOB` 请求，直到作业完成。`ctx.session.request()` 的用法和 `client.request()` 一样，`ctx.read_timeout_seconds` 是宿主传给 `client.call_tool()` 的超时时间。
* `client.call_tool()` 返回 `wait` 给出的结果。

新的结果类型需要 2026-07-28 或更高的协议版本。

## 声明依赖 {#declaring-dependencies}

如果扩展需要 MCP 的某项功能或另一个扩展，就用两个类属性来声明。下面这个用于编辑技能的扩展需要资源和 **[Skills](skills.md)** 扩展：

```python
class SkillEditing(Extension):
    identifier = "com.example/skill-editing"
    requires_capabilities = ["resources"]
    requires_extensions = ["io.modelcontextprotocol/skills"]
```

如果服务器缺少某个依赖项，启动时会抛出 `RuntimeError`。在 `ClientExtension` 上，这两个属性列出的是客户端自身必须具备的内容，比如 `"elicitation"`。

## 发布扩展 {#publishing-an-extension}

扩展就是普通的 Python 包。把服务器端和客户端的类放进包里，并声明支持的 SDK 版本：

```toml title="pyproject.toml"
[project]
name = "mcp-editing"
version = "1.0.0"
dependencies = ["mcp>=2.4,<2.5"]
```

把版本范围限定在测试过的次版本内，因为 [暂定 API](extension-points.md#provisional-apis) 可能在次版本之间变动。

标识符不需要在任何地方注册。`io.modelcontextprotocol/` 前缀保留给 [官方扩展](https://modelcontextprotocol.io/extensions/overview) 使用。

## 回顾 {#recap}

* 服务器端继承 `Extension`，客户端继承 `ClientExtension`，两者使用相同的 `identifier`。
* 只重写需要的方法。SDK 会调用你重写的方法，确定要添加什么。
* `Method` 描述一个新的请求或通知。`server_binding()` 把它和处理函数配对成 `MethodBinding`，再由你从 `methods()` 返回。
* 客户端用 `client.request()` 发送请求，用 `client.notify()` 发送通知。
