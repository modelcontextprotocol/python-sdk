---
translation:
  sections: [a838d57f003aed44, 4cbb50dd093bab6d, 42d9efcb9f542867, 7dea0ab08c0bf6ec, 91be9b73602abcf1, 6cdbad079f7b47f0, 5655ce552c12f75d, a2acf69ee0a51f7b, 1e3200649d4d888b, 35e0c9af6f89c40f, c851964bb3301907, 67affcf4d4f33626, d715db6f8dccc9cc, bbe63f3b131c72ae]
  tool: 1
---
# Yapılandırılmış çıktı {#structured-output}

Düz bir `str` döndüren bir araç, sonucu iki kez üretir: `content` içinde metin olarak ve `structured_content` içinde `{"result": "..."}` olarak.

Bu sayfa o ikinci kanalla ilgili: nereden geldiği, alabileceği her biçim ve SDK'nın onu nasıl tutarlı tuttuğu.

Kısaca: **dönüş türü açıklaması (annotation) çıktı şemasıdır**. Onu zaten yazdınız.

## Çıktı şeması {#the-output-schema}

```python title="server.py" hl_lines="9"
--8<-- "docs_src/structured_output/tutorial001.py"
```

Önemli olan satır imza: `-> int`.

Bu sayede SDK'nın `tools/list` sırasında gönderdiği araç, parametrelerinizden oluşturduğu girdi şemasının yanında (onu **[Araçlar](tools.md)** sayfası anlatır) bir de `output_schema` taşır:

```json
{
  "properties": {
    "result": {"type": "integer"}
  },
  "required": ["result"],
  "type": "object"
}
```

Tek başına bir `int` JSON nesnesi değildir, bu yüzden SDK onu `{"result": ...}` içine **sarar**. Aracı çağırdığınızda iki kanal da dolar:

```python
result.content             # [TextContent(text="17")]
result.structured_content  # {"result": 17}
```

Her skaler aynı sarmalayıcıyı alır: `str`, `int`, `float`, `bool`, `bytes`, `None`.

`bytes` değeri base64 olarak değil, metin olarak gönderilir; bu yüzden geçerli UTF-8 olmalıdır, yoksa çağrı başarısız olur. İkili veri için bunun yerine `Image`, `Audio` veya `EmbeddedResource` döndürün (**[Görseller, ses ve simgeler](media.md)** sayfasına bakın).

## İki kanal {#two-channels}

Neden aynı değer iki kez gönderiliyor?

* `content` **model** içindir. Bir dil modeli metin okur; sonucun gördüğü tek kısmı budur.
* `structured_content`, modelin içinde çalıştığı **uygulama** içindir: "17" geçen bir cümle değil, `17` isteyen kod.
* `output_schema` ikisi arasındaki sözleşmedir ve araç daha hiç çağrılmadan yayımlanır.

Siz tek bir Python değeri döndürürsünüz. Üçünü de SDK doldurur.

## Bir model döndürme {#return-a-model}

Biçimi bir Pydantic `BaseModel` olarak bildirin ve bir örneğini döndürün:

```python title="server.py" hl_lines="8-11 15"
--8<-- "docs_src/structured_output/tutorial002.py"
```

Artık şema `WeatherData`'nın **kendisi**. Sarmalayıcı yok, `result` anahtarı yok:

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

`structured_content` alan alan o nesnedir:

```python
result.structured_content  # {"temperature": 16.2, "humidity": 0.83, "conditions": "Overcast"}
```

Model de dışarıda kalmaz. SDK aynı nesneyi `content` için JSON metnine serileştirir:

```json
{
  "temperature": 16.2,
  "humidity": 0.83,
  "conditions": "Overcast"
}
```

`temperature` ve `humidity` üzerindeki `Field(description=...)` bilgisinin şemaya düştüğüne dikkat edin. **Girdilerinizi** tanımlayan aynı `Field`, çıktılarınızı da tanımlar.

