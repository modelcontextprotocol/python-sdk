---
translation:
  sections: [2467763d5c1fe5f1, 6846b4ff55185c2b, 2df3fddd59cb6482, d9b83c73a342726c, f8f071199d8e912d, 106db03ce4844544, c57e35de58b660e3, c2a5c28dc7042b60, 68258173e450a061, c1c5b2037b15ebcd, 67ff79c54c6663c7, 5f181fec18761bd0, 59765abbae95f912, ad754ae768a84e7e]
  tool: 1
---
# Uzantı yazma {#writing-an-extension}

**Uzantı**, yeni bir istek türü gibi MCP'de olmayan bir özellik ekler. Bu sayfa nasıl uzantı yazılacağını
gösterir. Mevcut bir uzantıyı etkinleştirmek için **[Uzantıları kullanma](extensions.md)** sayfasına bakın.

Bir uzantı, yalnızca **host** (kullanıcının konuştuğu ve istemciyi çalıştıran program) da destekliyorsa çalışır.
Çoğu özellik için uzantı gerekmez:

| Amaç | Kullanılacak özellik |
| --- | --- |
| Modelin bir şey yapabilmesini sağlamak | **[Araç](../servers/tools.md)** |
| Host'a okuyacağı bir şey vermek | **[Kaynak](../servers/resources.md)** |
| İstekleri log'a yazmak, sınırlamak veya reddetmek | **[Sunucu](middleware.md)** veya **[istemci](../client/middleware.md)** middleware'i |
| Birçok sunucu ve host'un üzerinde anlaştığı bir istek veya ek veri eklemek | Uzantı |

!!! warning
    Bu sayfadaki API'lerin çoğu [geçicidir](extension-points.md#provisional-apis) ve 2.x serisinin bir
    ara sürümünde değişebilir.

## Uzantının çalışma şekli {#how-an-extension-works}

`Extension`'dan bir alt sınıf türetir ve bazı metotlarını **geçersiz kılarsınız**. Birisi uzantınızı
`MCPServer(extensions=[...])` çağrısına geçirdiğinde SDK, sunucuya ne ekleyeceğini öğrenmek için bu metotları çağırır. Bunları hiçbir zaman
kendiniz çağırmazsınız.

Metotların temel sınıftaki hâlleri hiçbir şey eklemez, bu yüzden yalnızca ihtiyaç duyduklarınızı geçersiz kılın:

| Geçersiz kılınacak metot | Döndürdüğünüz değer | SDK'nın çağırdığı an |
| --- | --- | --- |
| [`methods()`](#your-first-extension) | Yeni istekler ve işleyicileri | Sunucu oluşturulduğunda |
| [`settings()`](#sending-settings-to-clients) | İstemcilerin okuyabileceği bir sözlük | Sunucu oluşturulduğunda |
| [`middleware_layers()`](#changing-existing-requests-and-results) | Eklenecek middleware'ler | Sunucu oluşturulduğunda |
| [`tools()`, `resources()`](#adding-tools-and-fixed-resources) | Eklenecek araçlar ve kaynaklar | Sunucu oluşturulduğunda |
| [`extension_lifespan()`](#sharing-an-http-client-or-a-database-pool) | Asenkron bir bağlam yöneticisi | Sunucu başladığında |

İstemcinin de aynı şekilde çalışan kendi temel sınıfı var: [`ClientExtension`](#writing-a-client-extension).

## İlk uzantınız {#your-first-extension}

Diyelim ki host'unuz kaynakları görüntülüyor ve buna bir Kaydet düğmesi eklemek istiyorsunuz. MCP'de kaynak okuyan bir istek var, ancak
kaynağa yazan bir istek yok. Araç bu işe uygun değil, çünkü onu model de çağırabilir.

Bu yüzden yeni bir istek eklersiniz: `com.example/editing/save`. MCP'de isteğin adına **metot** denir; `Method`
ve `methods()` adları da buradan gelir.

### Uzantıyı yazma {#write-the-extension}

```python title="mcp_editing.py" hl_lines="15 19 24-25 32-35"
--8<-- "docs_src/extensions/mcp_editing.py"
```

Dört parça var:

1. **`SAVE` isteği tanımlar.** Bir `Method`, isteğin adını, parametrelerinin Pydantic modelini ve
   sonucunun Pydantic modelini tutar. Bunu hem sunucu hem de istemci kullanır.
2. **`identifier`, uzantının benzersiz adıdır.** Size ait bir alan adını ters sırayla yazın, ardından eğik çizgi ve bir ad ekleyin. Her
   isteğin adını bu tanımlayıcıyla başlatın.
3. **`handle_save` işleyicidir**, yani istek geldiğinde sunucunun çağırdığı `async` fonksiyondur. Bir
   `ServerRequestContext` (araçlardaki `Context`'in daha düşük seviyeli hâli) ile parametreleri alır. Sonucu döndürür ya da
   hatayla yanıt vermek için `MCPError` fırlatır.
4. **`methods()`, işleyicinizi sunucuya vermek için geçersiz kıldığınız metottur.** `SAVE.server_binding(self.handle_save)` bir
   `MethodBinding` döndürür; bu, `SAVE` ile `self.handle_save`'i tutan bir veri sınıfıdır. Sunucu, `methods()` metodunun döndürdüğü
   her `MethodBinding`'i kaydeder. O andan itibaren her `SAVE` isteği geldiğinde `handle_save`'i çağırır.

### Sunucuya ekleme {#add-it-to-a-server}

```python title="server.py" hl_lines="1 7"
--8<-- "docs_src/extensions/tutorial001.py"
```

`MCPServer(...)`, `methods()` metodunuzu çağırır ve işleyiciyi kaydeder. Ayrıca `identifier` değerinizi sunucunun
**yeteneklerine** ekler; yetenekler, sunucunun neleri desteklediğini istemcilere bildirir.

### İsteği gönderme {#send-the-request}

`Method` nesnesini ve parametrelerini `client.request()`'e geçirin. Bunun için istemcide `extensions=[...]` gerekmez:

```python title="client.py" hl_lines="9"
--8<-- "docs_src/extensions/tutorial001_client.py"
```

Üç dosyayı aynı dizine koyun ve sunucuyu başlatın:

```console
uv run mcp run server.py --transport streamable-http
```

Ardından ikinci bir terminalde `uv run client.py` komutunu çalıştırın:

```text
Saved. The previous text was: Open 9 to 5.
```

İstemci bir `com.example/editing/save` isteği gönderdi. Sunucu parametreleri `SaveParams` modeline göre doğrulayıp
`handle_save`'i çağırdı, `client.request()` de onun ürettiği `SaveResult`'ı döndürdü.

!!! warning
    Bağlı olan her istemci bu isteği gönderebilir. Gerçek bir sunucuda, işleyicinin içinde
    [çağıranın erişim token'ını](../run/authorization.md#the-callers-identity) kontrol edin.

Bu, eksiksiz bir uzantı. Sayfanın geri kalanı isteğe bağlı özellikleri anlatır, bu yüzden yalnızca ihtiyaç duyduğunuz bölümleri okuyun.

## İstemcilere ayar gönderme {#sending-settings-to-clients}

Bir uzantının **ayarları**, sunucunun istemcilere gönderdiği bir sözlüktür. Diyelim ki host'un hangi kaynakların
düzenlenebildiğini bilmesi gerekiyor. Bunları listelemek için [`Editing` sınıfında](#write-the-extension) `settings()` metodunu geçersiz kılın:

```python
# Overrides Extension.settings().
def settings(self) -> dict[str, list[str]]:
    return {"uris": list(self.documents)}
```

SDK, `settings()` metodunu bir kez çağırır ve sözlüğü sunucunun yeteneklerine, tanımlayıcınızın altına koyar. Bağlı bir
istemci bunu okuyabilir:

```python
print(client.server_capabilities.extensions)
# {'com.example/editing': {'uris': ['shop://hours']}}
```

## İstemci uzantısı yazma {#writing-a-client-extension}

`client.request()`, isteğinizi `ClientExtension` olmadan da gönderebilir. Geliştiricilere daha basit bir API sunmak,
istemcinin özelliğinizi desteklediğini sunuculara bildirmek veya istemcinin davranışını değiştirmek için bir istemci uzantısı yazın.

`ClientExtension`'dan bir alt sınıf türetin, buna sunucudaki sınıfla aynı `identifier` değerini verin ve ihtiyaç duyduğunuz metotları tanımlayın:

| Tanımlanacak metot | Döndürdüğünüz değer | SDK'nın çağırdığı an |
| --- | --- | --- |
| [`bind(client)`](#adding-a-client-api) | İsteklerinizi gönderen bir nesne | İlk `client.extension()` çağrısında |
| [`settings()`](#checking-that-a-client-has-your-extension) | Sunucuların okuyabileceği bir sözlük | İstemci oluşturulduğunda |
| [`middleware_layers()`](#on-the-client) | Eklenecek middleware'ler | İstemci oluşturulduğunda |
| [`notifications()`](#from-the-server-to-the-client) | Bildirimler ve işleyicileri | İstemci oluşturulduğunda |
| [`claims()`](#handling-a-new-type-of-tool-result) | Yeni sonuç türleri ve işleyicileri | İstemci oluşturulduğunda |

### İstemci API'si ekleme {#adding-a-client-api}

Uzantınızı kullanan geliştiriciler, istek oluşturmak yerine `editor.save(uri, text)` yazmayı tercih eder. `save` metodunu
sıradan bir sınıfa koyun ve `bind()` metodundan bu sınıfın bir örneğini döndürün:

```python title="mcp_editing_client.py" hl_lines="18-20"
--8<-- "docs_src/extensions/mcp_editing_client.py"
```

Host, uzantıyı şöyle kullanır:

```python
async def main() -> None:
    async with Client("http://localhost:8000/mcp", extensions=[EditingClientExtension()]) as client:
        editor = client.extension(EditingClientExtension)
        await editor.save("shop://hours", "Open 9 to 8.")
```

`client.extension(EditingClientExtension)`, `bind()` metodunuzu bağlı istemciyle çağırır ve `bind()` ne döndürdüyse onu, yani
`Editor` nesnesini döndürür.

İki sınıf var, çünkü `EditingClientExtension()` istemci henüz yokken oluşturulur; `Editor` ise istek göndermek için
istemciye ihtiyaç duyar.

### İstemcide uzantınızın olup olmadığını kontrol etme {#checking-that-a-client-has-your-extension}

İstemci, uzantılarının tanımlayıcılarını sunucuya gönderir. Sizinki de aralarındaysa bu fonksiyon `True` döndürür.
Fonksiyonu bir istek işleyicisinden çağırın:

```python
from mcp.types import ClientCapabilities


def supports_editing(ctx: ServerRequestContext) -> bool:
    wanted = ClientCapabilities(extensions={"com.example/editing": {}})
    return ctx.session.check_client_capability(wanted)
```

Bu uzantısı olmayan istemcileri reddetmek için bunun yerine `require_client_extension(ctx, "com.example/editing")` fonksiyonunu çağırın; bu fonksiyon
o istemciler için `MCPError` fırlatır. Fonksiyonu `mcp.server.mcpserver` modülünden içe aktarın.

İstemcinin `settings()` metodundan gelen sözlük, `ctx.session.client_capabilities.extensions` içinde, tanımlayıcınızın altındadır.

## Mevcut istekleri ve sonuçları değiştirme {#changing-existing-requests-and-results}

`methods()` yalnızca yeni istekler ve bildirimler ekler. `tools/call` gibi MCP'de zaten var olan bir isteği değiştirmek için
**middleware**, yani her istekten önce ve sonra çalışan kod kullanın. `middleware_layers()` metodunu bir middleware listesi
döndürecek şekilde geçersiz kılın; SDK bunları
[sunucunun veya istemcinin kendi middleware'lerinden sonra](extension-points.md#middleware-order) ekler.

Diyelim ki araçlar kredi harcıyor ve host'lar kullanıcılara harcamalarını gösterebilsin diye her sunucunun maliyeti aynı şekilde
bildirmesini istiyorsunuz.

### Sunucu tarafı {#on-the-server}

Bu uzantı, maliyeti her sonucun `_meta` alanına, yani MCP'nin ek veriler için sunduğu alana koyar:

```python title="mcp_costs.py" hl_lines="16-20 29-31"
--8<-- "docs_src/extensions/mcp_costs.py"
```

* Buradaki **[middleware](middleware.md)**, `AddCost` sınıfıdır. Temel sınıfı olan `MethodMiddleware`'de, belirli istekler için
  geçersiz kılacağınız metotlar var. Sunucu her araç çağrısında `on_call_tool`'u çağırır.
* `call_next(ctx, params)` aracı çalıştırır ve sonucunu döndürür. `result.meta`, `_meta` alanıdır.
* Uzantı ise `Costs` sınıfıdır. `middleware_layers()` metodundan bir `AddCost` döndürür, sunucu da bunu kurar.
  `ExtensionMiddleware`, bu listedeki öğelerin tür ipucudur.

`extensions=[Costs({"translate": 5})]` verildiğinde sunucu, `translate` aracına yapılan her çağrı için 5 kredi bildirir.

Yalnızca araç çağrılarından önce ve sonra kod çalıştırmanız gerekiyorsa bunun yerine, geçici olmayan
`Extension.intercept_tool_call(params, ctx, call_next)` metodunu geçersiz kılabilirsiniz. Bu metodun içinde `await call_next(ctx)`,
aracı çalıştırır ve sonucunu döndürür.

### İstemci tarafı {#on-the-client}

Bu uzantı maliyetleri toplar:

```python title="mcp_costs_client.py" hl_lines="12-15 17-19"
--8<-- "docs_src/extensions/mcp_costs_client.py"
```

**[İstemci middleware'i](../client/middleware.md)**, istediğiniz adı verebileceğiniz bir fonksiyondur. İstemci, gönderdiği her mesaj için
`add_to_total` fonksiyonunu çağırır. `call_next` mesajı gönderir ve sonucu sözlük olarak döndürür.

Host, toplamı okuyabilmek için uzantıyı bir değişkende tutar:

```python
async def main() -> None:
    costs = CostTracker()
    async with Client("http://localhost:8000/mcp", extensions=[costs]) as client:
        await client.call_tool("translate", {"title": "Dune"})
        await client.call_tool("translate", {"title": "Emma"})
    print(costs.total)  # 10
```

İstemci middleware'i eklemek [istemcinin varsayılan önbelleğini kapatır](../client/middleware.md#caching).

## Bildirim gönderme {#sending-notifications}

**Bildirim**, yanıt almayan bir mesajdır. Bildirim tanımlamak için sonuç modeli olmayan bir `Method` oluşturun.

### İstemciden sunucuya {#from-the-client-to-the-server}

Host'unuzda her araç sonucu için beğenme ve beğenmeme düğmeleri var, sunucu geliştiricileri de bu değerlendirmeleri almak istiyor. Sunucu,
bildirimi tıpkı bir istek gibi ele alır; tek fark, işleyicinin hiçbir şey döndürmemesidir:

```python title="mcp_feedback.py" hl_lines="15 21-22"
--8<-- "docs_src/extensions/mcp_feedback.py"
```

Host, bildirimi `client.notify()` ile gönderir:

```python
async def on_thumbs_down(client: Client, tool: str) -> None:
    await client.notify(RATED, Rating(tool=tool, helpful=False))
```

### Sunucudan istemciye {#from-the-server-to-the-client}

Bir sunucu, araç çağrısı sırasında kullanıcıyı kredisinin tükenmek üzere olduğu konusunda uyarmak istiyor. Bu bildirimi almak için
bir istemci uzantısında `notifications()` metodunu geçersiz kılın:

```python title="mcp_billing.py" hl_lines="19-21"
--8<-- "docs_src/extensions/mcp_billing.py"
```

`LOW_BALANCE.client_binding(self.show_warning)` bir `NotificationBinding` döndürür; bu, bildirimin adını,
parametre modelini ve işleyicinizi tutan bir veri sınıfıdır. İstemci, bu bildirim her geldiğinde `show_warning`'i
çağırır.

Sunucu, bildirimi `ctx.session.notify()` ile gönderir. Bu örnekte bunu bir aracın içinden yapar:

```python
from mcp.server.mcpserver import Context


@mcp.tool()
async def translate(title: str, ctx: Context) -> str:
    """Translate a book."""
    await ctx.session.notify(LOW_BALANCE, Balance(credits=3))
    return f"Translated {title}."
```

[`json_response=True` ile çalışan](../run/index.md) bir sunucu bu bildirimleri iletmeden atar.

## HTTP istemcisi veya veritabanı havuzu paylaşma {#sharing-an-http-client-or-a-database-pool}

İşleyicileriniz arasında tek bir HTTP istemcisini veya veritabanı havuzunu paylaşmak için `extension_lifespan()` metodunu geçersiz kılın. `yield`'den önceki kod
sunucu başladığında, geri kalanı ise sunucu durduğunda çalışır.

[Değerlendirme uzantısının](#from-the-client-to-the-server) bu sürümü, her değerlendirmeyi bir analiz hizmetine gönderir:

```python title="mcp_analytics.py" hl_lines="16-20 23"
--8<-- "docs_src/extensions/mcp_analytics.py"
```

`ctx.extension_state(self)`, yield ettiğiniz değeri döndürür. Bu değeri `self` üzerinde saklamayın, çünkü bazı aktarımlar
`extension_lifespan()` metodunu her MCP istemcisi için ayrı çalıştırır.

## Araç ve sabit kaynak ekleme {#adding-tools-and-fixed-resources}

Uzantı `MCPServer`'a erişemez, bu yüzden `@mcp.tool()`'u kullanamaz. Bunun yerine `tools()` metodunu geçersiz kılın. Modelin
kredi harcamadan önce fiyatı kontrol edebilmesi için [`Costs` sınıfına](#on-the-server) şunu ekleyin:

```python
def get_price(self, tool: str) -> int:
    """Look up how many credits a tool costs."""
    return self.prices.get(tool, 0)


# Overrides Extension.tools().
def tools(self) -> list[ToolBinding]:
    return [ToolBinding(self.get_price)]
```

`ToolBinding` bir fonksiyon tutar. Sunucu bu fonksiyonu, `@mcp.tool()`'un yapacağı gibi araç olarak ekler.

Kaynak eklemek için `resources()` metodunu geçersiz kılın ve bir `ResourceBinding` listesi döndürün. Bunların her biri, `TextResource` gibi bir
**[kaynak](../servers/resources.md)** nesnesi tutar. `ToolBinding` ve `ResourceBinding` sınıflarını
`mcp.server.extension` modülünden içe aktarın.

## Değişen kaynakları sunma {#serving-resources-that-change}

SDK, `resources()` metodunu yalnızca bir kez çağırır. Uzantınız sunucu çalışırken kaynak oluşturuyorsa bunun yerine
`ResourceProvider`'dan bir alt sınıf türetin. Bu, geçersiz kılınacak bir metodu daha olan bir `Extension`'dır: `read_resource()`. Sunucu,
bir istemci her kaynak okuduğunda bu metodu çağırır.

Bu uzantı, host'un bir kaynağın önceki sürümlerini gösterebilmesini sağlar. Her sürümün URI'sini listeleyen bir istek ekler;
host da istediği sürümü `client.read_resource()` ile okur:

```python title="mcp_history.py" hl_lines="19 39-45"
--8<-- "docs_src/extensions/mcp_history.py"
```

* Size ait olmayan bir URI için `None` döndürün. Bu durumda sunucu, kaynağı her zamanki gibi arar.
* `list_resources()` metodunu da geçersiz kılmadığınız sürece bu kaynaklar `client.list_resources()` sonucunda görünmez.
* Bunları her istemci okuyabilir. Kaynaklarınız gizliyse `read_resource()` içinde çağıranı kontrol edin.

## Yeni bir araç sonucu türünü ele alma {#handling-a-new-type-of-tool-result}

Diyelim ki bir sunucu, resmî [Tasks uzantısının](https://modelcontextprotocol.io/extensions/tasks/overview) yaptığı gibi,
yavaş bir araç çağrısına aracın sonucu yerine bir iş kimliğiyle yanıt veriyor. Siz de `client.call_tool()`'un işi bekleyip
gerçek sonucu döndürmesini istiyorsunuz. Bu bölüm yalnızca istemciyi anlatır.

Bir sonucun türünü `resultType` alanı belirtir ve istemci, tanımadığı türleri reddeder. Bir türü
**üstlenmek**, yani o türü uzantınızın ele almasını sağlamak için bir istemci uzantısında `claims()` metodunu geçersiz kılın:

```python title="mcp_jobs.py" hl_lines="11 38-40"
--8<-- "docs_src/extensions/mcp_jobs.py"
```

* `ResultClaim` bir sonuç türünü, bu türün modelini ve çağrılacak fonksiyonu tutar. Bir araç sonucunun türü
  `com.example/job` olduğunda istemci, sonucu `JobStarted` olarak ayrıştırır ve `wait`'e geçirir.
* `wait`, iş bitene kadar `GET_JOB` istekleri gönderir. `ctx.session.request()`, `client.request()` gibi çalışır;
  `ctx.read_timeout_seconds` ise host'un `client.call_tool()`'a geçirdiği zaman aşımı süresidir.
* `client.call_tool()`, `wait`'ten gelen sonucu döndürür.

Yeni sonuç türleri için 2026-07-28 veya daha yeni bir protokol sürümü gerekir.

## Bağımlılıkları bildirme {#declaring-dependencies}

Uzantınız MCP'nin bir özelliğine veya başka bir uzantıya ihtiyaç duyuyorsa bunu iki sınıf özniteliğiyle belirtin. Becerileri
düzenlemeye yarayan bu uzantı, kaynaklara ve **[Skills](skills.md)** uzantısına ihtiyaç duyar:

```python
class SkillEditing(Extension):
    identifier = "com.example/skill-editing"
    requires_capabilities = ["resources"]
    requires_extensions = ["io.modelcontextprotocol/skills"]
```

Bağımlılıklardan biri eksikse sunucu başlarken `RuntimeError` fırlatır. `ClientExtension`'da ise aynı
öznitelikler, `"elicitation"` gibi istemcinin kendisinde olması gerekenleri listeler.

## Uzantı yayımlama {#publishing-an-extension}

Uzantı, sıradan bir Python paketidir. Sunucu ve istemci sınıflarını pakete koyun ve paketin desteklediği SDK sürümlerini
bildirin:

```toml title="pyproject.toml"
[project]
name = "mcp-editing"
version = "1.0.0"
dependencies = ["mcp>=2.4,<2.5"]
```

Yalnızca test ettiğiniz ara sürümlere izin verin, çünkü [geçici API'ler](extension-points.md#provisional-apis) bir ara sürümden
diğerine değişebilir.

Tanımlayıcınızı herhangi bir yere kaydettirmeniz gerekmez. `io.modelcontextprotocol/` öneki
[resmî uzantılara](https://modelcontextprotocol.io/extensions/overview) ayrılmıştır.

## Özet {#recap}

* Sunucu için `Extension`'dan, istemci için `ClientExtension`'dan alt sınıf türetin ve ikisine de aynı `identifier` değerini verin.
* Yalnızca ihtiyaç duyduklarınızı geçersiz kılın. SDK, ne ekleyeceğini öğrenmek için geçersiz kıldığınız metotları çağırır.
* `Method`, yeni bir isteği veya bildirimi tanımlar. `server_binding()` onu bir `MethodBinding` içinde işleyiciyle eşleştirir;
  siz de bunu `methods()` metodundan döndürürsünüz.
* İstemci, istekleri `client.request()` ile, bildirimleri ise `client.notify()` ile gönderir.
