---
translation:
  sections: [e81da19630149750, 8ecdd311dd3a1cb2, 32662ab4ec7acd30, 683a41491a442156, a07f3f5b151ab746, bf6e476b712930c0, 6de30c69c075f6ce]
  tool: 1
---
# MCP Python SDK {#mcp-python-sdk}

**MCP サーバーとクライアントを構築するための公式 Python SDK です。**

!!! info "このドキュメントは v2 向け"
    v1 から移行する場合は、**[v2 の新機能](whats-new.md)**、**[移行ガイド](migration.md)**、**[v1 のドキュメント](https://py.sdk.modelcontextprotocol.io/v1/)**を参照してください。

## MCP とは {#what-is-mcp}

[Model Context Protocol](https://modelcontextprotocol.io) を使うと、データや機能を安全かつ標準化された方法で LLM アプリケーションに公開するサーバーを構築できます。Web API のようなものですが、LLM とのやり取りのために設計されています。この SDK では次のことができます。

* **MCP サーバーの構築。** ツール、リソース、プロンプトをあらゆる MCP ホストに公開できます。
* **MCP クライアントの構築。** あらゆる MCP サーバーに接続できます。
* 標準のトランスポートすべてに対応：stdio、Streamable HTTP、SSE。

## 機能 {#features}

* **型ヒントからスキーマを生成。** [ツール](servers/tools.md)、[リソース](servers/resources.md)、[プロンプト](servers/prompts.md)を Python の関数として書きます。SDK がスキーマを生成し、引数を検証します。
* **あらゆる MCP ホストで動作。** [サーバーを接続](get-started/real-host.md)して、Claude、Cursor、VS Code などから使えます。サーバーは現行のプロトコルバージョンと[それ以前のバージョン](run/legacy-clients.md)に対応します。
* **ローカルでもリモートでも。** stdio または Streamable HTTP で[サーバーを実行](run/index.md)するか、[FastAPI や Starlette のアプリに追加](run/asgi.md)できます。
* **OAuth 対応のクライアント。** [あらゆる MCP サーバーに接続](client/index.md)できます。[OAuth クライアント](client/oauth.md)がアクセストークンの取得、保存、更新を代わりに行います。
* **本番環境に対応。** [認可](run/authorization.md)を必須にし、[OpenTelemetry](run/opentelemetry.md) でリクエストをトレースし、[複数のワーカーで実行](run/deploy.md)できます。
* **拡張機能。** [MCP Apps](advanced/apps.md) で対話的な UI を追加したり、[Skills](advanced/skills.md) を提供したり、[独自の拡張機能を書いたり](advanced/writing-extensions.md)できます。
* **テストが簡単。** サブプロセスもポートも使わずに、メモリ内で [pytest からサーバーを呼び出せます](get-started/testing.md)。

この SDK は 1 日あたり平均 1,000 万回以上ダウンロードされています。利用しているプロジェクトには、[Claude Agent SDK](https://github.com/anthropics/claude-agent-sdk-python)、[FastMCP](https://github.com/PrefectHQ/fastmcp)、[Google ADK](https://github.com/google/adk-python)、[OpenAI Agents SDK](https://github.com/openai/openai-agents-python)、[Strands Agents](https://github.com/strands-agents/harness-sdk) などがあります。

この SDK が役に立ったら、[GitHub でスターを付けてください](https://github.com/modelcontextprotocol/python-sdk)。

## 要件 {#requirements}

Python 3.11 以上が必要です。

## インストール {#installation}

=== "uv"

    ```bash
    uv add "mcp[cli]"
    ```

=== "pip"

    ```bash
    pip install "mcp[cli]"
    ```

`[cli]` エクストラを付けると `mcp` コマンドが使えるようになります。開発には入れておくことをおすすめします。各依存関係の用途については[インストール](get-started/installation.md)を参照してください。

## 例 {#example}

### 作成する {#create-it}

`server.py` というファイルを作成します。

```python title="server.py"
--8<-- "docs_src/index/tutorial001.py"
```

これで完全な MCP サーバーです。

**ツール**を 1 つ（`add`）と、テンプレート化された**リソース**を 1 つ（`greeting://{name}`）公開しています。

### 実行する {#run-it}

```console
uv run mcp dev server.py
```

これでサーバーが起動し、[MCP Inspector](https://github.com/modelcontextprotocol/inspector) が開きます。サーバーをあれこれ触って試せる対話型の UI です。表示される URL を開いてください。

!!! note
    Inspector は Node.js アプリなので、`mcp dev` を使うには `PATH` 上に `npx` が必要です。

### 試してみる {#try-it}

Inspector で **Tools** を開き、`a=1`、`b=2` を指定して `add` を呼び出してください。

`3` が返ってきます。✨

Inspector はこのフォーム（`a` 用の必須の整数フィールドが 1 つ、`b` 用にもう 1 つ）を型ヒントから組み立てました。Claude も、そのほかのあらゆる MCP ホストも同じことをします。

今度は **Resources** を開き、`greeting://World` を読み取ってみてください。

```text
Hello, World!
```

### まとめ {#recap}

ここで、**書かなかった**ものに改めて目を向けてみましょう。

* JSON Schema はありません。`a: int, b: int` がそのままスキーマです。
* リクエストの解析も、シリアライズも、バリデーションのコードもありません。
* プロトコルの処理は一切ありません。

書いたのは、型ヒントと docstring を付けた Python 関数 2 つだけです。残りは SDK が引き受けます。

## 次に読むもの {#where-to-go-next}

* **[はじめに](get-started/index.md)**では、インストールから、テストも済んだ動作するサーバーの完成までを案内します。
* MCP サーバーを「使う」側のアプリケーションを作るなら、**[クライアント](client/index.md)**から始めてください。
* すでに FastAPI や Starlette のアプリがあるなら、**[既存のアプリに追加する](run/asgi.md)**でその中に MCP サーバーをマウントできます。
* 特定のエラーメッセージを探しているなら、**[トラブルシューティング](troubleshooting.md)**がメッセージの文言そのままで引けるように整理されています。
* v2 で何が変わったか気になるなら、**[v2 の新機能](whats-new.md)**が 5 分で読めるツアーです。
* v1 から移行するなら、**[移行ガイド](migration.md)**から始めてください。
* この SDK と FastMCP の関係が気になるなら、**[MCPServer と FastMCP](fastmcp.md)**を参照してください。
* 正確なシグネチャを探しているなら、**[API リファレンス](api/mcp/index.md)**がソースから生成されています。
* LLM と一緒に読んでいるなら、このドキュメントは [llms.txt](https://llmstxt.org/) 形式でも公開されています。[llms.txt](https://py.sdk.modelcontextprotocol.io/llms.txt) は各ページの索引で、[llms-full.txt](https://py.sdk.modelcontextprotocol.io/llms-full.txt) は全ページを 1 つのファイルに収めたものです。