!!! info
    FastAPI'nin `response_model`'ını kullandıysanız bunu zaten biliyorsunuz: bildirilen yanıt olarak
    bir Pydantic modeli, sizin yerinize serileştirilir ve belgelenir. Tek fark, burada bildirimin
    tamamının dönüş açıklaması olmasıdır.

## Bir `TypedDict` {#a-typeddict}

Her biçim bir sınıfı hak etmez. Bir `TypedDict` aynı şemayı üretir:

```python title="server.py" hl_lines="8"
--8<-- "docs_src/structured_output/tutorial003.py"
```

`TypedDict` çalışma zamanında düz bir `dict`'tir; siz de onu oluşturup döndürürsünüz. Şema, doğrulama ve `structured_content`, `BaseModel` sürümüyle aynı kurallara uyar: bir sınıf docstring'i ya da `Annotated[..., Field(description=...)]` ekleyin, bunlar şemadaki tanımlar (description) olur; dict'in dışında bıraktığınız bir `NotRequired` anahtar da `structured_content`'in dışında kalır.

## Bir dataclass {#a-dataclass}

Dataclass'lar da çalışır; öznitelikleri tür ipucu taşıyan herhangi bir sıradan sınıf da öyle. SDK arka planda açıklamalardan bir Pydantic modeli oluşturur.

```python title="server.py" hl_lines="8-9"
--8<-- "docs_src/structured_output/tutorial004.py"
```

Üç yazım, tek şema. Kod tabanınızda hangisi varsa onu kullanın.

## Listeler {#lists}

Bir `list[...]` de JSON nesnesi değildir, bu yüzden `{"result": ...}` sarmalayıcısını alır; öğe türünüz içinde bir `$defs` başvurusu olarak yer alır:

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

İki günlük bir tahmin istediğinizde `structured_content`, `{"result": [{...}, {...}]}` olur. `content` ise öğe başına bir tane olmak üzere **iki** `TextContent` bloğuna dönüşür: liste, model için tek bir dizge olarak dökülmek yerine düzleştirilir. Boş liste tek bir `[]` bloğuna dönüşür; böylece model yine de bir yanıt alır.

`tuple[...]`, `set[...]`, `frozenset[...]`, union'lar ve `Optional[...]` aynı şekilde sarılır. Yalın bir `list`, `tuple`, `set` veya `frozenset` için, `structured_output=True` geçirmediğiniz sürece yapılandırılmış çıktı üretilmez. `list` veya `tuple` için önce **[İçerik blokları ve medya](#content-blocks-and-media)** bölümünü okuyun.

## Sözlükler {#dictionaries}

`dict[str, ...]` (veya `typing.Dict[str, ...]`) zaten bir JSON nesnesi *olan* tek generic türdür, bu yüzden sarılmaz:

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

Anahtarlar `str` olmalıdır. Bir `dict[int, float]` JSON nesnesi olamaz, bu yüzden `{"result": ...}` sarmalayıcısına geri düşer. Yalın bir `dict`, anahtarları veya değerleri hakkında hiçbir şey söylemez; bu yüzden onun için yapılandırılmış çıktı üretilmez. Şema elde etmek için `dict[str, Any]` yazın ya da `structured_output=True` geçirin; bu seçenek `dict`'i `dict[str, Any]` olarak ele alır.

Sözlük sonuçları, doğrulama ve serileştirme için Pydantic'in `TypeAdapter` sınıfını kullanır. Bir aracın `FuncMetadata.output_model` değerini incelerseniz, sözlük türü açıklamasının kendisini tuttuğunu görürsünüz.

## Bir `RootModel` {#a-rootmodel}

Pydantic `RootModel` da bir modeldir; bu yüzden kökü liste, skaler veya union olsa bile sarılmaz. Bir `RootModel[list[str]]` döndürdüğünüzde `structured_content` listenin kendisi olur: `["rain", "wind"]`.

