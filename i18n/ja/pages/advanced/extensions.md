---
translation:
  sections: [d3263b27556c70c3, 015d349b2dda83ce, 6e562895b0edf3a0, 23baab78107ff2e3, 79f5223a8739e511, 51848ceb46f5050b, 9a1b13e1f60d8a8a]
  tool: 1
---
# 拡張機能を使う {#using-extensions}

**拡張機能**は、MCP にオプションの機能を追加します。この機能は、サーバーとクライアントの両方がサポートしている場合に動作します。

SDK には次の 2 つの拡張機能が含まれています。ほかの拡張機能も Python パッケージとしてインストールできます。

* **[Skills](skills.md)** を使うと、返金処理などのタスクの指示をサーバーからエージェントに渡せます。
* **[MCP Apps](apps.md)** を使うと、ツールからユーザーにインタラクティブな HTML インターフェースを表示できます。

拡張機能はデフォルトでは無効です。有効にするには、サーバーやクライアントを作成するときに `extensions=[...]` で渡してください。

このページの例では Skills を使います。Skills には `skills` エクストラが必要です。

```bash
uv add "mcp[cli,skills]"
```

## サーバーで使う {#using-an-extension}

拡張機能を作成して、`MCPServer` に渡してください。

```python title="server.py" hl_lines="3 6"
--8<-- "docs_src/skills/tutorial001.py"
```

受け取る引数は拡張機能ごとに異なります。`Skills` は、スキルを置くディレクトリを受け取ります。そのディレクトリにスキルを作成してください。

```markdown title="skills/refunds/SKILL.md"
---
name: refunds
description: Handle a refund. Use when a customer wants to return a book.
---

Call `get_order`. If the book arrived in the last 30 days, call `request_refund`.
```

拡張機能を有効にすると、次の 2 点が変わります。

* サーバーが新しいリクエストを処理するようになります。たとえば Skills は、サーバーのスキル一覧を取得するリクエストを追加します。
* サーバーの**ケイパビリティ**にその拡張機能が載ります。ケイパビリティは、サーバーが何をサポートしているかをクライアントに伝えるものです。

Skills をサポートしていないクライアントでも、接続してツールを呼び出せます。

## クライアントで使う {#using-a-client-extension}

クライアントでは、サーバーとは別のクラスを使います。Skills の場合は `SkillsClientExtension` です。

```python title="client.py" hl_lines="4 8-10"
--8<-- "docs_src/extensions/skills_client.py"
```

* `extensions=[SkillsClientExtension()]` で拡張機能を有効にします。クライアントは、Skills をサポートしていることをサーバーに伝えます。
* `client.extension(SkillsClientExtension)` は、有効にした拡張機能を探し、そのリクエストを送信するオブジェクト（ここでは `SkillsClient`）を返します。使えるのは `async with` ブロックの中だけです。
* `skills.list_skills()` は、サーバーにスキルの一覧を要求します。

サーバーを起動してください。

```console
uv run mcp run server.py --transport streamable-http
```

次に、別のターミナルで `uv run client.py` を実行してください。

```text
refunds: Handle a refund. Use when a customer wants to return a book.
```

### サーバーが拡張機能をサポートしているか確認する {#checking-that-a-server-supports-an-extension}

どの拡張機能にも、`io.modelcontextprotocol/skills` のような**識別子**があります。自分で管理していないサーバーに接続する場合は、拡張機能を使う前に、サーバーのケイパビリティにその識別子があるか確認してください。

```python
def supports_skills(client: Client) -> bool:
    extensions = client.server_capabilities.extensions or {}
    return "io.modelcontextprotocol/skills" in extensions
```

### クライアントクラスのない拡張機能 {#extensions-without-a-client-class}

MCP Apps では HTML を自分のコードで表示するため、クライアントクラスがありません。クライアントが MCP Apps をサポートしていることをサーバーに伝えるには、`advertise()` を使ってください。この関数は識別子と、拡張機能の仕様で必要とされる設定を受け取り、`Client` に渡す拡張機能を返します。

```python
from mcp import Client
from mcp.client import advertise

apps = advertise("io.modelcontextprotocol/ui", {"mimeTypes": ["text/html;profile=mcp-app"]})
client = Client("http://localhost:8000/mcp", extensions=[apps])
```

## 低レベルの Server で使う {#on-the-low-level-server}

**[低レベルの Server](low-level-server.md)** には `extensions` 引数がありません。サーバーが起動する前に、すべての拡張機能を渡して `apply_extensions` を一度だけ呼び出してください。

```python title="server.py" hl_lines="7"
--8<-- "docs_src/skills/tutorial003.py"
```

MCP Apps のようにツールを追加する拡張機能は、`MCPServer` でのみ動作します。

## 拡張機能を有効にする前に {#what-an-extension-cannot-do}

拡張機能は、自分のコードと同じプロセス内で動作します。自分で用意した**[ミドルウェア](middleware.md)**がチェックした後でも、拡張機能はリクエストや結果を読み取ったり変更したりできます。そのため、信頼できる拡張機能だけを有効にしてください。

`client.extension()` と `apply_extensions` は[暫定的](extension-points.md#provisional-apis)なもので、2.x のマイナーリリースで変更される可能性があります。

## 独自の拡張機能を書く {#writing-your-own}

<span id="the-identifier"></span><span id="contributing-tools"></span><span id="serving-your-own-methods"></span>
<span id="the-client-side"></span><span id="intercepting-toolscall"></span><span id="extension-verbs"></span>
<span id="writing-a-client-extension"></span>
MCP に独自の機能を追加するには、**[拡張機能を書く](writing-extensions.md)**を参照してください。

## まとめ {#recap}

* 拡張機能は、`extensions=[...]` で `MCPServer` または `Client` に渡します。低レベルの `Server` では `apply_extensions` を呼び出します。
* `client.extension(...)` は、拡張機能のリクエストを送信するオブジェクトを返します。
* サーバーがどの拡張機能をサポートしているかは、`client.server_capabilities.extensions` でわかります。
