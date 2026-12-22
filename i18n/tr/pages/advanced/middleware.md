---
translation:
  sections: [0cca7ca283e95b40, 59b883c1363f6d63, 812b414557fb0c35, 6859e3451a3d025a, a7bfc888bd48be8f, dec1de370098f8d0, c26345c1fea6dad5, a71241e595dae604, e2e37abf718ac775]
  tool: 1
---
# Middleware {#middleware}

**Middleware** (ara katman), sunucunun aldığı her mesajı saran tek bir asenkron fonksiyondur.

Onu `async (ctx, call_next)` biçiminde yazar ve `server.middleware` listesine eklersiniz.
Tek bir metodu türü belirli parametreler ve sonuçlarla sarmak için [`MethodMiddleware`'den bir alt sınıf türetin](#showing-different-tools-to-different-users).
İstemciler için **[İstemci middleware'i](../client/middleware.md)** sayfasına bakın.

!!! warning
    Middleware listesi kaynak kodda **geçici (provisional)** olarak işaretlidir: imzası ve anlamı
    bir 2.x ara sürümünde değişebilir.

`MCPServer` listeyi oluşturulurken alır (`MCPServer(name, middleware=[...])`) ve onu
`mcp.middleware` olarak sunar; alt düzey `Server` aynı listeyi `server.middleware` olarak sunar. Bazı
örnekler alt düzey `Server`'ı kullanır; `Server(name, on_call_tool=...)` size yeniyse önce
**[Alt düzey Server](low-level-server.md)** sayfasını okuyun.

## Bir zamanlama middleware'i {#a-timing-middleware}

Bir sunucu, bir araç ve her mesajın ne kadar sürdüğünü log'a yazan bir middleware:

```python title="server.py" hl_lines="39-45 49"
--8<-- "docs_src/middleware/tutorial001.py"
```

* `ctx`, işleyicilerinizin aldığı `ServerRequestContext`'in aynısıdır. `ctx.method` ham
  metot dizgesidir; `ctx.params` ise herhangi bir doğrulamadan **önceki** ham parametrelerdir.
* `call_next(ctx)` zincirin geri kalanını çalıştırır: doğrulama, işleyici araması, işleyiciniz.
  Onun döndürdüğünü döndürürseniz yanıta dokunulmaz.
* `try`/`finally` bilinçli bir tercihtir: istisna fırlatan bir işleyicinin de süresi ölçülür, çünkü hata
  middleware'inize `call_next`'ten çıkan istisna olarak ulaşır.
* `server.middleware.append(...)` onu kaydeder. Liste dıştan içe doğru çalışır, yani
  `middleware[0]` ağ tarafına en yakın olandır.

### Deneyin {#try-it}

Bir istemci bağlayın, araçları listeleyin, birini çağırın. Log'unuzda **üç** satır var:

```text
server/discover took 18.3 ms
tools/list took 0.1 ms
tools/call took 0.1 ms
```

İki çağrı yaptınız ve üç satır elde ettiniz. İlki `server/discover`: siz herhangi bir şey
istemeden önce, istemcinin bağlantıyı kurmak için gönderdiği istek.

İşin özü de bu. Middleware gelen **her** mesajı sarar:

* Bağlantı kurulumu: `server/discover` ya da eski nesil bir oturumda `initialize` ve
  `notifications/initialized`.
* Sunucuya ulaşan her istek ve her bildirim. Bir bildirimde
  `ctx.request_id is None` olur, `call_next(ctx)` `None` döndürür ve sizin döndürdüğünüz her şey atılır.
  (`2026-07-28` sürümünde Streamable HTTP üzerinden gönderilen bir bildirim, sunucuya yalnızca
  [`Method`](writing-extensions.md#sending-notifications) olarak kayıtlıysa ulaşır.)
* Sunucunun işleyicisi olmayan bir metot bile: `call_next`,
  `MCPError(-32601, "Method not found")` istisnasını istemciye giderken middleware'inizin *içinden* fırlatır.

## Bir eşzamanlılık sınırı {#a-concurrency-cap}

Bir middleware `call_next(ctx)`'i çağırmak zorunda değildir. Onun yerine bir `MCPError` fırlatırsanız o tek
mesaj **reddedilir**: bağlantı ayakta kalır ve sonraki mesaj geçer.

Diyelim ki her arama, dört bağlantılık bir havuzdan bir bağlantı tutuyor. Bu middleware dört araç çağrısının
aynı anda çalışmasına izin verir, beşincisini reddeder:

```python title="server.py" hl_lines="15-16 40-55 59"
--8<-- "docs_src/middleware/tutorial002.py"
```

* Yalnızca `tools/call` sayılır; bu yüzden sunucu araç çağrılarını reddederken `server/discover` ve
  `tools/list` isteklerini yanıtlamayı sürdürür.
* MCP bir "sunucu meşgul" hata kodu tanımlamaz; bu yüzden `SERVER_BUSY` bu sunucunun kendi kodudur.
* Reddetmek, sunucunun aşırı yüklü olduğunu istemciye hemen bildirir. Çağıranları bekletmeyi
  tercih ederseniz bunun yerine `call_next(ctx)` çağrısı boyunca bir `anyio.CapacityLimiter` tutun.

Fırlatılan bir `MCPError` modele değil, istemci uygulamasına gider. Mesajı modelin okuması gerekiyorsa
bunun yerine `is_error=True` olan bir araç sonucu döndürün: bu, aşağıdaki **Yanıtlayın** maddesidir.

## Farklı kullanıcılara farklı araçlar gösterme {#showing-different-tools-to-different-users}

Diyelim ki müşteriler ve personel aynı sunucuyu kullanıyor, ancak `restock` aracını yalnızca personel görebilmeli ve çağırabilmeli.

`MethodMiddleware`'den bir alt sınıf türetin; bu sınıfta her metot için, parametrelerinin ve sonuçlarının türü belirli bir **kanca** var. Buradaki
iki kanca, çağıranın
[erişim token'ında](../run/authorization.md#the-callers-identity) `staff` kapsamını arar:

```python title="server.py" hl_lines="18 25-28 36-39 42"
--8<-- "docs_src/middleware/tutorial004.py"
```

* Liste kullanıcıdan kullanıcıya değişir; bu yüzden `on_list_tools`, `cache_scope` değerini `"private"` yapar. Bu,
  [paylaşılan bir önbelleğin](../client/caching.md) bir kullanıcının listesini başkasına sunmasını engeller.
* İstemci listede olmayan bir aracı da çağırabilir; bu yüzden `on_call_tool` da denetim yapar. Bir hata sonucu döndürür,
  çünkü `ToolError` yalnızca bir aracın içinde çalışır.
* **[Yetkilendirme](../run/authorization.md)** kurulumunu yapmadığınız sürece hiçbir çağıranın token'ı olmaz; bu yüzden herkes
  yalnızca `search_books` aracını görür.

Prompt'ların ve kaynakların da kancaları var. Her kanca `params` değerini ya da sonucu düzenleyebilir, kendi sonucunu döndürebilir
ya da reddetmek için `MCPError` fırlatabilir.

| Özellik | Kancalar |
| --- | --- |
| Araçlar | `on_list_tools`, `on_call_tool` |
| Prompt'lar | `on_list_prompts`, `on_get_prompt` |
| Kaynaklar | `on_list_resources`, `on_list_resource_templates`, `on_read_resource` |
| Tamamlamalar | `on_completion` |
| Abonelikler | `on_subscriptions_listen` |

!!! warning
    Çağıranın okuyabileceği URI'leri ya da geçirebileceği argümanları kısıtlamak için bunları işleyicide denetleyin, çünkü
    `MCPServer` ikisinin de kodunu middleware çalıştıktan sonra çözer. `files://payroll.csv` adresini engelleyen bir kanca, `files://payroll%2Ecsv` adresine yine de izin verir.

## Araç sonuçlarının boyutunu sınırlama {#limiting-the-size-of-tool-results}

Tek bir geniş arama, modelin bağlam penceresini dolduracak kadar metin döndürebilir. Tüm araçlara tek bir sınır
koymak için sonucu `on_call_tool` içinde denetleyin:

```python title="server.py" hl_lines="14-20 23"
--8<-- "docs_src/middleware/tutorial005.py"
```

`Book` araması 10.000 başlığın hepsiyle eşleşir; bu yüzden model hatayı alır ve daha dar bir sorgu deneyebilir.

`isinstance` denetiminin nedeni, araç çağrısının bir `InputRequiredResult` ya da uzantıdan gelen bir
`Result` da döndürebilmesidir. `on_get_prompt` ve `on_read_resource` için de benzer bir denetim gerekir.

!!! warning
    Sonucun yerine yenisini koymayıp onu düzenliyorsanız (örneğin e-posta adreslerini gizlemek için) hem
    `content` hem de `structured_content` alanını değiştirin. Aracın çıktısı ikisinde de var.

## Kullanıcı erişimini kaybettiğinde bildirimleri durdurma {#stopping-notifications-when-a-user-loses-access}

Bir `subscriptions/listen` akışı saatlerce açık kalabilir. İzinleri yalnızca
[akış açılırken](../handlers/subscriptions.md#deciding-who-may-watch) denetlerseniz, bir kaynağa erişimini kaybeden
kullanıcı o kaynak her değiştiğinde haber almaya devam eder.

Her bildirim gönderilmeden önce denetim yapmak için bir `OutgoingMiddleware` ekleyin:

```python title="server.py" hl_lines="17-20 23"
--8<-- "docs_src/middleware/tutorial003.py"
```

[Yetkilendirmeyi](../run/authorization.md), `subject` alanına kullanıcının adını yazan bir token doğrulayıcıyla kurun;
böylece hem Alice hem de Bob rapora abone olabilir.
Bob'u `READERS` içinden çıkarırsanız sonraki satış yalnızca Alice'e bildirilir.

* `check_access`, sunucunun bir isteğin sonucundan önce gönderdiği her mesajı alır: abonelik
  olayları, ilerleme güncellemeleri ve özel bildirimler. `message.context`, o isteğin `ctx`'idir.
* `call_next(message)` bildirimi gönderir. Onu çağırmadan dönerseniz bildirim atılır,
  akış ise açık kalır.
* `get_access_token()`, abonenin akışı açarken kullandığı token'ı döndürür. Bu token'ın kapsamları
  güncel olmayabilir; bu yüzden `can_read` kullanıcının o anki izinlerine bakar.

## İçinde yapabilecekleriniz {#what-you-can-do-inside-one}

Bir `(ctx, call_next)` fonksiyonu dört şey yapabilir. Ne kadar tereddüt etmeniz gerektiğine göre artan sırayla:

* **Gözlemleyin.** Süresini ölçün, sayın, log'a yazın. Yukarıdaki zamanlama middleware'i.
* **Reddedin.** `call_next(ctx)`'i çağırmak *yerine* bir `MCPError` fırlatın; o tek mesaj
  bir JSON-RPC hatasıyla yanıtlanır. Bağlantı ayakta kalır; sonraki mesaj geçer. Yukarıdaki eşzamanlılık sınırı. Bir sunucu
  `subscriptions/listen`'ı çağıran başına da böyle denetler:
  Abonelikler sayfasındaki **[Kimin izleyebileceğine karar verme](../handlers/subscriptions.md#deciding-who-may-watch)** bölümü
  bunu adım adım anlatır.
* **Yeniden yazın.** `ctx` bir dataclass'tır: `await call_next(dataclasses.replace(ctx, params=...))`
  zincirin geri kalanına istemcinin gönderdiğinden farklı parametreler verir. `_meta` alanını değiştirmek için bunun yerine
  `ctx.with_meta({key: value})` geçirin; `None` değeri ilgili girdiyi kaldırır. `initialize` isteğini
  asla yeniden yazmayın: istemcinin geri aldığı sonuç sizin yeniden yazdığınız parametrelerden oluşturulur, ancak
  sunucu bağlantı durumunu ağdan gelen özgün parametrelere göre kaydeder. İki taraf
  el sıkışmayı neyi müzakere ettikleri konusunda anlaşamadan bitirebilir.
* **Yanıtlayın.** `call_next(ctx)`'i çağırmadan bir sonuç döndürün; bu sonuç istemciye sizin
  yanıtınız olarak gider. `call_next` size tamamlanmış iletim biçimini verir ve işlem hattı döndürdüğünüzü
  asla yamalamaz; bu yüzden zarfın tamamı sizindir: 2026 neslinden bir bağlantıda buna
  `serverInfo` `_meta` damgası da dahildir. SDK bu damgayı işleyici sonuçlarına ekler, sizinkilere eklemez.

!!! check
    `initialize`, middleware'in sardığı şeylerden biridir ve onun için elinizdeki *tek* kanca
    budur. Onu `add_request_handler` ile devralmaya çalışırsanız SDK reddeder:

    ```text
    ValueError: 'initialize' is handled by the server runner and cannot be overridden;
    use Server.middleware to observe or wrap initialization
    ```

!!! warning
    `initialize` satır içinde ele alınır: middleware zinciriniz dönene kadar sunucu başka gelen
    mesaj okumaz. Bu yüzden `initialize`'ı işlerken sunucudan istemciye bir isteği (`ctx.session.send_request(...)`,
    bir elicitation) beklemek **bağlantıyı kilitler**: beklediğiniz
    yanıt asla okunamaz. Gönderip unutulan bildirimlerde sorun yoktur.

## Varsayılan olarak açık gelen tek middleware {#the-one-middleware-that-ships-on-by-default}

Her sunucunun listesinde zaten bir middleware var: her mesaj için
bir OpenTelemetry span'i yayan middleware. Onu siz eklemezsiniz ve çoğu zaman
aklınıza bile gelmez. Bir exporter kurana kadar hiçbir şey yapmaz ve kendi sayfası vardır:
**[OpenTelemetry](../run/opentelemetry.md)**.

!!! info
    ASGI middleware'i yazdıysanız bu yapıyı zaten biliyorsunuz. Starlette'in
    `(scope, receive, send)` üçlüsü `(ctx, call_next)` oldu ve aktarımdan *sonra*, ham
    HTTP isteği yerine çözülmüş mesaj üzerinde çalışır. İkisi birlikte kullanılabilir: `streamable_http_app()`
    üzerindeki Starlette middleware'i HTTP'yi görür; bu ise MCP'yi görür.

## Özet {#recap}

* Bir middleware `async (ctx, call_next) -> result` biçimindedir; `MCPServer(middleware=[...])` olarak geçirilir (ya da
  `mcp.middleware` listesine eklenir), alt düzey `Server`'da ise `server.middleware` listesine eklenir.
* Sunucuya ulaşan **her** gelen mesajı sarar (`server/discover`, `initialize`, istekler, bildirimler,
  bilinmeyen metotlar) ve dıştan içe doğru çalışır.
* Tek bir metodu türü belirli parametreler ve sonuçlarla sarmak için `MethodMiddleware`'den bir alt sınıf türetin.
* Bir bildirimi bir istekten `ctx.request_id is None` ile ayırt edersiniz.
* Tek bir mesajı reddetmek için `call_next`'i çağırmak yerine istisna fırlatın; bağlantı ayakta kalır.
* `OutgoingMiddleware(fn)`, bir işleyicinin kendi sonucundan önce gönderdiği mesajları sarar.
* Uzantılardan gelen middleware'ler sizinkilerin içinde çalışır. **[Middleware sırası](extension-points.md#middleware-order)** bölümü
  tüm adımları listeler.
* SDK'nın kendi OpenTelemetry izlemesi de bir middleware'dir ve zaten listededir. Bkz.
  **[OpenTelemetry](../run/opentelemetry.md)**.
* Middleware geçicidir: bir 2.x ara sürümünde değişebilir.

Bir isteği saran her şey bu kadar. İsteğin çalışıp çalışmayacağına karar veren ise
**[Yetkilendirme](../run/authorization.md)**.