**[Eski nesil istemciler](../run/legacy-clients.md)** bu alanda yalnızca nesne kabul eder, bu yüzden SDK onlar için şemayı ve değeri sarar: `{"result": ["rain", "wind"]}`.

## Doğrulama {#validation}

`output_schema` belgeleme değildir. Fonksiyonunuz ne döndürürse döndürsün, sunucudan çıkmadan önce **ona göre doğrulanır**.

Değeri elle oluşturduğunuz sürece bunu fark etmezsiniz: Pydantic, `WeatherData`'nızın bir `WeatherData` olduğundan zaten emin olmuştur. Bunu, verinin sizin denetlemediğiniz bir yerden geldiği gün fark edersiniz:

```python title="server.py" hl_lines="9 21"
--8<-- "docs_src/structured_output/tutorial007.py"
```

Açıklama `WeatherData` vaat ediyor. Üst servisin yanıtı `humidity` göndermeyi bırakmış.

!!! check
    `get_weather`'ı çağırdığınızda istemciye sessizce yarı boş bir nesne vermez. Çağrı başarısız
    olur: istemci `Error executing tool get_weather` iletisiyle birlikte `is_error=True` alır; böylece
    model, var olmayan bir hava durumunu kendinden emin biçimde okumak yerine çağrının başarısız
    olduğunu bilir. Alanın adı ise sizin için, sunucu log'unda `ERROR` düzeyinde:

    ```text
    Tool 'get_weather' raised an unexpected exception
    ...
    pydantic_core._pydantic_core.ValidationError: 1 validation error for WeatherData
    humidity
      Field required [type=missing, input_value={'temperature': 16.2, 'conditions': 'Overcast'}, input_type=dict]
    ```

Bu arada, `-> WeatherData` bir araçtan düz bir `dict` döndürmek sorun değil. `json.loads`'un ürettiği tam olarak buydu. Doğrulama Python türüne değil, değere uygulanır.

### NaN ve sonsuzluk {#nan-and-infinity}

JSON'da `nan` veya `inf` yazmanın bir yolu yoktur, bu yüzden bunlar `structured_content` içinde `null` olarak gönderilir.

Sunucu bunu yakalamaz, çünkü ikisi de geçerli birer Python float değeridir. Ancak düz bir `float` için üretilen şema `null` değerine izin vermez; bu yüzden sonucu denetleyen bir istemci onu reddeder. Bu SDK'nın `Client`'ı `RuntimeError` fırlatır.

Bir sayı tanımsız olabiliyorsa onu `float | None` olarak bildirin:

```python title="server.py" hl_lines="11"
--8<-- "docs_src/structured_output/tutorial010.py"
```

Reykjavik'i sorduğunuzda çağrı başarılı olur:

```python
result.structured_content  # {"result": None}
```

## Devre dışı bırakma {#opting-out}

Bazen dönüş açıklaması protokol için değil, tür denetleyiciniz içindir. `structured_output=False` geçirin; araç yalnızca metin üretir:

```python title="server.py" hl_lines="6"
--8<-- "docs_src/structured_output/tutorial008.py"
```

`output_schema` yok, sarmalama yok, doğrulama yok. `structured_content` `None`'dır ve `content` döndürdüğünüz dizgedir.

Tersi olan `structured_output=True`, otomatik algılamayı bir zorunluluğa çevirir: dönüş türü şema üretemeyen bir araç, metne geri düşmek yerine içe aktarma anında istisna fırlatır.

## İçerik blokları ve medya {#content-blocks-and-media}

