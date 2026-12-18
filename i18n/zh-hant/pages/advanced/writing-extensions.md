---
translation:
  sections: [2467763d5c1fe5f1, 6846b4ff55185c2b, 2df3fddd59cb6482, d9b83c73a342726c, f8f071199d8e912d, 106db03ce4844544, c57e35de58b660e3, c2a5c28dc7042b60, 68258173e450a061, c1c5b2037b15ebcd, 67ff79c54c6663c7, 5f181fec18761bd0, 59765abbae95f912, ad754ae768a84e7e]
  tool: 1
---
# 撰寫擴充功能 {#writing-an-extension}

**擴充功能**可以加入 MCP 沒有的功能，例如一種新的請求。本頁說明如何撰寫擴充功能。要啟用現成的擴充功能，請見 **[使用擴充功能](extensions.md)**。

擴充功能要能運作，**主機**（host）也必須支援才行。主機就是與使用者對話、負責執行用戶端的程式。大多數功能都不需要擴充功能：

| 想做的事 | 使用 |
| --- | --- |
| 讓模型做某件事 | **[工具](../servers/tools.md)** |
| 提供內容給主機讀取 | **[資源](../servers/resources.md)** |
| 記錄、限制或拒絕請求 | **[伺服器](middleware.md)** 或 **[用戶端](../client/middleware.md)** 中介軟體 |
| 加入許多伺服器與主機共同約定的請求或額外資料 | 擴充功能 |

