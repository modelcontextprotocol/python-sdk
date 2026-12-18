---
translation:
  sections: [9cac816674181eb0, eb2a7808a8afd6c5, 6993a30c9078a642, 10d151f2cc75317f, 5d4728457f10bbe0, 92742ba36533633d, 2d24a863ee28313e]
  tool: 1
---
# 用戶端傳輸方式 {#client-transports}

每個 `Client` 都透過一種**傳輸**（transport）和伺服器溝通：也就是實際承載訊息的那個東西。

你從來不需要單獨設定它。`Client` 只接受一個位置引數，並依據它的型別判斷要用哪一種傳輸方式。

每種傳輸方式的**伺服器**端（`mcp.run()` 做的事，以及你部署的東西）請見 **[執行伺服器](../run/index.md)**。

## Streamable HTTP {#streamable-http}

傳入一個 URL 字串，得到的就是 **Streamable HTTP**，也就是部署時使用、也該優先選用的傳輸方式：

```python title="client.py" hl_lines="5"
--8<-- "docs_src/client_transports/tutorial002.py"
```

這就是完整的正式環境用戶端。`Client` 會替你把 URL 包進 `streamable_http_client(...)`，底下是一個依 MCP 需求設定好的 `httpx2.AsyncClient`：connect/write/pool 的逾時為 30 秒，read 逾時則是 300 秒，因為伺服器可能會讓回應串流一直開著。

!!! check
    建立好的 `Client` **還沒有**連線。建立只是選定傳輸方式；真正開啟它的是 `async with`。在進入之前就去拿連線，SDK 會直接告訴你：

    ```text
    RuntimeError: Client must be used within an async context manager
    ```

    寫下 `Client("http://...")` 的時候，沒有解析、抓取或啟動任何東西。那一行是零成本的。

### 自備 `httpx2.AsyncClient` {#bring-your-own-httpx2asyncclient}

如果要用權杖或 OAuth，`Client(url, auth=...)` 就夠了：請見 **[OAuth](oauth.md)**。

一旦需要自訂標頭、cookie、proxy、mTLS，或不同的逾時，就自己建立 `httpx2.AsyncClient`，再交給 `streamable_http_client`：

```python title="client.py" hl_lines="8-13"
--8<-- "docs_src/client_transports/tutorial003.py"
```

有兩件事要注意：

* `httpx2.AsyncClient` 是你的，所以由**你**負責進入和離開它。SDK 永遠不會關閉不是它自己建立的用戶端。
* `streamable_http_client(url, http_client=...)` 回傳的是一個傳輸，而 `Client(transport)` 和接受其他東西一樣接受它。

保留 `timeout=`。這就是 SDK 自己的用戶端所用的設定（30 秒，read 為 300 秒）；沒有設定逾時就建立的 `httpx2.AsyncClient` 會套用 `httpx2` 的 5 秒預設值，執行時間超過這個長度的工具呼叫就會因為 read 逾時而失敗。

