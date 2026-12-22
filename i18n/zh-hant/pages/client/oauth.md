---
translation:
  sections: [250244bd99956dd0, 17baf110c2a74b9f, f32a14a47df5f5d1, 69317aad2e630b7d, 418dff7bf30b8c2a, 181a6bc60dfc8144, 13bd03950c0a212b, 4805db0d6c48fb0b]
  tool: 1
---
# OAuth {#oauth}

受保護的 MCP 伺服器在收到**存取權杖**之前，都會回應 `401 Unauthorized`。

把 `auth=` 傳給 `Client`，SDK 就會替你處理權杖。該傳入什麼，取決於你要開發什麼：

| 你的情況 | 使用 |
| --- | --- |
| 指令碼、CLI 或桌面應用程式，而且有人可以登入 | [`BrowserAuth`](#signing-in-with-a-browser) |
| 自己有憑證的服務 | [`ClientCredentialsAuth`](#machine-to-machine) |
| 已從別處取得權杖 | [`BearerAuth`](#a-token-you-already-have) |
| 有多位使用者的網頁應用程式 | [`OAuthApp`](oauth-many-users.md) |

這一頁談的是用戶端。要保護自己的伺服器，請見 **[授權](../run/authorization.md)**。

## 透過瀏覽器登入 {#signing-in-with-a-browser}

```python title="client.py" hl_lines="8-9"
--8<-- "docs_src/oauth/tutorial001.py"
```

`"Bookshop Agent"` 是應用程式的名稱，使用者核准時可能會看到。

MCP 伺服器回應 `401` 時，`BrowserAuth` 會：

1. 找出替該 MCP 伺服器簽發權杖的**授權伺服器**。
2. 向授權伺服器註冊應用程式。
3. 開啟使用者的瀏覽器，並在本機連接埠上等待使用者核准。
4. 取得權杖，再次送出請求。

之後，它會在需要時更新存取權杖。如果權杖無法再更新，或請求需要更多**範圍**（也就是權限，例如 `books:read`），瀏覽器會再次開啟。如果使用者在過去 5 分鐘內已經登入該 MCP 伺服器 5 次，請求則會改為引發 `OAuthError`。

!!! tip
    `Client` 只有在搭配 URL 時才接受 `auth=`。如果[自備 HTTP 用戶端](transports.md#bring-your-own-httpx2asyncclient)，就改把同一個物件傳給該用戶端：`httpx2.AsyncClient(auth=auth)`。OAuth 請求使用的是另一個 HTTP 用戶端，所以如果需要代理伺服器或私有 CA，還要把 `http_client_factory=lambda: httpx2.AsyncClient(...)` 傳給 `BrowserAuth`。

### 保持登入 {#staying-signed-in}

權杖預設存在記憶體內，所以每次執行時使用者都得登入。想把權杖留到下次執行，就傳入一個**儲存區**：

```python title="client.py" hl_lines="8-9 19"
--8<-- "docs_src/oauth/tutorial002.py"
```

* `FileOAuthStore` 會加密權杖，存進該目錄下的一個檔案，可供多個處理程序共用。
* 每個 MCP 伺服器 URL 都有各自的權杖，所以一個 `BrowserAuth` 就夠所有伺服器使用。
* `for_server()` 會回傳一個物件，用來管理單一伺服器的權杖。這個物件的 `authorize()` 會立即讓使用者登入；`delete_tokens()` 會刪除權杖，並要求授權伺服器撤銷這些權杖。

想把權杖存在別的地方，可以[自己撰寫儲存區](oauth-many-users.md#writing-a-store)。

### 加密金鑰 {#the-encryption-key}

用 `secrets.token_hex(32)` 產生一次金鑰就好，不要把它放進程式碼或儲存區的目錄。在伺服器上或容器裡，用 `os.environ[...]` 讀取。不要用 `os.environ.get()`，因為 `None` 會停用加密。

如果是 CLI 或桌面應用程式，就在第一次執行時產生金鑰，存進作業系統的鑰匙圈。這個範例使用 [`keyring`](https://pypi.org/project/keyring/) 套件，需要另外安裝：

```python title="store.py"
import secrets

import keyring

from mcp.client.oauth import FileOAuthStore

key = keyring.get_password("bookshop", "store-key")
if key is None:
    key = secrets.token_hex(32)
    keyring.set_password("bookshop", "store-key", key)

store = FileOAuthStore("~/.bookshop", encryption_key=key)
```

在沒有鑰匙圈的機器上，`keyring` 會引發錯誤，這時改用環境變數。

新增、更換或遺失金鑰後，使用者都得重新登入。請刪除舊檔案，因為儲存區無法讀取或撤銷裡面的權杖。

想以不加密的方式儲存權杖，就傳入 `encryption_key=None`。這樣一來，任何人只要拿到檔案的副本，就能使用這些權杖。

## 取得用戶端 ID {#getting-a-client-id}

授權伺服器靠**用戶端 ID** 辨識應用程式。預設情況下，SDK 會在使用者第一次登入時，透過動態用戶端註冊申請一個。這種做法不需要任何設定，但不是每個授權伺服器都允許，所以還有另外兩種方式：發布[用戶端 ID 中繼資料文件](#a-client-id-metadata-document)，或是[手動註冊](#a-pre-registered-client)。不論哪一種，都需要知道自己的重新導向 URI。

### 重新導向 URI {#redirect-uris}

使用者核准後，授權伺服器會把瀏覽器導向你的**重新導向 URI**，並附上授權碼，SDK 再用它換取權杖。SDK 必須知道授權碼是哪個授權伺服器簽發的，才能只把授權碼送給該伺服器（[RFC 9700](https://datatracker.ietf.org/doc/html/rfc9700#section-4.4.2)）。

所以 `redirect_uri` 的路徑裡需要有預留位置 **`{issuer_hash}`**。SDK 會把它換成**簽發者**的雜湊值，簽發者就是用來識別授權伺服器的 URL。預設情況下，`BrowserAuth` 會在可用的連接埠上使用 `http://127.0.0.1/{issuer_hash}/callback`。

### 用戶端 ID 中繼資料文件 {#a-client-id-metadata-document}

MCP 規格建議採用這種方式，並已棄用動態用戶端註冊。在某個 HTTPS URL 上發布一份描述應用程式的 JSON 文件，這個 URL 就是用戶端 ID：

```json title="https://app.example.com/client.json"
{
  "client_id": "https://app.example.com/client.json",
  "client_name": "Bookshop Agent",
  "application_type": "native",
  "redirect_uris": ["http://127.0.0.1/cimd/callback"],
  "grant_types": ["authorization_code", "refresh_token"],
  "token_endpoint_auth_method": "none"
}
```

在 `redirect_uris` 裡，用 `cimd` 取代 `{issuer_hash}`。所有授權伺服器都會重新導向到同一個 URI，所以各自都必須加上 `iss` 參數來表明身分（[RFC 9207](https://datatracker.ietf.org/doc/html/rfc9207)）。

把文件的 URL 當作 `client_metadata_url` 傳入：

```python title="client.py" hl_lines="8"
--8<-- "docs_src/oauth/tutorial003.py"
```

遇到同時支援用戶端 ID 中繼資料文件和 `iss` 參數的授權伺服器，SDK 會使用這份文件，其餘的則採用動態註冊。

### 預先註冊的用戶端 {#a-pre-registered-client}

有些授權伺服器會要你手動註冊應用程式。把填好雜湊值的重新導向 URI 提供給對方。**`issuer_hash()`** 會回傳這個雜湊值：

```python
from mcp.client.oauth import issuer_hash

value = issuer_hash("https://auth.example.com")
print(f"http://127.0.0.1:3030/{value}/callback")
```

接著把拿到的用戶端 ID 放進 **`ServerSettings`**，它用來存放針對單一 MCP 伺服器的選項：

```python title="client.py" hl_lines="9-13"
--8<-- "docs_src/oauth/tutorial004.py"
```

* `issuer` 是當初受理註冊的授權伺服器。如果 MCP 伺服器用的是別的授權伺服器，就會收到 `OAuthError`。
* `redirect_uri` 是註冊時填的 URI，其中雜湊值寫成 `{issuer_hash}`。`BrowserAuth` 會在該位址監聽，不再自行挑選可用的連接埠。
* 如果有拿到密鑰，就在 `RegisteredClient` 加上 `client_secret=`；若知道 `token_endpoint_auth_method=` 的值，也一併加上。

### 固定的重新導向 URI {#a-fixed-redirect-uri}

如果已註冊的 URI 無法更改，或授權伺服器只允許特定路徑，就在該 MCP 伺服器的 `ServerSettings` 中設定 `redirect_uri` 和 **`allow_fixed_redirect_uri=True`**。有了這個選項，即使授權伺服器不支援 `iss`，SDK 也能使用你的用戶端 ID 中繼資料文件。請只對信任的 MCP 伺服器設定這個選項，因為 SDK 可能無法判斷授權碼是哪個授權伺服器簽發的。

## 機器對機器 {#machine-to-machine}

每晚執行的排程工作沒有人可以登入。這類工作採用**用戶端憑證**授權方式，搭配自己的用戶端 ID 和密鑰：

```python title="client.py" hl_lines="10-16"
--8<-- "docs_src/oauth/tutorial005.py"
```

`issuer` 是發給你這組憑證的授權伺服器。即使 MCP 伺服器列出的是別的授權伺服器，SDK 仍會從你指定的這一個取得存取權杖，並在權杖過期時換新。

如果用戶端持有的是私密金鑰而不是密鑰，就[傳入 `assertion_provider`](oauth-migration.md#with-a-private-key)。

為每個 MCP 伺服器各建立一個 `ClientCredentialsAuth`，並且只列出它需要的 `scopes`。SDK 不會加上 MCP 伺服器要求的範圍，因為沒有使用者可以核准。

權杖的**資源**是指該權杖適用的 URL。SDK 只會針對 MCP 伺服器的 URL 請求權杖。如果伺服器的中繼資料寫的是別的資源，例如伺服器的來源（`https://mcp.example.com`），就會收到 `OAuthError`。若沒有其他人在該來源上執行伺服器，可以把來源當作 `resource=` 傳入。

## 現有的權杖 {#a-token-you-already-have}

如果是 API 金鑰或個人存取權杖，就用 `BearerAuth`：

```python title="client.py" hl_lines="8"
--8<-- "docs_src/oauth/tutorial006.py"
```

它會隨每個請求送出 `Authorization: Bearer <token>`，如果伺服器拒絕，就引發 `AuthorizationRequiredError`。除非傳入 `allow_insecure_http=True`，否則 URL 必須使用 HTTPS 或回送位址。

如果權杖會隨時間變動，就傳入一個回傳權杖的非同步函式。SDK 會在每次請求前呼叫這個函式。

## 處理錯誤 {#handling-errors}

授權失敗時會收到 **`OAuthError`**。不論在 `async with Client(...)` 裡面或外面，用一般的 `except` 就能攔截：

```python title="client.py" hl_lines="10-11"
--8<-- "docs_src/oauth/tutorial007.py"
```

`error.reason` 是代表原因的簡短名稱。如果使用者拒絕，這段程式碼會印出 `Could not sign in: access_denied`。[`OAuthError` 參考文件](../api/mcp/client/oauth/index.md#mcp.client.oauth.OAuthError)列出了程式碼可以放心使用的值。

`OAuthError` 只會讓目前的請求失敗，所以已連線的 `Client` 會保持開啟。從以下 4 個子類別可以知道接下來該怎麼做：

| 例外 | 發生了什麼事 | 該怎麼做 |
| --- | --- | --- |
| `AuthorizationRequiredError` | 沒有可用的權杖，或權杖需要更多範圍。 | 請使用者授權。`BrowserAuth` 會替你處理。 |
| `AuthorizationFailedError` | 使用者拒絕，或登入沒有完成。 | 詢問是否要重新開始。 |
| `OAuthUnavailableError` | 某個伺服器或你的儲存區暫時無法使用。 | 稍後再試。已儲存的權杖會保留。 |
| `PreRegistrationRequiredError` | SDK 無法取得用戶端 ID。 | 向 `error.issuer` [預先註冊用戶端](#a-pre-registered-client)。 |

如果授權是在 MCP 伺服器接受請求之後才失敗，收到的則是 `ConnectionClosedError` 或 `RuntimeError`。這時工具可能已經執行過，重試就有可能執行兩次。[多輪往返（multi-round-trip）呼叫](../handlers/multi-round-trip.md)在第一輪之後仍可能引發 `OAuthError`，因為每一輪都是新的請求。

採用動態用戶端註冊時，如果使用者再次登入，SDK 通常會沿用原本的用戶端 ID。但有時也可能註冊新的用戶端，例如 MCP 伺服器要求的範圍是舊用戶端當初沒有註冊的，或上一次登入沒有完成。使用 2025 年協定版本的 MCP 伺服器，可能已經把工作階段（session）綁定到舊的用戶端 ID。若是如此，請求會引發 [`SessionNotFoundError`](../troubleshooting.md#sessionnotfounderror-session-not-found)，必須重新連線。

## MCP 伺服器會選擇什麼 {#what-the-mcp-server-chooses}

使用者登入時，MCP 伺服器會替自己將收到的權杖選擇授權伺服器、資源和範圍。每一項你都可以限制：

* **授權伺服器**。如果知道 MCP 伺服器應該使用哪一個，就在對應的 [`ServerSettings`](oauth-customising.md#settings-for-one-server) 中設定 `issuer`。
* **資源**，也就是權杖適用的位置。MCP 伺服器可以選擇自己的來源，例如 `https://mcp.example.com`。如果有其他人在該來源上執行伺服器，就把 `resource` 設為 MCP 伺服器的 URL。
* **範圍**。MCP 伺服器要求的範圍可以超出其 `ServerSettings` 中的 `scopes`。想設下上限，就[覆寫 `select_scopes`](oauth-customising.md#changing-a-step)。

!!! warning
    SDK 仰賴授權伺服器把每個權杖限制在各自的 `resource`、精確比對重新導向 URI，並送出 `iss`。否則，MCP 伺服器可能會收到對其他 API 也有效的權杖。

## 重點回顧 {#recap}

* `Client(url, auth=...)` 會連線到受保護的伺服器。
* `BrowserAuth` 負責讓使用者登入。加上 `FileOAuthStore`，下次執行時就能保持登入。
* 取得用戶端 ID 時，SDK 會先嘗試 `ServerSettings`，接著是用戶端 ID 中繼資料文件，最後是動態用戶端註冊。
* `ClientCredentialsAuth` 適用於服務，`BearerAuth` 適用於自行管理的權杖。
* 攔截 `OAuthError` 或它的某個子類別。

想選擇範圍或更改某個步驟，請見 **[自訂 OAuth](oauth-customising.md)**。如果程式碼有從 `mcp.client.auth` 匯入，請見 **[從 OAuthClientProvider 遷移](oauth-migration.md)**。