!!! warning
    本頁大多數的 API 都是[暫定的](extension-points.md#provisional-apis)，可能會在 2.x 的次要版本中變更。

## 擴充功能如何運作 {#how-an-extension-works}

撰寫一個 `Extension` 的子類別，並**覆寫**其中幾個方法。有人把你的擴充功能傳給 `MCPServer(extensions=[...])` 時，SDK 就會呼叫這些方法，得知要替伺服器加入什麼。這些方法完全不用自己呼叫。

基底類別的版本不會加入任何東西，所以只覆寫需要的方法就好：

| 覆寫 | 回傳內容 | SDK 呼叫的時機 |
| --- | --- | --- |
| [`methods()`](#your-first-extension) | 新的請求及其處理函式 | 建立伺服器時 |
| [`settings()`](#sending-settings-to-clients) | 用戶端可讀取的 dict | 建立伺服器時 |
| [`middleware_layers()`](#changing-existing-requests-and-results) | 要加入的中介軟體 | 建立伺服器時 |
| [`tools()`、`resources()`](#adding-tools-and-fixed-resources) | 要加入的工具和資源 | 建立伺服器時 |
| [`extension_lifespan()`](#sharing-an-http-client-or-a-database-pool) | 非同步上下文管理器 | 伺服器啟動時 |

用戶端有自己的基底類別 [`ClientExtension`](#writing-a-client-extension)，運作方式相同。

## 第一個擴充功能 {#your-first-extension}

假設主機會顯示資源，而你想替它加上「儲存」按鈕。MCP 有讀取資源的請求，卻沒有寫入資源的請求。工具也不適合，因為模型同樣能呼叫。

所以要加入一個新的請求：`com.example/editing/save`。MCP 把請求的名稱叫做**方法**，`Method` 和 `methods()` 的名字就是這麼來的。

### 撰寫這個擴充功能 {#write-the-extension}

```python title="mcp_editing.py" hl_lines="15 19 24-25 32-35"
--8<-- "docs_src/extensions/mcp_editing.py"
```

一共有 4 個部分：

1. **`SAVE` 描述這個請求。** `Method` 包含請求的名稱、參數的 Pydantic 模型，以及結果的 Pydantic 模型。伺服器和用戶端都會用到。
2. **`identifier` 是擴充功能的唯一名稱。** 把自己擁有的網域反過來寫，再接上斜線和名稱。每個請求的名稱都要以這個識別碼開頭。
3. **`handle_save` 是處理函式**，也就是請求送達時伺服器會呼叫的 `async` 函式。它會收到 `ServerRequestContext`（工具所用 `Context` 的較低階版本）和參數，然後回傳結果，或是引發 `MCPError` 來回應錯誤。
4. **`methods()` 這個覆寫方法負責把處理函式交給伺服器。** `SAVE.server_binding(self.handle_save)` 會回傳 `MethodBinding`，這是包含 `SAVE` 和 `self.handle_save` 的 dataclass。伺服器會註冊 `methods()` 回傳的每個 `MethodBinding`。之後每當 `SAVE` 請求送達，就會呼叫 `handle_save`。

### 加到伺服器 {#add-it-to-a-server}

```python title="server.py" hl_lines="1 7"
--8<-- "docs_src/extensions/tutorial001.py"
```

`MCPServer(...)` 會呼叫你的 `methods()` 並註冊處理函式，也會把 `identifier` 加進伺服器的**能力**；用戶端就是從能力得知伺服器支援什麼。

### 傳送請求 {#send-the-request}

把 `Method` 及其參數傳給 `client.request()`。用戶端不需要為此設定 `extensions=[...]`：

```python title="client.py" hl_lines="9"
--8<-- "docs_src/extensions/tutorial001_client.py"
```

把這 3 個檔案放在同一個目錄，然後啟動伺服器：

```console
uv run mcp run server.py --transport streamable-http
```

接著在另一個終端機執行 `uv run client.py`：

```text
Saved. The previous text was: Open 9 to 5.
```

用戶端送出了 `com.example/editing/save` 請求。伺服器依據 `SaveParams` 驗證參數並呼叫 `handle_save`，`client.request()` 再回傳它產生的 `SaveResult`。

!!! warning
    任何已連線的用戶端都能傳送這個請求。在正式的伺服器上，請在處理函式中檢查[呼叫端的存取權杖](../run/authorization.md#the-callers-identity)。

這就是一個完整的擴充功能。本頁其餘內容都是選用功能，挑需要的小節閱讀即可。

## 傳送設定給用戶端 {#sending-settings-to-clients}

擴充功能的**設定**是伺服器傳送給用戶端的一個 dict。假設主機需要知道哪些資源可以編輯。要列出這些資源，就在 [`Editing` 類別](#write-the-extension)中覆寫 `settings()`：

```python
# Overrides Extension.settings().
def settings(self) -> dict[str, list[str]]:
    return {"uris": list(self.documents)}
```

SDK 會呼叫 `settings()` 一次，把這個 dict 放進伺服器的能力，位置就在你的識別碼底下。已連線的用戶端可以讀取：

```python
print(client.server_capabilities.extensions)
# {'com.example/editing': {'uris': ['shop://hours']}}
```

## 撰寫用戶端擴充功能 {#writing-a-client-extension}

不需要 `ClientExtension`，`client.request()` 就能傳送你的請求。如果想給開發者更簡單的 API、告訴伺服器用戶端支援你的功能，或是改變用戶端的行為，就寫一個。

繼承 `ClientExtension`，設定與伺服器端類別相同的 `identifier`，再定義需要的方法：

| 定義 | 回傳內容 | SDK 呼叫的時機 |
| --- | --- | --- |
| [`bind(client)`](#adding-a-client-api) | 負責傳送請求的物件 | 第一次呼叫 `client.extension()` 時 |
| [`settings()`](#checking-that-a-client-has-your-extension) | 伺服器可讀取的 dict | 建立用戶端時 |
| [`middleware_layers()`](#on-the-client) | 要加入的中介軟體 | 建立用戶端時 |
| [`notifications()`](#from-the-server-to-the-client) | 通知及其處理函式 | 建立用戶端時 |
| [`claims()`](#handling-a-new-type-of-tool-result) | 新的結果類型及其處理函式 | 建立用戶端時 |

### 加入用戶端 API {#adding-a-client-api}

比起自己組出請求，使用擴充功能的開發者更想直接寫 `editor.save(uri, text)`。把 `save` 放進一個普通的類別，再從 `bind()` 回傳該類別的實例：

```python title="mcp_editing_client.py" hl_lines="18-20"
--8<-- "docs_src/extensions/mcp_editing_client.py"
```

主機會這樣使用這個擴充功能：

```python
async def main() -> None:
    async with Client("http://localhost:8000/mcp", extensions=[EditingClientExtension()]) as client:
        editor = client.extension(EditingClientExtension)
        await editor.save("shop://hours", "Open 9 to 8.")
```

`client.extension(EditingClientExtension)` 會呼叫你的 `bind()` 並傳入已連線的用戶端，再回傳 `bind()` 的回傳值，也就是 `Editor`。

之所以分成兩個類別，是因為建立 `EditingClientExtension()` 時用戶端還不存在，而 `Editor` 需要用戶端才能傳送請求。

### 檢查用戶端是否有你的擴充功能 {#checking-that-a-client-has-your-extension}

用戶端會把自己各個擴充功能的識別碼傳送給伺服器。如果其中有你的識別碼，下面這個函式就會回傳 `True`。在請求處理函式中呼叫即可：

```python
from mcp.types import ClientCapabilities


def supports_editing(ctx: ServerRequestContext) -> bool:
    wanted = ClientCapabilities(extensions={"com.example/editing": {}})
    return ctx.session.check_client_capability(wanted)
```

要拒絕沒有這個擴充功能的用戶端，就改為呼叫 `require_client_extension(ctx, "com.example/editing")`，遇到這類用戶端時會引發 `MCPError`。這個函式要從 `mcp.server.mcpserver` 匯入。

用戶端 `settings()` 回傳的 dict 放在 `ctx.session.client_capabilities.extensions` 裡，就在你的識別碼底下。

## 變更既有的請求與結果 {#changing-existing-requests-and-results}

`methods()` 只能加入新的請求和通知。要變更 MCP 既有的請求（例如 `tools/call`），就用**中介軟體**，也就是在每個請求前後執行的程式碼。覆寫 `middleware_layers()` 並回傳中介軟體清單，SDK 就會把它們加在[伺服器或用戶端本身的中介軟體之後](extension-points.md#middleware-order)。

假設使用工具要花點數，而你希望每個伺服器都用同樣的方式回報費用，讓主機能告訴使用者花了多少。

### 在伺服器端 {#on-the-server}

這個擴充功能會把費用放進每個結果的 `_meta`，也就是 MCP 留給額外資料的欄位：

```python title="mcp_costs.py" hl_lines="16-20 29-31"
--8<-- "docs_src/extensions/mcp_costs.py"
```

* `AddCost` 是 **[中介軟體](middleware.md)**。它的基底類別 `MethodMiddleware` 提供了一些方法，可以針對特定請求覆寫。每次有工具呼叫，伺服器都會呼叫 `on_call_tool`。
* `call_next(ctx, params)` 會執行工具並回傳結果。`result.meta` 就是 `_meta` 欄位。
* `Costs` 是擴充功能。它從 `middleware_layers()` 回傳一個 `AddCost`，再由伺服器安裝。`ExtensionMiddleware` 是該清單中各項目的型別提示。

設定 `extensions=[Costs({"translate": 5})]` 之後，每呼叫一次 `translate` 工具，伺服器就會回報 5 點。

如果只需要在工具呼叫前後執行程式碼，可以改為覆寫 `Extension.intercept_tool_call(params, ctx, call_next)`，它不屬於暫定的 API。在這個方法中，`await call_next(ctx)` 會執行工具並回傳結果。

### 在用戶端 {#on-the-client}

這個擴充功能會加總費用：

```python title="mcp_costs_client.py" hl_lines="12-15 17-19"
--8<-- "docs_src/extensions/mcp_costs_client.py"
```

**[用戶端中介軟體](../client/middleware.md)** 是一個函式，名稱不限。用戶端每傳送一則訊息，都會呼叫 `add_to_total`。`call_next` 會送出訊息，並以 dict 形式回傳結果。

主機把擴充功能存在變數裡，這樣才能讀取總額：

```python
async def main() -> None:
    costs = CostTracker()
    async with Client("http://localhost:8000/mcp", extensions=[costs]) as client:
        await client.call_tool("translate", {"title": "Dune"})
        await client.call_tool("translate", {"title": "Emma"})
    print(costs.total)  # 10
```

加入用戶端中介軟體會[關閉用戶端的預設快取](../client/middleware.md#caching)。

## 傳送通知 {#sending-notifications}

**通知**是不會得到回應的訊息。要描述通知，建立一個不帶結果模型的 `Method` 即可。

### 從用戶端到伺服器 {#from-the-client-to-the-server}

你的主機在每個工具結果上都有「讚」和「倒讚」按鈕，而伺服器的作者想取得這些評分。伺服器處理通知的方式和請求相同，差別只在處理函式不回傳任何東西：

```python title="mcp_feedback.py" hl_lines="15 21-22"
--8<-- "docs_src/extensions/mcp_feedback.py"
```

主機用 `client.notify()` 傳送通知：

```python
async def on_thumbs_down(client: Client, tool: str) -> None:
    await client.notify(RATED, Rating(tool=tool, helpful=False))
```

### 從伺服器到用戶端 {#from-the-server-to-the-client}

伺服器想在工具呼叫期間警告使用者點數快用完了。要接收這則通知，就在用戶端擴充功能中覆寫 `notifications()`：

```python title="mcp_billing.py" hl_lines="19-21"
--8<-- "docs_src/extensions/mcp_billing.py"
```

`LOW_BALANCE.client_binding(self.show_warning)` 會回傳 `NotificationBinding`，這是包含通知名稱、參數模型和處理函式的 dataclass。每當這則通知送達，用戶端就會呼叫 `show_warning`。

伺服器用 `ctx.session.notify()` 傳送通知，這裡是從工具中送出：

```python
from mcp.server.mcpserver import Context


@mcp.tool()
async def translate(title: str, ctx: Context) -> str:
    """Translate a book."""
    await ctx.session.notify(LOW_BALANCE, Balance(credits=3))
    return f"Translated {title}."
```

[以 `json_response=True` 執行](../run/index.md)的伺服器會捨棄這些通知。

## 共用 HTTP 用戶端或資料庫連線池 {#sharing-an-http-client-or-a-database-pool}

要讓多個處理函式共用同一個 HTTP 用戶端或資料庫連線池，就覆寫 `extension_lifespan()`。`yield` 之前的程式碼會在伺服器啟動時執行，其餘部分則在伺服器停止時執行。

這個版本的[評分擴充功能](#from-the-client-to-the-server)會把每筆評分送到分析服務：

```python title="mcp_analytics.py" hl_lines="16-20 23"
--8<-- "docs_src/extensions/mcp_analytics.py"
```

`ctx.extension_state(self)` 會回傳你 yield 出來的值。不要把這個值存在 `self` 上，因為有些傳輸方式會替每個 MCP 用戶端分別執行 `extension_lifespan()`。

## 加入工具與固定資源 {#adding-tools-and-fixed-resources}

擴充功能無法存取 `MCPServer`，所以不能使用 `@mcp.tool()`，要改為覆寫 `tools()`。如果想讓模型在花點數之前先查價格，就把這段加進 [`Costs` 類別](#on-the-server)：

```python
def get_price(self, tool: str) -> int:
    """Look up how many credits a tool costs."""
    return self.prices.get(tool, 0)


# Overrides Extension.tools().
def tools(self) -> list[ToolBinding]:
    return [ToolBinding(self.get_price)]
```

`ToolBinding` 包含一個函式。伺服器會把這個函式加為工具，效果和 `@mcp.tool()` 一樣。

要加入資源，就覆寫 `resources()` 並回傳 `ResourceBinding` 的清單。每個項目都包含一個 **[資源](../servers/resources.md)** 物件，例如 `TextResource`。`ToolBinding` 和 `ResourceBinding` 要從 `mcp.server.extension` 匯入。

## 提供會變動的資源 {#serving-resources-that-change}

SDK 只會呼叫 `resources()` 一次。如果擴充功能會在伺服器執行期間建立資源，就改為繼承 `ResourceProvider`。它也是一種 `Extension`，但多了一個可覆寫的方法 `read_resource()`；每次用戶端讀取資源，伺服器都會呼叫這個方法。

這個擴充功能讓主機能顯示資源先前的版本。它加入一個請求來列出各版本的 URI，主機再用 `client.read_resource()` 讀取某個版本：

```python title="mcp_history.py" hl_lines="19 39-45"
--8<-- "docs_src/extensions/mcp_history.py"
```

* 遇到不屬於你的 URI 就回傳 `None`，伺服器會接著照常尋找該資源。
* 除非一併覆寫 `list_resources()`，否則這些資源不會出現在 `client.list_resources()` 中。
* 任何用戶端都能讀取這些資源。如果資源不公開，請在 `read_resource()` 中檢查呼叫端。

## 處理新類型的工具結果 {#handling-a-new-type-of-tool-result}

假設伺服器遇到耗時的工具呼叫時，回應的是作業 ID 而不是工具的結果，就像官方的 [Tasks 擴充功能](https://modelcontextprotocol.io/extensions/tasks/overview)那樣。你希望 `client.call_tool()` 等作業完成，再回傳真正的結果。本節只說明用戶端的部分。

結果的 `resultType` 欄位會標明結果的類型，用戶端會拒絕不認得的類型。要**認領**某個類型，也就是由你的擴充功能來處理，就在用戶端擴充功能中覆寫 `claims()`：

```python title="mcp_jobs.py" hl_lines="11 38-40"
--8<-- "docs_src/extensions/mcp_jobs.py"
```

* `ResultClaim` 包含結果類型、對應的模型，以及要呼叫的函式。工具結果的類型是 `com.example/job` 時，用戶端會把它解析成 `JobStarted` 並傳給 `wait`。
* `wait` 會持續傳送 `GET_JOB` 請求，直到作業結束。`ctx.session.request()` 的用法和 `client.request()` 一樣，`ctx.read_timeout_seconds` 則是主機傳給 `client.call_tool()` 的逾時時間。
* `client.call_tool()` 會回傳 `wait` 的結果。

新的結果類型需要 2026-07-28 或更新的協定版本。

## 宣告相依性 {#declaring-dependencies}

如果擴充功能需要 MCP 的某項功能或另一個擴充功能，就用兩個類別屬性來宣告。下面這個用來編輯技能的擴充功能，需要資源和 **[Skills](skills.md)** 擴充功能：

```python
class SkillEditing(Extension):
    identifier = "com.example/skill-editing"
    requires_capabilities = ["resources"]
    requires_extensions = ["io.modelcontextprotocol/skills"]
```

伺服器如果缺少某項相依性，啟動時就會引發 `RuntimeError`。在 `ClientExtension` 上，同樣的屬性列出的是用戶端本身必須具備的項目，例如 `"elicitation"`。

## 發布擴充功能 {#publishing-an-extension}

擴充功能就是普通的 Python 套件。把伺服器端和用戶端的類別放進去，並宣告支援的 SDK 版本：

```toml title="pyproject.toml"
[project]
name = "mcp-editing"
version = "1.0.0"
dependencies = ["mcp>=2.4,<2.5"]
```

只允許測試過的次要版本，因為[暫定的 API](extension-points.md#provisional-apis) 可能會在次要版本之間變更。

識別碼不需要到任何地方註冊。`io.modelcontextprotocol/` 前綴保留給[官方擴充功能](https://modelcontextprotocol.io/extensions/overview)使用。

## 重點回顧 {#recap}

* 伺服器端繼承 `Extension`，用戶端繼承 `ClientExtension`，兩者使用相同的 `identifier`。
* 只覆寫需要的部分。SDK 會呼叫你覆寫的方法，得知要加入什麼。
* `Method` 描述新的請求或通知。`server_binding()` 會把它和處理函式配對成 `MethodBinding`，再由你從 `methods()` 回傳。
* 用戶端用 `client.request()` 傳送請求，用 `client.notify()` 傳送通知。
