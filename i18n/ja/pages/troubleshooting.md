---
translation:
  sections: [3d58228e81b99543, e651736db1e5e6b7, ef9ccfa6e48eff7e, 17d61fad0a50d62b, 2938cd3e40caa7a5, 8a6e351ec756904d, 137454d469c867f5, fcf984fa0615ed11, c5f3ecb92cff4302, 41126fa9c4fe432f, 84d341ba3171984d, 4d45df89fe104f1a, ebbed3449c499db4, aa7e535076d8e278, 81ef1a8a63242bd7, 30fd31be74169d9a, 1e384f1728234e4b, c2dc3b1007d2e987, 0501f971f60f7238, d6eabf60cc366341, f798e815252852c2, 0cba47bae78d04eb, cf10439777b5605f]
  tool: 1
---
# トラブルシューティング {#troubleshooting}

このページの見出しはすべて、SDK が出すエラーの文字列そのままです。その下に、エラーの意味と一手で済む直し方を書いてあります。トレースバックの最後の行（またはサーバーログ）をブラウザーのページ内検索で探し、該当する項目だけを読んでください。

いくつかの項目は、次の 1 つのサーバーを相手に動かしています。ツールが 1 つとテンプレート付きリソースが 1 つあり、どちらも知らない都市を渡されると例外を送出します。

```python title="server.py"
--8<-- "docs_src/troubleshooting/tutorial001.py"
```

それらの項目は `http://localhost:8000/mcp` でこのサーバーにアクセスするので、HTTP で起動したままにしておいてください。

```console
uv run mcp run server.py --transport streamable-http
```

このページで引用しているエラーは本物です。SDK 自身のテストスイートが、そのすべてを再現しています。

## `ModuleNotFoundError: No module named 'mcp.server.fastmcp'` {#modulenotfounderror-no-module-named-mcpserverfastmcp}

このコードは、この SDK の v1 向けに書かれていますが、インストールされているのは v2 です。v2 では `FastMCP` が `MCPServer` に改名されました。

自分のコードなら、インポートとクラス名を変更してください。

```python
from mcp.server import MCPServer

mcp = MCPServer("Weather")
```

v2 のその他の変更点は **[移行ガイド](migration.md)** に一覧があります。

コードを変更せずに動かしたい場合は、`uv add "mcp<2"` または `pip install "mcp<2"` で v1 をインストールしてください。他人のサーバーを `uvx` で起動している場合は、`--with` を追加します。

```console
uvx --with "mcp<2" <package>
```

## `ExceptionGroup: unhandled errors in a TaskGroup (1 sub-exception)` {#exceptiongroup-unhandled-errors-in-a-taskgroup-1-sub-exception}

これは MCP のエラーではありません。anyio のノイズであり、本当のエラーは貼り付けたトレースバックの**最後の行**にあります。

