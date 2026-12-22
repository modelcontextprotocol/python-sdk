---
translation:
  sections: [a44904076ac54679, b82249c9c882e37a, a7422f48bdb124b6, 0dd44fa998d6fb6d, 2b0059a0560667d5, 64a2f2f450577faa, 6c1e542cf5e91956]
  tool: 1
---
# İstemci middleware'i {#client-middleware}

**İstemci middleware'i** (ara katman), `Client`'ın gönderdiği istekleri ve bildirimleri saran asenkron bir fonksiyondur. Bir ajan framework'ünün istemcinizle yaptığı çağrılar dahil her çağrıyı log'a yazmak, onaylamak veya yeniden denemek için middleware kullanın.

MCP mesajları üzerinde çalıştığı için her aktarımda aynıdır. HTTP başlıklarını ayarlamak için **[İstemci aktarımları](transports.md#bring-your-own-httpx2asyncclient)** sayfasına bakın. Sunucular için **[Middleware](../advanced/middleware.md)** sayfasına bakın.

!!! warning
    Middleware **henüz kesinleşmedi**: 2.x serisindeki bir ara sürümde değişebilir.

## Her istekle konuşma kimliği gönderme {#sending-a-conversation-id-with-every-request}

Sunucu log'larında her isteğin hangi konuşmadan geldiğini görmek istediğinizi varsayın. Her çağrıya `meta=` geçirmek yerine kimliği bir middleware'de ekleyin:

```python title="client.py" hl_lines="12-14 18-19"
--8<-- "docs_src/client_middleware/tutorial001.py"
```

* `message.with_meta(...)`, mesajın bu `_meta` girdileri ayarlanmış bir kopyasını döndürür. Sunucudaki bir araç bunları `ctx.request_context.meta` üzerinden okur.
* `call_next(message)` mesajı gönderir ve sonucu `dict` olarak döndürür. Sunucu hatayla yanıt verirse `call_next` bir `MCPError` fırlatır.
* Middleware, çağrıyı yapan görevin bağlam değişkenlerini görür. Böylece eşzamanlı konuşmaların her biri kendi kimliğini gönderir.

`None` değeri girdiyi kaldırır. Bu, SDK'nın eklediği girdiler için de geçerlidir; örneğin üçüncü taraf bir sunucuya göndermek istemediğiniz bir `traceparent` için.

## Araç çalışmadan önce kullanıcıya sorma {#asking-the-user-before-a-tool-runs}

Hangi araçların çağrılacağını model seçiyorsa kullanıcı hayır diyebilmelidir. Bu middleware aramaların geçmesine izin verir, diğer tüm araçlar için ise onay ister:

```python title="client.py" hl_lines="19-25 29"
--8<-- "docs_src/client_middleware/tutorial002.py"
```

```text
Run 'order_book' with {'title': 'Dune'}? [y/N]
```

* `message` içinde `method` ve `params` var; alan adları, iletilen veride olduğu gibidir.
* Kullanıcı reddederse `ask_first`, `call_next`'i çağırmaz; dolayısıyla istek sunucuya hiç ulaşmaz. `call_tool`, modele ne olduğunu anlatan hata sonucunu döndürür.
* Kullanıcının argümanları düzenleyebilmesi için `call_next`'e `dataclasses.replace(message, params=...)` geçirin.
* [Çok turlu bir isteğin](../handlers/multi-round-trip.md) (multi-round-trip) her turu middleware'den geçer, bu yüzden kullanıcıya her turda bir kez sorulur.

## Ağ hatasından sonra yeniden deneme {#retrying-after-a-network-error}

Streamable HTTP üzerinde bir istek, bağlantı koptuğu veya reddedildiği için başarısız olabilir. İsteği yeniden göndermek için `call_next`'i tekrar çağırın:

```python title="client.py" hl_lines="18-25 30"
--8<-- "docs_src/client_middleware/tutorial003.py"
```

* [`keep_open_on_network_error=True`](index.md#network-errors) geçirin. Aksi halde bir ağ hatası, middleware yeniden denemeye fırsat bulamadan istemcinin tamamını kapatabilir.
* Yalnızca tekrarlanması güvenli olan istekleri yeniden deneyin. Sunucu, bağlantı kopmadan önce aracı çalıştırmış olabilir; bu yüzden `order_book`'u yeniden denemek iki kitap sipariş edilmesine yol açabilir.
* `subscriptions/listen` isteğini yeniden denemeyin, çünkü abone bazı olayları kaçırdığını bilemez.

Listedeki ilk middleware en dıştakidir: isteği ilk, sonucu ise en son o görür. `middleware=[ask_first, retry]` kullanıldığında, yeniden denemede kullanıcıya tekrar sorulmaz. **[Middleware sırası](../advanced/extension-points.md#middleware-order)** bölümü tüm adımları listeler.

## Önbelleğe alma {#caching}

**[Önbellekten](caching.md)** karşılanan bir çağrıda hiçbir middleware çalışmaz. Bu yüzden siz ya da bir uzantı herhangi bir middleware eklediğinde önbellek varsayılan olarak kapalıdır.

Önbelleği açmak için `cache=CacheConfig()` geçirin. Bu, `retry` ile güvenlidir; ancak birebir aynı çağrıların farklı sonuçlar döndürmesine yol açan bir middleware ile güvenli değildir. Örneğin bir middleware geçerli kullanıcıyı ekliyorsa bir kullanıcı, başka bir kullanıcının önbellekteki sonucunu alabilir.

## Sunucudan gelen bildirimleri filtreleme {#filtering-notifications-from-the-server}

İstemcinin *aldığı* bildirimleri okumak için bir **[callback](callbacks.md)** kullanın. Bunları herhangi bir callback, abonelik veya önbellek görmeden önce değiştirmek ya da elemek için `middleware` listesine `NotificationFilter(fn)` ekleyin.

`fn`, `message` parametresini alan sıradan bir `def` fonksiyonudur. Mesajı iletmek için kendisini veya değiştirilmiş bir kopyasını döndürün. Elemek için `None` döndürün.

## Özet {#recap}

* İstemci middleware'i `async (message, call_next) -> result` biçimindedir ve `Client(middleware=[...])` şeklinde geçirilir.
* `message.with_meta(...)`, `_meta` girdilerini ekler, değiştirir ve kaldırır.
* Bir isteğin gönderilmesini engellemek için kendi sonucunuzu döndürün. Bir isteği yeniden denemek için `call_next`'i tekrar çağırın.
* Middleware'i olan bir istemci, önbelleği yalnızca `CacheConfig` geçirirseniz kullanır.
* `NotificationFilter(fn)`, sunucudan gelen bildirimleri değiştirir veya eler.
