---
translation:
  sections: [ebef1e7a0df854f4, b1aa415b6f2db4b9, f8038e1a3b88c92a, c997859861234b17, 0e844597859e4248, 3a97d9195ddcc92e, 1da08c483e59c141, 84702cc6e0a1fd42, 7f12d8f0741608dd, e93eb763aa5b74ef, 8dee7a31c86ffc5c, fbe03c12d8dab140]
  tool: 1
---
# 用戶端 {#the-client}

Python 程式要和 MCP 伺服器對話，靠的就是 **`Client`**。

它是一個物件，只有一套生命週期：建立它、進入 `async with`、呼叫方法。每個協定動作（列出工具、呼叫其中一個、讀取資源、算繪提示詞）都是它上面的一個 `async` 方法，回傳有型別的結果。

## 你的第一個用戶端 {#your-first-client}

用戶端需要有伺服器可以對話。這一頁的每段程式碼連的都是這間 Bookshop。把它存成 `server.py`，讓它透過 HTTP 持續執行：

```python title="server.py"
--8<-- "docs_src/client/tutorial001.py"
```

```console
uv run mcp run server.py --transport streamable-http
```

這樣伺服器就在 `http://localhost:8000/mcp` 提供服務。用戶端是另一個獨立的程式。把它存成 `client.py`，在第二個終端機執行 `python client.py`：

```python title="client.py" hl_lines="7-11"
--8<-- "docs_src/client/tutorial001_client.py"
```

* `Client("http://localhost:8000/mcp")` 拿到的是一個 **URL**，所以它透過 Streamable HTTP 連到你剛啟動的伺服器。
* `async with` 就是**生命週期**。進入時連線並協商；離開時斷線。沒有 `connect()` / `close()` 這種成對的方法，而且區塊結束後 `Client` 不能再重複使用。
* 在區塊內，連線的各項資訊已經以普通屬性的形式準備好了。

### 可以傳什麼給 `Client` {#what-you-can-pass-to-client}

`Client` 接受一個位置引數，並依它的型別決定傳輸方式：

* URL 字串（`Client("http://localhost:8000/mcp")`）：Streamable HTTP，也就是部署時使用的傳輸方式。如果伺服器需要權杖，就加上 `auth=`（請見 **[OAuth](oauth.md)**）。
* `StdioServerParameters`：要當作本機**子處理程序**啟動的命令，透過它的 stdin 和 stdout 溝通。
* 一個**傳輸**：任何可以 `async with ... as (read, write)` 的東西，例如用 `streamable_http_client(url, http_client=...)` 包住你自己的 HTTP 用戶端。
* `MCPServer`（或低階的 `Server`）實例：在**同一個處理程序內**連線，沒有子處理程序，也沒有連接埠。這一種是給測試用的，**[測試](../get-started/testing.md)** 就是以它為基礎。

這一頁其餘的內容在這四種情況下完全相同。標頭、子處理程序、HTTP 逾時，以及 `Transport` 協定另外有專屬的頁面：**[用戶端傳輸方式](transports.md)**。

### 連線後的用戶端上有什麼 {#whats-on-a-connected-client}

四個唯讀屬性，一進入區塊就填好了：

