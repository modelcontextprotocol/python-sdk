---
translation:
  sections: [9b3d13d43c5f9d2e, 48cac35269e1efdf, 45d6d76a0e8431c1, 8aeed5c49bd91c90, fa102601892d12ba, 115c93b2aec8c2ef, e8bb927474522468, 142a320bcea5ae57]
  tool: 1
---
# OAuth のカスタマイズ {#customising-oauth}

[`BrowserAuth`](oauth.md) と [`OAuthApp`](oauth-many-users.md) は必要な情報を MCP サーバーから自動的に取得するので、ほとんどのサーバーでは設定が不要です。

別の動作が必要なときは、特定のサーバーの設定、ユーザーのサインイン方法、フローの任意のステップを変更できます。

## サーバーごとの設定 {#settings-for-one-server}

**`server_settings`** を渡してください。MCP サーバーの正確な URL を、そのサーバーの `ServerSettings` に対応付けるマッピングです。

```python title="client.py" hl_lines="8-9"
--8<-- "docs_src/oauth_customising/tutorial001.py"
```

* `scopes` は、MCP サーバーが提案するスコープを置き換えます。認可サーバーがリフレッシュトークン（ユーザーのサインイン状態を維持するトークン）の発行に `offline_access` スコープを必要とする場合は、このスコープも含めてください。リクエストに追加のスコープが必要だと MCP サーバーが伝えてきた場合、SDK はそのスコープも要求します。
* `authorization_params` は認可 URL にパラメーターを追加し、`None` を指定するとそのパラメーターを削除します。たとえば、SDK は `offline_access` を要求するときに `prompt=consent` を送信します。管理者しか同意できない場合は、`{"prompt": None}` で削除してください。
* マッピングにないサーバーには、デフォルトの設定が使われます。