İçerik blokları ve medya (`TextContent`, `EmbeddedResource`, `Image`, `Audio` ve benzerleri; tek başlarına, bir `list`, `tuple` ya da `Sequence`'in öğeleri olarak veya bir union'ın kolları olarak) sizin yerinize devre dışı bırakılır: bunlar modelin okuması içindir, bu yüzden otomatik algılama onlardan şema türetmez (`Image` ve `Audio`'yu **[Görseller, ses ve simgeler](media.md)** sayfası anlatır). `structured_output=True`, içerik bloğu sınıfları için yine de bir şemayı zorunlu kılar.

Yalın bir `list` veya `tuple` için de yapılandırılmış çıktı devre dışıdır, çünkü öğeleri içerik bloğu olabilir. Çıktı şeması olsaydı SDK her görseli iki kez gönderirdi: bir kez model için blok olarak, bir kez de `structured_content` içinde base64 olarak. Şema elde etmek için öğe türünü yazın (`list[str]`, `tuple[int, ...]`) ya da her türden öğeye izin vermek için `structured_output=True` geçirin. Bu durumda SDK her öğeyi JSON olarak serileştirmek zorundadır; dolayısıyla bir `Image` veya `Audio` öğesi çağrının başarısız olmasına yol açar. Devre dışı bırakma yalnızca açıklamanın tamamı yalın bir `list` veya `tuple` olduğunda geçerlidir: `list | None`, diğer union'lar gibi sarılır.

## Tür ipucu olmayan bir sınıf {#a-class-without-type-hints}

İstemeden yapılandırılmamış sonuca varmanın bir yolu vardır: **gövdesinde hiç açıklama olmayan** bir sınıf döndürmek.

```python title="server.py" hl_lines="6-9"
--8<-- "docs_src/structured_output/tutorial009.py"
```

`Station`, `name` ve `online` değerlerini `__init__` içinde atar, ama *sınıf* hiçbir şey bildirmez. SDK sınıf açıklamalarını okur, hiçbir şey bulamaz ve vazgeçer.

!!! warning
    **Sessizce** vazgeçer. `output_schema` `None`'dır, `structured_content` `None`'dır ve modelin
    okuduğu metin nesnenin `repr`'idir:

    ```text
    "<server.Station object at 0x7f539d75b230>"
    ```

    Hata yok, uyarı yok, işe yaramaz bir araç. Açıklamaları sınıf gövdesine taşıyın ya da
    `structured_output=True` geçirin; bu, modül içe aktarıldığı anda durumu kesin bir hataya çevirir:
    `Function get_station: return type <class 'server.Station'> is not serializable for structured output`.

!!! tip
    Tam denetim mi gerekiyor (`CallToolResult`'ı kendiniz oluşturmak ya da uygulamanın görüp
    modelin göremediği bir `_meta` eklemek)? Bunun yeri **[Düşük seviyeli Server](../advanced/low-level-server.md)**.

## Özet {#recap}

* **Dönüş türü açıklaması** çıktı şemasıdır. `tools/list` içinde `output_schema` olarak yayımlanır.
* Skalerler, `list[...]`, `tuple[...]`, `set[...]` ve union'lar `{"result": ...}` içine sarılır. Modeller, `TypedDict`'ler, dataclass'lar, açıklamalı sınıflar ve `dict[str, ...]` zaten nesnedir ve oldukları gibi kalırlar.
* Her sonuç hem `content` (metin, model için) **hem de** `structured_content` (veri, uygulama için) taşır.
* Döndürdüğünüz şey şemaya göre doğrulanır. Uyuşmazlık bozuk bir sonuç değil, bir araç hatasıdır.
* `structured_output=False`, bir araçta yapılandırılmış çıktıyı devre dışı bırakır. İçerik blokları, `Image`, `Audio` ve yalın bir `dict`, `list`, `tuple`, `set` veya `frozenset` için bu çıktı varsayılan olarak devre dışıdır; tür ipucu olmayan bir sınıfta ise sessizce devre dışı kalır, buna dikkat edin.

Artık bir aracın geri söyleyebileceği her şeye hâkimsiniz. Sırada ikinci ilkel yapı var: **[Kaynaklar](resources.md)**.
