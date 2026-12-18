---
translation:
  sections: [9b3d13d43c5f9d2e, 48cac35269e1efdf, 45d6d76a0e8431c1, 8aeed5c49bd91c90, fa102601892d12ba, 115c93b2aec8c2ef, e8bb927474522468, 142a320bcea5ae57]
  tool: 1
---
# 自訂 OAuth {#customising-oauth}

[`BrowserAuth`](oauth.md) 和 [`OAuthApp`](oauth-many-users.md) 會從 MCP 伺服器探索所需的資訊，所以大多數伺服器都不需要設定。

有不同的需求時，可以變更單一伺服器的設定、使用者登入的方式，或流程中的任何一個步驟。

## 單一伺服器的設定 {#settings-for-one-server}

傳入 **`server_settings`**，這是一份對應表，將 MCP 伺服器的確切 URL 對應到該伺服器的 `ServerSettings`：

```python title="client.py" hl_lines="8-9"
--8<-- "docs_src/oauth_customising/tutorial001.py"
```

* `scopes` 會取代 MCP 伺服器建議的範圍。如果授權伺服器需要 `offline_access` 範圍才會核發更新權杖（用來讓使用者保持登入），就把這個範圍加進去。如果 MCP 伺服器表示某個請求需要更多範圍，SDK 也會一併請求。
* `authorization_params` 會在授權 URL 加上參數，設為 `None` 則會移除該參數。例如，SDK 請求 `offline_access` 時會送出 `prompt=consent`。如果只有管理員才能給予同意，就用 `{"prompt": None}` 把它移除。
* 不在對應表中的伺服器會使用預設值。