* `client.server_info`：伺服器的身分；如果是不回報身分的 2026 世代伺服器，則為 `None`（python-sdk 伺服器預設會回報）。這裡的 `server_info.name` 是 `"Bookshop"`，`server_info.version` 則是伺服器回報的值。
* `client.server_capabilities`：伺服器能做什麼（`tools`、`resources`、`prompts`、`completions`……）。伺服器沒有的能力會是 `None`。在 `ServerCapabilities` 中沒有對應欄位的能力，例如 MCP Events 的 `events`，會放在 `client.server_capabilities.model_extra` 裡。
* `client.protocol_version`：雙方談妥的協定版本。這裡是 `"2026-07-28"`。
* `client.instructions`：伺服器的 `instructions=` 字串；如果沒有設定則為 `None`（請見 **[伺服器指示](../servers/tools.md#server-instructions)**）。

你從頭到尾都沒有挑過協定版本。預設情況下 `Client` 會先探測伺服器，遇到較舊的伺服器就退回傳統的交握，所以同一個用戶端可以對應任何世代的伺服器。需要自己掌控時，完整說明請見 **[協定版本](../protocol-versions.md)**。

!!! tip
    `client.session` 是底層的 `ClientSession`，也就是低階的逃生出口。這一頁的任何內容都用不到它。

## 列出工具 {#listing-tools}

```python title="client.py" hl_lines="8-13"
--8<-- "docs_src/client/tutorial002.py"
```

`list_tools()` 回傳一個 `ListToolsResult`；工具在 `.tools` 裡。每一個都是 MCP 主機（host）會交給模型的完整定義。第一個是這樣：

```python
tool.name          # 'search_books'
tool.title         # 'Search the catalog'
tool.description   # 'Search the catalog by title or author.'
```

而 `tool.input_schema` 是伺服器從函式的型別提示推導出來的 JSON Schema：

```json
{
  "type": "object",
  "properties": {
    "query": {"type": "string"},
    "limit": {"default": 10, "type": "integer"}
  },
  "required": ["query"]
}
```

這份 schema 就是 UI 算繪引數表單所需的一切，也是模型產生合法引數所需的一切。

第二個工具 `lookup_book` 註冊時沒有給 `title=`，所以它的 `tool.title` 是 `None`。

!!! tip
    `title` 是選填的，所以把工具顯示給人看的 UI 得自己挑：有的話就用 `title`，沒有就用 `name`。`from mcp.shared.metadata_utils import get_display_name` 做的正是這件事，適用於工具、資源、資源範本和提示詞。

## 呼叫工具 {#calling-a-tool}

`call_tool(name, arguments)` 會執行工具，並回傳一個 `CallToolResult`。

```python title="client.py" hl_lines="9-16"
--8<-- "docs_src/client/tutorial003.py"
```

伺服器的 `lookup_book` 回傳一個 Pydantic 的 `Book`。用戶端看到的是：

```python
result.content             # [TextContent(type='text', text='{"title":"Dune","author":"Frank Herbert","year":1965}')]
result.structured_content  # {'title': 'Dune', 'author': 'Frank Herbert', 'year': 1965}
result.is_error            # False
```

一個回傳值，三樣東西可讀。各自有不同的使用對象。

### `content`：給模型讀的 {#content-what-the-model-reads}

`content` 是一個**內容區塊**的 `list`，而內容區塊是一個聯集：`TextContent`、`ImageContent`、`AudioContent`、`ResourceLink` 或 `EmbeddedResource`。一個工具可以回傳好幾個，而且種類各異。

這就是為什麼 `main` 在碰 `block.text` 之前，先用 `isinstance(block, TextContent)` 縮窄型別。注意 `isinstance` 之外完全沒有出現 `.text`：型別檢查器不會放行，因為 `ImageContent` 有的是 `.data`，不是 `.text`。這個聯集誠實地表達了工具可以送什麼給你；你的程式碼也應該如此。

### `structured_content`：給應用程式讀的 {#structured_content-what-your-application-reads}

`structured_content` 是工具回傳值的 JSON 形式，符合工具宣告的 `output_schema`。不用剖析字串，不用猜。

兩者同時存在時，是刻意把同一件事講兩遍：`content` 給模型，`structured_content` 給程式碼。結構化的那一半從哪裡來、又該怎麼控制，請見 **[結構化輸出](../servers/structured-output.md)** 頁面。

`call_tool` 會依照 `output_schema` 檢查 `structured_content`，不符合就引發 `RuntimeError`。如果還沒列出過這個工具，它會送出一個 `tools/list` 請求來取得 schema。

要跳過這項檢查和那次請求，就用 `Client(url, validate_tool_results=False)`。伺服器的 schema 已經過時，或你只是轉交結果時，這個做法很實用。

### `is_error`：工具有沒有失敗 {#is_error-whether-the-tool-failed}

會引發例外的工具，在用戶端這邊**不會**引發例外。它會以一個普通的結果回來，帶著 `is_error=True`。

!!! check
    向 `lookup_book` 要 `"Solaris"`（目錄裡沒有的書名），函式會引發 `ToolError`。呼叫仍然正常回傳：

    ```python
    result.is_error            # True
    result.content             # [TextContent(type='text', text="Error executing tool lookup_book: No book titled 'Solaris' in the catalog.")]
    result.structured_content  # None
    ```

    `ToolError` 的訊息落在 `content` 裡，**模型**可以讀到它並再試一次。這是刻意的設計：工具錯誤是對話的一部分，不是當機。（假如工具是因為其他例外而當掉，`content` 就只會寫 `Error executing tool lookup_book`。）在信任 `structured_content` 之前，一定要先看 `is_error`。

!!! warning
    `is_error=True` 涵蓋的不只是你自己的 `raise`。要一個伺服器根本沒有的工具（`call_tool("does_not_exist", {})`），也不會引發任何例外。你會拿回同樣的形狀：`is_error=True`，`content` 裡是 `Unknown tool: does_not_exist`。伺服器回的是 JSON-RPC **錯誤**而不是結果時，`Client` 的方法會引發 `MCPError`；伺服器什麼時候產生哪一種，請見 **[處理錯誤](../servers/handling-errors.md)**。

## 資源 {#resources}

資源的動作是成組的：兩種列出的方式，一種讀取的方式。

```python title="client.py" hl_lines="9-18"
--8<-- "docs_src/client/tutorial004.py"
```

* `list_resources()` 回傳**具體**的資源，也就是 URI 固定的那些。這裡是：`['catalog://genres']`。
* `list_resource_templates()` 回傳**參數化**的那些。這裡是：`['catalog://genres/{genre}']`。它們分成兩個清單，因為範本在填好之前是不能讀的。
* `read_resource(uri)` 接受一個普通的 `str` URI，兩種都適用：傳入 `"catalog://genres/poetry"`，伺服器會把它比對到範本。

`read_resource` 回傳 `contents`，一個由 `TextResourceContents` 或 `BlobResourceContents` 組成的清單。跟工具內容是同樣的概念：用 `isinstance` 縮窄，再讀 `.text`（或 `.blob`）。

用戶端也可以在資源變更時收到通知。在 2025 世代的連線上，這是 `subscribe_resource(uri)` / `unsubscribe_resource(uri)`——一組 `MCPServer` 沒有實作的方法，所以在 2026-07-28 的線路上（那裡已經沒有這些動作了），請求得到的回應是 `-32601`，「Method not found」。2026 的替代方案是 `subscriptions/listen` 串流，這個 `MCPServer` **有**提供——在那裡 `server_capabilities.resources.subscribe` 是 `True`——而用 `client.listen(...)` 來消費它，就是本節的 **[訂閱](subscriptions.md)** 頁面。

## 提示詞 {#prompts}

```python title="client.py" hl_lines="8-13"
--8<-- "docs_src/client/tutorial005.py"
```

`list_prompts()` 告訴你伺服器提供什麼，以及每個提示詞需要什麼：

```python
prompt.name        # 'recommend'
prompt.title       # 'Recommend a book'
prompt.arguments   # [PromptArgument(name='genre', required=True)]
```

`get_prompt(name, arguments)` 負責算繪它。引數 dict 是 `str -> str`：提示詞引數永遠是字串。結果是 `messages`，一個 `PromptMessage` 的清單，每個都有 `role` 和一個 `content` 區塊：

```python
message.role     # 'user'
message.content  # TextContent(type='text', text='Recommend one poetry book from the catalog and say why.')
```

主機會把這些訊息直接交給模型。整個功能就這樣。

## 自動完成 {#completions}

有自動完成處理函式的伺服器，可以在使用者輸入時自動完成提示詞和資源範本的引數。

```python title="client.py" hl_lines="9-13"
--8<-- "docs_src/client/tutorial006.py"
```

* `ref` 指出你正在填的是**哪一個**提示詞或範本：`PromptReference` 或 `ResourceTemplateReference`。
* `argument` 是 `{"name": ..., "value": ...}`：引數本身，以及使用者目前為止輸入的內容。

答案在 `result.completion.values` 裡。輸入 `"p"`，伺服器回的是 `['poetry']`。伺服器端的部分，以及處理函式如何利用**其他**已填好的引數來縮小建議範圍，請見 **[自動完成](../servers/completions.md)** 頁面。

## 分頁 {#pagination}

每個 `list_*` 方法都接受 `cursor=` 關鍵字引數，每個結果都帶有 `next_cursor`。當 `next_cursor` 是 `None`，表示全部拿到了。

```python title="client.py" hl_lines="7-15"
--8<-- "docs_src/client/tutorial007.py"
```

`list_all_tools` 對任何伺服器都正確。`MCPServer` 會一頁回傳全部，所以 `next_cursor` 是 `None`，迴圈只跑一次，這也是為什麼大部分程式碼從來不寫它。真正會分頁的伺服器，以及游標遵守的規則，請見 **[分頁](../advanced/pagination.md)**。

## 逾時 {#timeouts}

預設情況下，呼叫**沒有時間限制**。如果工具卡住，`call_tool` 會一直等下去。

用 `read_timeout_seconds` 設定時間限制：

```python title="client.py" hl_lines="8 10 15"
--8<-- "docs_src/client/tutorial008.py"
```

* 設在 `Client` 上，代表每個請求等待回應的時間。這裡是 `30` 秒。
* 設在 `call_tool` 上，只會取代那一次呼叫的限制。這次搜尋有 `120` 秒。
* 時間一到，呼叫會引發 `RequestTimeoutError`，訊息類似 `Request 'tools/call' timed out`。用戶端仍然可以使用。

進度通知不會重設逾時，所以時間要設得夠長，足以涵蓋整個呼叫。

逾時發生時，用戶端也會取消請求，但工具仍可能執行完畢，所以重試會造成變更的工具時要小心。伺服器端會發生什麼事，請見 **[取消](../handlers/cancellation.md)**。

!!! info
    HTTP 用戶端有自己的讀取逾時，傳入 URL 時是 300 秒。只要伺服器送出資料（包括 keep-alive），就會重新計時。如果伺服器可能超過這段時間都不送出任何東西，也要在 **[你自己的 `httpx2.AsyncClient`](transports.md#bring-your-own-httpx2asyncclient)** 上調高 `timeout=`。

## 逾時、連線與工作階段錯誤 {#timeout-connection-and-session-errors}

有 3 種例外會告訴你請求出了什麼狀況，全都從 `mcp` 匯入，`RequestTimeoutError` 就是其中之一：

* `RequestTimeoutError`：`read_timeout_seconds` 的時間到了。用戶端可以繼續使用。
* `ConnectionClosedError`：回應還沒送達，stdio 伺服器就結束了，或是已開啟的 SSE 串流就終止了。也可以選擇讓其他[網路錯誤](#network-errors)引發這個例外。
* `SessionNotFoundError`：伺服器上已經沒有你的工作階段（session），通常是因為伺服器重新啟動，或工作階段過期了（只有 2025 世代的 HTTP 連線才有工作階段）。請離開 `async with` 區塊，用新的 `Client` 連線。

這 3 種都是 `MCPError` 的子類別，所以要先攔截它們。

要檢查的是例外的**類別**，不是 `error.code`。伺服器可以把相同的錯誤碼用在自己的錯誤上，這類錯誤會以普通的 `MCPError` 出現。

!!! warning
    即使沒有收到回應，工具也可能已經執行了。只有能安全重複執行的呼叫才可以重試。

### 網路錯誤 {#network-errors}

使用 Streamable HTTP 時，連線中斷或遭拒會關閉**整個用戶端**，除非伺服器已經開始串流回應。`httpx2` 本身的錯誤會包在 `ExceptionGroup` 裡，從 `async with` 區塊傳出來，所以要在區塊外層用 `except* httpx2.TransportError` 攔截。

如果希望網路錯誤只讓受影響的呼叫失敗，就傳入 `keep_open_on_network_error=True`：

```python title="client.py" hl_lines="10 15"
--8<-- "docs_src/client/tutorial009.py"
```

* 呼叫會引發 `ConnectionClosedError`，它的 `__cause__` 就是 `httpx2` 的錯誤。
* 用戶端保持開啟。其他呼叫照常繼續，也可以發出新的呼叫。
* 不會有任何重試。如果用戶端沒能送出[回呼](callbacks.md)的結果，伺服器會一直等下去，所以也要設定[逾時](#timeouts)。
* 無法建立連線時，`async with` 仍然會引發例外。用 `except* ConnectionClosedError` 攔截即可。

如果是[自己建立傳輸](transports.md#bring-your-own-httpx2asyncclient)，就改把這個關鍵字引數傳給 `streamable_http_client`。

## 在測試中 {#in-tests}

這一頁的每個 `client.py` 都是透過 HTTP 連到 `server.py`。在測試裡可以跳過網路，直接把伺服器物件本身交給 `Client`：`from server import mcp`，然後 `Client(mcp)`。沒有處理程序、沒有連接埠，而上面的每個方法用起來都一樣。

有一個建構子旗標是專為此設計的：`Client(mcp, raise_exceptions=True)`。它只對同一處理程序內的連線有作用，而 **[測試](../get-started/testing.md)** 頁面會解釋它，並圍繞它建立整套模式。

## 重點回顧 {#recap}

* `Client(x)` 對 URL 字串透過 Streamable HTTP 連線，對 `StdioServerParameters` 啟動子處理程序，對傳輸則直接進入，在測試中則接受伺服器物件本身。
* `async with` 就是整個生命週期。在裡面，`server_capabilities` 和 `protocol_version` 已經填好；伺服器有提供時，`server_info` 和 `instructions` 也是。
* `list_tools()` 給你每個工具的 `name`、`title`、`description` 和 `input_schema`。
* `call_tool()` 回傳給模型的 `content`、給程式碼的 `structured_content`，以及 `is_error`。會引發例外的工具是一個結果，不是例外。
* `content` 是區塊型別的聯集；讀取前先用 `isinstance` 縮窄。
* `list_resources` / `list_resource_templates` / `read_resource`、`list_prompts` / `get_prompt`，以及 `complete` 補齊了其餘的動作。
* 每個 `list_*` 都接受 `cursor=`；一直迴圈到 `next_cursor` 是 `None` 為止。
* 除非在 `Client` 或單次 `call_tool` 上設定 `read_timeout_seconds`，否則呼叫沒有時間限制。
* `RequestTimeoutError`、`ConnectionClosedError` 和 `SessionNotFoundError` 都是 `MCPError` 的子類別，所以要在 `MCPError` 之前攔截。
* 設定 `keep_open_on_network_error=True` 後，網路錯誤只會讓單次呼叫失敗，不會關閉用戶端。

伺服器可以向**用戶端**要求的東西，以及你如何回應，請見 **[用戶端回呼](callbacks.md)**。
