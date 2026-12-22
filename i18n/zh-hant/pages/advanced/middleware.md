---
translation:
  sections: [0cca7ca283e95b40, 59b883c1363f6d63, 812b414557fb0c35, 6859e3451a3d025a, a7bfc888bd48be8f, dec1de370098f8d0, c26345c1fea6dad5, a71241e595dae604, e2e37abf718ac775]
  tool: 1
---
# 中介軟體 {#middleware}

**中介軟體（middleware）**是一個非同步函式，包住伺服器收到的每一則訊息。

寫成 `async (ctx, call_next)` 的形式，再附加到 `server.middleware` 就好。如果要包住單一方法，並使用帶型別的參數和結果，就[繼承 `MethodMiddleware`](#showing-different-tools-to-different-users)。用戶端的部分請見 **[用戶端中介軟體](../client/middleware.md)**。

!!! warning
    中介軟體清單在原始碼裡標示為**暫定（provisional）**：它的簽章和語意可能在 2.x 的小版本中變動。

`MCPServer` 在建構時接收這份清單（`MCPServer(name, middleware=[...])`），並以 `mcp.middleware` 公開；低階的 `Server` 則以 `server.middleware` 公開同一份清單。部分範例使用低階的 `Server`；如果還沒見過 `Server(name, on_call_tool=...)`，請先讀 **[低階 Server](low-level-server.md)**。

## 一個計時中介軟體 {#a-timing-middleware}

一個伺服器、一個工具、一個中介軟體，記錄每則訊息花了多久：

```python title="server.py" hl_lines="39-45 49"
--8<-- "docs_src/middleware/tutorial001.py"
```

* `ctx` 就是處理函式收到的同一個 `ServerRequestContext`。`ctx.method` 是原始的方法字串；`ctx.params` 是原始的參數，**尚未**經過任何驗證。
* `call_next(ctx)` 會執行鏈上剩下的部分：驗證、查找處理函式、你的處理函式。把它的回傳值原樣回傳，回應就不會被動到。
* `try`/`finally` 是刻意的：引發例外的處理函式一樣會被計時，因為失敗會以 `call_next` 拋出的例外形式抵達你的中介軟體。
* `server.middleware.append(...)` 完成註冊。清單由最外層開始執行，所以 `middleware[0]` 是最靠近線路的那一個。

### 試試看 {#try-it}

連上一個用戶端，列出工具，呼叫其中一個。記錄裡會有**三**行：

```text
server/discover took 18.3 ms
tools/list took 0.1 ms
tools/call took 0.1 ms
```

呼叫了兩次，卻得到三行。第一行是 `server/discover`：這是用戶端為了建立連線而送出的請求，早在你要求任何東西之前。

重點就在這裡。中介軟體包住**每一則**傳入的訊息：

* 連線建立階段：`server/discover`，或在舊版工作階段（session）上的 `initialize` 和 `notifications/initialized`。
* 每一個抵達伺服器的請求和每一則通知。對通知而言，`ctx.request_id is None`，`call_next(ctx)` 回傳 `None`，而你回傳的任何東西都會被丟棄。（在 `2026-07-28` 的 Streamable HTTP 上，只有註冊為 [`Method`](writing-extensions.md#sending-notifications) 的通知才會抵達伺服器。）
* 連伺服器沒有處理函式的方法也一樣：`call_next` 會引發 `MCPError(-32601, "Method not found")`，**穿過**你的中介軟體一路送到用戶端。

## 並行上限 {#a-concurrency-cap}

中介軟體不一定要呼叫 `call_next(ctx)`。改為引發 `MCPError`，就等於**拒絕**了那一則訊息：連線不會斷，下一則訊息照常通過。

假設每次搜尋都會佔用連線池裡的一條連線，而池子裡只有 4 條。這個中介軟體讓 4 個工具呼叫同時執行，第 5 個就拒絕：

```python title="server.py" hl_lines="15-16 40-55 59"
--8<-- "docs_src/middleware/tutorial002.py"
```

* 只計算 `tools/call`，所以伺服器在拒絕工具呼叫的同時，仍會繼續回應 `server/discover` 和 `tools/list`。
* MCP 沒有定義「伺服器忙碌」的錯誤碼，所以 `SERVER_BUSY` 是這個伺服器自己定義的。
* 拒絕能讓用戶端立刻知道伺服器已經過載。如果寧可讓呼叫端等待，就改在 `call_next(ctx)` 外面包一層 `anyio.CapacityLimiter`。

引發的 `MCPError` 會送到用戶端應用程式，而不是模型。如果要讓模型讀到這則訊息，就改為回傳一個帶有 `is_error=True` 的工具結果：這就是下面的**回答**。

## 讓不同的使用者看到不同的工具 {#showing-different-tools-to-different-users}

假設顧客和員工使用同一個伺服器，但只有員工才應該看到或呼叫 `restock`。

繼承 `MethodMiddleware`，它為每個方法各提供一個**掛鉤**，參數和結果都帶有型別。下面這兩個掛鉤會檢查呼叫端的[存取權杖](../run/authorization.md#the-callers-identity)裡有沒有 `staff` 範圍：

```python title="server.py" hl_lines="18 25-28 36-39 42"
--8<-- "docs_src/middleware/tutorial004.py"
```

* 清單因使用者而異，所以 `on_list_tools` 把 `cache_scope` 設為 `"private"`。這樣[共用快取](../client/caching.md)就不會把某個使用者的清單提供給另一個人。
* 用戶端可以呼叫沒有列出的工具，所以 `on_call_tool` 也會檢查。它回傳的是錯誤結果，因為 `ToolError` 只在工具內部有效。
* 在設定好 **[授權](../run/authorization.md)** 之前，所有呼叫端都沒有權杖，所以每個人都只看得到 `search_books`。

提示詞和資源也有掛鉤。任何掛鉤都可以修改 `params` 或結果、回傳自己的結果，或是引發 `MCPError` 來拒絕。

| 功能 | 掛鉤 |
| --- | --- |
| 工具 | `on_list_tools`、`on_call_tool` |
| 提示詞 | `on_list_prompts`、`on_get_prompt` |
| 資源 | `on_list_resources`、`on_list_resource_templates`、`on_read_resource` |
| 自動完成 | `on_completion` |
| 訂閱 | `on_subscriptions_listen` |

!!! warning
    要限制呼叫端能讀取的 URI 或能傳入的引數，請在處理函式裡檢查，因為 `MCPServer` 是在中介軟體執行之後才解碼這兩者。掛鉤就算擋下 `files://payroll.csv`，仍然會放行 `files://payroll%2Ecsv`。

## 限制工具結果的大小 {#limiting-the-size-of-tool-results}

光是一次條件寬鬆的搜尋，回傳的文字就可能塞滿模型的上下文視窗。要替所有工具設定同一個上限，就在 `on_call_tool` 裡檢查結果：

```python title="server.py" hl_lines="14-20 23"
--8<-- "docs_src/middleware/tutorial005.py"
```

搜尋 `Book` 會比對到全部 10,000 個書名，所以模型會收到錯誤，可以縮小查詢條件再試一次。

加上 `isinstance` 檢查，是因為工具呼叫也可能回傳 `InputRequiredResult`，或是來自擴充功能的 `Result`。`on_get_prompt` 和 `on_read_resource` 也需要類似的檢查。

!!! warning
    如果是修改結果而不是整個換掉，例如要遮蔽電子郵件地址，`content` 和 `structured_content` 都要改。兩邊都有工具的輸出。

## 使用者失去存取權時停止通知 {#stopping-notifications-when-a-user-loses-access}

`subscriptions/listen` 串流可能一開就是好幾個小時。如果只在[串流開啟時](../handlers/subscriptions.md#deciding-who-may-watch)檢查權限，使用者就算失去某個資源的存取權，每次資源變更時仍會收到通知。

要在每則通知送出前檢查，就加上一個 `OutgoingMiddleware`：

```python title="server.py" hl_lines="17-20 23"
--8<-- "docs_src/middleware/tutorial003.py"
```

設定好[授權](../run/authorization.md)，讓權杖驗證器把 `subject` 設為使用者的名稱，Alice 和 Bob 就都能訂閱這份報表。把 Bob 從 `READERS` 移除後，就只有 Alice 會收到下一筆銷售的通知。

* `check_access` 會收到伺服器在請求的結果之前送出的每一則訊息：訂閱事件、進度更新和自訂通知。`message.context` 就是該請求的 `ctx`。
* `call_next(message)` 會送出通知。不呼叫它就直接回傳，則會丟棄這則通知，串流仍保持開啟。
* `get_access_token()` 回傳的是訂閱者開啟串流時所用的權杖。權杖上的範圍可能已經過時，所以 `can_read` 會查詢使用者目前的權限。

## 在裡面能做什麼 {#what-you-can-do-inside-one}

`(ctx, call_next)` 函式能做 4 件事。依照該有的猶豫程度，由低到高排列：

* **觀察。**計時、計數、記錄。就是上面的計時中介軟體。
* **拒絕。**不呼叫 `call_next(ctx)`，**改為**引發 `MCPError`，那一則訊息就會以 JSON-RPC 錯誤回應。連線不會斷；下一則訊息照常通過。就是上面的並行上限。伺服器也是這樣依呼叫端控管 `subscriptions/listen` 的：訂閱頁面的 **[決定誰可以觀看](../handlers/subscriptions.md#deciding-who-may-watch)** 有逐步說明。
* **改寫。**`ctx` 是一個 dataclass：`await call_next(dataclasses.replace(ctx, params=...))` 會把和用戶端送來的不同的參數交給鏈上剩下的部分。要變更 `_meta`，就改為傳入 `ctx.with_meta({key: value})`；值為 `None` 時會移除該項目。絕對不要改寫 `initialize`：用戶端拿到的結果是根據你改寫後的參數建立的，但伺服器提交連線狀態時用的是線路上原本的參數。雙方可能在交握結束時，對彼此協商出的內容認知不一致。
* **回答。**不呼叫 `call_next(ctx)` 就直接回傳一個結果，它會作為你的回應送到用戶端。`call_next` 交給你的是完成的線路格式，而管線絕不會修補你回傳的東西，所以整個封包都由你負責：在 2026 世代的連線上，這包括 `serverInfo` 的 `_meta` 戳記，SDK 會替處理函式的結果加上它，但不會替你的加。

!!! check
    `initialize` 是中介軟體包住的東西之一，而且這是它**唯一**的掛鉤點。試著用 `add_request_handler` 接管它，SDK 會拒絕：

    ```text
    ValueError: 'initialize' is handled by the server runner and cannot be overridden;
    use Server.middleware to observe or wrap initialization
    ```

!!! warning
    `initialize` 是就地處理的：在你的中介軟體鏈回傳之前，伺服器不會再讀取任何傳入的訊息。因此在處理 `initialize` 時等待一個伺服器對用戶端的請求（`ctx.session.send_request(...)`、一次徵詢（elicitation）），會**讓連線死結**：你在等的回應永遠讀不到。射後不理的通知則沒問題。

## 唯一一個預設就啟用的中介軟體 {#the-one-middleware-that-ships-on-by-default}

每個伺服器的清單上都已經有一個中介軟體：為每則訊息發出一個 OpenTelemetry span 的那一個。不需要自己附加，大多數時候也不用去想它。在安裝匯出器之前它什麼都不做，而且有自己的頁面：**[OpenTelemetry](../run/opentelemetry.md)**。

!!! info
    如果寫過 ASGI 中介軟體，這個形狀你已經認得。Starlette 的 `(scope, receive, send)` 變成了 `(ctx, call_next)`，而且它在傳輸**之後**執行，處理的是解碼後的訊息而不是原始的 HTTP 請求。兩者可以組合：掛在 `streamable_http_app()` 上的 Starlette 中介軟體看到的是 HTTP；這裡看到的是 MCP。

## 重點回顧 {#recap}

* 中介軟體是 `async (ctx, call_next) -> result`，以 `MCPServer(middleware=[...])` 傳入（或附加到 `mcp.middleware`），在低階的 `Server` 上則附加到 `server.middleware`。
* 它包住**每一則**抵達伺服器的傳入訊息（`server/discover`、`initialize`、請求、通知、未知的方法），並由最外層開始執行。
* 繼承 `MethodMiddleware` 就能包住單一方法，並使用帶型別的參數和結果。
* 用 `ctx.request_id is None` 區分通知和請求。
* 不呼叫 `call_next` 改為引發例外，就能拒絕一則訊息；連線會存活下來。
* `OutgoingMiddleware(fn)` 包住處理函式在回傳結果之前送出的訊息。
* 來自擴充功能的中介軟體會在你的中介軟體內層執行。**[中介軟體順序](extension-points.md#middleware-order)** 列出了每個步驟。
* SDK 自己的 OpenTelemetry 追蹤也是一個中介軟體，已經在清單上。請見 **[OpenTelemetry](../run/opentelemetry.md)**。
* 中介軟體是暫定的：可能在 2.x 的小版本中變動。

以上就是包住請求的一切。至於請求到底能不能執行，則由 **[授權](../run/authorization.md)** 決定。
