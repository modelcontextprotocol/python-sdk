---
translation:
  sections: [250244bd99956dd0, 17baf110c2a74b9f, f32a14a47df5f5d1, 69317aad2e630b7d, 418dff7bf30b8c2a, 181a6bc60dfc8144, 13bd03950c0a212b, 4805db0d6c48fb0b]
  tool: 1
---
# OAuth {#oauth}

保護された MCP サーバーは、**アクセストークン**を送るまで `401 Unauthorized` を返します。

`Client` に `auth=` を渡せば、トークンは SDK が処理します。何を渡すかは、作るものによって変わります。

| 手元にあるもの | 使うもの |
| --- | --- |
| サインインする人がいるスクリプト、CLI、デスクトップアプリケーション | [`BrowserAuth`](#signing-in-with-a-browser) |
| 専用のクレデンシャルを持つサービス | [`ClientCredentialsAuth`](#machine-to-machine) |
| 別の場所で取得したトークン | [`BearerAuth`](#a-token-you-already-have) |
| 多数のユーザーがいる Web アプリケーション | [`OAuthApp`](oauth-many-users.md) |

このページではクライアント側を扱います。自分のサーバーを保護するには、**[認可](../run/authorization.md)**を参照してください。

## ブラウザーでサインインする {#signing-in-with-a-browser}

```python title="client.py" hl_lines="8-9"
--8<-- "docs_src/oauth/tutorial001.py"
```

`"Bookshop Agent"` はアプリケーションの名前で、ユーザーが承認するときに表示されることがあります。

MCP サーバーが `401` を返すと、`BrowserAuth` は次のように動作します。

1. その MCP サーバー用のトークンを発行する**認可サーバー**を検出します。
2. その認可サーバーにアプリケーションを登録します。
3. ユーザーのブラウザーを開き、ローカルポートで承認を待ちます。
4. トークンを取得し、リクエストを再送します。

その後は、必要に応じてアクセストークンを更新します。トークンを更新できなくなった場合や、リクエストに追加の**スコープ**（`books:read` などの権限）が必要な場合は、ブラウザーが再び開きます。ユーザーが直近 5 分間にその MCP サーバーへすでに 5 回サインインしている場合は、代わりにリクエストが `OAuthError` を送出します。

!!! tip
    `Client` が `auth=` を受け取るのは、URL を渡したときだけです。[独自の HTTP クライアントを使う](transports.md#bring-your-own-httpx2asyncclient)場合は、`httpx2.AsyncClient(auth=auth)` のように、同じオブジェクトをそちらに渡してください。OAuth のリクエストには別の HTTP クライアントが使われます。そのため、プロキシやプライベート CA が必要な場合は、`BrowserAuth` に `http_client_factory=lambda: httpx2.AsyncClient(...)` も渡してください。

### サインイン状態を維持する {#staying-signed-in}

デフォルトではトークンはメモリに保持されるため、ユーザーは実行のたびにサインインします。実行をまたいで保持するには、**ストア**を渡してください。

```python title="client.py" hl_lines="8-9 19"
--8<-- "docs_src/oauth/tutorial002.py"
```

* `FileOAuthStore` はトークンを暗号化し、そのディレクトリ内のファイルに保存します。複数のプロセスで共有できます。
* トークンは MCP サーバーの URL ごとに分かれているため、`BrowserAuth` が 1 つあればすべてのサーバーに対応できます。
* `for_server()` は、1 つのサーバーのトークンを管理するオブジェクトを返します。このオブジェクトの `authorize()` は、その場でユーザーをサインインさせます。`delete_tokens()` はトークンを削除し、認可サーバーにその失効を要求します。

トークンを別の場所に保存するには、[独自のストアを作成](oauth-many-users.md#writing-a-store)してください。

### 暗号化キー {#the-encryption-key}

キーは `secrets.token_hex(32)` で一度だけ生成し、コードやストアのディレクトリには置かないでください。サーバー上やコンテナー内では、`os.environ[...]` で読み込んでください。`None` だと暗号化が無効になるため、`os.environ.get()` は使わないでください。

CLI やデスクトップアプリケーションでは、初回の実行時にキーを生成し、オペレーティングシステムのキーチェーンに保存してください。次の例では、別途インストールが必要な [`keyring`](https://pypi.org/project/keyring/) パッケージを使っています。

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

キーチェーンのないマシンでは `keyring` がエラーを送出するため、その場合は環境変数を使ってください。

キーを追加、変更、または紛失すると、ユーザーはサインインし直す必要があります。ストアは古いファイル内のトークンを読み取ることも失効させることもできないため、そのファイルは削除してください。

トークンを暗号化せずに保存するには、`encryption_key=None` を渡してください。この場合、ファイルのコピーがあれば誰でもトークンを使えてしまいます。

## クライアント ID の取得 {#getting-a-client-id}

認可サーバーは、アプリケーションを**クライアント ID** で識別します。デフォルトでは、ユーザーが初めてサインインするときに、SDK が動的クライアント登録でクライアント ID を要求します。この方法は準備が不要ですが、すべての認可サーバーが許可しているわけではありません。そのため、ほかに [Client ID Metadata Document](#a-client-id-metadata-document) を公開する方法と、[手動で登録する](#a-pre-registered-client)方法の 2 つがあります。どちらの場合も、リダイレクト URI を把握しておく必要があります。

### リダイレクト URI {#redirect-uris}

ユーザーが承認すると、認可サーバーはコードを付けてブラウザーを**リダイレクト URI** に転送します。SDK はこのコードをトークンと交換します。コードを発行元のサーバーにだけ送るために、SDK はどの認可サーバーがコードを発行したかを知る必要があります（[RFC 9700](https://datatracker.ietf.org/doc/html/rfc9700#section-4.4.2)）。

そのため、`redirect_uri` のパスにはプレースホルダー **`{issuer_hash}`** が必要です。SDK はこれを、**発行者**（認可サーバーを識別する URL）のハッシュに置き換えます。デフォルトでは、`BrowserAuth` は空いているポートで `http://127.0.0.1/{issuer_hash}/callback` を使います。

### Client ID Metadata Document {#a-client-id-metadata-document}

MCP の仕様はこの方法を推奨し、動的クライアント登録を非推奨としています。アプリケーションについて記述した JSON ドキュメントを HTTPS の URL で公開し、その URL をクライアント ID として使います。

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

`redirect_uris` では、`{issuer_hash}` の代わりに `cimd` と書いてください。どの認可サーバーもこの同じ URI にリダイレクトするため、それぞれが `iss` パラメーターを付けて自身の身元を示す必要があります（[RFC 9207](https://datatracker.ietf.org/doc/html/rfc9207)）。

ドキュメントの URL を `client_metadata_url` として渡してください。

```python title="client.py" hl_lines="8"
--8<-- "docs_src/oauth/tutorial003.py"
```

SDK は、Client ID Metadata Document と `iss` パラメーターに対応している認可サーバーではこの URL を使い、それ以外の認可サーバーには動的に登録します。

### 事前登録済みのクライアント {#a-pre-registered-client}

認可サーバーによっては、アプリケーションを手動で登録する必要があります。その際は、ハッシュを埋め込んだリダイレクト URI を指定してください。ハッシュは **`issuer_hash()`** が返します。

```python
from mcp.client.oauth import issuer_hash

value = issuer_hash("https://auth.example.com")
print(f"http://127.0.0.1:3030/{value}/callback")
```

次に、発行されたクライアント ID を **`ServerSettings`** に設定してください。これは、1 つの MCP サーバー向けのオプションをまとめるものです。

```python title="client.py" hl_lines="9-13"
--8<-- "docs_src/oauth/tutorial004.py"
```

* `issuer` は登録先の認可サーバーです。MCP サーバーが別の認可サーバーを使っている場合は、`OAuthError` が発生します。
* `redirect_uri` は登録した URI で、ハッシュの部分は `{issuer_hash}` と書きます。`BrowserAuth` は空いているポートを選ぶ代わりに、この URI で待ち受けます。
* シークレットが発行された場合は、`RegisteredClient` に `client_secret=` を追加してください。値がわかっていれば、`token_endpoint_auth_method=` も追加してください。

### 固定のリダイレクト URI {#a-fixed-redirect-uri}

登録済みの URI を変更できない場合や、認可サーバーが特定のパスしか許可しない場合は、その MCP サーバーの `ServerSettings` に `redirect_uri` と **`allow_fixed_redirect_uri=True`** を設定してください。このオプションを設定すると、SDK は `iss` に対応していない認可サーバーでも Client ID Metadata Document を使えます。どの認可サーバーがコードを発行したかを SDK が判別できないことがあるため、信頼できる MCP サーバーにだけ設定してください。

## マシン間通信 {#machine-to-machine}

夜間ジョブには、サインインする人がいません。そこで、専用のクライアント ID とシークレットによる**クライアントクレデンシャル**グラントを使います。

```python title="client.py" hl_lines="10-16"
--8<-- "docs_src/oauth/tutorial005.py"
```

`issuer` は、そのクレデンシャルを発行した認可サーバーです。MCP サーバーが別の認可サーバーを提示していても、SDK はここで指定した認可サーバーからアクセストークンを取得し、有効期限が切れると新しいものに置き換えます。

クライアントがシークレットではなく秘密鍵を持っている場合は、[`assertion_provider` を渡してください](oauth-migration.md#with-a-private-key)。

`ClientCredentialsAuth` は MCP サーバーごとに 1 つ作成し、必要な `scopes` だけを指定してください。承認するユーザーがいないため、MCP サーバーがスコープを要求しても SDK は追加しません。

トークンの**リソース**とは、そのトークンが有効な URL のことです。SDK は、MCP サーバーの URL だけを対象とするトークンを要求します。サーバーのメタデータに、オリジン（`https://mcp.example.com`）など別のリソースが記載されている場合は、`OAuthError` が発生します。そのオリジンでほかに誰もサーバーを運用していなければ、オリジンを `resource=` として渡せます。

## 取得済みのトークン {#a-token-you-already-have}

API キーや個人用アクセストークンには、`BearerAuth` を使ってください。

```python title="client.py" hl_lines="8"
--8<-- "docs_src/oauth/tutorial006.py"
```

すべてのリクエストで `Authorization: Bearer <token>` を送信し、サーバーに拒否されると `AuthorizationRequiredError` を送出します。`allow_insecure_http=True` を渡さない限り、URL には HTTPS かループバックアドレスを使う必要があります。

トークンが時間とともに変わる場合は、トークンを返す非同期関数を渡してください。SDK は各リクエストの前にその関数を呼び出します。

## エラーの処理 {#handling-errors}

認可に失敗すると、**`OAuthError`** が発生します。`async with Client(...)` の内側でも外側でも、通常の `except` で捕捉できます。

```python title="client.py" hl_lines="10-11"
--8<-- "docs_src/oauth/tutorial007.py"
```

`error.reason` は原因を表す短い名前です。ユーザーが拒否した場合、このコードは `Could not sign in: access_denied` と出力します。コードで前提にできる値の一覧は、[`OAuthError` のリファレンス](../api/mcp/client/oauth/index.md#mcp.client.oauth.OAuthError)にあります。

`OAuthError` で失敗するのは現在のリクエストだけなので、接続済みの `Client` は開いたままです。次に何をすべきかは、4 つのサブクラスからわかります。

| 例外 | 起きたこと | 対処方法 |
| --- | --- | --- |
| `AuthorizationRequiredError` | 使えるトークンがないか、トークンに追加のスコープが必要です。 | ユーザーに認可を求めてください。`BrowserAuth` はこれを自動で行います。 |
| `AuthorizationFailedError` | ユーザーが拒否したか、サインインが完了しませんでした。 | 最初からやり直せるよう案内してください。 |
| `OAuthUnavailableError` | サーバーまたはストアが一時的に利用できません。 | 時間をおいて再試行してください。保存済みのトークンは保持されます。 |
| `PreRegistrationRequiredError` | SDK がクライアント ID を取得できませんでした。 | `error.issuer` に[クライアントを事前登録](#a-pre-registered-client)してください。 |

MCP サーバーがリクエストを受け付けた後で認可に失敗した場合は、代わりに `ConnectionClosedError` または `RuntimeError` が発生します。ツールがすでに実行されている可能性があるため、再試行すると 2 回実行されるおそれがあります。なお、[マルチラウンドトリップ（multi-round-trip）の呼び出し](../handlers/multi-round-trip.md)は各ラウンドが新しいリクエストなので、最初のラウンドの後でも `OAuthError` を送出することがあります。

動的クライアント登録では、ユーザーが再びサインインするとき、SDK は通常クライアント ID を再利用します。たとえば、以前のクライアントの登録に含まれていなかったスコープを MCP サーバーが必要とする場合や、前回のサインインが完了しなかった場合は、新しいクライアントを登録することがあります。2025 年のプロトコルバージョンを使う MCP サーバーは、セッションを以前のクライアント ID に紐付けていることがあります。その場合はリクエストが [`SessionNotFoundError`](../troubleshooting.md#sessionnotfounderror-session-not-found) を送出するため、再接続する必要があります。

## MCP サーバーが選ぶもの {#what-the-mcp-server-chooses}

ユーザーがサインインするとき、MCP サーバーは自身が受け取るトークンの認可サーバー、リソース、スコープを選びます。これらはそれぞれ制限できます。

* **認可サーバー**：MCP サーバーが使うべき認可サーバーがわかっている場合は、その MCP サーバーの [`ServerSettings`](oauth-customising.md#settings-for-one-server) に `issuer` を設定してください。
* **リソース**（トークンが有効な場所）：MCP サーバーは、`https://mcp.example.com` のような自身のオリジンを選べます。そのオリジンでほかの誰かがサーバーを運用している場合は、`resource` に MCP サーバーの URL を設定してください。
* **スコープ**：MCP サーバーは、`ServerSettings` の `scopes` より多くのスコープを要求できます。上限を設けるには、[`select_scopes` をオーバーライド](oauth-customising.md#changing-a-step)してください。

!!! warning
    SDK は、認可サーバーが各トークンをその `resource` に限定し、リダイレクト URI を完全一致で比較し、`iss` を送信することを前提としています。そうでない場合、ほかの API でも有効なトークンを MCP サーバーが受け取るおそれがあります。

## まとめ {#recap}

* `Client(url, auth=...)` で、保護されたサーバーに接続します。
* `BrowserAuth` はユーザーをサインインさせます。実行をまたいでサインイン状態を維持するには、`FileOAuthStore` を追加してください。
* クライアント ID については、SDK は `ServerSettings`、Client ID Metadata Document、動的クライアント登録の順に試します。
* `ClientCredentialsAuth` はサービス向け、`BearerAuth` は自分で管理するトークン向けです。
* `OAuthError` か、そのサブクラスのいずれかを捕捉してください。

スコープを選んだりステップを変更したりするには、**[OAuth のカスタマイズ](oauth-customising.md)**を参照してください。コードで `mcp.client.auth` からインポートしている場合は、**[OAuthClientProvider からの移行](oauth-migration.md)**を参照してください。
