---
translation:
  sections: [0eaf37e097c20322, a6f7c72e30945644, ff99fab46ad6ec90, 6fd69059c55b635a, d48f63011585c294, a49f73607ba7d060]
  tool: 1
---
# 多数のユーザー向けの OAuth {#oauth-for-many-users}

Web アプリケーションは多数のユーザーに代わって MCP サーバーに接続し、ユーザーはそれぞれ自分のトークンを持ちます。

**`OAuthApp`** は、これらのトークンの取得、保存、リフレッシュを担当します。1 つ作成して、すべてのユーザーとすべての MCP サーバーに使います。

ユーザーが 1 人だけのスクリプトや CLI の場合は、**[OAuth](oauth.md)** を参照してください。

## Web アプリケーション {#a-web-application}

アプリケーションには 2 つのルートが必要です。この例の `tools` は MCP サーバーを呼び出しますが、先にユーザーの認可が必要な場合はリンクを返します。`callback` は、認可のあとにユーザーのブラウザーが戻ってくる場所です。

この例では Starlette を使っていますが、`OAuthApp` は Web フレームワークに依存しません。`signed_in` は、アプリケーション独自のセッションに置き換えてください。

```python title="app.py" hl_lines="15-19 31 35-37 44"
--8<-- "docs_src/oauth_many_users/tutorial001.py"
```

