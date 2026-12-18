---
translation:
  sections: [0eaf37e097c20322, a6f7c72e30945644, ff99fab46ad6ec90, 6fd69059c55b635a, d48f63011585c294, a49f73607ba7d060]
  tool: 1
---
# 多使用者的 OAuth {#oauth-for-many-users}

網頁應用程式會代表許多人連線到 MCP 伺服器，而每個人都有自己的權杖。

**`OAuthApp`** 負責取得、儲存和更新這些權杖。只要建立一個，就能用於所有使用者和所有 MCP 伺服器。

如果是只有一位使用者的指令碼或 CLI，請改看 **[OAuth](oauth.md)**。

## 網頁應用程式 {#a-web-application}

應用程式需要兩個路由。在這個範例中，`tools` 會呼叫 MCP 伺服器；如果使用者必須先授權，則回傳一個連結。授權之後，使用者的瀏覽器會回到 `callback`。

範例使用 Starlette，不過 `OAuthApp` 不相依於任何網頁框架。把 `signed_in` 換成應用程式自己的工作階段（session）機制即可。

```python title="app.py" hl_lines="15-19 31 35-37 44"
--8<-- "docs_src/oauth_many_users/tutorial001.py"
```

1. `oauth.auth()` 會回傳 **`UserAuth`**，負責把一位使用者的存取權杖送到一個 MCP 伺服器。每位使用者都要有自己的 `Client`。
2. 如果使用者沒有可用的權杖，或需要更多權限範圍，請求會引發 `AuthorizationRequiredError`。
3. `error.start_authorization()` 會回傳一個物件，其中的 `url` 就是使用者核准應用程式的地方。這個 URL 只能用一次，30 分鐘後過期。把它顯示成連結，或交給前端開啟。**不要在回應中重新導向到這個 URL**。URL 是由 MCP 伺服器決定的，這麼做會讓你的路由變成[開放式重新導向](https://datatracker.ietf.org/doc/html/rfc9700#section-4.11.1)。
4. 授權伺服器會把瀏覽器導向你的 `redirect_uri`，其中的 [`{issuer_hash}`](oauth.md#redirect-uris) 已經填好。`finish_authorization()` 會在那裡取得權杖並儲存起來。

`data` 是選用的字典，用來放你自己的 JSON 值，之後可以從 `result.data` 取回。範例用它來記住要返回哪個頁面。

使用者登入期間，不需要有任何請求或任務持續執行。待完成的授權存放在**儲存區**裡，所以任何共用這個儲存區的處理程序都能處理回呼。每個處理程序都要使用同一把[加密金鑰](oauth.md#the-encryption-key)。

!!! warning
    `user_id` 和 `session_id` 要從你自己的工作階段取得，絕對不要從 URL 取得。SDK 會用這兩個值，確認完成授權的瀏覽器就是當初發起授權的那一個。

`OAuthApp` 接受的 `client_metadata_url` 和 `server_settings` 與 `BrowserAuth` 相同。請見[取得用戶端 ID](oauth.md#getting-a-client-id)；其他例外請見[處理錯誤](oauth.md#handling-errors)。

## 連線與中斷連線 {#connecting-and-disconnecting}

設定頁面通常會替每個 MCP 伺服器放一個按鈕。`oauth.auth()` 回傳的 `UserAuth` 提供了顯示狀態、連線和中斷連線的方法：

```python title="settings.py" hl_lines="7 12 17"
--8<-- "docs_src/oauth_many_users/tutorial002.py"
```

* `status()` 只會讀取儲存區，所以要等到更新失敗，才知道權杖已遭撤銷。`"expired"` 表示權杖無法更新，使用者必須重新授權。
* `start_authorization()` 會直接啟動流程，不必等請求失敗。把它的 URL 回傳給頁面，不要重新導向。瀏覽器會回到同一個回呼路由。
* `delete_tokens()` 會刪除權杖，並要求授權伺服器撤銷這些權杖。

請求需要更多權限範圍時，MCP 伺服器會把這些範圍列在**挑戰**（challenge）中，而 SDK 不會儲存挑戰。如果之後想透過「重新連線」按鈕請求這些權限範圍，就把 `AuthorizationRequiredError` 的 `challenge`（一個 Pydantic 模型）存在你的伺服器上，再呼叫 `auth.start_authorization(challenge, session_id=...)`。

如果使用者在同一個 MCP 伺服器上有多個帳號，就替每個帳號加上標籤：`oauth.auth(url, user_id=user_id, account="work")`。每個帳號都有自己的權杖。

## 撰寫儲存區 {#writing-a-store}

`FileOAuthStore` 適用於同一台機器上的處理程序。如果有多台機器，就把權杖存放在資料庫裡。

**`OAuthStore`** 是存放字串的鍵值儲存區。寫一個具備下列兩個非同步方法的類別，再透過 `store=` 傳入實例：

* `get(key)` 回傳最新的值；如果值不存在或已過期，則回傳 `None`。不要從快取或複本讀取。
* `compare_and_set(key, expected, value, ttl)` 只在 `get` 會回傳 `expected` 時才寫入 `value`，並回傳是否已寫入。`value` 為 `None` 時會刪除該鍵。`ttl` 是距離過期的秒數；如果永不過期，則為 `None`。

這個範例以 `str(key)` 為鍵，把值存放在 SQL 資料表中。`fetch_value` 要由你提供，這個函式會用你的資料庫函式庫執行一個陳述式並提交，再回傳結果中的單一值或 `None`：

```python title="store.py" hl_lines="27 30"
--8<-- "docs_src/oauth_many_users/tutorial003.py"
```

比較和寫入必須是一個**原子操作**，這樣同一時間才只會有一個處理程序更新某位使用者的權杖。範例只有在資料列自讀取後沒有變動時才會寫入。

這些值含有權杖，而 SDK 傳給儲存區時並未加密，所以範例會自行加密。用 `Fernet.generate_key()` 建立一次加密金鑰，並讓每個處理程序都使用同一把。同一個值加密兩次會得到不同的結果，所以要拿 `expected` 和解密後的值比較。

每隔一段時間要刪除過期的資料列。

## 不信任的伺服器 {#servers-you-dont-trust}

如果使用者可以加入自己的 MCP 伺服器，應用程式會向哪些 URL 發出請求，就由這些伺服器決定。這些請求要透過會封鎖私有位址的**出口代理伺服器**送出：

```python title="app.py" hl_lines="16 22"
--8<-- "docs_src/oauth_many_users/tutorial004.py"
```

兩個 HTTP 用戶端都要設定代理伺服器：`OAuthApp` 用其中一個送出 OAuth 請求，傳輸則用另一個送出 MCP 請求。

代理伺服器不會限制伺服器可以索取哪些權杖。這部分請見 [MCP 伺服器決定哪些事](oauth.md#what-the-mcp-server-chooses)。

## 重點回顧 {#recap}

* 建立一個 `OAuthApp`，再針對每位使用者和每個 MCP 伺服器呼叫 `oauth.auth(url, user_id=...)`。
* 攔截 `AuthorizationRequiredError`，並把 `start_authorization()` 提供的 URL 以連結顯示給使用者。
* 在重新導向 URI 呼叫 `finish_authorization()`，並傳入從你自己的登入機制取得的使用者和工作階段。
* `status()` 會告訴你使用者是否已連線，`delete_tokens()` 則會中斷使用者的連線。
* 儲存區需要兩個方法：`get`，以及具原子性的 `compare_and_set`。
* 如果使用者會加入自己的伺服器，就使用出口代理伺服器。

因伺服器或客戶而異的設定，請見 **[自訂 OAuth](oauth-customising.md)**。
