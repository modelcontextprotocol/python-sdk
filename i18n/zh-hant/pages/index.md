---
translation:
  sections: [e81da19630149750, 8ecdd311dd3a1cb2, 32662ab4ec7acd30, 683a41491a442156, a07f3f5b151ab746, bf6e476b712930c0, 6de30c69c075f6ce]
  tool: 1
---
# MCP Python SDK {#mcp-python-sdk}

**建立 MCP 伺服器與用戶端的官方 Python SDK。**

!!! info "這份說明文件是 v2 的"
    從 v1 過來？請見 **[v2 的新功能](whats-new.md)**、**[遷移指南](migration.md)** 或 **[v1 說明文件](https://py.sdk.modelcontextprotocol.io/v1/)**。

## 什麼是 MCP？ {#what-is-mcp}

[Model Context Protocol](https://modelcontextprotocol.io) 讓你建立伺服器，以安全、標準化的方式把資料和功能提供給 LLM 應用程式。可以把它想成 web API，只是專為 LLM 互動而設計。有了這個 SDK，你可以：

* **建立 MCP 伺服器**，把工具、資源和提示詞提供給任何 MCP 主機（host）。
* **建立 MCP 用戶端**，連線到任何 MCP 伺服器。
* 使用每一種標準傳輸方式：stdio、Streamable HTTP 和 SSE。

## 功能特色 {#features}

* **從型別提示產生 schema。** 把[工具](servers/tools.md)、[資源](servers/resources.md)和[提示詞](servers/prompts.md)寫成 Python 函式，SDK 會產生 schema 並驗證引數。
* **適用於任何 MCP 主機。** [把伺服器連接](get-started/real-host.md)到 Claude、Cursor、VS Code 等。伺服器支援目前的協定版本，也支援[較早的版本](run/legacy-clients.md)。
* **本機或遠端皆可。** [執行伺服器](run/index.md)可以透過 stdio 或 Streamable HTTP，也可以[把它加進 FastAPI 或 Starlette 應用程式](run/asgi.md)。
* **內建 OAuth 的用戶端。** [連線到任何 MCP 伺服器](client/index.md)。[OAuth 用戶端](client/oauth.md)會替你取得、儲存並更新存取權杖。
* **可直接上線。** 要求[授權](run/authorization.md)、用 [OpenTelemetry](run/opentelemetry.md) 追蹤請求，並[執行多個 worker](run/deploy.md)。
* **擴充功能。** 用 [MCP Apps](advanced/apps.md) 加入互動式 UI、提供 [Skills](advanced/skills.md)，或[自己寫一個擴充功能](advanced/writing-extensions.md)。
* **容易測試。** [從 pytest 呼叫伺服器](get-started/testing.md)，在記憶體內進行，不需要子處理程序或連接埠。

這個 SDK 平均每天的下載量超過 1000 萬次。使用它的專案包括 [Claude Agent SDK](https://github.com/anthropics/claude-agent-sdk-python)、[FastMCP](https://github.com/PrefectHQ/fastmcp)、[Google ADK](https://github.com/google/adk-python)、[OpenAI Agents SDK](https://github.com/openai/openai-agents-python) 和 [Strands Agents](https://github.com/strands-agents/harness-sdk)。

如果覺得這個 SDK 有用，歡迎[在 GitHub 上給它一顆星](https://github.com/modelcontextprotocol/python-sdk)。

## 環境需求 {#requirements}

Python 3.11+。

## 安裝 {#installation}

=== "uv"

    ```bash
    uv add "mcp[cli]"
    ```

=== "pip"

    ```bash
    pip install "mcp[cli]"
    ```

`[cli]` extra 會提供 `mcp` 指令，開發時會用到。每個相依套件的用途請見[安裝](get-started/installation.md)。

## 範例 {#example}

### 建立 {#create-it}

建立 `server.py` 檔案：

```python title="server.py"
--8<-- "docs_src/index/tutorial001.py"
```

這就是一個完整的 MCP 伺服器。

它公開了一個**工具** `add`，以及一個範本化的**資源** `greeting://{name}`。

### 執行 {#run-it}

```console
uv run mcp dev server.py
```

這會啟動伺服器並開啟 [MCP Inspector](https://github.com/modelcontextprotocol/inspector)，一個可以動手操作伺服器的互動式介面。打開它印出的 URL 即可。

!!! note
    Inspector 是 Node.js 應用程式，所以 `mcp dev` 需要 `PATH` 上找得到 `npx`。

### 試試看 {#try-it}

在 Inspector 中前往 **Tools**，用 `a=1`、`b=2` 呼叫 `add`。

得到的結果是 `3`。✨

那張表單（`a` 一個必填整數欄位、`b` 另一個）是 Inspector 從型別提示建出來的。Claude 和其他所有 MCP 主機也都會這麼做。

接著前往 **Resources**，讀取 `greeting://World`：

```text
Hello, World!
```

### 重點回顧 {#recap}

再看一次你**沒有**寫的東西：

* 沒有 JSON Schema。`a: int, b: int` **就是** schema。
* 沒有請求解析、沒有序列化、不用寫驗證程式碼。
* 完全不用處理協定。

你寫了兩個帶型別提示和 docstring 的 Python 函式，剩下的交給 SDK。

## 接下來 {#where-to-go-next}

* **[開始使用](get-started/index.md)** 帶你從安裝一路走到一個可運作、經過測試的伺服器。
* 要打造**使用** MCP 伺服器的應用程式？從 **[用戶端](client/index.md)** 開始。
* 已經有 FastAPI 或 Starlette 應用程式？**[加入現有應用程式](run/asgi.md)** 教你把 MCP 伺服器掛載進去。
* 在找某個確切的錯誤訊息？**[疑難排解](troubleshooting.md)** 以原文字串為索引。
* 想知道 v2 改了什麼？**[v2 的新功能](whats-new.md)** 是五分鐘導覽。
* 從 v1 遷移？從 **[遷移指南](migration.md)** 開始。
* 想知道這個 SDK 和 FastMCP 的關係？請見 **[MCPServer 與 FastMCP](fastmcp.md)**。
* 在找確切的函式簽章？**[API 參考](api/mcp/index.md)** 是從原始碼產生的。
* 和 LLM 一起閱讀？這份說明文件也以 [llms.txt](https://llmstxt.org/) 格式發布：[llms.txt](https://py.sdk.modelcontextprotocol.io/llms.txt) 是各頁面的索引，[llms-full.txt](https://py.sdk.modelcontextprotocol.io/llms-full.txt) 則把每一頁放進單一檔案。