[`ServerSettings`](../api/mcp/client/oauth/index.md#mcp.client.oauth.ServerSettings) には、[事前登録済みのクライアント](oauth.md#a-pre-registered-client)など、ほかにもフィールドがあります。

設定がデータベースにある場合は、マッピングの代わりに非同期関数を渡してください。この関数は `server_url` と `user_id` を持つ `AuthContext` を受け取り、`ServerSettings`（デフォルトを使う場合は `None`）を返します。SDK はリクエストのたびにこの関数を呼び出すので、処理がすぐ終わるようにしてください。

SDK は、返された設定をそのまま信頼します。サービスの利用者が自分で設定を入力する場合は、入力を任せても安全なフィールドを `ServerSettings` のリファレンスで確認してください。

## PKCE 対応を明示していないサーバー {#servers-that-dont-advertise-pkce}

**PKCE** は、サインインを開始したアプリケーションだけがそのサインインを完了できるようにする仕組みです。MCP の仕様では、メタデータに PKCE の記載がない認可サーバーをクライアントは拒否しなければなりません。そのため SDK は、そのサーバーについて「does not advertise PKCE with S256」と伝える `OAuthError` を送出します。

認可サーバーの中には、PKCE に対応していても記載していないものがあります。その場合は **`assume_pkce_support`** を設定してください。

```python title="client.py" hl_lines="5"
--8<-- "docs_src/oauth_customising/tutorial006.py"
```

Microsoft Entra ID では、発行者 URL が `/v2.0` で終わる場合にこの設定が必要です。

!!! warning
    この設定は、`S256` による PKCE に対応していると認可サーバーのドキュメントに書かれている場合にだけ使ってください。SDK は常に PKCE のパラメーターを送信しますが、サーバーがそれを無視しても検知できません。

## 独自のサインインインターフェース {#your-own-sign-in-interface}

SSH 経由で動かしている CLI には、開けるブラウザーがありません。独自のサインインインターフェースを使うには、`OAuthApp` に **`authorization_handler`** を渡してください。

```python title="client.py" hl_lines="9-13 21"
--8<-- "docs_src/oauth_customising/tutorial002.py"
```

リクエストにユーザーの認可が必要になると、SDK は `AuthorizationRequiredError` を送出する代わりにハンドラーを呼び出します。ハンドラーから処理が戻ると、リクエストを再送信します。

* `auth` は、`Client` に渡したオブジェクトです。
* `challenge` は、MCP サーバーの `WWW-Authenticate` ヘッダー（リクエストに何が必要かを示すヘッダー）を解析したもの、または `None` です。これを `start_authorization()` に渡してください。
* `finish_authorization()` は、ブラウザーのリダイレクト先の URL を受け取ります。ポート 3030 では何も待ち受けていないので、ページの読み込みは失敗します。ユーザーはアドレスバーから URL をコピーします。
* ユーザーが 1 人だけなら、`user_id` は任意の固定の名前でかまいません。`BrowserAuth` とトークンを共有するには、`"local"` を指定し、同じストアを使ってください。

デスクトップアプリケーションでは、ハンドラーでダイアログを表示してから、SDK の `authorize_in_browser(auth, challenge)` を await できます。この関数は `BrowserAuth` と同じように、フロー全体をユーザー自身のブラウザーで実行します。認可サーバーによっては、アプリケーションに埋め込まれたブラウザーからのサインインをブロックします。

## JWT をトークンと交換する {#exchanging-a-jwt-for-a-token}

プラットフォームがすでにワークロードに署名付きの JWT を提供している場合は、**JWT ベアラーグラント**（[RFC 7523](https://datatracker.ietf.org/doc/html/rfc7523)）でアクセストークンと交換できます。誰もサインインする必要はありません。

```python title="client.py" hl_lines="11-13 17"
--8<-- "docs_src/oauth_customising/tutorial003.py"
```

`grant=jwt_bearer(read_jwt)` がサインインの代わりになります。SDK は新しいアクセストークンが必要になるたびに `read_jwt` を呼び出し、JWT を `issuer` に送信します。ユーザーはいないので、`user_id` は任意の固定の名前でかまいません。

**[アイデンティティアサーション](identity-assertion.md)** も同じグラントを使います。その場合は、`client` に自分の `RegisteredClient` を設定してください。関数からは、アイデンティティプロバイダーが `context.user_id`、`context.issuer`、`context.resource` に対して発行する JWT（ID-JAG）を返してください。

## ステップを変更する {#changing-a-step}

**`OAuthSteps`** には、フローのステップごとにメソッドが 1 つずつあります。変更したいメソッドをオーバーライドし、インスタンスを `steps` として渡してください。

```python title="client.py" hl_lines="5-8 12"
--8<-- "docs_src/oauth_customising/tutorial004.py"
```

`super().select_scopes()` は、SDK が本来要求するスコープを返します。`discovery` は `discover` ステップの結果です。このオーバーライドは常に `books:read` を要求し、さらに 2 つのスコープを許可して、それ以外（`billing:admin` など）は除外します。空のリストを返すと、認可サーバーはデフォルトのスコープを使います。

| メソッド | 役割 |
| --- | --- |
| `discover` | 認可サーバーとそのエンドポイントを検出します。 |
| `select_scopes` | 要求するスコープを選択します。 |
| `get_client` | クライアントを選択または登録します。 |
| `start_authorization` | 認可 URL を組み立てます。 |
| `finish_authorization` | コールバックを検証し、そのコードをトークンと交換します。 |
| `refresh` | リフレッシュトークンを新しいトークンと交換します。 |
| `request_tokens` | サインインが不要なグラントでトークンを取得します。 |
| `revoke` | トークンを失効させます。 |

1 つのインスタンスが、すべてのユーザーと MCP サーバーを扱います。呼び出しの対象となるユーザーとサーバーは、`ctx.user_id` と `ctx.server_url` でわかります。

## ステップを自分で呼び出す {#calling-the-steps-yourself}

各ステップは何も保存しません。トークンの保存と更新を担うシステムがすでにある場合は、`OAuthApp` を使わずにステップを直接呼び出してください。

```python title="tokens.py" hl_lines="12-15 19 23"
--8<-- "docs_src/oauth_customising/tutorial005.py"
```

`PendingAuthorization` と `Tokens` は Pydantic モデルなので、`model_dump_json()` で保存し、`model_validate_json()` で読み込めます。残りは呼び出し側の担当です。

* ユーザーには `pending.url` へのリンクを表示し、`pending` 自体は自分のサーバーに保持してください。使うのは一度だけにし、それを開始したブラウザーセッションに限定してください。
* リフレッシュトークンは一度しか使えないことがあるので、トークンの読み込みから新しいトークンの保存が終わるまで、ロックを保持してください。
* `tokens.access_token` は、[`BearerAuth`](oauth.md#a-token-you-already-have) を使って `Client` に渡してください。

## まとめ {#recap}

* `ServerSettings` は 1 つの MCP サーバーを設定します。`server_settings` にはマッピングか非同期関数を渡してください。
* `authorization_handler` は、リクエストを待機させている間に、独自のインターフェースでユーザーをサインインさせます。
* `grant=jwt_bearer(...)` は、JWT をアクセストークンと交換します。
* ステップを変更するには `OAuthSteps` をサブクラス化し、トークンを自分で管理するにはそのメソッドを呼び出してください。
