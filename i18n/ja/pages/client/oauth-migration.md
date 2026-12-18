---
translation:
  sections: [5594ce924bb2abd5, 3dbd3d5cbc2b9182, c22912d66c8373fc, a626adceabbeccf1, f50fa93a7896c526, b367f901200b7ce0, fc67a09466450745, ca2b3293fcca6284, 920e6f429a645f41]
  tool: 1
---
# OAuthClientProvider からの移行 {#migrating-from-oauthclientprovider}

`OAuthClientProvider` をはじめとする `mcp.client.auth` のプロバイダーは非推奨で、後継は **[`mcp.client.oauth`](oauth.md)** です。従来のプロバイダーも引き続き動作するので、アプリケーションを一部ずつ移行できます。

| 使用中のもの | 置き換え先 |
| --- | --- |
| スクリプト、CLI、デスクトップアプリケーションでの `OAuthClientProvider` | [`BrowserAuth`](#a-cli) |
| Web アプリケーションでの `OAuthClientProvider` | [`OAuthApp`](#a-web-application) |
| `ClientCredentialsOAuthProvider` | [`ClientCredentialsAuth`](#a-background-job) |
| `PrivateKeyJWTOAuthProvider` | [`assertion_provider` を指定した `ClientCredentialsAuth`](#with-a-private-key) |
| `IdentityAssertionOAuthProvider` | [`jwt_bearer` を使う `OAuthApp`](#identity-assertion) |

`OAuthClientProvider` を置き換えた後は、[トークンをコピー](#keeping-users-signed-in)しない限り、各ユーザーがもう一度サインインする必要があります。どちらの場合も、`TokenStorage` が保存したトークンは最後に削除してください。

## CLI {#a-cli}

この CLI は書店の本を検索し、次回の実行でも使えるようにユーザーのトークンを保存します。

```python title="cli.py (before)"
--8<-- "docs_src/oauth_migration/tutorial001.py"
```

プロバイダーとその 2 つのハンドラーを **`BrowserAuth`** に、ストレージクラスを **`FileOAuthStore`** に置き換えてください。

```python title="cli.py (after)" hl_lines="10-12"
--8<-- "docs_src/oauth_migration/tutorial002.py"
```

* `BrowserAuth` はブラウザーを開き、リダイレクトを待ち受けます。ローカルのコールバックサーバーを自作していた場合は、削除してください。
* `FileOAuthStore` はトークンを暗号化します。鍵を作成してユーザーのキーチェーンに保管する方法は、[暗号化鍵](oauth.md#the-encryption-key)で説明しています。
* CLI を SSH 経由で実行する場合は、[引き続きユーザーに URL を貼り付けてもらう](oauth-customising.md#your-own-sign-in-interface)こともできます。

## Web アプリケーション {#a-web-application}

このチャットアシスタントは、多数のユーザーのために書店の本を検索します。`Chat` はアプリケーション独自のセッションクラスに置き換えてください。

`OAuthClientProvider` では、ユーザーがサインインを終えるまで検索処理が待機します。そのため、コールバックは同じプロセスに届く必要があります。

```python title="assistant.py (before)"
--8<-- "docs_src/oauth_migration/tutorial003.py"
```

**`OAuthApp`** では、検索処理は待機せずに `AuthorizationRequiredError` を送出します。リンクを送り、コールバックの後に検索をもう一度実行します。

```python title="assistant.py (after)" hl_lines="9-13 24 28-33 41-45 49-50"
--8<-- "docs_src/oauth_migration/tutorial004.py"
```

* ユーザーごとに用意していたプロバイダーと `TokenStorage` は、1 つの `OAuthApp` と 1 つのストアに置き換わります。トークンをデータベースに保存するには、[`OAuthStore` を実装](oauth-many-users.md#writing-a-store)してください。
* ストアを共有していれば、どのプロセスでもコールバックを処理できます。`start_authorization()` に渡した `data` は、`result.data` として返ってきます。
* ユーザーがコールバックページを再読み込みすると、`result.repeated` が true になります。ツールが 2 回実行されないように、この値を確認してください。
* リダイレクト URI のパスに [`{issuer_hash}`](oauth.md#redirect-uris) が必要になりました。SDK が認可サーバーごとに異なる値を埋め込むので、コールバックのルートではパスパラメーターにしてください。
* 認可 URL は MCP サーバーが決めるため、その URL にはリダイレクトせず、リンクとして表示してください。

ルートも含めたアプリケーション全体は、**[多数のユーザー向けの OAuth](oauth-many-users.md)** に掲載しています。

## バックグラウンドジョブ {#a-background-job}

この夜間ジョブは、在庫切れの本を報告します。ジョブには専用のクライアント ID とシークレットがあります。

```python title="job.py (before)"
--8<-- "docs_src/oauth_migration/tutorial005.py"
```

プロバイダーを **`ClientCredentialsAuth`** に置き換えてください。このクラスはトークンをメモリに保持します。

```python title="job.py (after)" hl_lines="10-17"
--8<-- "docs_src/oauth_migration/tutorial006.py"
```

* `issuer` は、クライアント ID を発行した認可サーバーの URL です。`scopes` にはジョブに必要な権限を列挙します。従来のプロバイダーは、これを MCP サーバーから取得していました。
* `token_endpoint_auth_method` を渡していた場合は、削除してください。方式は SDK が選びます。
* SDK は `SERVER_URL` 向けのトークンをリクエストします。MCP サーバーが別の URL 向けのトークンを想定している場合は、`OAuthError` が発生します。[`resource` を渡す場面](oauth.md#machine-to-machine)を参照してください。

### 秘密鍵を使う場合 {#with-a-private-key}

`PrivateKeyJWTOAuthProvider` の置き換え先も `ClientCredentialsAuth` です。シークレットの代わりに、既存の `assertion_provider` を渡してください。

```python title="auth.py" hl_lines="11"
--8<-- "docs_src/oauth_migration/tutorial007.py"
```

`SignedJWTParameters` と `static_assertion_provider` は非推奨ではありません。

## アイデンティティアサーション {#identity-assertion}

**[アイデンティティアサーション](identity-assertion.md)** では、`IdentityAssertionOAuthProvider` を、**`jwt_bearer`** グラントを使う `OAuthApp` に置き換えてください。

```python title="auth.py" hl_lines="13-14 25-27"
--8<-- "docs_src/oauth_migration/tutorial008.py"
```

* `assertion_provider` は `get_assertion` に置き換わります。オーディエンスは `context.issuer` から、リソースは `context.resource` から読み取ってください。
* `OAuthApp` は一度だけ作成してください。ユーザーごとに、`oauth.auth(SERVER_URL, user_id=...)` を `auth` として `Client` に渡してください。
* MCP サーバーが要求するスコープを SDK は追加しないため、必要なスコープはすべて列挙してください。

## その他のオプション {#other-options}

一部のオプションは [`ServerSettings`](oauth-customising.md#settings-for-one-server) に移りました。これらは `server_settings={SERVER_URL: ServerSettings(...)}` の形で、`BrowserAuth` または `OAuthApp` に渡してください。

| 使用中のもの | 置き換え先 |
| --- | --- |
| 手動で登録し、`get_client_info()` から返しているクライアント ID | [`ServerSettings(client=...)`](oauth.md#a-pre-registered-client) |
| `client_metadata_url` | [同じ引数](oauth.md#a-client-id-metadata-document)（認可サーバーが `iss` をサポートしている場合にのみ使用） |
| `redirect_uris` | パスに [`{issuer_hash}`](oauth.md#redirect-uris) を含む `redirect_uri` |
| `scope="read write"` | `ServerSettings(scopes=["read", "write"])` |
| `logo_uri` など、`OAuthClientMetadata` のその他のフィールド | `registration_params={"logo_uri": ...}` |
| `select_scopes` | [`OAuthSteps.select_scopes`](oauth-customising.md#changing-a-step) |
| `generate_state` | `start_authorization(data=...)` |
| `validate_resource_url` | `ServerSettings(resource=...)` |
| `OAuthClientProvider` のサブクラス | [`OAuthSteps` のサブクラス](oauth-customising.md#changing-a-step) |

## デプロイ前の確認 {#before-you-deploy}

* **新しいリダイレクト URI を登録してください**。[クライアントを手動で登録した](oauth.md#a-pre-registered-client)場合や、[Client ID Metadata Document](oauth.md#a-client-id-metadata-document) を公開している場合は、そこに新しい URI を追加してください。URI を変更できない場合は、[固定のリダイレクト URI](oauth.md#a-fixed-redirect-uri) を参照してください。
* **プロキシと TLS の設定を渡してください**。OAuth リクエストは、別の HTTP クライアントを使うようになりました。`http_client_factory=lambda: httpx2.AsyncClient(...)` で設定してください。
* **[`OAuthError`](oauth.md#handling-errors) をキャッチしてください**。`OAuthFlowError` と、OAuth リクエストが送出していた `httpx2` の例外は、この例外に置き換わります。
* **[`SessionNotFoundError`](oauth.md#handling-errors) が発生したら再接続してください**。動的クライアント登録では、スコープの追加などのために、再サインイン時にクライアント ID が変わる場合があるようになりました。その結果、接続中の 2025 年世代のセッションが終了することがあります。
* **`http://` の URL がないか確認してください**。`localhost` などのループバックアドレスを除き、こうした URL には `ServerSettings` または `ClientCredentialsAuth` で `allow_insecure_http=True` の指定が必要です。認可サーバーが `http://` の場合は、`issuer` も設定してください。
* **各 MCP サーバーにサインインしてみてください**。SDK は、[PKCE への対応を公開していない](oauth-customising.md#servers-that-dont-advertise-pkce)認可サーバーを拒否します。

## ユーザーのサインイン状態を維持する {#keeping-users-signed-in}

MCP サーバーを信頼していて、保存済みのトークンを発行した認可サーバーもわかっている場合は、**`set_tokens`** でトークンを新しいストアにコピーできます。そうでない場合（ユーザーが自分で MCP サーバーを追加する場合など）は、もう一度サインインしてもらってください。

```python title="migrate.py" hl_lines="4 29"
--8<-- "docs_src/oauth_migration/tutorial009.py"
```

* `copy_tokens` は、ユーザーと MCP サーバーの組み合わせごとに一度ずつ呼び出してください。`auth` を取得するには、`BrowserAuth` の `.for_server(url)` か、`OAuthApp` の `.auth(url, user_id=...)` を呼び出してください。
* `ISSUER` は、トークンを発行した認可サーバーです。`discovery` から読み取らず、自分で設定してください。そうすれば、MCP サーバーが現在は別の認可サーバーを使っている場合に、`set_tokens` が `OAuthError` を送出します。この例では、別の発行者のものとして保存されたトークンとクライアントをスキップします。
* この例は、動的に登録されたクライアント向けです。クライアントを `ServerSettings` で指定している場合は、`client` を省略してください。
* `overwrite=False` を指定すると、新しいストアにすでにあるトークンはそのまま残ります。

リフレッシュトークンは一度しか使えないことがあります。そのため、トークンをコピーする前に従来のプロバイダーの使用をやめ、コピーした後は元のトークンを削除してください。

## まとめ {#recap}

* ユーザーが 1 人なら `BrowserAuth` を、多数なら `OAuthApp` を、ジョブやサービスには `ClientCredentialsAuth` を使ってください。
* Web アプリケーションでは、コールバックを待つ代わりに `AuthorizationRequiredError` をキャッチします。
* リダイレクト URI が変わるので、すべての登録先で更新してください。
* `set_tokens` でトークンをコピーしない限り、ユーザーはもう一度サインインする必要があります。
