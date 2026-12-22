---
translation:
  sections: [5594ce924bb2abd5, 3dbd3d5cbc2b9182, c22912d66c8373fc, a626adceabbeccf1, f50fa93a7896c526, b367f901200b7ce0, fc67a09466450745, ca2b3293fcca6284, 920e6f429a645f41]
  tool: 1
---
# 從 OAuthClientProvider 遷移 {#migrating-from-oauthclientprovider}

`OAuthClientProvider` 和 `mcp.client.auth` 中的其他提供者都已棄用，由 **[`mcp.client.oauth`](oauth.md)** 取代。這些提供者仍然可以運作，所以應用程式可以一次只遷移一部分。

| 如果原本使用 | 改用 |
| --- | --- |
| 指令碼、CLI 或桌面應用程式中的 `OAuthClientProvider` | [`BrowserAuth`](#a-cli) |
| 網頁應用程式中的 `OAuthClientProvider` | [`OAuthApp`](#a-web-application) |
| `ClientCredentialsOAuthProvider` | [`ClientCredentialsAuth`](#a-background-job) |
| `PrivateKeyJWTOAuthProvider` | [`ClientCredentialsAuth` 搭配 `assertion_provider`](#with-a-private-key) |
| `IdentityAssertionOAuthProvider` | [`OAuthApp` 搭配 `jwt_bearer`](#identity-assertion) |

換掉 `OAuthClientProvider` 之後，除非你 [複製使用者的權杖](#keeping-users-signed-in)，否則每位使用者都要再登入一次。不論哪一種做法，最後都要刪除 `TokenStorage` 存下的權杖。

## CLI {#a-cli}

這個 CLI 會搜尋一間書店，並儲存使用者的權杖，留到下次執行時使用：

```python title="cli.py (before)"
--8<-- "docs_src/oauth_migration/tutorial001.py"
```

把提供者和它的兩個處理函式換成 **`BrowserAuth`**，儲存類別則換成 **`FileOAuthStore`**：

```python title="cli.py (after)" hl_lines="10-12"
--8<-- "docs_src/oauth_migration/tutorial002.py"
```

* `BrowserAuth` 會開啟瀏覽器，並監聽重新導向。如果之前自己寫了本機回呼伺服器，把它刪掉。
* `FileOAuthStore` 會加密權杖。[加密金鑰](oauth.md#the-encryption-key) 一節示範如何建立金鑰，並存放在使用者的鑰匙圈中。
* 如果 CLI 是透過 SSH 執行，可以 [繼續請使用者貼上 URL](oauth-customising.md#your-own-sign-in-interface)。

## 網頁應用程式 {#a-web-application}

這個聊天助理會替多位使用者搜尋書店。把 `Chat` 換成應用程式自己的工作階段（session）類別。

使用 `OAuthClientProvider` 時，搜尋會停下來等使用者登入，所以回呼必須送到同一個處理程序：

```python title="assistant.py (before)"
--8<-- "docs_src/oauth_migration/tutorial003.py"
```

改用 **`OAuthApp`** 後，搜尋不會等待，而是引發 `AuthorizationRequiredError`。這時由你送出連結，收到回呼後再執行一次搜尋：

```python title="assistant.py (after)" hl_lines="9-13 24 28-33 41-45 49-50"
--8<-- "docs_src/oauth_migration/tutorial004.py"
```

* 原本每位使用者各有一組提供者和 `TokenStorage`，現在由一個 `OAuthApp` 和一個儲存區取代。想把權杖存在自己的資料庫，就 [撰寫一個 `OAuthStore`](oauth-many-users.md#writing-a-store)。
* 只要共用同一個儲存區，任何處理程序都能處理回呼。傳給 `start_authorization()` 的 `data` 可以從 `result.data` 取回。
* 如果使用者重新載入回呼頁面，`result.repeated` 會是 true。記得檢查這個值，工具才不會執行兩次。
* 重新導向 URI 的路徑現在必須包含 [`{issuer_hash}`](oauth.md#redirect-uris)。SDK 會替每個授權伺服器填入不同的值，所以要在回呼路由中把它設為路徑參數。
* 把授權 URL 顯示成連結，不要直接重新導向過去，因為這個 URL 是由 MCP 伺服器決定的。

包含路由在內的完整應用程式請見 **[多使用者的 OAuth](oauth-many-users.md)**。

## 背景工作 {#a-background-job}

這個每晚執行的工作會回報哪些書缺貨，它有自己的用戶端 ID 和密鑰：

```python title="job.py (before)"
--8<-- "docs_src/oauth_migration/tutorial005.py"
```

把提供者換成 **`ClientCredentialsAuth`**，它會把權杖存在記憶體內：

```python title="job.py (after)" hl_lines="10-17"
--8<-- "docs_src/oauth_migration/tutorial006.py"
```

* `issuer` 是核發用戶端 ID 給你的那個授權伺服器的 URL。`scopes` 列出這個工作需要的權限；舊的提供者則是從 MCP 伺服器取得這份清單。
* 如果原本有傳入 `token_endpoint_auth_method`，把它移除。SDK 會自行選擇方法。
* SDK 請求的是供 `SERVER_URL` 使用的權杖。如果 MCP 伺服器預期的是供其他 URL 使用的權杖，就會出現 `OAuthError`。請見 [何時該傳入 `resource`](oauth.md#machine-to-machine)。

### 使用私密金鑰 {#with-a-private-key}

`ClientCredentialsAuth` 也取代了 `PrivateKeyJWTOAuthProvider`。不傳密鑰，改傳入現有的 `assertion_provider`：

```python title="auth.py" hl_lines="11"
--8<-- "docs_src/oauth_migration/tutorial007.py"
```

`SignedJWTParameters` 和 `static_assertion_provider` 並未棄用。

## 身分斷言 {#identity-assertion}

如果使用 **[身分斷言](identity-assertion.md)**，把 `IdentityAssertionOAuthProvider` 換成採用 **`jwt_bearer`** 授權類型的 `OAuthApp`：

```python title="auth.py" hl_lines="13-14 25-27"
--8<-- "docs_src/oauth_migration/tutorial008.py"
```

* `get_assertion` 取代原本的 `assertion_provider`。受眾從 `context.issuer` 讀取，資源則從 `context.resource` 讀取。
* `OAuthApp` 建立一次就好。針對每位使用者，把 `oauth.auth(SERVER_URL, user_id=...)` 當作 `auth` 傳給 `Client`。
* 需要的權限範圍要全部列出，因為 SDK 不會加上 MCP 伺服器要求的權限範圍。

## 其他選項 {#other-options}

有些選項現在移到了 [`ServerSettings`](oauth-customising.md#settings-for-one-server)。用 `server_settings={SERVER_URL: ServerSettings(...)}` 把這些選項傳給 `BrowserAuth` 或 `OAuthApp`。

| 如果原本使用 | 改用 |
| --- | --- |
| 手動註冊並從 `get_client_info()` 回傳的用戶端 ID | [`ServerSettings(client=...)`](oauth.md#a-pre-registered-client) |
| `client_metadata_url` | [同一個引數](oauth.md#a-client-id-metadata-document)，只有在授權伺服器支援 `iss` 時才會用到 |
| `redirect_uris` | `redirect_uri`，路徑中要包含 [`{issuer_hash}`](oauth.md#redirect-uris) |
| `scope="read write"` | `ServerSettings(scopes=["read", "write"])` |
| 其他 `OAuthClientMetadata` 欄位，例如 `logo_uri` | `registration_params={"logo_uri": ...}` |
| `select_scopes` | [`OAuthSteps.select_scopes`](oauth-customising.md#changing-a-step) |
| `generate_state` | `start_authorization(data=...)` |
| `validate_resource_url` | `ServerSettings(resource=...)` |
| `OAuthClientProvider` 的子類別 | [`OAuthSteps` 的子類別](oauth-customising.md#changing-a-step) |

## 部署之前 {#before-you-deploy}

* **註冊新的重新導向 URI。** 如果當初是 [手動註冊用戶端](oauth.md#a-pre-registered-client)，或有發布 [用戶端 ID 中繼資料文件](oauth.md#a-client-id-metadata-document)，就到那裡加上新的 URI。如果無法變更 URI，請見 [固定的重新導向 URI](oauth.md#a-fixed-redirect-uri)。
* **傳入代理伺服器和 TLS 設定。** OAuth 請求現在使用獨立的 HTTP 用戶端，要透過 `http_client_factory=lambda: httpx2.AsyncClient(...)` 設定。
* **攔截 [`OAuthError`](oauth.md#handling-errors)。** 這個例外取代了 `OAuthFlowError`，以及 OAuth 請求原本會引發的 `httpx2` 例外。
* **發生 [`SessionNotFoundError`](oauth.md#handling-errors) 後重新連線。** 使用動態用戶端註冊時，現在重新登入可能會改變用戶端 ID，例如為了新增權限範圍。這可能會讓進行中的 2025 世代工作階段結束。
* **檢查有沒有 `http://` URL。** 除非是 `localhost` 這類回送位址，否則這些 URL 都需要在 `ServerSettings` 或 `ClientCredentialsAuth` 中設定 `allow_insecure_http=True`。如果授權伺服器使用 `http://`，還要設定 `issuer`。
* **試著登入每個 MCP 伺服器。** SDK 會拒絕 [未宣告支援 PKCE](oauth-customising.md#servers-that-dont-advertise-pkce) 的授權伺服器。

## 讓使用者保持登入 {#keeping-users-signed-in}

如果信任 MCP 伺服器，也知道已儲存的權杖是哪個授權伺服器核發的，就可以用 **`set_tokens`** 把權杖複製到新的儲存區。如果不是這樣（例如使用者會自行新增 MCP 伺服器），就讓使用者重新登入。

```python title="migrate.py" hl_lines="4 29"
--8<-- "docs_src/oauth_migration/tutorial009.py"
```

* 針對每一組使用者和 MCP 伺服器，各呼叫一次 `copy_tokens`。要取得 `auth`，就呼叫 `BrowserAuth` 的 `.for_server(url)`，或 `OAuthApp` 的 `.auth(url, user_id=...)`。
* `ISSUER` 是核發這些權杖的授權伺服器。這個值要自己設定，不要從 `discovery` 讀取；這樣一來，如果 MCP 伺服器已改用別的授權伺服器，`set_tokens` 就會引發 `OAuthError`。權杖和用戶端如果儲存時對應的是其他核發者，範例會直接略過。
* 這個範例適用於動態註冊的用戶端。如果用戶端是設定在 `ServerSettings` 中，就省略 `client`。
* `overwrite=False` 會保留新儲存區中已有的權杖。

更新權杖可能只能用一次，所以複製權杖之前要先停用舊的提供者，複製完再刪除舊的那一份。

## 重點回顧 {#recap}

* 單一使用者用 `BrowserAuth`，多位使用者用 `OAuthApp`，背景工作或服務則用 `ClientCredentialsAuth`。
* 網頁應用程式不再等待回呼，而是攔截 `AuthorizationRequiredError`。
* 重新導向 URI 會改變，所以註冊過的地方都要更新。
* 除非用 `set_tokens` 複製權杖，否則使用者要再登入一次。
