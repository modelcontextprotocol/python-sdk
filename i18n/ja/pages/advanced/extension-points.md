---
translation:
  sections: [3915ee81a7a7cafa, 42288e2fbd9043b3, d42ec9bbba09d71b, 82cfd88f5a321655]
  tool: 1
---
# 拡張ポイント {#extension-points}

**拡張ポイント**とは、別のパッケージからクライアントやサーバーに動作を追加できるようにする公開 API です。[SEP-3371](https://github.com/modelcontextprotocol/modelcontextprotocol/pull/3371) では、登録、カスタムメソッド、ミドルウェアの 3 つが定義されています。

SDK はクライアントとサーバーの両方の役割で SEP-3371 を実装していますが、[いくつかの違い](#differences-from-the-sep)があります。例については、**[拡張機能を使う](extensions.md)** と **[拡張機能を書く](writing-extensions.md)** を参照してください。

| | サーバー | クライアント |
| --- | --- | --- |
| **登録** | | |
| 拡張機能を有効にする | `MCPServer(extensions=...)`、`apply_extensions()` | `Client(extensions=...)` |
| 拡張機能のケイパビリティを宣言する | `identifier`、`settings()` | `identifier`、`settings()` |
| 依存関係を宣言する | `requires_extensions`、`requires_capabilities` | `requires_extensions`、`requires_capabilities` |
| 登録済みの拡張機能の一覧を取得する | `server.extensions`、`on_extensions_registered()` | `client.extensions`、`on_extensions_registered()` |
| 接続相手のケイパビリティを読み取る | `ctx.session` の `client_capabilities` | `client.server_capabilities` |
| **カスタムメソッド** | | |
| 処理する | `methods()` 内の `Method.server_binding()`、`Server.add_method()` | `notifications()` 内の `Method.client_binding()` |
| 送信する | `ctx.session.notify()` | `client.request()`、`client.notify()` |
| **ミドルウェア** | | |
| アプリケーションから追加する | `MCPServer(middleware=...)`、`server.middleware` | `Client(middleware=...)` |
| 拡張機能から追加する | `middleware_layers()` | `middleware_layers()` |
| クライアントのメッセージをラップする | `MethodMiddleware`、`async (ctx, call_next)` | `async (message, call_next)` |
| サーバーの通知をラップする | `OutgoingMiddleware` | `NotificationFilter` |

## 暫定 API {#provisional-apis}

**暫定** API は、2.x のマイナーリリースで変更される可能性があります。ミドルウェアは暫定です。また、SEP-3371 のステータスが Final になるまでは、次の API も暫定です。

* `Method`、`client.request()`、`client.notify()`、`ctx.session.notify()` および `Method` を受け取るその他すべての呼び出し
* `apply_extensions`、`ResourceProvider`、`MCPServer.extensions`、`ctx.extension_state()`、`ctx.with_meta()`、`client.extension()`
* 拡張機能の `extension_lifespan`、`requires_extensions`、`requires_capabilities`、`on_extensions_registered`

このうち一部には、安定版の代替手段があります。

| 目的 | 使うもの |
| --- | --- |
| カスタムリクエストを処理する | `methods()` から返す `MethodBinding(name, params_type, handler)` |
| カスタムリクエストを送信する | `client.session.send_request()` と `Request` のサブクラス |
| クライアントでカスタム通知を処理する | `notifications()` から返す `NotificationBinding` |
| サーバーでツール呼び出しの前後にコードを実行する | `Extension.intercept_tool_call()` のオーバーライド |

## ミドルウェアの順序 {#middleware-order}

どちらの側でも、まずアプリケーションのミドルウェアがリストの順に実行されます。続いて各拡張機能のミドルウェアが `extensions=[...]` の順に実行され、同じ拡張機能の中ではその拡張機能のリストの順に従います。結果、エラー、サーバーの通知は逆順に通過します。依存関係は順序に影響しません。

クライアントがリクエストを送信するときの流れは次のとおりです。

1. クライアントがキャッシュを確認し、パラメーターをシリアライズして、トレースコンテキストを含む自身の `_meta` エントリを追加します。
2. アプリケーションのミドルウェアが実行されます。
3. 拡張機能のミドルウェアが実行されます。
4. クライアントがリクエスト ID、進捗トークン、HTTP ヘッダーを追加し、リクエストを送信します。
5. 結果がミドルウェアを通って戻り、その後クライアントが結果を検証します。

サーバーがリクエストを受信したときの流れは次のとおりです。

1. トランスポートが認可を確認し、JSON-RPC メッセージを解析します。
2. SDK の組み込みミドルウェアが実行され、続いてアプリケーションのミドルウェアが実行されます。
3. サーバーがハンドラーを見つけ、パラメーターを検証します。
4. 拡張機能のミドルウェアが実行されます。
5. `intercept_tool_call` フックまたはリソースプロバイダーが実行され、続いてハンドラーが実行されます。
6. 結果が拡張機能のミドルウェアを通って戻ります。その後、サーバーが結果を検証してシリアライズし、アプリケーションのミドルウェアを通して返します。

2 つの拡張機能の間で独自のミドルウェアを実行するには、1 つ目の拡張機能をサブクラス化し、`middleware_layers()` から `[*super().middleware_layers(), your_middleware]` を返してください。

1 つのリクエストのレスポンスストリーム上では、メッセージの順序が保たれます。サーバーは別々のリクエストや通知を並行して処理するため、それぞれのハンドラーが開始される順序は決まっていません。

## SEP との違い {#differences-from-the-sep}

拡張機能に特に影響しやすい違いは次のとおりです。

* ツール名やリソース URI がすでに登録されている場合、`MCPServer` はエラーを送出せずに警告をログに記録し、最初に登録されたものを残します。ツールとリソースにはプレフィックスを付けてください。
* `NotificationFilter` は同期的に動作し、`call_next` がありません。カスタム通知が届いたときに何かを `await` するには、`Method.client_binding()` を使ってください。
* SDK が送信する `notifications/cancelled` は、クライアントのミドルウェアには渡されません。キャンセルされたリクエストの後処理をするには、`call_next` を `try`/`finally` で囲んでください。
* コアのリクエストと結果では、SDK は値が `null` の `_meta` エントリを取り除きます。エントリがない場合と `null` の場合は、同じように扱ってください。