`Client.__aenter__` はタスクグループを開始します。anyio はタスクグループから抜けていくものをすべて `ExceptionGroup` に包むので、`async with Client(...)` ブロックから抜け出した例外は、[`OAuthError`](client/oauth.md#handling-errors) を除いて「すべて」この形で届きます。

```python
async def main() -> None:
    async with Client("http://localhost:8000/mcp") as client:
        await client.read_resource("weather://Atlantis")
```

```text
  + Exception Group Traceback (most recent call last):
  |   ...
  | ExceptionGroup: unhandled errors in a TaskGroup (1 sub-exception)
  +-+---------------- 1 ----------------
    | Exception Group Traceback (most recent call last):
    |   ...
    | ExceptionGroup: unhandled errors in a TaskGroup (1 sub-exception)
    +-+---------------- 1 ----------------
      | Traceback (most recent call last):
      |   ...
      | mcp.shared.exceptions.MCPError: No forecast for 'Atlantis'.
      +------------------------------------
```

これに対してやることは 2 つです。

1. **一番下を読む。** 失敗の正体は `MCPError: No forecast for 'Atlantis'.` です。「その」文字列をこのページで探してください。
2. **ブロックの内側で捕まえる。** `ExceptionGroup` が現れるのは、例外が `async with` から「抜け出した」ときだけです。内側で捕まえれば、同じ失敗は素の `MCPError` であり、グループはどこにもありません。

```python
async def main() -> None:
    async with Client("http://localhost:8000/mcp") as client:
        try:
            await client.read_resource("weather://Atlantis")
        except MCPError as e:
            print(e)  # No forecast for 'Atlantis'.
```

!!! tip
    「接続」中の失敗（間違った URL、起動していないサーバー、このページの後ろに出てくる `421`）は `async with` そのものから抜け出すので、捕まえるための「内側」がありません。その場合は、グループの一番下を読んでください。

## `RuntimeError: Client must be used within an async context manager` {#runtimeerror-client-must-be-used-within-an-async-context-manager}

`Client(...)` はオブジェクトを組み立てるだけです。`async with` に入るまで何も接続しないので、どのメソッドも拒否します。

```python
async def main() -> None:
    client = Client("http://localhost:8000/mcp")
    tools = await client.list_tools()  # RuntimeError
```

中に入ってください。`__aenter__` が接続です。

```python
async def main() -> None:
    async with Client("http://localhost:8000/mcp") as client:
        tools = await client.list_tools()
```

`__aexit__` が切断です。だからこそ、呼び忘れる `client.close()` というものが存在しません。**[テスト](get-started/testing.md)** は、まさにこのパターンの上に組み立てられています。

## `RuntimeError: Attempted to exit cancel scope in a different task than it was entered in` {#runtimeerror-attempted-to-exit-cancel-scope-in-a-different-task-than-it-was-entered-in}

あるタスクが開いた `Client` を、別のタスクが閉じました。あるいは、閉じないままだったので、Python が代わりに後片付けをしようとしました。

開いている `Client` は anyio のタスクグループを保持しており、これには 2 つの規則が伴います。クライアントを「呼び出す」ことはどのタスクからでもできますが、**閉じるのは開いたタスクでなければなりません**。また、複数のクライアントを開いたタスクは、**開いたときと逆の順序で**閉じます。この 2 つ目の規則を破ると、次のエラーが出ます。

```text
RuntimeError: Attempted to exit a cancel scope that isn't the current tasks's current cancel scope
```

同じ規則は、`ClientSession` にも、`stdio_client` などのトランスポートにも当てはまります。

よくある原因は、`AsyncExitStack` や `__aenter__()` を使って自作した `connect()` と `close()` のペアです。`connect()` を `asyncio.gather()` 経由で実行したり、`close()` とは別の Web リクエストで実行したりすると、タスクが 2 つに分かれます。

このペアを、クライアントを使うコードを囲む 1 つの `async with` に置き換えてください。Web アプリなら、その場所はライフスパンです。

```python
async def main() -> None:
    url = "http://localhost:8000/mcp"
    async with Client(url) as first, Client(url) as second:
        await first.call_tool("forecast", {"city": "London"})
        await second.call_tool("forecast", {"city": "Cairo"})
```

クライアントを個別に開いたり閉じたりする必要がある場合は、それぞれに専用のタスクを用意してください。

```python title="client.py" hl_lines="14-17 31-32 35"
--8<-- "docs_src/troubleshooting/tutorial009.py"
```

* `tg.start()` はクライアントが接続した時点で戻り、接続できなければ例外を送出します。
* イベントをセットすると、それを合図に `keep_open` がクライアントを閉じます。どのタスクからでも、どの順序でもセットできます。
* `except` は、接続が 1 つ切れたときに他のクライアントまでキャンセルされるのを防ぎます。
* タスクグループはすべてのクライアントが閉じるのを待つので、抜ける前にすべてのイベントをセットしてください。

!!! warning
    長く使い続けるクライアントは、サーバーが復帰した後も `MCPError: Connection closed` から回復しません。呼び出している場所でこの例外を捕まえ、新しい `Client` を開いてください。

    クライアントを開いたままにしておきたい場合は、**[ネットワークエラー](client/index.md#network-errors)** を参照してください。

## `Error executing tool <name>: <message>`、`Error executing tool <name>`、`Unknown tool: <name>` {#error-executing-tool-name-message-error-executing-tool-name-and-unknown-tool-name}

読んでいるのは**結果**であって、例外ではありません。`call_tool` は例外を送出しておらず、ツールが失敗しても送出することは決してありません。

サーバーが知らない都市で `forecast` を呼ぶと、ツールが送出した `ToolError` は、リクエストが「成功」と記された形で返ってきます。

```python
result.is_error  # True
result.content   # [TextContent(text="Error executing tool forecast: No forecast for 'Atlantis'.")]
result.structured_content  # None
```

`Unknown tool: get_forecast` は、サーバーが登録したことのない名前に対する同じ形の結果です。不正な引数も同じように、関数が実行される前にツールの入力スキーマと照合されて拒否されます。

直すのはクライアント側です。**`result.is_error` を確認してください**。`call_tool` を `try/except` で囲んでも、これらはどれも捕まりません。捕まえるものがないからです。これは意図した設計であり、このページで身につけておくと一番役に立つ点です。呼び出しを選んだのは「モデル」なので、メッセージを受け取ってやり直す機会を得るのもモデルです。詳しくは **[エラーの処理](servers/handling-errors.md)** を参照してください。例外を「送出する」側の `MCPError` の経路も含めて説明しています。

メッセージのない素の形、`Error executing tool <name>` は、ツールが**クラッシュした**ことを意味します。ツールが想定していなかった例外が抜け出した（または戻り値が出力スキーマに通らなかった）場合で、その例外の文字列は通信路には載せません。トレースバックは**サーバーのログ**に `ERROR` で、`Tool '<name>' raised an unexpected exception` として記録されています。

## `TypeError: The @tool decorator was used incorrectly. Did you forget to call it? Use @tool() instead of @tool` {#typeerror-the-tool-decorator-was-used-incorrectly-did-you-forget-to-call-it-use-tool-instead-of-tool}

`@mcp.tool()` ではなく `@mcp.tool` と書いています。`tool()` はデコレーターの「ファクトリー」です。括弧がないと、Python は関数をその `name=` パラメーターに渡してしまいます。

```python
@mcp.tool  # <- missing ()
def forecast(city: str) -> str:
    """Today's forecast for one city."""
    return f"{city}: Rain."
```

```text
TypeError: The @tool decorator was used incorrectly. Did you forget to call it? Use @tool() instead of @tool
```

括弧を付けてください。`@mcp.resource(...)` と `@mcp.prompt()` も、同じ書き間違いに対して同じことを言います。

!!! note
    これはモジュールが**インポート**された時点で送出されます。どのクライアントが接続するよりも前です。そのため、ホストがサーバーを「接続済みでツール 0 個」ではなく「起動失敗」（または「切断」）と表示している場合は、この形を疑ってください。自分で `python server.py` を実行し、トレースバックを読んでください。型チェッカーでも検出できます。関数は有効な `name=` ではないからです。

## `InvalidSignature: Tool '<name>' has an invalid x-mcp-header annotation: <reason>` {#invalidsignature-tool-name-has-an-invalid-x-mcp-header-annotation-reason}

ツールの引数が、仕様の認めていない形で `x-mcp-header` によってマークされています。どの規則に違反しているかは `<reason>` に書かれています。`2026-07-28` のクライアントはそのようなツールを一覧から外してしまうので、SDK は登録を拒否します。

マークできるのは `str`、`int`、`bool` の引数だけで、`str | None` はそのどれでもありません。オプションの引数の書き方は **[ヘッダーパラメーター](advanced/header-parameters.md)** にあります。

上の項目と同じく、これはモジュールが**インポート**された時点で送出されます。どのクライアントが接続するよりも前です。

## `Tool already exists: <name>` {#tool-already-exists-name}

2 つの登録が同じツール名を使いました。勝つのは**最初の**登録で、2 つ目は黙って捨てられます。「サーバーログ」に出るこの警告が唯一の合図です。

```python title="server.py" hl_lines="6 12"
--8<-- "docs_src/troubleshooting/tutorial002.py"
```

```text
WARNING mcp.server.mcpserver.tools.tool_manager: Tool already exists: forecast
```

`tools/list` が報告する `forecast` は 1 つで、それは `forecast_today` のほうです。どちらかの名前を変えてください。`MCPServer(..., warn_on_duplicate_tools=False)` は結果を変えずに警告だけを黙らせるので、有効のままにしておいてください。リソースとプロンプトにも同じ規則と同じログ行があります（`Resource already exists:`、`Prompt already exists:`）。

リソーステンプレートだけは別です。勝つのは**最後の**登録で、ログ行は `Resource template already exists, replacing it:` です。

## ホストに表示されるツールが 0 個 {#my-host-lists-zero-tools}

これにはエラー文字列がありません。だからこそ検索しにくいのです。SDK が登録済みのツールを `tools/list` から落とすことはないので、外側に向かって確認していきます。

* **サーバーはそもそも起動したか。** 括弧のない `@mcp.tool` はインポート時に例外を送出しますし、クラッシュしたサーバーは一部のホストでは空のサーバーによく似て見えます。自分で `python server.py` を実行してください。
* **ツールは、ホストが動かしている `mcp` に載っているか。** 別のモジュールにある 2 つ目の `MCPServer(...)` は、別の空のサーバーです。ホストのコマンドが実際にどのオブジェクトをインポートしているか確認してください。
* **2 つのツールが名前を共有していないか。** していれば、片方は消えています。サーバーログで `Tool already exists:` を探してください。
* **ホスト側の一覧が古くないか。** 起動後に追加したツールは、`notifications/tools/list_changed` を処理するクライアントにしか届きません。ホストの再起動が手っ取り早い直し方です。
* **退避される区間の外で、何かが `stdout` に書き込んでいないか。** 提供中、SDK は「フラッシュされた」迷子の stdout 出力を stderr に退避します（ベストエフォートです。標準ストリームを差し替える環境はそのまま提供されます）。しかし、それより前に stdout にフラッシュされた出力（エコーするラッパースクリプト、バッファリングなしのプロセスでのインポート時の `print()`）や、インタープリター終了時に吐き出されるバッファリング済みの `print()` は、プロトコルのストリームに載ってしまいます。ゴミが 1 行混じるだけでホストが接続を切ることがあり、一部のホストはそれを中身のないサーバーとして表示します。代わりに `logging` モジュールでログを出してください。ホスト側のチェックリストの残りは **[実際のホストに接続する](get-started/real-host.md)** にあります。

「無効な」ツール名は、このリストには「入りません」。規約に沿わない名前は警告をログに出しますが、ツールはそれでも登録され、一覧に載ります。

## `MCPError: Server returned an error response` {#mcperror-server-returned-an-error-response}

サーバーが HTTP リクエストを門前払いし、そのボディが JSON-RPC ではなかったため、python の `Client` にはこの代用メッセージよりましなものを見せる手段がありません。

群を抜いて多い原因は、デプロイしたばかりの Streamable HTTP サーバーです。`transport_security=` なしの `streamable_http_app()`（および `mcp.run("streamable-http")`）は、デフォルトで **DNS リバインディング保護** が有効です。`Host` ヘッダーが localhost のリクエストだけを受け付けます。手元のノート PC では正しいデフォルトですが、実際のホスト名の裏では間違ったデフォルトです。

```python title="server.py" hl_lines="12"
--8<-- "docs_src/troubleshooting/tutorial003.py"
```

これをデプロイしてクライアントを向けると、接続はハンドシェイクで失敗します。

```python
async with Client("https://mcp.example.com/mcp") as client:
    ...
```

```text
mcp.shared.exceptions.MCPError: Server returned an error response
```

サーバーが実際に送った言葉、`421` と `Invalid Host header` は、手元には届きません。421 のボディには `Content-Type: application/json` がないので、クライアントはそれをパースできないのです。それらは**サーバーのログ**にあります。次に見るべき場所はそこです。

```text
WARNING mcp.server.transport_security: Invalid Host header: 'mcp.example.com'
```

直し方は `transport_security=` です。実際に提供するホスト名を許可リストに入れてください。

```python title="server.py" hl_lines="14-17"
--8<-- "docs_src/troubleshooting/tutorial004.py"
```

!!! check
    変更はこれだけです。まったく同じクライアントが今度は接続し、`2026-07-28` をネゴシエートして、`forecast` を呼び出します。

各フィールドの意味、リバースプロキシの場合、その他デプロイ時に変わることはすべて **[デプロイとスケール](run/deploy.md)** で扱っています。そして、すぐ下の `421 Misdirected Request` / `Invalid Host header` は、同じ失敗を反対側から見たものです。

## `421 Misdirected Request` / `Invalid Host header` {#421-misdirected-request-invalid-host-header}

これは `Server returned an error response` を、python の `Client`「以外」から見たものです。curl、ブラウザーのネットワークタブ、リバースプロキシのアクセスログ、別の SDK などが該当します。

```bash
curl -i https://mcp.example.com/mcp \
  -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' \
  -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"curl","version":"1"}}}'
```

```text
HTTP/1.1 421 Misdirected Request

Invalid Host header
```

`421 Misdirected Request` は、このステータスに対する HTTP 自体の理由句です。`Invalid Host header` は SDK のレスポンスボディです。そして python の `Client` は、同じ出来事を `Server returned an error response` として表示します。3 つとも 1 つの拒否です。チェックはサーバーがバインドしたアドレスではなく、**リクエストが運ぶ `Host` ヘッダー**に対して行われます。そのため、公開ホスト名を転送するリバースプロキシは、直接接続するクライアントとまったく同じようにこれに引っかかります。

直し方は `Server returned an error response` で示したのと同じ `transport_security=TransportSecuritySettings(allowed_hosts=[...], allowed_origins=[...])` です。境界的な挙動を 2 つ挙げておきます。

* `allowed_hosts` の項目は、大文字と小文字の違いを除いて完全に一致する必要があります。`"mcp.example.com"` はポートなしの `Host` ヘッダーに一致し、`"mcp.example.com:*"` は明示的なポートが付いたものすべてに一致します。両方を列挙してください。
* ボディが `Invalid Origin header` の `403` は、`Origin` ヘッダーに対する兄弟分のチェックです。発動するのはブラウザーに対してだけで（`Origin` を送るものは他にありません）、その許可リストが `allowed_origins=` です。

チェックを無効にするのが正直な設定になるのはいつか、という点も含め、詳しくは **[デプロイとスケール](run/deploy.md)** を参照してください。

## `RuntimeError: Task group is not initialized. Make sure to use run().` {#runtimeerror-task-group-is-not-initialized-make-sure-to-use-run}

MCP アプリが別の ASGI アプリの中にマウントされていて、その**セッションマネージャー**を起動するものが何もありません。

`mcp.streamable_http_app()` は、自身のライフスパンでマネージャーを起動する Starlette アプリを返します。`uvicorn server:app` はそのライフスパンを実行してくれます。しかし Starlette は**マウントされたサブアプリケーションのライフスパンを決して実行しません**。そのため、アプリを `Mount` の中に入れた瞬間にマネージャーは起動されなくなり、最初のリクエストで爆発します。

```python title="server.py" hl_lines="16"
--8<-- "docs_src/troubleshooting/tutorial005.py"
```

サーバーは起動します。ルートも解決します。そのうえで、`uvicorn` はリクエストごとにこれを出力します。

```text
ERROR:    Exception in ASGI application
Traceback (most recent call last):
  ...
RuntimeError: Task group is not initialized. Make sure to use run().
```

クライアントには 500 が見えます。直し方は、**ホスト**側のアプリに `mcp.session_manager.run()` に入るライフスパンを付けることです。

```python
@asynccontextmanager
async def lifespan(app: Starlette) -> AsyncIterator[None]:
    async with mcp.session_manager.run():
        yield


app = Starlette(routes=[Mount("/", app=mcp.streamable_http_app())], lifespan=lifespan)
```

これを扱うページは **[既存のアプリに追加する](run/asgi.md)** です。1 つのアプリに複数のサーバーを入れる場合や FastAPI の場合も含みます。同じクラスから出る隣接した文字列を 2 つ挙げます。

* `StreamableHTTPSessionManager .run() can only be called once per instance. Create a new instance if you need to run again.` マネージャーは使い切りです。同じアプリのライフスパンに 2 回入ると、これに当たります。
* `mcp.session_manager` が存在するのは `streamable_http_app()` が呼ばれた**後**だけです。先にルートを組み立て、マネージャーにはライフスパンの中でだけ触れてください。

## `SessionNotFoundError: Session not found` {#sessionnotfounderror-session-not-found}

クライアントが送った `Mcp-Session-Id` をサーバーが認識していません。サーバーが**再起動した**（または別のインスタンスにルーティングされた）か、`session_idle_timeout`（デフォルトで 30 分）の間に進行中のものが何もなく、セッションが**期限切れになった**かのどちらかです。[セッションの寿命と上限](run/legacy-clients.md#session-lifetime-and-limits)を参照してください。セッションは、その 1 つのプロセスのメモリの中にあります。

探すべきサーバーのバグはありません。HTTP レスポンスは `404` で、そのボディは JSON-RPC「です」。そのため上の `421` とは違い、python の `Client` はこれをそのまま見せてくれます。

```json
{"jsonrpc": "2.0", "id": null, "error": {"code": -32600, "message": "Session not found"}}
```

直し方は再接続です。`async with Client(...)` ブロックを抜けて新しいブロックに入れば、新しいセッションがネゴシエートされます。長く使い続けるクライアントであれば、呼び出しの周りで `SessionNotFoundError`（`mcp` からインポートします）を捕まえ、無効になったセッションの中でリトライするのではなく再接続してください。

メッセージはサーバーの `404` レスポンスのボディによって変わるので、`SessionNotFoundError: Session terminated` と表示されることもあります。

再起動「なしで」、かつクライアントがそれほど長く静かだったわけでもないのにこれが起きるなら、スティッキーセッションなしで複数のワーカーを動かしています。ワーカーごとに独自のセッションテーブルを持つので、間違ったワーカーにルーティングされたリクエストはここに行き着きます。この話とその 2 つの直し方（スティッキールーティング、または `stateless_http=True`）は、**[デプロイとスケール](run/deploy.md)** と **[レガシークライアントへの提供](run/legacy-clients.md)** が担当しています。

サーバー運用者向けには、対応するログ行は `Rejected request with unknown or expired session ID: <id>` です。`INFO` で記録されるので、通常の `WARNING` のしきい値では見えません。デプロイ直後にまとまって出るのは正常です。接続中のクライアントがすべて再接続しているのです。セッションが期限切れになった場合は、その行の前に `Session <id> idle timeout` が同じく `INFO` で出ます。

## `MCPError: Received request before initialization was complete` {#mcperror-received-request-before-initialization-was-complete}

クライアントが、`initialize` ハンドシェイクの前にリクエストを送りました。

`ClientSession` を直接使っている場合は、先に `await session.initialize()` を呼んでください。または、接続の準備を代わりに済ませてくれる `Client` を使ってください。

サーバーの**再起動**後に起き始めたのなら、おそらく SSE クライアントがハンドシェイクをやり直さずにストリームを開き直しています。SSE のストリームはそれぞれが新しいセッションなので、クライアントをいったん切断して接続し直してください。

## `MCPError: Method not found` {#mcperror-method-not-found}

片側が、もう片側にハンドラーのない JSON-RPC リクエストを送りました。`e.error.data` にメソッド名が入っています。よくある原因は**世代の不一致**です。あるプロトコルリビジョンには存在して別のリビジョンには存在しないメソッドを、違う世代のピアに送った場合です。たとえば `2025` 年世代の `resources/subscribe` が `2026-07-28` の接続に届いたり、`2026` 専用の `subscriptions/listen` が `mode="legacy"` に固定されたクライアントから送られたりした場合です。どちら側が何を話すかの地図は **[プロトコルバージョン](protocol-versions.md)** にあります。もう 1 つの正当な原因（ハンドラーを登録しなかったオプションのケイパビリティ）は **[補完](servers/completions.md)** にあります。

モダンなプロトコルが削除したリクエストであるにもかかわらず、このエラーに**ならない**ものが 1 つあります。`2026-07-28` の接続でツールが `ctx.elicit()` を呼ぶ場合です。サーバーはそのリクエストを「送る」こと自体を拒否するので、代わりに得られるのは、このページの後ろに出てくる `Cannot send 'elicitation/create': ...` です。

## `MCPError: Client did not declare the form elicitation capability required by resolver '<name>'` {#mcperror-client-did-not-declare-the-form-elicitation-capability-required-by-resolver-name}

サーバーはユーザーに何かを尋ねたいのに、このクライアントは尋ねられることができると一度も言っていません。

この Bistro は、予約する前にリゾルバーを通じて尋ねます。

```python title="server.py" hl_lines="15-17 21"
--8<-- "docs_src/troubleshooting/tutorial007.py"
```

Weather サーバーの代わりにこれを提供し、`elicitation_callback` を渡していないクライアントから `book_table` を呼んでください。接続中のクライアントがフォームのエリシテーション（elicitation）を一度も宣言していないので、リゾルバーは最初の時点で拒否します。`e.error.data` には、足りないものが正確に書かれています。

```json
{
  "code": -32021,
  "message": "Client did not declare the form elicitation capability required by resolver 'server:ask_to_confirm'",
  "data": {"requiredCapabilities": {"elicitation": {"form": {}}}}
}
```

`Client(...)` に `elicitation_callback=` を渡してください。コールバックの登録そのものがケイパビリティの宣言です。`elicitation_capabilities=` で URL モードだけを宣言している場合を除き、この宣言にはフォームモードが含まれます。

```python
async def main() -> None:
    async with Client("http://localhost:8000/mcp", elicitation_callback=handle_elicitation) as client:
        result = await client.call_tool("book_table", {"date": "Friday"})
```

他のコールバック（`sampling_callback`、`list_roots_callback`）は **[クライアントのコールバック](client/callbacks.md)** に一覧があります。どれも同じように宣言を兼ねています。

!!! info
    `-32021` は `MISSING_REQUIRED_CLIENT_CAPABILITY` で、2026-07-28 の仕様が追加した 3 つのエラーコードのうちの 1 つです。どれも例外クラスではありません。すべて `MCPError` として届き、見るべき場所は `e.error.code` です。定数は `mcp.types` がエクスポートしています。残りの 2 つは `-32020` `HEADER_MISMATCH`（HTTP ヘッダーが、それに伴うリクエストボディと食い違っている）と `-32022` `UNSUPPORTED_PROTOCOL_VERSION`（リクエストが、このサーバーの話さないバージョンを指定した）です。仕様に準拠した SDK クライアントはどちらも起こせないので、見かけたら、クライアントとサーバーの間でリクエストを書き換えている何かを調べてください。

## `MCPError: Elicitation not supported` {#mcperror-elicitation-not-supported}

`Client did not declare the form elicitation capability ...` と同じ欠落を、最初の時点でチェックしない経路が綴ったものです。サーバーはエリシテーションへの回答を必要としたのに、接続中のクライアントは `elicitation_callback` を登録していませんでした。

これを目にするのは、レガシー接続での `ctx.elicit()` からです。また、どの接続であっても、返されたマルチラウンドトリップ（multi-round-trip）の質問（**[マルチラウンドトリップリクエスト](handlers/multi-round-trip.md)**）が、それに答えるコールバックのないクライアントに届いた場合にも目にします。直し方はまったく同じで、`Client(...)` に `elicitation_callback=` を渡してください。「ユーザーに尋ねなかった」ことをツールが `decline` として受け取る形はありません。尋ねられないクライアントは失敗した呼び出しなので、それを前提にツールを設計してください。

## `MCPError: Elicitation mode 'url' not supported` {#mcperror-elicitation-mode-url-not-supported}

クライアントが `elicitation_capabilities=` で宣言していないモードで、サーバーがエリシテーションのリクエストを送りました。フォームモードの場合、メッセージは `MCPError: Elicitation mode 'form' not supported` です。

コールバックが両方のモードを処理できるなら、この引数を削除してください。この引数が何を宣言するかは **[クライアントのコールバック](client/callbacks.md#declare-only-one-elicitation-mode)** で説明しています。

## `MCPError: Cannot send 'elicitation/create': this transport context has no back-channel for server-initiated requests.` {#mcperror-cannot-send-elicitationcreate-this-transport-context-has-no-back-channel-for-server-initiated-requests}

ハンドラーがリクエストの途中でクライアントに連絡を取ろうとしましたが、その接続の呼び出しには、サーバーからのリクエストを運べるチャネルがありません。呼び出しをそこに置くサーバー設定は 3 つあります。

**`2026-07-28` の接続。どのトランスポートでも、常に。** モダンなプロトコルにはサーバー起点のリクエストがそもそも存在しないので、サーバーは何かを送る前に拒否します。ツールの中の `ctx.elicit()` が、これに出会う典型的な経路です。たいていは、そのツールの最初のインメモリ**[テスト](get-started/testing.md)**で出会います。`Client(mcp)` は頼まれなくても `2026-07-28` をネゴシエートするからです。`elicitation_callback=` を渡しても何も変わりません。答えるべきリクエストがクライアントに届くことがないからです。

```python title="server.py" hl_lines="16"
--8<-- "docs_src/troubleshooting/tutorial006.py"
```

```python
async def test_book_table() -> None:
    async with Client(mcp) as client:
        await client.call_tool("book_table", {"date": "Friday"})
```

```text
mcp.shared.exceptions.MCPError: Cannot send 'elicitation/create': this transport context has no back-channel for server-initiated requests.
```

**`stateless_http=True` のサーバーでのレガシー接続。** ステートレスとは、すべてのリクエストがそれぞれ独立した世界だということです。セッションもサーバーからクライアントへのストリームもなく、したがって、それらを持つ世代であっても `elicitation/create`（または `sampling/createMessage`、または `roots/list`）を送る先がどこにもありません。

```python title="server.py" hl_lines="16 23"
--8<-- "docs_src/troubleshooting/tutorial008.py"
```

**`json_response=True` のサーバーでのレガシー接続。** `POST` には 1 つの JSON ボディで応答します。1 つのボディが運ぶのはレスポンスだけなので、リクエスト途中の `ctx.elicit()` が必要とするリクエストスコープのストリームは、ここにも存在しません。セッション、その `Mcp-Session-Id`、そしてスタンドアロンのストリームはすべて残っています。なくなったのはリクエストスコープのチャネルだけです。

メッセージには、送れなかったメソッド名が入っています。サーバーが送出するクラスは `NoBackChannelError` ですが、通信路が運ぶのは基底の `MCPError` だけなので、トレースバックの最後の行はクラス名ではなく上の文章です。

`2026-07-28` のクライアントに対しては、直し方は 3 つとも同じです。呼び出しの途中で連絡を取り返さないことです。質問を**リゾルバー**に移す（または自分で `InputRequiredResult` を返す）と、質問は「レスポンス」の一部になり、どの接続でも運べます。

```python title="server.py" hl_lines="15-17 21"
--8<-- "docs_src/troubleshooting/tutorial007.py"
```

同じ質問、クライアント側も同じ `elicitation_callback` です。違いは内部にあります。リゾルバーを使うと、サーバーは質問を押し込むのではなく呼び出しから「返す」ことができるので、サーバーからクライアントへ流れるものは何もなくなります。これで、サーバーが 3 つの設定のどれであっても、すべての `2026-07-28` クライアントが救われます。「レガシー」クライアントは、書き換えだけでは救われません。`2025-11-25` には質問を返す手段がないので、レガシー接続ではリゾルバーは依然として `elicitation/create` をリクエストスコープのチャネルに送ります。そのため、そのチャネルを保持するサーバー、つまり `stateless_http=True` でも `json_response=True` でもないサーバーが依然として必要です。リゾルバーについては **[エリシテーション](handlers/elicitation.md)**、通信路上で何が起きるかについては **[マルチラウンドトリップリクエスト](handlers/multi-round-trip.md)** を参照してください。

!!! check
    `ctx.elicit()` を使うツールは間違っているのではなく、「2026 年より前」のものです。`mode="legacy"`（従来の `initialize` ハンドシェイク、仕様 `2025-11-25` 以前）で、`stateless_http=True` でも `json_response=True` でもないサーバーに接続すれば動きます。そこにはサーバーからクライアントへのチャネルが存在するからです。各バージョンが何を持つかについては **[プロトコルバージョン](protocol-versions.md)** を参照してください。

## `MCPError: Invalid or expired requestState` {#mcperror-invalid-or-expired-requeststate}

クライアントがエコーバックした `requestState` トークンをサーバーが検証できなかったため、そのラウンドを拒否しました。

`requestState` は、**[マルチラウンドトリップ](handlers/multi-round-trip.md)**の呼び出しが区間と区間の間で運ぶ、不透明な再開トークンです。`MCPServer` は送り出すときにこれを封印し、すべてのエコーを検証します。さらに、トークンを発行しないハンドラーに対してであっても、`tools/call`、`prompts/get`、`resources/read` に届く「すべての」`request_state` を検証します。そのため、このプロセスが封印していないトークンは、どこに届いても拒否されます。

```python
async def main() -> None:
    async with Client("http://localhost:8000/mcp") as client:
        await client.call_tool("forecast", {"city": "London"}, request_state="round-1-from-worker-a")
```

```text
mcp.shared.exceptions.MCPError: Invalid or expired requestState
```

メッセージは意図的に固定されています。どのチェックが失敗したかは、通信上には決して現れません。理由は**サーバーログ**に行くので、それを読むことが診断のすべてです。

```text
WARNING mcp.server.request_state: requestState rejected on tools/call: malformed
```

実際に目にする理由は次のとおりです。

* **`unknown key`** が重要です。デフォルトの封印キーはプロセス起動時に生成されるので、**別のワーカー**、ロードバランサーの裏の別のインスタンス、あるいは**再起動後の**同じサーバーに届いたリトライは、このプロセスが一度も持ったことのないキーで封印されています。これは攻撃者ではなく、デフォルトが複数のプロセスに出会っただけです。
* **`audience`**：トークンは「別のサーバー名」を持つインスタンスによって封印されました。名前は封印のデフォルトの audience クレームなので、フリートはキーだけでなく名前も共有する（または明示的な `RequestStateSecurity(audience=...)` を設定する）必要があります。
* **`expired`**：ラウンドが封印の `ttl` より長くかかりました。これは 600 秒で、呼び出しごとではなくラウンドごとです。
* **`malformed`** / **`codec error`**：トークンが転送中に改変されたか、そもそも封印されたトークンではありませんでした。
* **`request binding`**：トークンが、別のツール、別の引数、または別のメソッドとともに戻ってきました。

マルチプロセスの直し方は、引数 1 つ（すべてのインスタンスで「同じ」`keys`）に加えて、引数ですらないものが 1 つです。同じサーバー「名」（または明示的に共有した `audience=`）です。

```python
mcp = MCPServer("Weather", request_state_security=RequestStateSecurity(keys=[key]))
```

封印するのは `keys[0]` で、リスト内のすべてのキーが検証します。これがダウンタイムなしのローテーションを可能にしています。封印が何を守るのかとローテーションの手順は **[マルチラウンドトリップリクエスト](handlers/multi-round-trip.md#protecting-requeststate)** で説明しています。2 ワーカーでの失敗の一部始終とその 2 段構えの直し方は **[デプロイとスケール](run/deploy.md)** でたどっています。

!!! tip
    `keys=[...]` は弱いキーを即座に拒否し、珍しく親切なメッセージを出します。

    ```text
    ValueError: request-state keys must be at least 32 bytes of secret randomness; keys[0] is 7 bytes. Generate one with: python -c "import secrets; print(secrets.token_hex(32))"
    ```

    書いてあるとおりにしてください。

## まだ解決しない場合 {#still-stuck}

* SDK が出したメッセージがこのページにないなら、それ自体が報告する価値のあるドキュメントのバグです。
* [イシュートラッカー](https://github.com/modelcontextprotocol/python-sdk/issues)を検索してください。そこに出てくるエラー文字列の大半は、すでに誰かがまとめています。
* 何も見つからない場合は、完全なトレースバックを添えて[イシューを開く](https://github.com/modelcontextprotocol/python-sdk/issues/new?template=v2-feedback.yaml)か、[MCP Contributors Discord の #python-sdk-dev](https://discord.gg/6CSzBmMkjX) で尋ねてください。

## まとめ {#recap}

* `No module named 'mcp.server.fastmcp'` は、v1 のコードを v2 で動かしているという意味です。`MCPServer` を使うか、`mcp<2` をインストールしてください。
* `ExceptionGroup: unhandled errors in a TaskGroup` がエラーであることは決してありません。**最後の行**を読んでください。`async with Client(...)` ブロックの「内側」で `MCPError` を捕まえれば、包まれること自体を完全に避けられます。
* `call_tool` は、ツールが失敗しても例外を送出しません。`Error executing tool ...` と `Unknown tool: ...` は結果です。`result.is_error` を確認してください。ツール名の後にメッセージがなければクラッシュしたという意味で、トレースバックはサーバーログにあります。
* `Client must be used within an async context manager` -> `async with` を使ってください。`Use @tool() instead of @tool` -> 括弧を付けてください。
* `Attempted to exit cancel scope in a different task` -> 各 `Client` は、それを開いたタスクの中で、開いたときと逆の順序で閉じてください。
* `has an invalid x-mcp-header annotation` -> マークできるのは `str`、`int`、`bool` の引数だけです。
* サーバーログの `Tool already exists:` は、同名の 2 つのツールが 1 つに潰れた唯一の合図です。
* 1 つの 421、3 つの綴り：`Server returned an error response`（python の `Client`）、`421 Misdirected Request` / `Invalid Host header`（それ以外すべて）、`Invalid Host header: '<host>'`（サーバーログ）。直し方：`transport_security=TransportSecuritySettings(allowed_hosts=[...])`。
* `Task group is not initialized` -> マウントされたアプリで、ホストのライフスパンが `mcp.session_manager.run()` に入っていません。
* `Session not found` -> サーバーが再起動したか、セッションが期限切れになりました（`session_idle_timeout`）。再接続してください。
* `Cannot send 'elicitation/create': ... no back-channel ...` -> `ctx.elicit()` にはサーバーからクライアントへのチャネルが必要です。`2026-07-28` の接続にはそれが決してなく、`stateless_http=True` はレガシーのチャネルを奪い、`json_response=True` はリクエストスコープのチャネルを奪います。リゾルバーを使ってください（レガシークライアントには、チャネルを保持するサーバーも必要です）。隣の `Method not found` は、相手側のプロトコルリビジョンにないメソッドへのリクエストです。
* `Client did not declare the form elicitation capability ...` と `Elicitation not supported` -> クライアントに `elicitation_callback=` が足りません。
* `Invalid or expired requestState` は、通信上では決して理由を言いません。サーバーログが言います。`unknown key` は、ワーカー間で `RequestStateSecurity(keys=[...])` を共有せよという意味です。
