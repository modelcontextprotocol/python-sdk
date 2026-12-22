---
translation:
  sections: [d3263b27556c70c3, 015d349b2dda83ce, 6e562895b0edf3a0, 23baab78107ff2e3, 79f5223a8739e511, 51848ceb46f5050b, 9a1b13e1f60d8a8a]
  tool: 1
---
# 使用擴充功能 {#using-extensions}

**擴充功能**可以替 MCP 加上一項選用功能。伺服器和用戶端都支援時，這項功能就能運作。

SDK 內建兩個擴充功能，其他的可以透過 Python 套件安裝：

* **[Skills](skills.md)** 讓伺服器能提供指示給代理程式，說明如何完成某項任務，例如處理退款。
* **[MCP Apps](apps.md)** 讓工具能向使用者顯示互動式 HTML 介面。

擴充功能預設為停用。要啟用的話，在建立伺服器或用戶端時透過 `extensions=[...]` 傳入即可。

本頁的範例使用 Skills，需要安裝 `skills` extra：

```bash
uv add "mcp[cli,skills]"
```

## 在伺服器上 {#using-an-extension}

建立擴充功能，再傳給 `MCPServer`：

```python title="server.py" hl_lines="3 6"
--8<-- "docs_src/skills/tutorial001.py"
```

每個擴充功能都有各自的引數。`Skills` 接受的是存放技能的目錄。在該目錄中建立一個技能：

```markdown title="skills/refunds/SKILL.md"
---
name: refunds
description: Handle a refund. Use when a customer wants to return a book.
---

Call `get_order`. If the book arrived in the last 30 days, call `request_refund`.
```

啟用擴充功能後，會有兩項改變：

* 伺服器會處理新的請求。例如，Skills 會新增一種請求，用來列出伺服器的技能。
* 伺服器會把這個擴充功能列在自己的**能力**中，用戶端就是從能力得知伺服器支援什麼。

不支援 Skills 的用戶端仍然可以連線並呼叫工具。

## 在用戶端上 {#using-a-client-extension}

用戶端使用的類別和伺服器不同。以 Skills 來說，是 `SkillsClientExtension`：

```python title="client.py" hl_lines="4 8-10"
--8<-- "docs_src/extensions/skills_client.py"
```

* `extensions=[SkillsClientExtension()]` 會啟用擴充功能。用戶端會告訴伺服器自己支援 Skills。
* `client.extension(SkillsClientExtension)` 會找出已啟用的擴充功能，並回傳負責替它送出請求的物件，在這裡是 `SkillsClient`。這個方法只能在 `async with` 區塊內使用。
* `skills.list_skills()` 會向伺服器查詢有哪些技能。

啟動伺服器：

```console
uv run mcp run server.py --transport streamable-http
```

接著在另一個終端機執行 `uv run client.py`：

```text
refunds: Handle a refund. Use when a customer wants to return a book.
```

### 確認伺服器是否支援擴充功能 {#checking-that-a-server-supports-an-extension}

每個擴充功能都有一個**識別碼**，例如 `io.modelcontextprotocol/skills`。如果連線的伺服器不由你掌控，使用擴充功能之前，先確認伺服器的能力中有沒有這個識別碼：

```python
def supports_skills(client: Client) -> bool:
    extensions = client.server_capabilities.extensions or {}
    return "io.modelcontextprotocol/skills" in extensions
```

### 沒有用戶端類別的擴充功能 {#extensions-without-a-client-class}

MCP Apps 沒有用戶端類別，因為 HTML 是由你自己的程式碼負責顯示。要讓伺服器知道用戶端支援 MCP Apps，請使用 `advertise()`。這個函式接受識別碼和該擴充功能規格所要求的設定，並回傳一個可以傳給 `Client` 的擴充功能：

```python
from mcp import Client
from mcp.client import advertise

apps = advertise("io.modelcontextprotocol/ui", {"mimeTypes": ["text/html;profile=mcp-app"]})
client = Client("http://localhost:8000/mcp", extensions=[apps])
```

## 在低階 Server 上 {#on-the-low-level-server}

**[低階 Server](low-level-server.md)** 沒有 `extensions` 引數。在伺服器啟動前呼叫一次 `apply_extensions`，把所有擴充功能一併傳入：

```python title="server.py" hl_lines="7"
--8<-- "docs_src/skills/tutorial003.py"
```

會新增工具的擴充功能（例如 MCP Apps）只能在 `MCPServer` 上運作。

## 啟用擴充功能之前 {#what-an-extension-cannot-do}

擴充功能是在你的處理程序中執行的。就算請求和結果已經由你自己的 **[中介軟體](middleware.md)** 檢查過，擴充功能仍然可以讀取和修改，所以請只啟用你信任的擴充功能。

`client.extension()` 和 `apply_extensions` 都是[暫定](extension-points.md#provisional-apis)的，也就是可能會在 2.x 的次要版本中變更。

## 撰寫自己的擴充功能 {#writing-your-own}

<span id="the-identifier"></span><span id="contributing-tools"></span><span id="serving-your-own-methods"></span>
<span id="the-client-side"></span><span id="intercepting-toolscall"></span><span id="extension-verbs"></span>
<span id="writing-a-client-extension"></span>
想替 MCP 加上自己的功能，請見 **[撰寫擴充功能](writing-extensions.md)**。

## 重點回顧 {#recap}

* 透過 `extensions=[...]` 把擴充功能傳給 `MCPServer` 或 `Client`。如果是低階 `Server`，則呼叫 `apply_extensions`。
* `client.extension(...)` 會回傳負責替擴充功能送出請求的物件。
* 從 `client.server_capabilities.extensions` 可以得知伺服器支援哪些擴充功能。
