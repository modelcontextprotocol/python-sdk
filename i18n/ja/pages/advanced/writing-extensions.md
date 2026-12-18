---
translation:
  sections: [2467763d5c1fe5f1, 6846b4ff55185c2b, 2df3fddd59cb6482, d9b83c73a342726c, f8f071199d8e912d, 106db03ce4844544, c57e35de58b660e3, c2a5c28dc7042b60, 68258173e450a061, c1c5b2037b15ebcd, 67ff79c54c6663c7, 5f181fec18761bd0, 59765abbae95f912, ad754ae768a84e7e]
  tool: 1
---
# 拡張機能の作成 {#writing-an-extension}

**拡張機能**は、新しい種類のリクエストなど、MCP にない機能を追加するものです。このページでは、その書き方を説明します。既存の拡張機能を有効にする方法は、**[拡張機能の使用](extensions.md)**を参照してください。

拡張機能が動作するのは、**ホスト**（ユーザーの対話相手で、クライアントを実行するプログラム）もそれをサポートしている場合だけです。ほとんどの機能には、拡張機能は必要ありません。

| やりたいこと | 使うもの |
| --- | --- |
| モデルが何かを実行できるようにする | **[ツール](../servers/tools.md)** |
| ホストが読み取れるものを提供する | **[リソース](../servers/resources.md)** |
| リクエストを記録、制限、または拒否する | **[サーバー](middleware.md)**または**[クライアント](../client/middleware.md)**のミドルウェア |
| 多くのサーバーとホストで共通に使うリクエストや付加データを追加する | 拡張機能 |