1. `oauth.auth()` は **`UserAuth`** を返します。これは、1 人のユーザーのアクセストークンを 1 つの MCP サーバーに送信します。`Client` はユーザーごとに用意してください。
2. ユーザーが使えるトークンを持っていない場合や、追加のスコープが必要な場合、リクエストは `AuthorizationRequiredError` を送出します。
3. `error.start_authorization()` は、ユーザーがアプリケーションを承認するための `url` を持つオブジェクトを返します。この URL は一度しか使えず、30 分で期限切れになります。リンクとして表示するか、フロントエンドで開いてください。**この URL へのリダイレクトで応答しないでください**。URL を決めるのは MCP サーバーなので、ルートが[オープンリダイレクト](https://datatracker.ietf.org/doc/html/rfc9700#section-4.11.1)になってしまいます。
4. 認可サーバーは、[`{issuer_hash}`](oauth.md#redirect-uris) に値が入った `redirect_uri` へブラウザーを遷移させます。そこで `finish_authorization()` がトークンを取得して保存します。

`data` は独自の JSON 値を入れられる省略可能な辞書で、あとから `result.data` として受け取れます。この例では、どのページに戻るかを覚えておくために使っています。

ユーザーがサインインを済ませるまで、リクエストやタスクを実行し続ける必要はありません。保留中の認可は**ストア**にあるため、ストアを共有していればどのプロセスでもコールバックを処理できます。すべてのプロセスに同じ[暗号化キー](oauth.md#the-encryption-key)を渡してください。

!!! warning
    `user_id` と `session_id` はアプリケーション独自のセッションから取得し、URL からは決して取得しないでください。SDK はこれらを使って、認可を完了しようとしているブラウザーが、認可を開始したブラウザーと同じであることを確認します。

`OAuthApp` は、`BrowserAuth` と同じ `client_metadata_url` と `server_settings` を受け取ります。[クライアント ID の取得](oauth.md#getting-a-client-id)を参照し、その他の例外については[エラーの処理](oauth.md#handling-errors)を参照してください。

## 接続と接続解除 {#connecting-and-disconnecting}

設定ページには、MCP サーバーごとにボタンを置くのが一般的です。`oauth.auth()` が返す `UserAuth` には、状態の表示、接続、接続解除のためのメソッドがあります。

```python title="settings.py" hl_lines="7 12 17"
--8<-- "docs_src/oauth_many_users/tutorial002.py"
```

* `status()` はストアを読み取るだけなので、トークンが取り消されていても、リフレッシュに失敗するまでは検知できません。`"expired"` は、トークンをリフレッシュできず、ユーザーがもう一度認可する必要があることを意味します。
* `start_authorization()` は、リクエストの失敗を待たずにフローを開始します。リダイレクトはせず、その URL をページに返してください。ブラウザーは同じコールバックルートに戻ってきます。
* `delete_tokens()` はトークンを削除し、認可サーバーにその取り消しを要求します。

リクエストに追加のスコープが必要な場合、MCP サーバーはそのスコープを**チャレンジ**に列挙しますが、SDK はチャレンジを保存しません。あとで「再接続」ボタンからそれらのスコープを要求するには、`AuthorizationRequiredError` の `challenge`（Pydantic モデル）を自分のサーバーに保存しておき、`auth.start_authorization(challenge, session_id=...)` を呼び出してください。

ユーザーが 1 つの MCP サーバーに複数のアカウントを持っている場合は、`oauth.auth(url, user_id=user_id, account="work")` のように、それぞれにラベルを付けてください。トークンはアカウントごとに別々です。

## ストアの作成 {#writing-a-store}

`FileOAuthStore` は、1 台のマシン上のプロセスで使えます。マシンが複数ある場合は、トークンをデータベースに保存してください。

**`OAuthStore`** は、文字列を保存するキーバリューストアです。次の 2 つの非同期メソッドを持つクラスを書き、そのインスタンスを `store=` に渡してください。

* `get(key)` は最新の値を返します。値が存在しないか期限切れの場合は、`None` を返します。キャッシュやレプリカからは読み取らないでください。
* `compare_and_set(key, expected, value, ttl)` は、`get` が `expected` を返す状態のときにだけ `value` を書き込み、書き込んだかどうかを返します。`value` が `None` の場合はキーを削除します。`ttl` は期限切れになるまでの秒数で、無期限の場合は `None` です。

この例では、`str(key)` をキーとして値を SQL テーブルに保存します。`fetch_value` は自分で用意してください。これは、データベースライブラリで SQL 文を 1 つ実行してコミットし、結果に含まれる単一の値または `None` を返す関数です。

```python title="store.py" hl_lines="27 30"
--8<-- "docs_src/oauth_many_users/tutorial003.py"
```

あるユーザーのトークンをリフレッシュするプロセスを一度に 1 つだけにするため、比較と書き込みは**アトミック**でなければなりません。この例では、読み取ったあとに行が変更されていない場合にだけ書き込みます。

値にはトークンが含まれており、SDK は値を暗号化せずにストアへ渡すため、この例では値を暗号化しています。暗号化キーは `Fernet.generate_key()` で一度だけ作成し、すべてのプロセスに同じものを渡してください。同じ値でも暗号化するたびに結果が変わるので、`expected` は復号した値と比較してください。

期限切れの行は、ときどき削除してください。

## 信頼できないサーバー {#servers-you-dont-trust}

ユーザーが独自の MCP サーバーを追加できる場合、アプリケーションがどの URL にリクエストを送るかは、そのサーバーが決めることになります。こうしたリクエストは、プライベートアドレスをブロックする**エグレスプロキシ**経由で送信してください。

```python title="app.py" hl_lines="16 22"
--8<-- "docs_src/oauth_many_users/tutorial004.py"
```

プロキシは両方の HTTP クライアントに設定してください。一方は `OAuthApp` が OAuth リクエストに使い、もう一方はトランスポートが MCP リクエストに使います。

プロキシを使っても、サーバーがどのトークンを要求できるかは制限されません。これについては、[MCP サーバーが決めること](oauth.md#what-the-mcp-server-chooses)を参照してください。

## まとめ {#recap}

* `OAuthApp` を 1 つ作成し、ユーザーと MCP サーバーの組み合わせごとに `oauth.auth(url, user_id=...)` を呼び出してください。
* `AuthorizationRequiredError` を捕捉し、`start_authorization()` で得た URL へのリンクをユーザーに表示してください。
* リダイレクト URI では、アプリケーション独自のサインインで得たユーザーとセッションを渡して `finish_authorization()` を呼び出してください。
* `status()` でユーザーが接続済みかどうかを確認でき、`delete_tokens()` で接続を解除できます。
* ストアに必要なメソッドは、`get` とアトミックな `compare_and_set` の 2 つです。
* ユーザーが独自のサーバーを追加する場合は、エグレスプロキシを使ってください。

サーバーごと、またはクライアント企業ごとに異なる設定については、**[OAuth のカスタマイズ](oauth-customising.md)**を参照してください。
