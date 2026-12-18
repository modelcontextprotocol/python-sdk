---
translation:
  sections: [2722d5d7fb74790d, d54f1177c87ab916, 91e9c95830abf522, 42d9894749a7519f, 441ff7210ee07748, 000a1780e3e47260, 9fa6b74cc452c232, be92559917b06ef6]
  tool: 1
---
# 技能 {#skills}

**技能**（skill）是一個存放指示的目錄，用來教代理程式（agent）完成某一項工作。代理程式一開始會先看到技能的名稱和描述，其餘內容等到需要時才讀取。

有了 [Skills 擴充功能](https://modelcontextprotocol.io/extensions/skills/overview)，伺服器就能把技能和技能所說明的工具一起提供。

!!! warning
    Skills API 目前是**暫定**的，可能在 2.x 的次要版本中變動。這個擴充功能還在 [Beta](https://modelcontextprotocol.io/extensions/overview#extension-lifecycle) 階段，因此規格仍可能出現破壞性變更。

安裝 `skills` extra，它會加入一個 YAML 剖析器：

```bash
uv add "mcp[cli,skills]"
```

如果是由 **[MCP 主機（host）啟動伺服器](../get-started/real-host.md)**，伺服器會在專案環境之外執行，所以要在 `uv run` 或 `mcp install` 指令加上 `--with pyyaml`。

## 提供技能 {#serving-a-skill}

你的書店伺服器有查詢訂單和申請退款的工具。代理程式還需要知道退貨政策和處理步驟，但這些內容太長，不適合放進工具描述。把它們寫成技能，放在專屬的目錄裡：

```text
server.py
skills/
└── refunds/
    ├── SKILL.md
    └── references/
        └── policy.md
```

`SKILL.md` 採用 [Agent Skills](https://agentskills.io/) 格式。其中的 YAML **frontmatter** 包含 `name`（必須與目錄名稱相同）和 `description`：

```markdown title="skills/refunds/SKILL.md"
--8<-- "docs_src/skills/skills/refunds/SKILL.md"
```

把退貨政策寫在 `references/policy.md`，再將 `skills/` 目錄傳給 `Skills`：

```python title="server.py" hl_lines="6"
--8<-- "docs_src/skills/tutorial001.py"
```

* 不論在哪一層，只要目錄裡有 `SKILL.md`，就是一個技能。要從多個路徑載入技能，寫成 `Skills(first, second)` 即可。
* 技能裡的每個檔案都會成為資源，例如 `skill://refunds/references/policy.md`。`.env` 這類隱藏檔不會納入，符號連結在預設情況下則會引發 `ValueError`。
* 檔案只在啟動時讀取一次。修改後要重新啟動伺服器才會生效。

無效的技能會讓伺服器無法啟動，錯誤訊息會指出該修正的地方：

```text
ValueError: refunds/SKILL.md: name must be 'refunds', to match its directory
```

## 用 Python 撰寫技能 {#writing-a-skill-in-python}

想從程式碼或資料產生技能，就建立一個 `SkillDefinition` 並傳給 `Skills`。SDK 會以 `instructions` 為內文寫好 `SKILL.md`。

這個技能告訴代理程式如何撰寫庫存匯入檔。從 `Book` 類別產生這個檔案的 JSON Schema，兩者就能保持同步：

```python title="server.py" hl_lines="17-26 28"
--8<-- "docs_src/skills/tutorial002.py"
```

* `files` 把每個輔助檔案的路徑對應到該檔案的文字或位元組。
* 要設定其他 frontmatter 欄位，把 `frontmatter={"license": "MIT"}` 傳給 `SkillDefinition`。
* 要同時提供一個目錄和一份定義清單，寫成 `Skills(directory, *definitions)` 即可。
* 如果已經有 `SKILL.md` 的文字內容，就改傳字典：`Skills({"refunds/SKILL.md": text})`。

## 在代理程式中使用技能 {#using-skills-in-your-agent}

如果你開發的是代理程式，就需要告訴模型有哪些技能，並給它一個讀取技能的工具。

### 在系統提示詞中列出技能 {#listing-skills-in-the-system-prompt}

註冊 `SkillsClientExtension` 擴充功能，並把每個技能的描述放進系統提示詞：

```python title="client.py" hl_lines="10 15-16"
--8<-- "docs_src/skills/tutorial001_client.py"
```

用 `uv run mcp run server.py --transport streamable-http` 啟動 **[提供技能](#serving-a-skill)** 一節的伺服器，再執行 `client.py`：

```text
The Bookshop MCP server has these skills. To use one, call read_skill with its URI.
- refunds (skill://refunds/SKILL.md): Handle a refund. Use when a customer wants to return a book.
```

`client.extension(SkillsClientExtension)` 有 3 個方法可以用來尋找技能和其中的檔案：

* `list_skills()` 會取得所有分頁，並略過無效的技能。每個 `Skill` 都是一筆**條目**：包含技能的 frontmatter，以及每個檔案的大小和 SHA-256 摘要。過程中不會下載任何檔案。
* `get_skill(uri)` 依 `SKILL.md` 的 URI 取得單筆條目，即使伺服器沒有列出也能取得。
* `read_directory(uri)` 會列出目錄（例如 `skill://refunds/references`）的內容，前提是伺服器有支援。

如果回應格式有誤，或伺服器不支援 Skills，這 3 個方法都會引發 `ValueError`。要檢查是否支援 Skills，可以用 `SkillsClientExtension.identifier in (client.server_capabilities.extensions or {})`。

### 讓模型讀取技能 {#letting-the-model-read-a-skill}

用擴充功能的 `read_file` 方法撰寫 `read_skill` 工具：

```python title="skill_reader.py" hl_lines="19"
--8<-- "docs_src/skills/tutorial002_client.py"
```

在 `client.py` 的 `async with` 區塊內建立 `SkillReader(client)`，並把它的 `read_skill` 方法當成工具交給模型。顧客要求退款時，模型會先呼叫 `read_skill` 取得指示，再呼叫一次取得 `references/policy.md`。

`read_file` 回傳每個檔案之前都會先**驗證**：確認條目列有這個檔案，再拿檔案的大小和摘要與條目比對。如果是 `SKILL.md`，還會比對 frontmatter。只要有一項檢查沒通過，就會收到 `SkillVerificationError`。

伺服器上的技能可能變動，所以每次模型讀取 `SKILL.md` 時，`read_skill` 都會取得目前的條目，並依這筆條目檢查其他檔案。如果技能要經過使用者核准，`skill.resources` 有變動時就再詢問一次。

* `file.content` 是原始位元組，適用於圖片這類檔案。
* `resources` 為 `"dynamic"` 的技能沒有摘要，所以除非傳入 `allow_dynamic=True`，否則 `read_file` 會引發 `SkillVerificationError`。
* 要檢查手邊已有的位元組（例如快取的副本），呼叫 `mcp.extensions.skills.client` 的 `verify_file(skill, path, content)` 即可。
* 檔案超過約 1 MB 時，可能需要調高 **[傳輸方式](../client/transports.md)** 的 `max_sse_event_size`。

!!! warning "技能是不受信任的輸入"
    摘要相符只表示檔案正是伺服器所描述的那一個，不代表檔案安全。要告訴模型技能來自哪個伺服器；執行技能的指令碼或採用它的 `allowed-tools` 之前，先詢問使用者。開發主機之前，請先閱讀這個擴充功能的[安全性考量](https://modelcontextprotocol.io/extensions/skills/overview#security-considerations)。

## 在低階 Server 上使用 {#on-the-low-level-server}

用 `apply_extensions` 把同一個擴充功能註冊到 **[低階 Server](low-level-server.md)** 上：

```python title="server.py" hl_lines="7"
--8<-- "docs_src/skills/tutorial003.py"
```

如果伺服器有自己的資源處理函式，技能檔案以外的資源仍由這些處理函式提供。

## 為不同使用者提供不同技能 {#different-skills-for-different-users}

顧客和員工使用同一個伺服器，但套用折扣的技能應該只有員工看得到。

`Skills(directory)` 是 `Skills(SkillCatalog(directory))` 的簡寫。**型錄**（catalog）會把一組技能連同檔案存在記憶體內。

要為每個請求選擇型錄，就傳入一個非同步函式作為 `get_catalog`。替這個伺服器加上 **[授權](../run/authorization.md)** 之後，具有 `staff` 範圍的呼叫端就會得到額外的技能：

```python title="server.py" hl_lines="12-14 17"
--8<-- "docs_src/skills/tutorial004.py"
```

呼叫端只能列出和讀取你回傳的型錄裡的技能。如果不想給某個呼叫端任何技能，回傳空的 `SkillCatalog()` 即可。

也可以用 `get_catalog` 更新技能，不必重新啟動：檔案變動時建立新的型錄，再回傳這份新型錄。

## 自己撰寫處理函式 {#writing-your-own-handlers}

如果記憶體放不下所有技能，或內容是每次讀取時才產生，就用 `Skills(list_skills=..., get_skill=...)` 傳入處理函式。每個處理函式都是非同步函式，接收 `(ctx, params)`，並回傳 `mcp.extensions.skills.types` 中的 `ListSkillsResult` 或 `GetSkillResult`。

* 自行把檔案註冊為資源。資源處理函式裡也要檢查存取權限，因為不把技能列在清單中，並不能阻止任何人讀取。
* 用 `Skill(uri=..., frontmatter=..., resources=...)` 建立每筆條目。`resources` 要列出所有檔案；如果內容沒有固定的摘要，則設為 `"dynamic"`。
* 只要是呼叫端能使用的技能，`get_skill` 都必須回傳條目，即使 `list_skills` 沒有列出也一樣。
* 一併傳入 `read_directory=`，用戶端就能列出目錄內容。如果這個處理函式會從磁碟讀取，請用 `mcp.shared.path_security.safe_join` 組出路徑。
* 在結果上設定 `ttl_ms`，用戶端就能快取這份結果。只有在每位使用者的結果都相同時，才使用 `cache_scope="public"`。

## 重點回顧 {#recap}

* `Skills(directory)` 提供整個目錄的技能，可用於 `MCPServer` 或低階 `Server`。
* `Skills(SkillDefinition(...))` 提供用 Python 撰寫的技能。
* `Skills(get_catalog=...)` 為每個請求選擇技能。
* `Skills(list_skills=..., get_skill=...)` 讓你自行回應每個請求。
* `client.extension(SkillsClientExtension)` 可列出伺服器的技能，它的 `read_file` 會下載並驗證檔案。