!!! warning
    このページの API の多くは[暫定的](extension-points.md#provisional-apis)なもので、2.x のマイナーリリースで変更される可能性があります。

## 拡張機能の仕組み {#how-an-extension-works}

`Extension` のサブクラスを書き、一部のメソッドを**オーバーライド**します。拡張機能が `MCPServer(extensions=[...])` に渡されると、SDK がそれらのメソッドを呼び出し、サーバーに何を追加するかを調べます。自分で呼び出すことはありません。

基底クラスの実装は何も追加しないので、必要なものだけをオーバーライドしてください。

| オーバーライドするメソッド | 返すもの | SDK が呼び出すタイミング |
| --- | --- | --- |
| [`methods()`](#your-first-extension) | 新しいリクエストとそのハンドラー | サーバーの作成時 |
| [`settings()`](#sending-settings-to-clients) | クライアントが読み取れる辞書 | サーバーの作成時 |
| [`middleware_layers()`](#changing-existing-requests-and-results) | 追加するミドルウェア | サーバーの作成時 |
| [`tools()`、`resources()`](#adding-tools-and-fixed-resources) | 追加するツールとリソース | サーバーの作成時 |
| [`extension_lifespan()`](#sharing-an-http-client-or-a-database-pool) | 非同期コンテキストマネージャー | サーバーの起動時 |

クライアントには専用の基底クラス [`ClientExtension`](#writing-a-client-extension) があり、同じ仕組みで動作します。

## 最初の拡張機能 {#your-first-extension}

リソースを表示するホストがあり、そこに保存ボタンを付けたいとします。MCP にはリソースを読み取るリクエストはありますが、書き込むリクエストはありません。ツールはモデルからも呼び出せてしまうため、この用途には向きません。

そこで、新しいリクエスト `com.example/editing/save` を追加します。MCP ではリクエストの名前を**メソッド**と呼びます。`Method` や `methods()` という名前は、これに由来します。

### 拡張機能を書く {#write-the-extension}

```python title="mcp_editing.py" hl_lines="15 19 24-25 32-35"
--8<-- "docs_src/extensions/mcp_editing.py"
```

構成要素は 4 つです。

1. **`SAVE` はリクエストを定義します。** `Method` は、リクエストの名前、パラメーターの Pydantic モデル、結果の Pydantic モデルを保持します。サーバーとクライアントの両方がこれを使います。
2. **`identifier` は拡張機能の一意な名前です。**所有しているドメインを逆順にし、その後にスラッシュと名前を続けてください。各リクエストの名前は、この識別子で始めてください。
3. **`handle_save` はハンドラーです。**リクエストが届いたときにサーバーが呼び出す `async` 関数で、`ServerRequestContext`（ツールの `Context` の低レベル版）とパラメーターを受け取ります。結果を返すか、エラーで応答する場合は `MCPError` を送出します。
4. **`methods()` は、ハンドラーをサーバーに渡すためのオーバーライドです。** `SAVE.server_binding(self.handle_save)` は `MethodBinding` を返します。これは `SAVE` と `self.handle_save` を保持するデータクラスです。サーバーは、`methods()` が返す `MethodBinding` をそれぞれ登録します。それ以降は、`SAVE` リクエストが届くたびに `handle_save` を呼び出します。

### サーバーに追加する {#add-it-to-a-server}

```python title="server.py" hl_lines="1 7"
--8<-- "docs_src/extensions/tutorial001.py"
```

`MCPServer(...)` は `methods()` を呼び出して、ハンドラーを登録します。さらに、`identifier` をサーバーの**ケイパビリティ**に追加します。ケイパビリティは、サーバーが何をサポートしているかをクライアントに伝えるものです。

### リクエストを送信する {#send-the-request}

`Method` とそのパラメーターを `client.request()` に渡してください。このとき、クライアントに `extensions=[...]` は必要ありません。

```python title="client.py" hl_lines="9"
--8<-- "docs_src/extensions/tutorial001_client.py"
```

3 つのファイルを同じディレクトリに置き、サーバーを起動してください。

```console
uv run mcp run server.py --transport streamable-http
```

次に、別のターミナルで `uv run client.py` を実行してください。

```text
Saved. The previous text was: Open 9 to 5.
```

クライアントは `com.example/editing/save` リクエストを送信しました。サーバーはパラメーターを `SaveParams` で検証して `handle_save` を呼び出し、その `SaveResult` が `client.request()` から返されました。

!!! warning
    このリクエストは、接続しているどのクライアントからでも送信できます。実際のサーバーでは、ハンドラーの中で[呼び出し側のアクセストークン](../run/authorization.md#the-callers-identity)を確認してください。

これで拡張機能は完成です。ここから先はオプションの機能の説明なので、必要なセクションだけを読んでください。

## クライアントへの設定の送信 {#sending-settings-to-clients}

拡張機能の**設定**は、サーバーがクライアントに送信する辞書です。どのリソースを編集できるかを、ホストが知る必要があるとします。その一覧を示すには、[`Editing` クラス](#write-the-extension)で `settings()` をオーバーライドしてください。

```python
# Overrides Extension.settings().
def settings(self) -> dict[str, list[str]]:
    return {"uris": list(self.documents)}
```

SDK は `settings()` を一度だけ呼び出し、識別子をキーとして、その辞書をサーバーのケイパビリティに格納します。接続したクライアントは、これを読み取れます。

```python
print(client.server_capabilities.extensions)
# {'com.example/editing': {'uris': ['shop://hours']}}
```

## クライアント拡張機能の作成 {#writing-a-client-extension}

`ClientExtension` がなくても、`client.request()` でリクエストを送信できます。クライアント拡張機能を書くのは、開発者にもっとシンプルな API を提供したいとき、クライアントがその機能をサポートしているとサーバーに伝えたいとき、またはクライアントの動作を変えたいときです。

`ClientExtension` のサブクラスを作り、サーバー側のクラスと同じ `identifier` を付けて、必要なメソッドを定義してください。

| 定義するメソッド | 返すもの | SDK が呼び出すタイミング |
| --- | --- | --- |
| [`bind(client)`](#adding-a-client-api) | リクエストを送信するオブジェクト | `client.extension()` の初回呼び出し時 |
| [`settings()`](#checking-that-a-client-has-your-extension) | サーバーが読み取れる辞書 | クライアントの作成時 |
| [`middleware_layers()`](#on-the-client) | 追加するミドルウェア | クライアントの作成時 |
| [`notifications()`](#from-the-server-to-the-client) | 通知とそのハンドラー | クライアントの作成時 |
| [`claims()`](#handling-a-new-type-of-tool-result) | 新しい結果タイプとそのハンドラー | クライアントの作成時 |

### クライアント API の追加 {#adding-a-client-api}

拡張機能を使う開発者は、リクエストを組み立てるよりも `editor.save(uri, text)` と書きたいはずです。普通のクラスに `save` を定義し、そのインスタンスを `bind()` から返してください。

```python title="mcp_editing_client.py" hl_lines="18-20"
--8<-- "docs_src/extensions/mcp_editing_client.py"
```

ホストでは、この拡張機能を次のように使います。

```python
async def main() -> None:
    async with Client("http://localhost:8000/mcp", extensions=[EditingClientExtension()]) as client:
        editor = client.extension(EditingClientExtension)
        await editor.save("shop://hours", "Open 9 to 8.")
```

`client.extension(EditingClientExtension)` は、接続済みのクライアントを渡して `bind()` を呼び出します。そして `bind()` の戻り値、つまり `Editor` を返します。

クラスが 2 つあるのは、`EditingClientExtension()` がクライアントより先に作成される一方で、`Editor` はリクエストの送信にクライアントを必要とするからです。

### クライアントが拡張機能を備えているかの確認 {#checking-that-a-client-has-your-extension}

クライアントは、備えている拡張機能の識別子をサーバーに送信します。次の関数は、その中に自分の拡張機能の識別子があれば `True` を返します。リクエストハンドラーから呼び出してください。

```python
from mcp.types import ClientCapabilities


def supports_editing(ctx: ServerRequestContext) -> bool:
    wanted = ClientCapabilities(extensions={"com.example/editing": {}})
    return ctx.session.check_client_capability(wanted)
```

拡張機能を備えていないクライアントを拒否するには、代わりに `require_client_extension(ctx, "com.example/editing")` を呼び出してください。該当するクライアントに対して `MCPError` を送出します。この関数は `mcp.server.mcpserver` からインポートしてください。

クライアントの `settings()` が返した辞書は、識別子をキーとして `ctx.session.client_capabilities.extensions` に入っています。

## 既存のリクエストと結果の変更 {#changing-existing-requests-and-results}

`methods()` でできるのは、新しいリクエストと通知の追加だけです。`tools/call` など、MCP にすでにあるリクエストを変更するには、**ミドルウェア**（各リクエストの前後に実行されるコード）を使ってください。`middleware_layers()` をオーバーライドしてミドルウェアのリストを返すと、SDK がそれを[サーバーやクライアント自身のミドルウェアの後](extension-points.md#middleware-order)に追加します。

ツールの利用にクレジットがかかる場合を考えてみましょう。ホストがユーザーに消費量を表示できるように、どのサーバーにも同じ方法でコストを報告させたいとします。

### サーバー側 {#on-the-server}

この拡張機能は、各結果の `_meta` にコストを格納します。これは、MCP が付加データ用に用意しているフィールドです。

```python title="mcp_costs.py" hl_lines="16-20 29-31"
--8<-- "docs_src/extensions/mcp_costs.py"
```

* `AddCost` は**[ミドルウェア](middleware.md)**です。基底クラスの `MethodMiddleware` には、特定のリクエスト向けにオーバーライドするメソッドが用意されています。サーバーは、ツール呼び出しのたびに `on_call_tool` を呼び出します。
* `call_next(ctx, params)` はツールを実行し、その結果を返します。`result.meta` が `_meta` フィールドです。
* `Costs` は拡張機能です。`middleware_layers()` から `AddCost` を返し、サーバーがそれを組み込みます。`ExtensionMiddleware` は、そのリストの要素の型ヒントです。

`extensions=[Costs({"translate": 5})]` を指定すると、サーバーは `translate` ツールが呼び出されるたびに 5 クレジットを報告します。

ツール呼び出しの前後でコードを実行するだけでよければ、代わりに `Extension.intercept_tool_call(params, ctx, call_next)` をオーバーライドすることもできます。こちらは暫定的な API ではありません。このメソッドの中では、`await call_next(ctx)` がツールを実行し、その結果を返します。

### クライアント側 {#on-the-client}

この拡張機能は、コストを合計します。

```python title="mcp_costs_client.py" hl_lines="12-15 17-19"
--8<-- "docs_src/extensions/mcp_costs_client.py"
```

**[クライアントミドルウェア](../client/middleware.md)**は関数で、名前は自由に付けられます。クライアントは、送信するメッセージごとに `add_to_total` を呼び出します。`call_next` はメッセージを送信し、結果を辞書として返します。

ホストは、合計を読み取れるように拡張機能を変数に保持しておきます。

```python
async def main() -> None:
    costs = CostTracker()
    async with Client("http://localhost:8000/mcp", extensions=[costs]) as client:
        await client.call_tool("translate", {"title": "Dune"})
        await client.call_tool("translate", {"title": "Emma"})
    print(costs.total)  # 10
```

クライアントミドルウェアを追加すると、[クライアントのデフォルトのキャッシュは無効になります](../client/middleware.md#caching)。

## 通知の送信 {#sending-notifications}

**通知**は、レスポンスが返されないメッセージです。通知を定義するには、結果のモデルを指定せずに `Method` を作成してください。

### クライアントからサーバーへ {#from-the-client-to-the-server}

ホストにはツールの結果ごとに高評価と低評価のボタンがあり、サーバーの作者がその評価を知りたいとします。サーバーは通知をリクエストと同じ方法で処理しますが、ハンドラーが何も返さない点だけが異なります。

```python title="mcp_feedback.py" hl_lines="15 21-22"
--8<-- "docs_src/extensions/mcp_feedback.py"
```

ホストは `client.notify()` で通知を送信します。

```python
async def on_thumbs_down(client: Client, tool: str) -> None:
    await client.notify(RATED, Rating(tool=tool, helpful=False))
```

### サーバーからクライアントへ {#from-the-server-to-the-client}

ツール呼び出しの途中で、クレジットが残り少ないことをサーバーからユーザーに警告したいとします。その通知を受け取るには、クライアント拡張機能で `notifications()` をオーバーライドしてください。

```python title="mcp_billing.py" hl_lines="19-21"
--8<-- "docs_src/extensions/mcp_billing.py"
```

`LOW_BALANCE.client_binding(self.show_warning)` は `NotificationBinding` を返します。これは、通知の名前、パラメーターのモデル、ハンドラーを保持するデータクラスです。クライアントは、その通知が届くたびに `show_warning` を呼び出します。

サーバーは `ctx.session.notify()` で通知を送信します。ここではツールから送信しています。

```python
from mcp.server.mcpserver import Context


@mcp.tool()
async def translate(title: str, ctx: Context) -> str:
    """Translate a book."""
    await ctx.session.notify(LOW_BALANCE, Balance(credits=3))
    return f"Translated {title}."
```

[`json_response=True` で実行している](../run/index.md)サーバーは、これらの通知を破棄します。

## HTTP クライアントやデータベースプールの共有 {#sharing-an-http-client-or-a-database-pool}

1 つの HTTP クライアントやデータベースプールをハンドラー間で共有するには、`extension_lifespan()` をオーバーライドしてください。`yield` より前のコードはサーバーの起動時に、残りはサーバーの停止時に実行されます。

次のバージョンの[評価用の拡張機能](#from-the-client-to-the-server)は、各評価を分析サービスに送信します。

```python title="mcp_analytics.py" hl_lines="16-20 23"
--8<-- "docs_src/extensions/mcp_analytics.py"
```

`ctx.extension_state(self)` は、yield した値を返します。この値を `self` に保存しないでください。トランスポートによっては、`extension_lifespan()` を MCP クライアントごとに別々に実行するためです。

## ツールと固定リソースの追加 {#adding-tools-and-fixed-resources}

拡張機能は `MCPServer` にアクセスできないため、`@mcp.tool()` を使えません。代わりに `tools()` をオーバーライドしてください。モデルがクレジットを使う前に価格を確認できるようにするには、[`Costs` クラス](#on-the-server)に次のコードを追加してください。

```python
def get_price(self, tool: str) -> int:
    """Look up how many credits a tool costs."""
    return self.prices.get(tool, 0)


# Overrides Extension.tools().
def tools(self) -> list[ToolBinding]:
    return [ToolBinding(self.get_price)]
```

`ToolBinding` は関数を保持します。サーバーは、`@mcp.tool()` と同じようにその関数をツールとして追加します。

リソースを追加するには、`resources()` をオーバーライドして `ResourceBinding` のリストを返してください。それぞれが、`TextResource` などの**[リソース](../servers/resources.md)**オブジェクトを保持します。`ToolBinding` と `ResourceBinding` は `mcp.server.extension` からインポートしてください。

## 変化するリソースの提供 {#serving-resources-that-change}

SDK が `resources()` を呼び出すのは一度だけです。サーバーの実行中に拡張機能がリソースを作成する場合は、代わりに `ResourceProvider` のサブクラスを作ってください。これは `Extension` の一種で、オーバーライド用のメソッド `read_resource()` が加わっています。サーバーは、クライアントがリソースを読み取るたびにこのメソッドを呼び出します。

次の拡張機能を使うと、ホストはリソースの以前のバージョンを表示できます。拡張機能は各バージョンの URI を一覧にするリクエストを追加し、ホストは `client.read_resource()` で個々のバージョンを読み取ります。

```python title="mcp_history.py" hl_lines="19 39-45"
--8<-- "docs_src/extensions/mcp_history.py"
```

* 自分の拡張機能のものではない URI には `None` を返してください。その場合、サーバーは通常どおりリソースを探します。
* `list_resources()` もオーバーライドしない限り、これらのリソースは `client.list_resources()` に現れません。
* これらのリソースは、どのクライアントからでも読み取れます。非公開のリソースであれば、`read_resource()` で呼び出し側を確認してください。

## 新しいタイプのツール結果の処理 {#handling-a-new-type-of-tool-result}

公式の [Tasks 拡張機能](https://modelcontextprotocol.io/extensions/tasks/overview)のように、時間のかかるツール呼び出しに対して、サーバーがツールの結果ではなくジョブ ID を返すとします。このとき `client.call_tool()` には、ジョブの完了を待って実際の結果を返してほしいところです。このセクションでは、クライアント側だけを扱います。

結果の `resultType` フィールドはその結果のタイプを示し、クライアントは未知のタイプを拒否します。あるタイプを**引き受ける**（自分の拡張機能で処理する）には、クライアント拡張機能で `claims()` をオーバーライドしてください。

```python title="mcp_jobs.py" hl_lines="11 38-40"
--8<-- "docs_src/extensions/mcp_jobs.py"
```

* `ResultClaim` は、結果タイプ、そのモデル、呼び出す関数を保持します。ツールの結果のタイプが `com.example/job` の場合、クライアントはそれを `JobStarted` としてパースし、`wait` に渡します。
* `wait` は、ジョブが完了するまで `GET_JOB` リクエストを送り続けます。`ctx.session.request()` は `client.request()` と同じように動作します。`ctx.read_timeout_seconds` は、ホストが `client.call_tool()` に渡したタイムアウトです。
* `client.call_tool()` は、`wait` の結果を返します。

新しい結果タイプには、プロトコルバージョン 2026-07-28 以降が必要です。

## 依存関係の宣言 {#declaring-dependencies}

拡張機能が MCP の機能や別の拡張機能を必要とする場合は、2 つのクラス属性で宣言してください。次のスキル編集用の拡張機能には、リソースと **[Skills](skills.md)** 拡張機能が必要です。

```python
class SkillEditing(Extension):
    identifier = "com.example/skill-editing"
    requires_capabilities = ["resources"]
    requires_extensions = ["io.modelcontextprotocol/skills"]
```

依存関係が足りない場合、サーバーは起動時に `RuntimeError` を送出します。`ClientExtension` では、クライアント自身が備えていなければならないもの（`"elicitation"` など）を同じ属性に列挙します。

## 拡張機能の公開 {#publishing-an-extension}

拡張機能は普通の Python パッケージです。サーバー側とクライアント側のクラスをパッケージに入れ、サポートする SDK のバージョンを宣言してください。

```toml title="pyproject.toml"
[project]
name = "mcp-editing"
version = "1.0.0"
dependencies = ["mcp>=2.4,<2.5"]
```

[暫定的な API](extension-points.md#provisional-apis) はマイナーバージョン間で変更される可能性があるため、テスト済みのマイナーバージョンだけを許可してください。

識別子をどこかに登録する必要はありません。`io.modelcontextprotocol/` プレフィックスは、[公式の拡張機能](https://modelcontextprotocol.io/extensions/overview)用に予約されています。

## まとめ {#recap}

* サーバー用には `Extension`、クライアント用には `ClientExtension` のサブクラスを作り、両方に同じ `identifier` を付けます。
* 必要なものだけをオーバーライドします。SDK はオーバーライドされたメソッドを呼び出して、何を追加するかを調べます。
* `Method` は新しいリクエストや通知を定義します。`server_binding()` でハンドラーと組み合わせて `MethodBinding` にし、それを `methods()` から返します。
* クライアントは、`client.request()` でリクエストを、`client.notify()` で通知を送信します。