[`ServerSettings`](../api/mcp/client/oauth/index.md#mcp.client.oauth.ServerSettings) 還有更多欄位，包括[預先註冊的用戶端](oauth.md#a-pre-registered-client)。

如果設定存放在資料庫裡，就改傳非同步函式來代替對應表。這個函式會收到帶有 `server_url` 和 `user_id` 的 `AuthContext`，並回傳 `ServerSettings`，或回傳 `None` 表示使用預設值。SDK 每次請求都會呼叫它，所以執行速度要快。

SDK 會信任你回傳的設定。如果設定是由客戶自行輸入，請查閱 `ServerSettings` 的參考文件，確認哪些欄位可以安全地交給他們填寫。

## 未宣告支援 PKCE 的伺服器 {#servers-that-dont-advertise-pkce}

**PKCE** 確保只有發起登入的應用程式才能完成該次登入。MCP 規格要求用戶端必須拒絕中繼資料未列出 PKCE 的授權伺服器，所以 SDK 會引發 `OAuthError`，指出該伺服器「does not advertise PKCE with S256」。

有些授權伺服器支援 PKCE，卻沒有列出來。遇到這類伺服器，就設定 **`assume_pkce_support`**：

```python title="client.py" hl_lines="5"
--8<-- "docs_src/oauth_customising/tutorial006.py"
```

如果 Microsoft Entra ID 的簽發者 URL 以 `/v2.0` 結尾，就需要這項設定。

!!! warning
    只有在授權伺服器的說明文件寫明支援 `S256` 的 PKCE 時，才設定這個選項。SDK 一律會送出 PKCE 參數，但無法得知伺服器是否忽略了這些參數。

## 使用自己的登入介面 {#your-own-sign-in-interface}

透過 SSH 執行的 CLI 沒有瀏覽器可以開。要使用自己的登入介面，就傳一個 **`authorization_handler`** 給 `OAuthApp`：

```python title="client.py" hl_lines="9-13 21"
--8<-- "docs_src/oauth_customising/tutorial002.py"
```

請求需要使用者授權時，SDK 會呼叫你的處理函式，而不是引發 `AuthorizationRequiredError`。處理函式回傳後，SDK 會重新送出請求。

* `auth` 就是你傳給 `Client` 的物件。
* `challenge` 是 MCP 伺服器的 `WWW-Authenticate` 標頭解析後的結果，說明這個請求需要什麼，也可能是 `None`。把它傳給 `start_authorization()`。
* `finish_authorization()` 接收瀏覽器重新導向後的 URL。沒有任何程式在監聽連接埠 3030，所以頁面會載入失敗，使用者再從網址列複製 URL。
* 只有一位使用者時，`user_id` 可以是任何固定的名稱。要與 `BrowserAuth` 共用權杖，就使用 `"local"` 和同一個儲存區。

在桌面應用程式中，處理函式可以先顯示對話方塊，再 await SDK 的 `authorize_in_browser(auth, challenge)`。這個函式和 `BrowserAuth` 一樣，會在使用者自己的瀏覽器中執行整個流程。有些授權伺服器會封鎖來自應用程式內嵌瀏覽器的登入。

## 用 JWT 換取權杖 {#exchanging-a-jwt-for-a-token}

如果平台本來就會提供已簽署的 JWT 給你的工作負載，可以透過 **JWT bearer 授權類型**（[RFC 7523](https://datatracker.ietf.org/doc/html/rfc7523)）把它換成存取權杖。不需要任何人登入：

```python title="client.py" hl_lines="11-13 17"
--8<-- "docs_src/oauth_customising/tutorial003.py"
```

`grant=jwt_bearer(read_jwt)` 會取代登入。每當 SDK 需要新的存取權杖，就會呼叫 `read_jwt`，並把 JWT 送到 `issuer`。這裡沒有使用者，所以 `user_id` 可以是任何固定的名稱。

**[身分斷言](identity-assertion.md)** 也使用同一種授權類型。使用時，把 `client` 設為你的 `RegisteredClient`，並讓函式回傳身分提供者針對 `context.user_id`、`context.issuer` 和 `context.resource` 核發的 JWT（即 ID-JAG）。

## 變更某個步驟 {#changing-a-step}

流程中的每個步驟，在 **`OAuthSteps`** 都有一個對應的方法。覆寫想變更的方法，再把實例傳給 `steps`：

```python title="client.py" hl_lines="5-8 12"
--8<-- "docs_src/oauth_customising/tutorial004.py"
```

`super().select_scopes()` 會回傳 SDK 原本要請求的範圍，`discovery` 則是 `discover` 步驟的結果。這個覆寫的方法一律請求 `books:read`，另外允許 2 個範圍，其餘的（例如 `billing:admin`）全部排除。如果回傳空串列，授權伺服器會使用自己的預設範圍。

| 方法 | 作用 |
| --- | --- |
| `discover` | 找出授權伺服器及其端點。 |
| `select_scopes` | 選擇要請求的範圍。 |
| `get_client` | 選擇或註冊用戶端。 |
| `start_authorization` | 建立授權 URL。 |
| `finish_authorization` | 驗證回呼，並用其中的授權碼換取權杖。 |
| `refresh` | 用更新權杖換取新的權杖。 |
| `request_tokens` | 透過不需要登入的授權類型取得權杖。 |
| `revoke` | 撤銷權杖。 |

所有使用者和 MCP 伺服器都由同一個實例處理。從 `ctx.user_id` 和 `ctx.server_url` 可以得知這次呼叫是針對哪位使用者、哪個伺服器。

## 自行呼叫各個步驟 {#calling-the-steps-yourself}

這些步驟不會儲存任何東西。如果已經有負責儲存並更新權杖的系統，就略過 `OAuthApp`，直接呼叫這些步驟：

```python title="tokens.py" hl_lines="12-15 19 23"
--8<-- "docs_src/oauth_customising/tutorial005.py"
```

`PendingAuthorization` 和 `Tokens` 都是 Pydantic 模型，所以可以用 `model_dump_json()` 儲存，用 `model_validate_json()` 載入。其餘的就由你負責：

* 向使用者顯示前往 `pending.url` 的連結，`pending` 本身則留在你的伺服器上。只能使用一次，而且只能用於當初發起它的瀏覽器工作階段（session）。
* 更新權杖可能只能用一次，所以從載入權杖到存好新權杖為止，都要持有鎖。
* 透過 [`BearerAuth`](oauth.md#a-token-you-already-have) 把 `tokens.access_token` 交給 `Client`。

## 重點回顧 {#recap}

* `ServerSettings` 用來設定單一 MCP 伺服器。把對應表或非同步函式傳給 `server_settings`。
* `authorization_handler` 會在請求等待期間，用你自己的介面讓使用者登入。
* `grant=jwt_bearer(...)` 會用 JWT 換取存取權杖。
* 繼承 `OAuthSteps` 來變更某個步驟，或呼叫它的方法來自行管理權杖。
