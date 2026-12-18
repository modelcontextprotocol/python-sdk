---
translation:
  sections: [a838d57f003aed44, 4cbb50dd093bab6d, 42d9efcb9f542867, 7dea0ab08c0bf6ec, 91be9b73602abcf1, 6cdbad079f7b47f0, 5655ce552c12f75d, a2acf69ee0a51f7b, 1e3200649d4d888b, 35e0c9af6f89c40f, c851964bb3301907, 67affcf4d4f33626, d715db6f8dccc9cc, bbe63f3b131c72ae]
  tool: 1
---
# 構造化出力 {#structured-output}

単なる `str` を返すツールは、結果を 2 回生み出します。`content` にはテキストとして、`structured_content` には `{"result": "..."}` として入ります。

このページで扱うのは、その 2 つ目のチャネルです。それがどこから来るのか、どんな形を取りうるのか、そして SDK がその正しさをどう担保しているのかを見ていきます。

ひとことで言えば、**戻り値の型アノテーションが出力スキーマです**。もう書いてあります。

## 出力スキーマ {#the-output-schema}

```python title="server.py" hl_lines="9"
--8<-- "docs_src/structured_output/tutorial001.py"
```

重要なのはシグネチャの行、`-> int` です。

この行があるおかげで、SDK が `tools/list` で送るツールには、パラメーターから組み立てる入力スキーマ（こちらは **[ツール](tools.md)** で扱っています）の隣に `output_schema` が付きます。

```json
{
  "properties": {
    "result": {"type": "integer"}
  },
  "required": ["result"],
  "type": "object"
}
```

`int` 単体は JSON オブジェクトではないため、SDK はそれを `{"result": ...}` で**ラップ**します。ツールを呼び出すと、両方のチャネルが埋まります。

```python
result.content             # [TextContent(text="17")]
result.structured_content  # {"result": 17}
```

スカラーはどれも同じラッパーに包まれます。`str`、`int`、`float`、`bool`、`bytes`、`None` のすべてが対象です。

`bytes` の値は base64 ではなくテキストとして送られるため、有効な UTF-8 でなければ呼び出しは失敗します。バイナリデータの場合は、代わりに `Image`、`Audio`、`EmbeddedResource` のいずれかを返してください（**[画像、音声、アイコン](media.md)** を参照）。

## 2 つのチャネル {#two-channels}

なぜ同じ値を 2 回送るのでしょうか。

* `content` は**モデル**のためのものです。言語モデルが読むのはテキストであり、結果のうちモデルの目に入るのはこの部分だけです。
* `structured_content` は、モデルがその中で動いている**アプリケーション**のためのものです。つまり「17」を含んだ文章ではなく、`17` そのものが欲しいコードです。
* `output_schema` は両者をつなぐ契約で、ツールが一度でも呼ばれる前に公開されます。

返すのは Python の値 1 つです。3 つすべてを埋めるのは SDK です。

## モデルを返す {#return-a-model}

形を Pydantic の `BaseModel` として宣言し、そのインスタンスを返します。

```python title="server.py" hl_lines="8-11 15"
--8<-- "docs_src/structured_output/tutorial002.py"
```

今度は `WeatherData` **そのものが**スキーマです。ラッパーも `result` キーもありません。

```json
{
  "properties": {
    "temperature": {"description": "Degrees Celsius.", "type": "number"},
    "humidity": {"description": "Relative humidity, 0 to 1.", "type": "number"},
    "conditions": {"type": "string"}
  },
  "required": ["temperature", "humidity", "conditions"],
  "title": "WeatherData",
  "type": "object"
}
```

`structured_content` は、そのオブジェクトをフィールドごとにそのまま写したものです。

```python
result.structured_content  # {"temperature": 16.2, "humidity": 0.83, "conditions": "Overcast"}
```

モデルも置き去りにはしません。SDK は同じオブジェクトを JSON テキストにシリアライズして `content` に入れます。

```json
{
  "temperature": 16.2,
  "humidity": 0.83,
  "conditions": "Overcast"
}
```

`temperature` と `humidity` に付けた `Field(description=...)` がスキーマに入っている点に注目してください。**入力**を説明したのと同じ `Field` が、出力も説明します。

!!! info
    FastAPI の `response_model` を使ったことがあれば、これはすでにおなじみのはずです。宣言したレスポンスとして Pydantic モデルを置けば、シリアライズもドキュメント化も任せられる、というものです。唯一の違いは、ここでは戻り値のアノテーションだけで宣言が完結する点です。

## `TypedDict` {#a-typeddict}

どんな形にもクラスがふさわしいわけではありません。`TypedDict` でも同じスキーマになります。

```python title="server.py" hl_lines="8"
--8<-- "docs_src/structured_output/tutorial003.py"
```

`TypedDict` は実行時にはただの `dict` なので、組み立てて返すのもそれです。スキーマもバリデーションも `structured_content` も、`BaseModel` 版と同じルールに従います。クラスの docstring や `Annotated[..., Field(description=...)]` を足せばそれが説明になり、dict に入れなかった `NotRequired` のキーは `structured_content` にも入りません。