關於 TLS 有一點要提：`httpx2` 是對照作業系統的信任存放區驗證憑證（透過 [`truststore`](https://pypi.org/project/truststore/)），而不是內建的 CA 清單。在沒有可用系統 CA 存放區的環境（某些精簡容器）裡，請設定標準的 `SSL_CERT_FILE`/`SSL_CERT_DIR` 環境變數，或明確傳入 `verify=ssl_context` 給你的 `httpx2.AsyncClient`（背景說明請見 [`httpx` 和 `httpx-sse` 已由 `httpx2` 取代](../migration.md#httpx-and-httpx-sse-replaced-by-httpx2)）。

### 更大的 SSE 事件 {#larger-sse-events}

伺服器在單一 SSE 事件裡送出很大的工具結果或通知時，傳入 `max_sse_event_size`：

```python title="client.py" hl_lines="6-9"
--8<-- "docs_src/client_transports/tutorial005.py"
```

預設值是每個事件 1 MiB，以事件解析前的位元組數計算。這個上限適用於 POST 回應、GET 串流和恢復的串流。POST 回應或恢復的串流裡出現過大的事件時，該請求會失敗並回報 SSE 錯誤。在背景的 GET 串流上，用戶端會記錄這個錯誤並重試串流。信任伺服器、又需要更大的事件時，設定 `max_sse_event_size=None` 即可停用上限。JSON 回應不受影響。如果使用 `ClientSessionGroup`，請在 `StreamableHttpParameters` 上設定同一個選項。

!!! warning
    `streamable_http_client` 以前可以直接接受 `headers=` 和 `timeout=`。現在不行了：它的參數是 `url`、`http_client`、`terminate_on_close`、`max_sse_event_size` 和 [`keep_open_on_network_error`](index.md#network-errors)。如果習慣性地寫了 `headers=`，會得到：

    ```text
    TypeError: streamable_http_client() got an unexpected keyword argument 'headers'
    ```

    標頭、驗證、proxy 和逾時都放在你傳入的那一個 `httpx2.AsyncClient` 上。`max_sse_event_size` 則是套用在 MCP 傳輸的 SSE 讀取器上。

!!! info
    `httpx2` 保留了熟悉的 `httpx` API，所以只要會用 `httpx`，就已經知道這裡的驗證、proxy、事件掛鉤、重試和連線數限制該怎麼做。SDK 沒有在上面加任何東西，也沒有拿掉任何東西，[重新導向的處理](#redirects)除外。OAuth 也是從這裡接上的：`httpx2.AsyncClient(auth=BrowserAuth(...))`。整個流程請見 **[OAuth](oauth.md)**。

### 每位使用者各用不同的權杖 {#a-different-token-for-each-user}

應用程式代表多位使用者呼叫伺服器時，讓每位使用者各有自己的 `Client`。這些用戶端仍然可以共用一個**連線池**，也就是一個 `httpx2.AsyncHTTPTransport`：

```python title="client.py" hl_lines="9-10 17"
--8<-- "docs_src/client_transports/tutorial006.py"
```

Alice 和 Bob 的請求會各自帶著自己的權杖。每個新的 `Client` 都要多花幾個請求，所以只要那位使用者還有呼叫要發出，就讓它保持開啟。如何取得和更新這些權杖，請見 **[多使用者的 OAuth](oauth-many-users.md)**。

* 這裡的 `async with` 要用在**連線池**上，而不是每個 `httpx2.AsyncClient` 上。關閉任何一個 `httpx2.AsyncClient` 都會關閉共用的連線池，所有使用者的呼叫都會因此中斷。
* `verify=`、`proxy=` 和 `limits=` 要設在連線池上。傳入 `transport=` 時，`httpx2` 會忽略 `HTTP_PROXY` 和 `HTTPS_PROXY`，所以需要 proxy 的話就自己傳入 `proxy=`。
* 2026 世代之前的伺服器可能會為每個已連線的 `Client` 各保持一條連線不關閉，所以範例移除了連線池預設的 100 條連線上限。

!!! warning
    不要在同一個共用的 `Client` 上切換權杖。它只有一份 **[快取](caching.md)**，而快取不看標頭：替 Alice 讀取的資源可能會回傳給 Bob。

### 個別請求的標頭 {#per-request-headers}

如果標頭的值會隨每次呼叫改變，例如關聯 ID，就把值存在 `ContextVar` 裡，再由**請求掛鉤**加上去：

```python title="client.py" hl_lines="9 12-14 18 24"
--8<-- "docs_src/client_transports/tutorial007.py"
```

掛鉤看到的上下文變數來自**發出呼叫的那個任務**。兩筆訂單共用同一個 `Client`，各自送出自己的 `X-Correlation-ID`。如果你的 Web 框架已經把請求 ID 存在 `ContextVar` 裡，直接讀取那一個就好。

!!! tip
    如果只有 MCP 伺服器需要這個值，就用不著標頭。呼叫時傳入 `meta={"com.example/order": "order-1"}`，處理函式就能在 `ctx.request_context.meta` 裡找到。這個做法適用於每一種傳輸方式。

### 重新導向 {#redirects}

傳輸只會連到你給它的那個 URL，而且只限那個來源（origin）。

* 留在同一個 scheme、主機和連接埠上的 `307`/`308` 重新導向會跟隨，同一台主機上的 `http://` → `https://` 也會。這涵蓋了常見的 `/mcp` → `/mcp/` 結尾斜線重新導向。
* 導向其他任何地方的重新導向則**不會**跟隨。呼叫會失敗，並出現：

    ```text
    MCPError: Redirect to https://other.example.com/mcp not followed; use that URL as the endpoint if it is the intended server
    ```

    如果那個 URL 就是你要的伺服器，把它寫進設定裡。如果不是，那就是伺服器或它前面的 proxy 設定有誤。

不管傳入哪個 `httpx2.AsyncClient` 都一樣：MCP 請求不會參考它的 `follow_redirects` 設定，不論設成哪個方向。SDK 的 OAuth provider 對自己發出的請求也套用同一條規則。

!!! tip
    `Redirect to http://… not followed: it would downgrade this HTTPS endpoint to plain HTTP` 表示伺服器前面有一個它不知道的、負責終結 TLS 的 proxy，所以它發出的是 `http://` 重新導向。這要在伺服器端修正（**[部署與擴展](../run/deploy.md#behind-a-tls-terminating-proxy)**），或者改用訊息裡建議的那個確切的 `https://…/` URL。

### 結束工作階段 {#ending-the-session}

在 `2026-07-28` 之前的協定版本中，伺服器可以替用戶端保留一個工作階段（session）。離開 `async with` 區塊時，會送出 `DELETE` 請求來結束這個工作階段。

即使 `anyio.fail_after()` 這類取消範圍中斷了區塊，也一樣會這麼做。這種情況下，用戶端最多等 5 秒讓伺服器回應。

想略過這個請求、讓工作階段保持開啟，就把 `terminate_on_close=False` 傳給 `streamable_http_client`。

## stdio {#stdio}

**stdio** 伺服器是一個子處理程序。用戶端啟動它，把 JSON-RPC 寫進它的 stdin，再從它的 stdout 讀取 JSON-RPC。桌面版 MCP 主機（host）就是這樣在你的機器上執行伺服器的：主機**就是**這段程式碼加上一個 UI，而 **[連接到真正的主機](../get-started/real-host.md)** 則是從主機那一側、以設定檔的形式看同一個關係。

用 `StdioServerParameters` 描述這個處理程序，再把它交給 `Client`：

```python title="client.py" hl_lines="3-7 11"
--8<-- "docs_src/client_transports/tutorial004.py"
```

進入區塊時會啟動處理程序。離開區塊時，子處理程序也會一併關閉：關掉 stdin、等待、拖太久就強制終止。你永遠不需要自己清理。

子處理程序的 stderr 會接到你的 stderr。想送到別的地方，就自己用 `stdio_client`（來自 `mcp`）建立傳輸，改傳入那個：`Client(stdio_client(server, errlog=log_file))`。

如果結果裡有些位元組不是有效的 UTF-8，這些位置會變成替代字元（`U+FFFD`）。想讓該次呼叫改為引發 `MCPError`，就在 `StdioServerParameters` 上設定 `encoding_error_handler="strict"`。如果伺服器使用其他編碼，把 `encoding` 設成相同的編碼即可。

!!! warning
    子處理程序**不會**繼承你的環境。它拿到的是一份精簡的允許清單（POSIX 上是 `HOME`、`LOGNAME`、`PATH`、`SHELL`、`TERM` 和 `USER`），這樣敏感的東西才不會洩漏到一個可能不是你寫的處理程序裡。

    需要 API 金鑰的伺服器在那裡是找不到的。請用 `env=` 明確傳入；這些變數會疊加在允許清單之上。上面的 `BOOKSHOP_API_KEY` 做的就是這件事。

在 Windows 上，允許清單包含 `PATH`、`SYSTEMROOT` 和 `PROGRAMDATA` 等系統變數。Windows 的變數名稱不區分大小寫，所以 `env=` 裡的 `Path` 會取代整個繼承而來的 `PATH`。

## 記憶體內 {#in-memory}

在測試裡沒有東西要部署，也沒有東西要啟動。直接傳入伺服器物件本身：

```python hl_lines="14"
--8<-- "docs_src/client_transports/tutorial001.py"
```

沒有子處理程序，沒有連接埠，線路上也沒有任何位元組。用戶端和伺服器是同一個處理程序裡的兩個物件，但呼叫仍然會經過真正的協定層：`search_books` 被列出、驗證、呼叫的方式，和透過 HTTP 時完全一樣。**[測試](../get-started/testing.md)** 那一頁整個模式就是圍繞它建立的。

同樣的寫法也可以當成嵌入用的 API：自己建立伺服器的應用程式，不需要繞一圈網路就能呼叫它的工具。

## SSE {#sse}

`mcp.client.sse` 裡的 `sse_client(url)` 是被 Streamable HTTP 取代的那個 HTTP 傳輸。要和還在講它的伺服器溝通，用同樣的方式包起來即可：`Client(sse_client("http://localhost:8000/sse"))`，但不要在它上面蓋任何新東西。

伺服器送來的每則訊息都是一個事件，預設上限為 1 MiB。超過上限的事件會結束工作階段：`async with` 區塊會結束並引發 `ExceptionGroup`，其中的 `httpx2.SSEError` 會指出這個上限。

如果預期會有更大的結果，就把 `max_sse_event_size`（以位元組為單位）傳給 `sse_client`。如果信任伺服器，傳入 `None` 即可移除上限。

要在 `ClientSessionGroup` 裡調整上限，就自己開啟那條連線，再用 [`connect_with_session`](session-groups.md#adding-and-removing-servers) 加進去。

## `Transport` 協定 {#the-transport-protocol}

對 `Client` 來說，上面這些全都是同一種東西。

**傳輸**是任何會產出一對 `(read, write)` 訊息串流的非同步 context manager：正式地說，就是 `mcp.client` 裡的 `Transport` 協定。`Client` 依型別解析它的引數：`str` 會變成 `streamable_http_client(url)`，`StdioServerParameters` 會變成 `stdio_client(params)`，伺服器物件就在處理程序內連線，其他任何東西則直接當成傳輸進入。最後這條規則就是為什麼 `stdio_client(...)`、`streamable_http_client(...)` 和 `sse_client(...)` 都能放進同一個位置，也是為什麼你可以自己寫一個。

## 重點回顧 {#recap}

* `Client("http://.../mcp")`（URL）透過 Streamable HTTP 連線，也就是正式環境用的傳輸方式。
* `Client(url, auth=...)` 會加上驗證。標頭、proxy 和逾時都放在你傳給 `streamable_http_client(url, http_client=...)` 的 `httpx2.AsyncClient` 上。沒有 `headers=` 這個關鍵字引數。
* 用 `streamable_http_client(url, max_sse_event_size=...)` 調整每個 SSE 事件的位元組上限。
* 每位使用者各有自己的 `Client`，彼此可以共用一個連線池。用 `httpx2` 的請求掛鉤設定個別請求的標頭。
* 重新導向只在 URL 自己的來源內跟隨（結尾斜線的 `307`/`308`），外加同一台主機上的 `http`→`https`。其他的一律失敗並出現 `Redirect to … not followed`；把最終的 URL 寫進設定即可。
* stdio 是 `Client(StdioServerParameters(...))`。只有要把子處理程序的 stderr 導到別處時，才需要自己用 `stdio_client(...)` 包起來。
* 子處理程序拿到的是允許清單上的環境，不是你的環境；`env=` 會往上加。
* `Client(mcp)`（伺服器物件）在記憶體內連線。用在測試裡，或是把伺服器嵌入建立它的那個應用程式。
* 傳輸就是任何可以 `async with x as (read, write)` 的東西。只要不是伺服器物件、URL 或 `StdioServerParameters`，`Client` 就會直接交給那個協定處理。
* 建立 `Client` 是選定傳輸方式。`async with` 才是開啟它。

傳輸開啟之後，兩邊得對協定版本達成一致。平常根本不需要去想這件事；真的需要的時候，請看 **[協定版本](../protocol-versions.md)**。
