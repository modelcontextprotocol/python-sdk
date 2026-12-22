---
translation:
  sections: [07968345fdc0b84e, 4ea8416db9efa0dc, 336a7b4c5d0a4578, c6d338e9b9509bef, 19f961d60f3f6840]
  tool: 1
---
# キャンセル {#cancellation}

クライアントは呼び出しを途中で諦めることがあります。ユーザーが停止ボタンを押した場合や、タイムアウトの時間が切れた場合です。

そのとき、SDK は**ハンドラーをキャンセルします**。ハンドラーが待機している `await` が例外を送出し、関数は巻き戻され、戻り値は何も送信されません。ほとんどのハンドラーでは、これについて何もする必要はありません。

対応が必要なのは 2 種類です。クリーンアップするものがあるハンドラーと、通常の `def` で書かれたハンドラーです。

## `async def` ツールでクリーンアップする {#clean-up-in-an-async-def-tool}

クリーンアップは `finally` に書いてください。

```python title="server.py" hl_lines="23 26-28"
--8<-- "docs_src/cancellation/tutorial001.py"
```

* `finally` は、ツールがどのように終了しても実行されます。値を返した場合も、例外を送出した場合も、キャンセルされた場合もです。
* `await` が必要なクリーンアップには `shield=True` が必要です。キャンセルされたハンドラーでは、以降の `await` もすべて例外を送出するため、シールドがなければ `release_hold` は最初の行で止まってしまいます。
* シールドされたブロックは何からもキャンセルできないので、制限時間を設定してください。ここでは `5` 秒です。

!!! tip
    `except` ではなく `finally` を使ってください。クリーンアップが終わったあとも、キャンセルは上位へ伝わり続ける必要があります。`finally` ならそれができます。

## 通常の `def` ツールで早めに停止する {#stop-early-in-a-plain-def-tool}

通常の `def` ツールはスレッドで実行され、スレッドを外部から中断する手段はありません。ツールの側から確認する必要があります。

```python title="server.py" hl_lines="22 25-26"
--8<-- "docs_src/cancellation/tutorial002.py"
```

* `anyio.from_thread.check_cancelled()` は、呼び出しが有効な間は何もせず、キャンセルされたあとは例外を送出します。作業の区切りごとに呼び出してください。
* ここでもクリーンアップは `finally` に書きます。スレッド内では何も await しないので、シールドは不要です。
* 一度も確認しない `def` ツールは最後まで実行され、その結果は破棄されます。

## 適用される範囲 {#where-it-applies}

プロンプトとリソースの関数も、ツールとまったく同じようにキャンセルされます。

stdio でも Streamable HTTP でも同じように動作します。この SDK の `Client` で呼び出しを諦めるとは、`call_tool` を await しているタスクをキャンセルするか、`read_timeout_seconds` が切れるのに任せることです。

!!! warning
    Streamable HTTP の 2 つのオプションでは、キャンセルがハンドラーに伝わりません。`2026-07-28` の接続での `json_response=True` と、レガシー接続での `stateless_http=True` です。この場合、クライアントが何をしても、ハンドラーは最後まで実行されます。

JSON レスポンスを使いながらキャンセルも有効にするには、`json_cancel_on_disconnect=True` を追加してください。

```python
mcp.run(transport="streamable-http", json_response=True, json_cancel_on_disconnect=True)
```

## まとめ {#recap}

* クライアントが呼び出しを諦めると、SDK はハンドラーをキャンセルします。ツール、プロンプト、リソースのいずれも対象です。
* `async def`：`finally` でクリーンアップし、await を伴うクリーンアップは `anyio.move_on_after(seconds, shield=True)` の中に置いてください。
* 通常の `def`：作業の区切りごとに `anyio.from_thread.check_cancelled()` を呼び出してください。そうしないと、ツールは最後まで実行されます。クリーンアップは通常の `finally` でできます。
* `json_response=True`（モダンな接続）と `stateless_http=True`（レガシー接続）は、キャンセルを無効にします。モダンな接続では、`json_cancel_on_disconnect=True` で再び有効にできます。

進捗とキャンセルは、実行中のツールとその「呼び出し側」との間のやり取りです。サーバーを運用する「自分」に向けてツールが記録するログは別のチャネルで、それが **[ロギング](logging.md)** です。
