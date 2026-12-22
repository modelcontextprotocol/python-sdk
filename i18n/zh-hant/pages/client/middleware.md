---
translation:
  sections: [a44904076ac54679, b82249c9c882e37a, a7422f48bdb124b6, 0dd44fa998d6fb6d, 2b0059a0560667d5, 64a2f2f450577faa, 6c1e542cf5e91956]
  tool: 1
---
# 用戶端中介軟體 {#client-middleware}

**用戶端中介軟體**是一個非同步函式，會包住 `Client` 送出的請求和通知。可以用它來記錄、核准或重試每一次呼叫，包括代理框架透過你的用戶端發出的呼叫。

中介軟體處理的是 MCP 訊息，所以在每一種傳輸方式上都一樣。要設定 HTTP 標頭，請見 **[用戶端傳輸方式](transports.md#bring-your-own-httpx2asyncclient)**。伺服器的部分請見 **[中介軟體](../advanced/middleware.md)**。

!!! warning
    中介軟體是**暫定**功能：可能會在 2.x 的次要版本中變更。

## 在每個請求附上對話 ID {#sending-a-conversation-id-with-every-request}

假設想讓伺服器記錄顯示每個請求來自哪一段對話。不必每次呼叫都傳入 `meta=`，在中介軟體裡加上 ID 就好：

```python title="client.py" hl_lines="12-14 18-19"
--8<-- "docs_src/client_middleware/tutorial001.py"
```

* `message.with_meta(...)` 會回傳訊息的副本，其中已設定好這些 `_meta` 項目。伺服器上的工具可以從 `ctx.request_context.meta` 讀到這些項目。
* `call_next(message)` 會送出訊息，並以 `dict` 回傳結果。如果伺服器回應的是錯誤，`call_next` 會引發 `MCPError`。
* 呼叫由哪個任務發出，中介軟體看到的就是該任務的上下文變數，所以同時進行的對話會各自送出自己的 ID。

把值設為 `None` 會移除該項目。SDK 加上的項目也適用，例如不想送給第三方伺服器的 `traceparent`。

## 在工具執行前詢問使用者 {#asking-the-user-before-a-tool-runs}

由模型決定要呼叫哪些工具時，使用者應該要能拒絕。這個中介軟體會直接放行搜尋，其他工具則一律先詢問：

```python title="client.py" hl_lines="19-25 29"
--8<-- "docs_src/client_middleware/tutorial002.py"
```

```text
Run 'order_book' with {'title': 'Dune'}? [y/N]
```

* `message` 帶有 `method` 和 `params`，欄位名稱與線路上的一致。
* 如果使用者拒絕，`ask_first` 就不會呼叫 `call_next`，所以伺服器根本不會收到請求。`call_tool` 會回傳該錯誤結果，讓模型知道發生了什麼事。
* 想讓使用者編輯引數，就把 `dataclasses.replace(message, params=...)` 傳給 `call_next`。
* [多輪往返（multi-round-trip）請求](../handlers/multi-round-trip.md)的每一輪都會經過中介軟體，所以每一輪都會詢問使用者一次。

## 發生網路錯誤後重試 {#retrying-after-a-network-error}

使用 Streamable HTTP 時，請求可能因為連線中斷或遭拒而失敗。要重送請求，再呼叫一次 `call_next` 即可：

```python title="client.py" hl_lines="18-25 30"
--8<-- "docs_src/client_middleware/tutorial003.py"
```

* 傳入 [`keep_open_on_network_error=True`](index.md#network-errors)。少了它，中介軟體還來不及重試，網路錯誤就可能讓整個用戶端關閉。
* 只重試可以安全重複的請求。伺服器可能在連線中斷前就已經執行了工具，所以重試 `order_book` 可能會訂到兩本書。
* 不要重試 `subscriptions/listen`，因為訂閱者不會知道自己漏掉了事件。

清單中的第一個中介軟體在最外層：最先看到請求，最後看到結果。使用 `middleware=[ask_first, retry]` 時，重試不會再次詢問使用者。**[中介軟體順序](../advanced/extension-points.md#middleware-order)** 列出了每個步驟。

## 快取 {#caching}

由 **[快取](caching.md)** 提供結果的呼叫不會執行任何中介軟體。所以只要你或擴充功能加入了任何中介軟體，快取就預設為停用。

要啟用快取，傳入 `cache=CacheConfig()` 即可。這樣做搭配 `retry` 是安全的，但如果中介軟體會讓相同的呼叫回傳不同的結果，就不安全。例如，若某個中介軟體會附上目前的使用者，一位使用者就可能拿到另一位使用者的快取結果。

## 過濾來自伺服器的通知 {#filtering-notifications-from-the-server}

要讀取用戶端**收到**的通知，請使用 **[回呼](callbacks.md)**。如果想在任何回呼、訂閱或快取看到通知之前先修改或捨棄，就把 `NotificationFilter(fn)` 加進 `middleware` 清單。

`fn` 是一個接收 `message` 的普通 `def`。回傳原訊息或修改過的副本，訊息就會送達。回傳 `None` 則會捨棄。

## 重點回顧 {#recap}

* 用戶端中介軟體的形式是 `async (message, call_next) -> result`，透過 `Client(middleware=[...])` 傳入。
* `message.with_meta(...)` 可以新增、修改和移除 `_meta` 項目。
* 自行回傳結果，就能阻止請求送出。再呼叫一次 `call_next` 就能重試請求。
* 有中介軟體的用戶端，只有在傳入 `CacheConfig` 時才會快取。
* `NotificationFilter(fn)` 可以修改或捨棄來自伺服器的通知。
