---
translation:
  sections: [2722d5d7fb74790d, d54f1177c87ab916, 91e9c95830abf522, 42d9894749a7519f, 441ff7210ee07748, 000a1780e3e47260, 9fa6b74cc452c232, be92559917b06ef6]
  tool: 1
---
# スキル {#skills}

**スキル**は、1 つの仕事のやり方をエージェントに教える指示をまとめたディレクトリです。エージェントは最初に名前と説明を確認し、残りは必要になったときにだけ読みます。

[Skills 拡張機能](https://modelcontextprotocol.io/extensions/skills/overview)を使うと、サーバーはツールと一緒に、そのツールを説明するスキルも提供できます。

!!! warning
    Skills API は**暫定的**なもので、2.x のマイナーリリースで変更される可能性があります。この拡張機能は[ベータ](https://modelcontextprotocol.io/extensions/overview#extension-lifecycle)段階のため、今後も仕様に破壊的変更が入ることがあります。

`skills` エクストラをインストールしてください。YAML パーサーが追加されます。

```bash
uv add "mcp[cli,skills]"
```

**[ホストがサーバーを起動する](../get-started/real-host.md)**場合、サーバーはプロジェクトの環境の外で動作します。そのため、`uv run` または `mcp install` コマンドに `--with pyyaml` を追加してください。

## スキルを提供する {#serving-a-skill}

書店のサーバーに、注文を調べるツールと返金を申請するツールがあるとします。エージェントには返品ポリシーと従うべき手順も必要ですが、ツールの説明に書くには長すぎます。専用のディレクトリを用意して、スキルにまとめてください。

```text
server.py
skills/
└── refunds/
    ├── SKILL.md
    └── references/
        └── policy.md
```

`SKILL.md` は [Agent Skills](https://agentskills.io/) の形式に従います。YAML の**フロントマター**には、`name`（ディレクトリ名と一致する必要があります）と `description` を書きます。

```markdown title="skills/refunds/SKILL.md"
--8<-- "docs_src/skills/skills/refunds/SKILL.md"
```

返品ポリシーを `references/policy.md` に書いたら、`skills/` ディレクトリを `Skills` に渡してください。

```python title="server.py" hl_lines="6"
--8<-- "docs_src/skills/tutorial001.py"
```

* `SKILL.md` があるディレクトリは、階層の深さにかかわらずすべてスキルです。複数のパスからスキルを読み込むには、`Skills(first, second)` と書いてください。
* スキル内のファイルはすべて、`skill://refunds/references/policy.md` のようなリソースになります。`.env` などの隠しファイルは除外され、シンボリックリンクがあるとデフォルトでは `ValueError` が送出されます。
* ファイルは起動時に一度だけ読み込まれます。編集内容を反映するには、サーバーを再起動してください。

無効なスキルがあるとサーバーは起動せず、修正すべき点がエラーに表示されます。

```text
ValueError: refunds/SKILL.md: name must be 'refunds', to match its directory
```

## Python でスキルを書く {#writing-a-skill-in-python}

コードやデータからスキルを組み立てるには、`SkillDefinition` を作成して `Skills` に渡してください。SDK が、`instructions` を本文とする `SKILL.md` を生成します。

次のスキルは、在庫のインポートファイルの書き方をエージェントに伝えます。ファイルの JSON Schema を `Book` クラスから生成すれば、両者を常に一致させておけます。

```python title="server.py" hl_lines="17-26 28"
--8<-- "docs_src/skills/tutorial002.py"
```

* `files` は、各補助ファイルのパスをそのテキストまたはバイト列に対応付けます。
* フロントマターのほかのフィールドを設定するには、`SkillDefinition` に `frontmatter={"license": "MIT"}` を渡してください。
* ディレクトリと定義のリストをまとめて提供するには、`Skills(directory, *definitions)` と書いてください。
* `SKILL.md` のテキストがすでにある場合は、代わりに `Skills({"refunds/SKILL.md": text})` のように辞書を渡してください。

## エージェントでスキルを使う {#using-skills-in-your-agent}

エージェントを作る場合は、どのようなスキルがあるかをモデルに伝え、スキルを読むためのツールを渡す必要があります。

### システムプロンプトにスキルの一覧を載せる {#listing-skills-in-the-system-prompt}

`SkillsClientExtension` 拡張機能を登録し、各スキルの説明をシステムプロンプトに入れてください。

```python title="client.py" hl_lines="10 15-16"
--8<-- "docs_src/skills/tutorial001_client.py"
```

**[スキルを提供する](#serving-a-skill)**で作ったサーバーを `uv run mcp run server.py --transport streamable-http` で起動してから、`client.py` を実行してください。

```text
The Bookshop MCP server has these skills. To use one, call read_skill with its URI.
- refunds (skill://refunds/SKILL.md): Handle a refund. Use when a customer wants to return a book.
```

`client.extension(SkillsClientExtension)` には、スキルとそのファイルを探すためのメソッドが 3 つあります。

* `list_skills()` はすべてのページを取得し、無効なスキルは除外します。各 `Skill` は**エントリ**で、スキルのフロントマターに加えて、各ファイルのサイズと SHA-256 ダイジェストを持ちます。ファイルはダウンロードされません。
* `get_skill(uri)` は、`SKILL.md` の URI を指定してエントリを 1 つ取得します。サーバーが一覧に載せていないエントリも取得できます。
* `read_directory(uri)` は、サーバーが対応していれば、`skill://refunds/references` などのディレクトリの内容を一覧で返します。

レスポンスの形式が不正な場合やサーバーが Skills に対応していない場合は、3 つとも `ValueError` を送出します。Skills に対応しているかどうかを確認するには、`SkillsClientExtension.identifier in (client.server_capabilities.extensions or {})` を使ってください。

### モデルがスキルを読めるようにする {#letting-the-model-read-a-skill}

拡張機能の `read_file` メソッドを使って、`read_skill` ツールを書いてください。

```python title="skill_reader.py" hl_lines="19"
--8<-- "docs_src/skills/tutorial002_client.py"
```

`client.py` の `async with` ブロック内で `SkillReader(client)` を作成し、その `read_skill` メソッドをツールとしてモデルに渡してください。購入者から返金を求められると、モデルは `read_skill` を呼び出して指示を読み、もう一度呼び出して `references/policy.md` を読みます。

`read_file` は、各ファイルを返す前に**検証**します。ファイルがエントリに載っていることを確認し、ファイルのサイズとダイジェストをエントリと照合します。`SKILL.md` の場合は、フロントマターも照合します。いずれかのチェックに失敗すると、`SkillVerificationError` が送出されます。

スキルはサーバー側で変更されることがあります。そのため `read_skill` は、モデルが `SKILL.md` を読むたびに最新のエントリを取得し、ほかのファイルをそのエントリと照合します。ユーザーがスキルを承認する仕組みにしている場合は、`skill.resources` が変わったときに改めて承認を求めてください。

* `file.content` には生のバイト列が入っており、画像などのファイルに使えます。
* `resources` が `"dynamic"` のスキルにはダイジェストがないため、`allow_dynamic=True` を渡さない限り、`read_file` は `SkillVerificationError` を送出します。
* キャッシュしたコピーなど、すでに手元にあるバイト列を検証するには、`mcp.extensions.skills.client` の `verify_file(skill, path, content)` を呼び出してください。
* 約 1 MB を超えるファイルでは、**[トランスポート](../client/transports.md)**の `max_sse_event_size` の引き上げが必要になることがあります。

!!! warning "スキルは信頼できない入力"
    ダイジェストの一致からわかるのは、ファイルがサーバーの示したものと同じだということであり、安全だということではありません。スキルの提供元のサーバーをモデルに伝え、スキルのスクリプトを実行したり `allowed-tools` を適用したりする前には、ユーザーに確認してください。ホストを作る前に、この拡張機能の[セキュリティに関する考慮事項](https://modelcontextprotocol.io/extensions/skills/overview#security-considerations)を読んでください。

## 低レベルの Server で使う {#on-the-low-level-server}

**[低レベルの Server](low-level-server.md)** には、`apply_extensions` を使って同じ拡張機能を登録してください。

```python title="server.py" hl_lines="7"
--8<-- "docs_src/skills/tutorial003.py"
```

サーバーに独自のリソースハンドラーがある場合、スキルのファイル以外のリソースは引き続きそのハンドラーが提供します。

## ユーザーごとに異なるスキル {#different-skills-for-different-users}

購入者とスタッフが同じサーバーを使っていて、割引を適用するスキルはスタッフにだけ見せたいとします。

`Skills(directory)` は `Skills(SkillCatalog(directory))` の省略形です。**カタログ**は、スキル一式とそのファイルをメモリに保持します。

リクエストごとにカタログを選ぶには、`get_catalog` に非同期関数を渡してください。このサーバーに**[認可](../run/authorization.md)**を追加すると、`staff` スコープを持つ呼び出し側は追加のスキルを使えるようになります。

```python title="server.py" hl_lines="12-14 17"
--8<-- "docs_src/skills/tutorial004.py"
```

呼び出し側が一覧を取得したり読んだりできるのは、関数が返したカタログにあるスキルだけです。呼び出し側にスキルを 1 つも提供しない場合は、空の `SkillCatalog()` を返してください。

`get_catalog` を使えば、再起動せずにスキルを更新することもできます。ファイルが変更されたら新しいカタログを作り、それを返してください。

## 独自のハンドラーを書く {#writing-your-own-handlers}

スキルがメモリに収まらない場合や、読み取りのたびに内容を生成する場合は、`Skills(list_skills=..., get_skill=...)` でハンドラーを渡してください。どちらも `(ctx, params)` を受け取り、`mcp.extensions.skills.types` の `ListSkillsResult` または `GetSkillResult` を返す非同期関数です。

* ファイルは自分でリソースとして登録してください。スキルを一覧から外しても読み取りは防げないため、リソースハンドラーでもアクセス権を確認してください。
* 各エントリは `Skill(uri=..., frontmatter=..., resources=...)` で作成してください。`resources` にはすべてのファイルを列挙します。内容のダイジェストが一定しない場合は `"dynamic"` にします。
* `get_skill` は、`list_skills` が一覧に載せないものも含め、呼び出し側が使えるすべてのスキルについてエントリを返す必要があります。
* クライアントがディレクトリの内容を一覧できるようにするには、`read_directory=` も渡してください。そのハンドラーがディスクから読み取る場合は、`mcp.shared.path_security.safe_join` でパスを組み立ててください。
* クライアントが結果をキャッシュできるようにするには、結果に `ttl_ms` を設定してください。`cache_scope="public"` は、結果がすべてのユーザーで同じ場合にだけ使ってください。

## まとめ {#recap}

* `Skills(directory)` は、`MCPServer` または低レベルの `Server` で、ディレクトリ内のスキルを提供します。
* `Skills(SkillDefinition(...))` は、Python で書いたスキルを提供します。
* `Skills(get_catalog=...)` は、リクエストごとにスキルを選びます。
* `Skills(list_skills=..., get_skill=...)` を使うと、各リクエストに自分で応答できます。
* `client.extension(SkillsClientExtension)` はサーバーのスキルの一覧を取得し、その `read_file` はファイルをダウンロードして検証します。
