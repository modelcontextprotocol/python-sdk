---
translation:
  sections: [a44904076ac54679, b82249c9c882e37a, a7422f48bdb124b6, 0dd44fa998d6fb6d, 2b0059a0560667d5, 64a2f2f450577faa, 6c1e542cf5e91956]
  tool: 1
---
# クライアントミドルウェア {#client-middleware}

**クライアントミドルウェア**は、`Client` が送信するリクエストと通知をラップする非同期関数です。エージェントフレームワークがクライアントを使って行うものも含め、すべての呼び出しのログ記録、承認、リトライに使えます。

MCP メッセージを対象に動作するため、どのトランスポートでも同じように使えます。HTTP ヘッダーを設定するには、**[クライアントのトランスポート](transports.md#bring-your-own-httpx2asyncclient)** を参照してください。サーバーについては、**[ミドルウェア](../advanced/middleware.md)** を参照してください。

!!! warning
    ミドルウェアは**暫定的**な機能です。2.x のマイナーリリースで変更される可能性があります。

## すべてのリクエストで会話 ID を送信する {#sending-a-conversation-id-with-every-request}

各リクエストがどの会話から来たのかを、サーバーのログで確認したいとします。呼び出しのたびに `meta=` を渡す代わりに、ミドルウェアで ID を追加してください。

```python title="client.py" hl_lines="12-14 18-19"
--8<-- "docs_src/client_middleware/tutorial001.py"
```

* `message.with_meta(...)` は、指定した `_meta` エントリを設定したメッセージのコピーを返します。サーバー側のツールは、これらのエントリを `ctx.request_context.meta` から読み取ります。
* `call_next(message)` はメッセージを送信し、結果を `dict` として返します。サーバーがエラーを返した場合、`call_next` は `MCPError` を送出します。
* ミドルウェアは呼び出し元タスクのコンテキスト変数を参照するため、複数の会話が並行していても、それぞれが自分の ID を送信します。

値に `None` を指定すると、エントリが削除されます。これは、サードパーティのサーバーに送りたくない `traceparent` など、SDK が追加するエントリにも使えます。

## ツールの実行前にユーザーに確認する {#asking-the-user-before-a-tool-runs}

呼び出すツールをモデルが選ぶ場合は、ユーザーが拒否できるようにしておくべきです。次のミドルウェアは、検索はそのまま通し、それ以外のすべてのツールについて確認を求めます。

```python title="client.py" hl_lines="19-25 29"
--8<-- "docs_src/client_middleware/tutorial002.py"
```

```text
Run 'order_book' with {'title': 'Dune'}? [y/N]
```

* `message` には `method` と `params` があり、フィールド名は実際に送受信されるものと同じです。
* ユーザーが拒否すると、`ask_first` は `call_next` を呼び出さないため、リクエストはサーバーに届きません。`call_tool` はエラーの結果を返し、それによって何が起きたかがモデルに伝わります。
* ユーザーが引数を編集できるようにするには、`dataclasses.replace(message, params=...)` を `call_next` に渡してください。
* [マルチラウンドトリップ（multi-round-trip）リクエスト](../handlers/multi-round-trip.md)では各ラウンドがミドルウェアを通るため、ユーザーはラウンドごとに 1 回確認を求められます。

## ネットワークエラーの後にリトライする {#retrying-after-a-network-error}

Streamable HTTP では、接続が切れたり拒否されたりして、リクエストが失敗することがあります。再送するには、`call_next` をもう一度呼び出してください。

```python title="client.py" hl_lines="18-25 30"
--8<-- "docs_src/client_middleware/tutorial003.py"
```

* [`keep_open_on_network_error=True`](index.md#network-errors) を渡してください。渡さないと、ミドルウェアがリトライする前に、ネットワークエラーでクライアント全体が閉じてしまうことがあります。
* リトライするのは、繰り返しても安全なリクエストだけにしてください。接続が切れる前にサーバーがツールを実行していた可能性があるため、`order_book` をリトライすると本を 2 冊注文してしまうおそれがあります。
* `subscriptions/listen` はリトライしないでください。サブスクライバーがイベントの取りこぼしに気づけないためです。

リストの先頭のミドルウェアが最も外側になり、リクエストを最初に、結果を最後に受け取ります。`middleware=[ask_first, retry]` とすれば、リトライの際にユーザーに再確認することはありません。すべてのステップは、**[ミドルウェアの順序](../advanced/extension-points.md#middleware-order)** に記載されています。

## キャッシュ {#caching}

**[キャッシュ](caching.md)** から結果が返される呼び出しでは、ミドルウェアは実行されません。そのため、直接または拡張機能によってミドルウェアが 1 つでも追加されると、キャッシュはデフォルトで無効になります。

キャッシュを有効にするには、`cache=CacheConfig()` を渡してください。`retry` との併用は安全ですが、同じ呼び出しでも結果が変わるようなミドルウェアとの併用は安全ではありません。たとえば、ミドルウェアが現在のユーザーの情報を追加する場合、あるユーザーが別のユーザーのキャッシュ済みの結果を受け取ってしまうことがあります。

## サーバーからの通知をフィルタリングする {#filtering-notifications-from-the-server}

クライアントが「受信する」通知を読み取るには、**[コールバック](callbacks.md)** を使ってください。コールバック、サブスクリプション、キャッシュに届く前に通知を変更または破棄するには、`middleware` リストに `NotificationFilter(fn)` を追加してください。

`fn` は、`message` を受け取る通常の `def` 関数です。メッセージそのもの、または変更したコピーを返すと配信されます。`None` を返すと破棄されます。

## まとめ {#recap}

* クライアントミドルウェアは `async (message, call_next) -> result` という形の関数で、`Client(middleware=[...])` のように渡します。
* `message.with_meta(...)` で、`_meta` エントリを追加、変更、削除できます。
* 独自の結果を返せば、リクエストの送信を止められます。`call_next` をもう一度呼び出せば、リトライできます。
* ミドルウェアを持つクライアントは、`CacheConfig` を渡した場合にだけキャッシュします。
* `NotificationFilter(fn)` は、サーバーからの通知を変更または破棄します。
