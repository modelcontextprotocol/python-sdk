---
translation:
  sections: [3915ee81a7a7cafa, 42288e2fbd9043b3, d42ec9bbba09d71b, 82cfd88f5a321655]
  tool: 1
---
# 擴充點 {#extension-points}

**擴充點**是一種公開 API，讓獨立的套件能替用戶端或伺服器加入新的行為。[SEP-3371](https://github.com/modelcontextprotocol/modelcontextprotocol/pull/3371) 定義了 3 種：註冊、自訂方法和中介軟體。

SDK 在用戶端和伺服器這兩種角色上都實作了 SEP-3371，但有[一些差異](#differences-from-the-sep)。範例請見 **[使用擴充功能](extensions.md)** 和 **[撰寫擴充功能](writing-extensions.md)**。

| | 伺服器 | 用戶端 |
| --- | --- | --- |
| **註冊** | | |
| 啟用擴充功能 | `MCPServer(extensions=...)`、`apply_extensions()` | `Client(extensions=...)` |
| 宣告擴充功能的能力 | `identifier`、`settings()` | `identifier`、`settings()` |
| 宣告相依性 | `requires_extensions`、`requires_capabilities` | `requires_extensions`、`requires_capabilities` |
| 列出已註冊的擴充功能 | `server.extensions`、`on_extensions_registered()` | `client.extensions`、`on_extensions_registered()` |
| 讀取對方的能力 | `ctx.session` 上的 `client_capabilities` | `client.server_capabilities` |
| **自訂方法** | | |
| 處理 | `methods()` 中的 `Method.server_binding()`、`Server.add_method()` | `notifications()` 中的 `Method.client_binding()` |
| 傳送 | `ctx.session.notify()` | `client.request()`、`client.notify()` |
| **中介軟體** | | |
| 從應用程式加入 | `MCPServer(middleware=...)`、`server.middleware` | `Client(middleware=...)` |
| 從擴充功能加入 | `middleware_layers()` | `middleware_layers()` |
| 包裝用戶端的訊息 | `MethodMiddleware`、`async (ctx, call_next)` | `async (message, call_next)` |
| 包裝伺服器的通知 | `OutgoingMiddleware` | `NotificationFilter` |

## 暫定 API {#provisional-apis}

**暫定**的 API 可能會在 2.x 的次要版本中變更。中介軟體就屬於暫定 API。在 SEP-3371 進入 Final 狀態之前，下列 API 也是暫定的：

* `Method`、`client.request()`、`client.notify()`、`ctx.session.notify()`，以及其他所有接受 `Method` 的呼叫。
* `apply_extensions`、`ResourceProvider`、`MCPServer.extensions`、`ctx.extension_state()`、`ctx.with_meta()` 和 `client.extension()`。
* 擴充功能的 `extension_lifespan`、`requires_extensions`、`requires_capabilities` 和 `on_extensions_registered`。

其中一部分有穩定的替代做法：

| 目的 | 做法 |
| --- | --- |
| 處理自訂請求 | 從 `methods()` 回傳 `MethodBinding(name, params_type, handler)` |
| 傳送自訂請求 | 使用 `client.session.send_request()` 搭配 `Request` 的子類別 |
| 在用戶端處理自訂通知 | 從 `notifications()` 回傳 `NotificationBinding` |
| 在伺服器端的工具呼叫前後執行程式碼 | 覆寫 `Extension.intercept_tool_call()` |

## 中介軟體的順序 {#middleware-order}

不論哪一端，都是應用程式的中介軟體先依清單順序執行。接著是各擴充功能的中介軟體，先依 `extensions=[...]` 的順序，再依各自清單的順序。結果、錯誤和伺服器的通知則以相反的順序經過各層。相依性不會影響順序。

用戶端傳送請求時：

1. 用戶端檢查快取、將參數序列化，並加上自己的 `_meta` 項目，包括追蹤上下文。
2. 執行應用程式的中介軟體。
3. 執行擴充功能的中介軟體。
4. 用戶端加上請求 ID、進度權杖和 HTTP 標頭，然後送出請求。
5. 結果經由中介軟體回傳，再由用戶端驗證。

伺服器收到請求時：

1. 傳輸層檢查授權，並解析 JSON-RPC 訊息。
2. 先執行 SDK 內建的中介軟體，再執行應用程式的中介軟體。
3. 伺服器找出處理函式，並驗證參數。
4. 執行擴充功能的中介軟體。
5. 先執行 `intercept_tool_call` 掛鉤或資源提供者，再執行處理函式。
6. 結果經由擴充功能的中介軟體回傳。伺服器接著驗證結果並序列化，再經由應用程式的中介軟體回傳。

要在兩個擴充功能之間執行自己的中介軟體，可以建立第一個擴充功能的子類別，並從 `middleware_layers()` 回傳 `[*super().middleware_layers(), your_middleware]`。

在同一個請求的回應串流上，訊息會維持原本的順序。伺服器會並行處理不同的請求和通知，所以各自的處理函式可能以任何順序開始執行。

## 與 SEP 的差異 {#differences-from-the-sep}

以下是最可能影響擴充功能的幾項差異：

* 如果工具名稱或資源 URI 已經註冊過，`MCPServer` 會記錄一則警告並保留先註冊的那個，不會引發錯誤。請替工具和資源加上前綴。
* `NotificationFilter` 是同步的，也沒有 `call_next`。如果收到自訂通知時需要 `await`，就用 `Method.client_binding()`。
* 用戶端的中介軟體看不到 SDK 送出的 `notifications/cancelled`。要在請求取消後做清理，把 `call_next` 放進 `try`/`finally` 即可。
* 在核心請求和結果中，SDK 會捨棄值為 `null` 的 `_meta` 項目。項目不存在和值為 `null` 要用相同的方式處理。