## データクラス {#a-dataclass}

データクラスも使えますし、属性に型ヒントの付いた普通のクラスならどれでも使えます。SDK が裏側で、アノテーションから Pydantic モデルを組み立てます。

```python title="server.py" hl_lines="8-9"
--8<-- "docs_src/structured_output/tutorial004.py"
```

書き方は 3 通り、スキーマは 1 つです。コードベースにすでにあるものを使ってください。

## リスト {#lists}

`list[...]` も JSON オブジェクトではないので、`{"result": ...}` ラッパーに包まれます。要素の型は、その中で `$defs` への参照になります。

```python title="server.py" hl_lines="15"
--8<-- "docs_src/structured_output/tutorial005.py"
```

```json
{
  "$defs": {
    "WeatherData": {
      "properties": {
        "temperature": {"type": "number"},
        "humidity": {"type": "number"},
        "conditions": {"type": "string"}
      },
      "required": ["temperature", "humidity", "conditions"],
      "title": "WeatherData",
      "type": "object"
    }
  },
  "properties": {
    "result": {"items": {"$ref": "#/$defs/WeatherData"}, "type": "array"}
  },
  "required": ["result"],
  "type": "object"
}
```

2 日分の予報を要求すると、`structured_content` は `{"result": [{...}, {...}]}` になります。`content` のほうは、要素ごとに 1 つずつ、**2 つ**の `TextContent` ブロックになります。リストは 1 本の文字列として丸ごと出力されるのではなく、モデル向けに平坦化されます。空のリストは `[]` というブロック 1 つになるので、その場合もモデルは答えを受け取れます。

