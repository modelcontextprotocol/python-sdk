---
translation:
  sections: [0cca7ca283e95b40, 59b883c1363f6d63, 812b414557fb0c35, 6859e3451a3d025a, a7bfc888bd48be8f, dec1de370098f8d0, c26345c1fea6dad5, a71241e595dae604, e2e37abf718ac775]
  tool: 1
---
# ミドルウェア {#middleware}

**ミドルウェア**とは、サーバーが受け取るすべてのメッセージを包み込む 1 つの非同期関数です。

`async (ctx, call_next)` の形で書き、`server.middleware` に追加します。型付きのパラメーターと結果を使って 1 つのメソッドを包むには、[`MethodMiddleware` をサブクラス化](#showing-different-tools-to-different-users)してください。クライアントについては、**[クライアントミドルウェア](../client/middleware.md)**を参照してください。

!!! warning
    ミドルウェアのリストは、ソース上で**暫定（provisional）**とマークされています。シグネチャやセマンティクスは 2.x のマイナーリリースで変わる可能性があります。

`MCPServer` は構築時にこのリストを受け取り（`MCPServer(name, middleware=[...])`）、`mcp.middleware` として公開します。低レベルの `Server` も同じリストを `server.middleware` として公開します。一部の例では低レベルの `Server` を使います。`Server(name, on_call_tool=...)` に馴染みがなければ、先に**[低レベルの Server](low-level-server.md)** を読んでください。

## 計時ミドルウェア {#a-timing-middleware}

サーバー 1 つ、ツール 1 つ、そして各メッセージにかかった時間をログに出すミドルウェア 1 つです。

```python title="server.py" hl_lines="39-45 49"
--8<-- "docs_src/middleware/tutorial001.py"
```

* `ctx` はハンドラーが受け取るのと同じ `ServerRequestContext` です。`ctx.method` は生のメソッド文字列、`ctx.params` はバリデーション**前**の生のパラメーターです。
* `call_next(ctx)` はチェーンの残り、つまりバリデーション、ハンドラーの検索、ハンドラー本体を実行します。返ってきたものをそのまま返せば、レスポンスには手が加わりません。
* `try`/`finally` は意図的なものです。ハンドラーが例外を送出しても計時されます。失敗は `call_next` から出てくる例外としてミドルウェアに届くからです。
* `server.middleware.append(...)` で登録します。リストは外側から順に実行されるので、`middleware[0]` が通信路に最も近いミドルウェアです。

### 試してみる {#try-it}

クライアントを接続し、ツールを一覧し、1 つ呼び出してください。ログには **3 行**出ます。

```text
server/discover took 18.3 ms
tools/list took 0.1 ms
tools/call took 0.1 ms
```

呼び出しは 2 回なのに、行は 3 つです。最初の行は `server/discover`、つまり何かを要求する前に、クライアントが接続をセットアップするために送ったリクエストです。

ここがポイントです。ミドルウェアは受信する**すべての**メッセージを包みます。

* 接続のセットアップ。`server/discover`、あるいはレガシーセッションでは `initialize` と `notifications/initialized` です。
* サーバーに届くすべてのリクエストとすべての通知。通知の場合は `ctx.request_id is None` であり、`call_next(ctx)` は `None` を返し、何を返しても破棄されます。（`2026-07-28` の Streamable HTTP では、通知がサーバーに届くのは、その通知が [`Method`](writing-extensions.md#sending-notifications) として登録されている場合だけです。）
* サーバーにハンドラーがないメソッドでさえ対象です。`call_next` は `MCPError(-32601, "Method not found")` を送出し、それがミドルウェアを「通り抜けて」クライアントへ向かいます。

## 同時実行数の上限 {#a-concurrency-cap}

ミドルウェアは必ずしも `call_next(ctx)` を呼ぶ必要はありません。代わりに `MCPError` を送出すると、そのメッセージ 1 つが**拒否**されます。接続は維持され、次のメッセージは通ります。

たとえば、検索のたびに 4 本の接続プールから接続を 1 本占有するとします。このミドルウェアは、ツール呼び出しを同時に 4 つまで実行させ、5 つ目は拒否します。

```python title="server.py" hl_lines="15-16 40-55 59"
--8<-- "docs_src/middleware/tutorial002.py"
```

* 数えるのは `tools/call` だけなので、ツール呼び出しを拒否している間も、サーバーは `server/discover` と `tools/list` に応答し続けます。
* MCP は「サーバーがビジー」を表すエラーコードを定義していないので、`SERVER_BUSY` はこのサーバー独自のものです。
* 拒否すると、サーバーが過負荷であることがクライアントにすぐ伝わります。呼び出し側を待たせたい場合は、代わりに `call_next(ctx)` を `anyio.CapacityLimiter` で囲んでください。

送出した `MCPError` は、モデルではなくクライアントアプリケーションに届きます。モデルにメッセージを読ませたい場合は、代わりに `is_error=True` のツール結果を返してください。これは下で説明する**応答する**にあたります。

## ユーザーごとに異なるツールを見せる {#showing-different-tools-to-different-users}

たとえば、買い物客とスタッフが同じサーバーを使っていて、`restock` の表示と呼び出しはスタッフだけに限りたいとします。

`MethodMiddleware` をサブクラス化してください。このクラスにはメソッドごとに**フック**があり、パラメーターと結果には型が付いています。次の 2 つのフックは、呼び出し側の[アクセストークン](../run/authorization.md#the-callers-identity)に `staff` スコープがあるかどうかを調べます。

```python title="server.py" hl_lines="18 25-28 36-39 42"
--8<-- "docs_src/middleware/tutorial004.py"
```

* 一覧はユーザーごとに異なるので、`on_list_tools` は `cache_scope` を `"private"` に設定します。これで、[共有キャッシュ](../client/caching.md)が、あるユーザーの一覧を別のユーザーに返すのを防げます。
* クライアントは一覧にないツールも呼び出せるので、`on_call_tool` でもチェックします。`ToolError` はツールの中でしか機能しないため、このフックはエラー結果を返します。
* **[認可](../run/authorization.md)**を設定するまでは、どの呼び出し側もトークンを持たないので、全員に `search_books` だけが表示されます。

プロンプトとリソースにもフックがあります。どのフックでも、`params` や結果を編集したり、独自の結果を返したり、`MCPError` を送出して拒否したりできます。

| 機能 | フック |
| --- | --- |
| ツール | `on_list_tools`、`on_call_tool` |
| プロンプト | `on_list_prompts`、`on_get_prompt` |
| リソース | `on_list_resources`、`on_list_resource_templates`、`on_read_resource` |
| 補完 | `on_completion` |
| サブスクリプション | `on_subscriptions_listen` |

!!! warning
    呼び出し側が読み取れる URI や渡せる引数を制限するには、ハンドラーの中でチェックしてください。`MCPServer` は、どちらもミドルウェアの実行後にデコードするからです。フックで `files://payroll.csv` をブロックしても、`files://payroll%2Ecsv` は通ってしまいます。

## ツール結果のサイズを制限する {#limiting-the-size-of-tool-results}

範囲の広い検索を 1 回するだけで、モデルのコンテキストウィンドウを埋め尽くすほどのテキストが返ることがあります。すべてのツールに共通の上限を設けるには、`on_call_tool` で結果をチェックしてください。

```python title="server.py" hl_lines="14-20 23"
--8<-- "docs_src/middleware/tutorial005.py"
```

`Book` を検索すると 10,000 件のタイトルすべてに一致するので、モデルはエラーを受け取り、クエリを絞り込んで試し直せます。

`isinstance` のチェックがあるのは、ツール呼び出しが `InputRequiredResult` や、拡張機能の `Result` を返すこともあるからです。`on_get_prompt` と `on_read_resource` にも同様のチェックが必要です。

!!! warning
    メールアドレスを伏せるときなど、結果を置き換えるのではなく編集する場合は、`content` と `structured_content` の両方を変更してください。ツールの出力は両方に入っています。

## ユーザーがアクセス権を失ったら通知を止める {#stopping-notifications-when-a-user-loses-access}

`subscriptions/listen` のストリームは、何時間も開いたままになることがあります。[ストリームを開くとき](../handlers/subscriptions.md#deciding-who-may-watch)にしか権限をチェックしないと、リソースへのアクセス権を失ったユーザーにも、そのリソースが変更されるたびに通知が届き続けます。

通知を送る前に毎回チェックするには、`OutgoingMiddleware` を追加してください。

```python title="server.py" hl_lines="17-20 23"
--8<-- "docs_src/middleware/tutorial003.py"
```

`subject` にユーザー名を入れるトークンベリファイアーを使って[認可](../run/authorization.md)を設定すると、Alice と Bob はどちらもレポートをサブスクライブできます。`READERS` から Bob を外すと、次の売り上げは Alice にだけ通知されます。

* `check_access` は、サーバーがリクエストの結果より前に送る各メッセージを受け取ります。サブスクリプションのイベント、進捗の更新、カスタム通知がこれにあたります。`message.context` はそのリクエストの `ctx` です。
* `call_next(message)` が通知を送信します。これを呼ばずに戻ると通知は破棄され、ストリームは開いたままです。
* `get_access_token()` は、サブスクライバーがストリームを開いたときに使ったトークンを返します。そのスコープは古くなっている可能性があるので、`can_read` はユーザーの現在の権限を調べます。

## ミドルウェアの中でできること {#what-you-can-do-inside-one}

`(ctx, call_next)` 関数でできることは 4 つあります。ためらうべき度合いが小さいものから順に並べます。

* **観察する。** 時間を計る、数える、ログに出す。上の計時ミドルウェアがこれです。
* **拒否する。** `call_next(ctx)` を呼ぶ「代わりに」`MCPError` を送出すると、そのメッセージ 1 つに JSON-RPC エラーで応答します。接続は維持され、次のメッセージは通ります。上の同時実行数の上限がこれです。サーバーが呼び出し側ごとに `subscriptions/listen` を制御するのもこの方法です。サブスクリプションのページの**[誰が監視できるかを決める](../handlers/subscriptions.md#deciding-who-may-watch)**で順を追って説明しています。
* **書き換える。** `ctx` はデータクラスです。`await call_next(dataclasses.replace(ctx, params=...))` とすると、クライアントが送ったものとは異なるパラメーターをチェーンの残りに渡せます。`_meta` を変更するには、代わりに `ctx.with_meta({key: value})` を渡してください。値を `None` にすると、そのエントリは削除されます。`initialize` は決して書き換えないでください。クライアントが受け取る結果は書き換えたパラメーターから組み立てられますが、サーバーは元の通信路上のパラメーターから接続状態を確定します。両者が、ネゴシエートした内容について食い違ったままハンドシェイクを終える可能性があります。
* **応答する。** `call_next(ctx)` を呼ばずに結果を返すと、それがレスポンスとしてクライアントへ送られます。`call_next` が渡してくるのは完成した送信形式であり、パイプラインは返したものに一切手を加えないので、エンベロープ全体が自分の責任になります。2026 年世代の接続ではこれに `serverInfo` の `_meta` スタンプが含まれます。SDK はハンドラーの結果にはこれを付けますが、ミドルウェアが返すものには付けません。

!!! check
    `initialize` もミドルウェアが包むものの 1 つであり、ミドルウェアはそのための「唯一の」フックです。`add_request_handler` で乗っ取ろうとすると、SDK は拒否します。

    ```text
    ValueError: 'initialize' is handled by the server runner and cannot be overridden;
    use Server.middleware to observe or wrap initialization
    ```

!!! warning
    `initialize` はインラインで処理されます。ミドルウェアチェーンが返るまで、サーバーはそれ以上の受信メッセージを読みません。そのため、`initialize` の処理中にサーバーからクライアントへのリクエスト（`ctx.session.send_request(...)` やエリシテーション（elicitation））を await すると、**接続がデッドロックします**。待っているレスポンスは決して読まれないからです。送りっぱなしの通知は問題ありません。

## デフォルトで有効な唯一のミドルウェア {#the-one-middleware-that-ships-on-by-default}

どのサーバーのリストにも、すでにミドルウェアが 1 つ載っています。すべてのメッセージに対して OpenTelemetry のスパンを発行するミドルウェアです。自分で追加する必要はなく、ほとんどの場合は意識することもありません。エクスポーターをインストールするまでは何もしません。専用のページがあります。**[OpenTelemetry](../run/opentelemetry.md)** を参照してください。

!!! info
    ASGI ミドルウェアを書いたことがあれば、この形はもう知っています。Starlette の `(scope, receive, send)` が `(ctx, call_next)` になり、トランスポートの「後」で、生の HTTP リクエストではなくデコード済みのメッセージに対して動きます。2 つは組み合わせられます。`streamable_http_app()` 上の Starlette ミドルウェアは HTTP を見て、こちらは MCP を見ます。

## まとめ {#recap}

* ミドルウェアは `async (ctx, call_next) -> result` です。`MCPServer(middleware=[...])` として渡すか（または `mcp.middleware` に追加し）、低レベルの `Server` では `server.middleware` に追加します。
* サーバーに届く**すべての**受信メッセージ（`server/discover`、`initialize`、リクエスト、通知、未知のメソッド）を包み、外側から順に実行されます。
* 型付きのパラメーターと結果を使って 1 つのメソッドを包むには、`MethodMiddleware` をサブクラス化します。
* `ctx.request_id is None` で、通知とリクエストを見分けます。
* `call_next` を呼ぶ代わりに例外を送出すると、メッセージを 1 つ拒否できます。接続は維持されます。
* `OutgoingMiddleware(fn)` は、ハンドラーが結果より前に送るメッセージを包みます。
* 拡張機能のミドルウェアは、自分で追加したミドルウェアの内側で実行されます。すべてのステップは**[ミドルウェアの順序](extension-points.md#middleware-order)**に載っています。
* SDK 自身の OpenTelemetry トレースもミドルウェアであり、すでにリストに載っています。**[OpenTelemetry](../run/opentelemetry.md)** を参照してください。
* ミドルウェアは暫定です。2.x のマイナーリリースで変わる可能性があります。

リクエストを包むものはこれですべてです。**[認可](../run/authorization.md)**は、そもそもそのリクエストを実行させるかどうかを決めるものです。