`tuple[...]`、`set[...]`、`frozenset[...]`、ユニオンや `Optional[...]` も同じようにラップされます。型引数のない `list`、`tuple`、`set`、`frozenset` は `structured_output=True` を渡さない限り構造化出力になりません。`list` や `tuple` の場合は、先に **[コンテンツブロックとメディア](#content-blocks-and-media)** を読んでください。

## 辞書 {#dictionaries}

`dict[str, ...]`（または `typing.Dict[str, ...]`）は、それ自体がすでに JSON オブジェクトである唯一のジェネリック型なので、ラップされません。

```python title="server.py" hl_lines="9"
--8<-- "docs_src/structured_output/tutorial006.py"
```

```json
{
  "additionalProperties": {"type": "number"},
  "type": "object"
}
```

```python
result.structured_content  # {"London": 16.2, "Reykjavik": 4.4}
```

キーは `str` でなければなりません。`dict[int, float]` は JSON オブジェクトになれないため、`{"result": ...}` ラッパーにフォールバックします。型引数のない `dict` はキーについても値についても何も示さないため、構造化出力になりません。スキーマを得るには、`dict[str, Any]` と書くか、`structured_output=True` を渡してください。後者の場合、`dict` は `dict[str, Any]` として扱われます。

辞書の結果は、バリデーションとシリアライズに Pydantic の `TypeAdapter` を使います。ツールの `FuncMetadata.output_model` を調べると、そこには辞書の型アノテーションそのものが入っています。

## `RootModel` {#a-rootmodel}

Pydantic の `RootModel` はモデルなので、ルートがリストやスカラー、ユニオンであってもラップされません。`RootModel[list[str]]` を返すと、`structured_content` はリストそのもの、つまり `["rain", "wind"]` になります。

**[レガシークライアント](../run/legacy-clients.md)** は、このフィールドにオブジェクトしか受け付けません。そのため、こうしたクライアントに対しては SDK がスキーマと値をラップし、`{"result": ["rain", "wind"]}` の形にします。

## バリデーション {#validation}

`output_schema` は単なるドキュメントではありません。関数が返すものは何であれ、サーバーを出る前に**このスキーマに照らして検証されます**。

値を手で組み立てているうちは、このことに気づきません。`WeatherData` が本当に `WeatherData` であることは、Pydantic がすでに保証しているからです。気づくのは、自分では制御できない場所からデータが来るようになった日です。

```python title="server.py" hl_lines="9 21"
--8<-- "docs_src/structured_output/tutorial007.py"
```

アノテーションは `WeatherData` を約束しています。ところが、上流のレスポンスが `humidity` を送ってこなくなりました。

!!! check
    `get_weather` を呼び出しても、中身が半分欠けたオブジェクトがこっそりクライアントに渡ることはありません。呼び出しは失敗します。クライアントは `Error executing tool get_weather` とともに `is_error=True` を受け取るので、モデルは、ありもしない天気を自信満々に読み上げる代わりに、呼び出しが失敗したと分かります。フィールド名は開発者向けに、サーバーログの `ERROR` レベルに出力されます。

    ```text
    Tool 'get_weather' raised an unexpected exception
    ...
    pydantic_core._pydantic_core.ValidationError: 1 validation error for WeatherData
    humidity
      Field required [type=missing, input_value={'temperature': 16.2, 'conditions': 'Overcast'}, input_type=dict]
    ```

ちなみに、`-> WeatherData` のツールから単なる `dict` を返してもかまいません。`json.loads` が返したのはまさにそれです。バリデーションの対象は Python の型ではなく、値です。

### NaN と無限大 {#nan-and-infinity}

JSON には `nan` や `inf` を表す方法がないため、`structured_content` では `null` として送られます。

どちらも Python では有効な浮動小数点数なので、サーバーはこれを検出しません。ところが、単なる `float` のスキーマは `null` を許容しないため、結果を検証するクライアントはその結果を拒否します。この SDK の `Client` は `RuntimeError` を送出します。

数値が未定義になりうる場合は、`float | None` と宣言してください。

```python title="server.py" hl_lines="11"
--8<-- "docs_src/structured_output/tutorial010.py"
```

Reykjavik を指定すると、呼び出しは成功します。

```python
result.structured_content  # {"result": None}
```

## オプトアウト {#opting-out}

戻り値のアノテーションが、プロトコルのためではなく型チェッカーのためにある場合もあります。`structured_output=False` を渡せば、ツールはテキストのみになります。

```python title="server.py" hl_lines="6"
--8<-- "docs_src/structured_output/tutorial008.py"
```

`output_schema` も、ラップも、バリデーションもありません。`structured_content` は `None` になり、`content` は返した文字列そのものです。

その逆の `structured_output=True` は、自動検出を必須要件に変えます。戻り値の型からスキーマを作れないツールは、テキストにフォールバックするのではなく、インポート時に例外を送出します。

## コンテンツブロックとメディア {#content-blocks-and-media}

コンテンツブロックとメディア（`TextContent`、`EmbeddedResource`、`Image`、`Audio` など）は、何もしなくてもオプトアウトされます。単体で返しても、`list`、`tuple`、`Sequence` の要素にしても、ユニオンの一方にしても同じです。これらはモデルが読むためのものなので、自動検出はそこからスキーマを導き出しません（`Image` と `Audio` については **[画像、音声、アイコン](media.md)** で扱っています）。それでも `structured_output=True` を渡せば、コンテンツブロックのクラスにはスキーマが強制されます。

型引数のない `list` や `tuple` も、要素がコンテンツブロックかもしれないため、オプトアウトされます。もし出力スキーマがあると、SDK は各画像を 2 回送ってしまいます。1 回はモデル向けのブロックとして、もう 1 回は `structured_content` 内の base64 としてです。要素の型を書いて（`list[str]`、`tuple[int, ...]`）スキーマを得るか、`structured_output=True` を渡して任意の型の要素を許可してください。その場合、SDK はすべての要素を JSON にシリアライズする必要があるため、`Image` や `Audio` の要素があると呼び出しは失敗します。オプトアウトされるのは、アノテーション全体が型引数のない `list` または `tuple` である場合だけです。`list | None` は、ほかのユニオンと同じようにラップされます。

## 型ヒントのないクラス {#a-class-without-type-hints}

頼んでもいないのに非構造化になってしまう道が 1 つだけあります。**本体にアノテーションが 1 つもない**クラスを返すことです。

```python title="server.py" hl_lines="6-9"
--8<-- "docs_src/structured_output/tutorial009.py"
```

`Station` は `__init__` の中で `name` と `online` を設定していますが、クラス自体は何も宣言していません。SDK はクラスのアノテーションを読みにいき、何も見つからず、諦めます。

!!! warning
    しかも**黙って**諦めます。`output_schema` は `None`、`structured_content` も `None` で、モデルが読むテキストはオブジェクトの `repr` です。

    ```text
    "<server.Station object at 0x7f539d75b230>"
    ```

    エラーも警告もなく、役に立たないツールができあがります。アノテーションをクラス本体へ移すか、`structured_output=True` を渡してください。後者なら、モジュールをインポートした瞬間に `Function get_station: return type <class 'server.Station'> is not serializable for structured output` というハードエラーに変わります。

!!! tip
    完全な制御が必要な場合（`CallToolResult` を自分で組み立てたい、あるいはアプリケーションからは見えてモデルからは見えない `_meta` を付けたいなど）は、**[低レベル Server](../advanced/low-level-server.md)** を参照してください。

## まとめ {#recap}

* **戻り値の型アノテーション**が出力スキーマです。`tools/list` で `output_schema` として公開されます。
* スカラー、`list[...]`、`tuple[...]`、`set[...]`、ユニオンは `{"result": ...}` でラップされます。モデル、`TypedDict`、データクラス、アノテーション付きクラス、`dict[str, ...]` はもともとオブジェクトなので、そのままです。
* どの結果も `content`（モデル向けのテキスト）**と** `structured_content`（アプリケーション向けのデータ）の両方を持ちます。
* 返したものはスキーマに照らして検証されます。食い違いは壊れた結果ではなく、ツールエラーになります。
* `structured_output=False` を渡すと、そのツールはオプトアウトします。コンテンツブロック、`Image`、`Audio` はデフォルトでオプトアウトします。型引数のない `dict`、`list`、`tuple`、`set`、`frozenset` も同様です。型ヒントのないクラスは黙ってオプトアウトするので、気をつけてください。

これで、ツールが返せるものはすべて押さえました。次は 2 つ目のプリミティブ、**[リソース](resources.md)** です。
