---
translation:
  sections: [9cac816674181eb0, eb2a7808a8afd6c5, 6993a30c9078a642, 10d151f2cc75317f, 5d4728457f10bbe0, 92742ba36533633d, 2d24a863ee28313e]
  tool: 1
---
# İstemci aktarımları {#client-transports}

Her `Client`, sunucusuyla bir **aktarım** üzerinden konuşur: mesajları fiilen taşıyan şey budur.

Aktarımı hiçbir zaman ayrıca yapılandırmazsınız. `Client` tek bir konumsal argüman alır ve aktarımı bu argümanın türünden çıkarır.

Her birinin *sunucu* tarafı (`mcp.run()`'ın ne yaptığı ve neyi dağıttığınız) **[Sunucunuzu çalıştırma](../run/index.md)** sayfasında.

## Streamable HTTP {#streamable-http}

Bir URL dizesi geçirin; arkasına dağıtım yaptığınız ve ilk başvurmanız gereken aktarım olan **Streamable HTTP**'yi elde edersiniz:

```python title="client.py" hl_lines="5"
--8<-- "docs_src/client_transports/tutorial002.py"
```

Üretim istemcisinin tamamı bu. `Client`, URL'yi sizin için `streamable_http_client(...)` ile sarar; bunu da MCP'nin gerektirdiği şekilde yapılandırılmış bir `httpx2.AsyncClient` üzerine kurar: connect/write/pool için 30 saniyelik zaman aşımı ve sunucu bir yanıt akışını açık tutabileceği için 300 saniyelik okuma zaman aşımı.

!!! check
    Oluşturduğunuz bir `Client` bağlı **değildir**. Oluşturma yalnızca aktarımı seçer;
    onu açan `async with`'tir. İçine girmeden bağlantıyı kullanmaya çalışırsanız SDK bunu size söyler:

    ```text
    RuntimeError: Client must be used within an async context manager
    ```

    `Client("http://...")` yazdığınızda hiçbir şey çözümlenmedi, getirilmedi ya da başlatılmadı. O satırın hiçbir maliyeti yok.

### Kendi `httpx2.AsyncClient`'ınızı getirme {#bring-your-own-httpx2asyncclient}

Token ya da OAuth için `Client(url, auth=...)` yeterlidir: **[OAuth](oauth.md)** sayfasına bakın.

Kendi başlıklarınıza, çereze, vekil sunucuya, mTLS'ye ya da farklı bir zaman aşımına ihtiyaç duyduğunuz anda `httpx2.AsyncClient`'ı kendiniz oluşturun ve `streamable_http_client`'a verin:

```python title="client.py" hl_lines="8-13"
--8<-- "docs_src/client_transports/tutorial003.py"
```

Dikkat edilecek iki şey:

* `httpx2.AsyncClient`'ın sahibi sizsiniz, bu yüzden içine **siz** girer ve çıkarsınız. SDK, kendi oluşturmadığı bir istemciyi asla kapatmaz.
* `streamable_http_client(url, http_client=...)` bir aktarım döndürür ve `Client(transport)` onu diğer her şey gibi kabul eder.

`timeout=` değerini koruyun. Bu, SDK'nın kendi istemcisinin kullandığı değerdir (30 saniye, okumalar için 300); zaman aşımı verilmeden oluşturulan bir `httpx2.AsyncClient`, `httpx2`'nin 5 saniyelik varsayılan değerini alır ve bundan uzun süren bir araç çağrısı okuma zaman aşımıyla başarısız olur.

TLS ile ilgili bir not: `httpx2`, sertifikaları paketle gelen bir CA listesine göre değil, işletim sisteminin güven deposuna göre doğrular
([`truststore`](https://pypi.org/project/truststore/) aracılığıyla). Kullanılabilir bir sistem CA deposu olmayan bir ortamda (bazı minimal kapsayıcılar) standart `SSL_CERT_FILE`/`SSL_CERT_DIR`
ortam değişkenlerini ayarlayın ya da `httpx2.AsyncClient`'ınıza açıkça bir `verify=ssl_context` geçirin
(arka plan bilgisi için
[`httpx` ve `httpx-sse`'nin yerini `httpx2` aldı](../migration.md#httpx-and-httpx-sse-replaced-by-httpx2)).

### Daha büyük SSE olayları {#larger-sse-events}

Sunucu büyük bir araç sonucunu ya da bildirimi tek bir SSE olayında gönderiyorsa `max_sse_event_size` geçirin:

```python title="client.py" hl_lines="6-9"
--8<-- "docs_src/client_transports/tutorial005.py"
```

Varsayılan değer olay başına 1 MiB; bu, olay ayrıştırılmadan önce bayt cinsinden ölçülür. Sınır
POST yanıtlarına, GET akışına ve sürdürülen akışlara uygulanır. Bir POST yanıtındaki ya da sürdürülen
bir akıştaki aşırı büyük bir olay, o isteği bir SSE hatasıyla başarısız kılar. Arka plandaki GET akışında ise istemci
hatayı log'a yazar ve akışı yeniden dener. Sunucuya güveniyorsanız ve daha büyük olaylara ihtiyacınız varsa
sınırı devre dışı bırakmak için `max_sse_event_size=None` ayarlayın. JSON yanıtları bundan etkilenmez. `ClientSessionGroup` kullanıyorsanız
aynı seçeneği `StreamableHttpParameters` üzerinde ayarlayın.

!!! warning
    `streamable_http_client` eskiden `headers=` ve `timeout=` parametrelerini doğrudan alırdı. Artık almıyor:
    parametreleri `url`, `http_client`, `terminate_on_close`, `max_sse_event_size` ve
    [`keep_open_on_network_error`](index.md#network-errors). Alışkanlıkla `headers=` kullanırsanız şunu alırsınız:

    ```text
    TypeError: streamable_http_client() got an unexpected keyword argument 'headers'
    ```

    Başlıklar, kimlik doğrulama, vekil sunucular ve zaman aşımları, geçirdiğiniz o tek `httpx2.AsyncClient` üzerinde yer alır.
    `max_sse_event_size` ise MCP aktarımının SSE okuyucularına uygulanır.

!!! info
    `httpx2`, tanıdık `httpx` API'sini korur; yani `httpx`'i biliyorsanız kimlik doğrulama,
    vekil sunucular, olay kancaları, yeniden denemeler ve bağlantı sınırlarının burada nasıl yapılacağını zaten biliyorsunuz. SDK üzerine hiçbir şey eklemez,
    [yönlendirme işleme](#redirects) dışında hiçbir şeyi de eksiltmez. OAuth da burada devreye girer:
    `httpx2.AsyncClient(auth=BrowserAuth(...))`. Bu akışın tamamı **[OAuth](oauth.md)** sayfasında.

### Her kullanıcı için farklı bir token {#a-different-token-for-each-user}

Uygulamanız bir sunucuyu çok sayıda kullanıcı adına çağırıyorsa her kullanıcıya kendi `Client`'ını verin. Bunlar yine de tek bir **bağlantı havuzunu**, yani bir `httpx2.AsyncHTTPTransport` nesnesini paylaşabilir:

```python title="client.py" hl_lines="9-10 17"
--8<-- "docs_src/client_transports/tutorial006.py"
```

Alice'in istekleri Alice'in token'ını, Bob'un istekleri de Bob'unkini taşır. Her yeni `Client` birkaç ek isteğe mal olur; bu yüzden o kullanıcının yapacağı çağrılar olduğu sürece açık tutun. Bu token'ları almak ve yenilemek için **[Çok sayıda kullanıcı için OAuth](oauth-many-users.md)** sayfasına bakın.

* Burada `async with`, her bir `httpx2.AsyncClient`'a değil, **havuza** uygulanır. Herhangi bir `httpx2.AsyncClient`'ı kapatmak paylaşılan havuzu kapatır; bu da tüm kullanıcıların çağrılarını yarıda keser.
* `verify=`, `proxy=` ve `limits=` havuzda ayarlanır. `transport=` verildiğinde `httpx2`, `HTTP_PROXY` ve `HTTPS_PROXY` değişkenlerini yok sayar; bu yüzden vekil sunucu gerekiyorsa `proxy=` parametresini kendiniz geçirin.
* 2026 öncesi bir sunucu, bağlı her `Client` için bir bağlantıyı açık tutabilir; bu yüzden örnek, havuzun 100 bağlantılık varsayılan sınırını kaldırır.

!!! warning
    Paylaşılan tek bir `Client` üzerinde token değiştirmeyin. Bu istemcinin tek bir **[önbelleği](caching.md)** var ve önbellek
    başlıklara bakmaz: Alice için okunan bir kaynak Bob'a sunulabilir.

### İsteğe özel başlıklar {#per-request-headers}

Korelasyon kimliği gibi değeri çağrıdan çağrıya değişen bir başlık için değeri bir `ContextVar` içinde tutun ve bir **istek kancasından** ekleyin:

```python title="client.py" hl_lines="9 12-14 18 24"
--8<-- "docs_src/client_transports/tutorial007.py"
```

Kanca, **çağrıyı yapan görevin** bağlam değişkenlerini görür. İki sipariş de aynı `Client`'ı paylaşır ve her biri kendi `X-Correlation-ID` başlığını gönderir. Web çatınız istek kimliğini zaten bir `ContextVar` içinde tutuyorsa onu okuyun.

!!! tip
    Değere yalnızca MCP sunucusu ihtiyaç duyuyorsa başlığa gerek yok. Çağrıya
    `meta={"com.example/order": "order-1"}` geçirin; işleyici bunu
    `ctx.request_context.meta` içinde bulur. Bu yöntem her aktarımda çalışır.

### Yönlendirmeler {#redirects}

Aktarım, verdiğiniz URL'ye ve yalnızca o kökene (origin) bağlanır.

* Aynı şema, ana bilgisayar ve portta kalan bir `307`/`308` yönlendirmesi izlenir; aynı ana bilgisayar üzerindeki `http://` → `https://` yönlendirmesi de öyle. Bu, alışıldık `/mcp` → `/mcp/` sondaki eğik çizgi yönlendirmesini kapsar.
* Başka herhangi bir yere yapılan yönlendirme **izlenmez**. Çağrı şu hatayla başarısız olur:

    ```text
    MCPError: Redirect to https://other.example.com/mcp not followed; use that URL as the endpoint if it is the intended server
    ```

    O URL kastettiğiniz sunucuysa yapılandırmanıza yazın. Değilse sunucu ya da önündeki bir vekil sunucu yanlış yapılandırılmıştır.

Bu, geçirdiğiniz her `httpx2.AsyncClient` için geçerlidir: MCP isteklerinde `follow_redirects` ayarına hiçbir yönde bakılmaz. SDK'nın OAuth sağlayıcıları da aynı kuralı kendi isteklerine uygular.

!!! tip
    `Redirect to http://… not followed: it would downgrade this HTTPS endpoint to plain HTTP` mesajı,
    sunucunun haberdar olmadığı, TLS sonlandıran bir vekil sunucunun arkasında durduğu ve `http://` yönlendirmeleri
    verdiği anlamına gelir. Bu, sunucu tarafında (**[Dağıtım ve ölçekleme](../run/deploy.md#behind-a-tls-terminating-proxy)**)
    ya da mesajın önerdiği `https://…/` URL'si aynen kullanılarak düzeltilir.

### Oturumu sonlandırma {#ending-the-session}

`2026-07-28` öncesindeki protokol sürümlerinde sunucu, istemciniz için bir oturum tutabilir. `async with` bloğundan çıkmak bu oturumu bir `DELETE` isteğiyle sonlandırır.

`anyio.fail_after()` gibi bir iptal kapsamı bloğu yarıda kesse bile bu geçerlidir. Bu durumda istemci, sunucunun yanıt vermesini en fazla 5 saniye bekler.

İsteği atlayıp oturumu açık bırakmak için `streamable_http_client`'a `terminate_on_close=False` geçirin.

## stdio {#stdio}

Bir **stdio** sunucusu bir alt süreçtir. İstemci onu başlatır, stdin'ine JSON-RPC yazar ve stdout'undan JSON-RPC okur. Bir masaüstü host'un makinenizde bir sunucuyu çalıştırma biçimi budur: bir host, bu kod artı bir kullanıcı arayüzü*dür* ve **[Gerçek bir host'a bağlanma](../get-started/real-host.md)**, aynı ilişkinin host'un tarafından, bir yapılandırma dosyası olarak görülen halidir.

Süreci `StdioServerParameters` ile tanımlayın ve `Client`'a verin:

```python title="client.py" hl_lines="3-7 11"
--8<-- "docs_src/client_transports/tutorial004.py"
```

Bloğa girmek süreci başlatır. Bloktan çıkmak alt süreci kapatır: stdin'i kapatır, bekler, oyalanıyorsa sonlandırır. Onu hiçbir zaman kendiniz temizlemezsiniz.

Alt sürecin stderr'i sizinkine gider. Başka bir yere göndermek için aktarımı `stdio_client` ile (`mcp` içinden) kendiniz oluşturun ve onun yerine bunu geçirin: `Client(stdio_client(server, errlog=log_file))`.

Bir sonuçta geçerli UTF-8 olmayan baytlar varsa bunların yerine değiştirme karakterini (`U+FFFD`) alırsınız. O çağrının bunun yerine `MCPError` fırlatması için `StdioServerParameters` üzerinde `encoding_error_handler="strict"` ayarlayın. Sunucu başka bir kodlama kullanıyorsa `encoding` değerini buna göre ayarlayın.

!!! warning
    Alt süreç ortamınızı **devralmaz**. Minimal bir izin listesi alır (POSIX'te `HOME`, `LOGNAME`,
    `PATH`, `SHELL`, `TERM` ve `USER`); böylece sizin yazmamış olabileceğiniz bir sürece hassas hiçbir şey
    sızmaz.

    Bir API anahtarına ihtiyaç duyan bir sunucu onu orada bulamaz. `env=` ile açıkça geçirin; bu
    değişkenler izin listesinin üstüne birleştirilir. Yukarıda `BOOKSHOP_API_KEY`'in yaptığı budur.

Windows'ta izin listesi `PATH`, `SYSTEMROOT` ve `PROGRAMDATA` gibi sistem değişkenlerini içerir. Windows değişken adları büyük/küçük harfe duyarlı değildir; bu yüzden `env=` içindeki bir `Path`, devralınan `PATH` değerinin tamamının yerini alır.

## Bellek içinde {#in-memory}

Bir testte dağıtılacak da başlatılacak da bir şey yoktur. Sunucu nesnesinin kendisini geçirin:

```python hl_lines="14"
--8<-- "docs_src/client_transports/tutorial001.py"
```

Alt süreç yok, port yok, ağ üzerinde tek bir bayt yok. İstemci ve sunucu aynı süreçteki iki nesnedir; yine de çağrı gerçek protokol katmanından geçer: `search_books`, HTTP üzerinden nasıl olacaksa tam olarak öyle listelenir, doğrulanır ve çağrılır. **[Test etme](../get-started/testing.md)** sayfası tüm deseni bunun üzerine kurar.

Aynı biçim bir gömme API'si olarak da iş görür: sunucuyu kendisi oluşturan bir uygulama, araçlarını ağ üzerinden bir sıçrama olmadan çağırabilir.

## SSE {#sse}

`mcp.client.sse` içindeki `sse_client(url)`, Streamable HTTP'nin yerini aldığı HTTP aktarımıdır. Hâlâ onu konuşan bir sunucuyla konuşmak için aynı şekilde sarın, `Client(sse_client("http://localhost:8000/sse"))`, ve üzerine yeni hiçbir şey kurmayın.

Sunucunun gönderdiği her mesaj tek bir olay halinde gelir ve varsayılan olarak 1 MiB ile sınırlıdır. Daha büyük bir mesaj oturumu sonlandırır: `async with` bloğu, sınırı belirten `httpx2.SSEError` hatasını içeren bir `ExceptionGroup` ile sona erer.

Daha büyük sonuçlar bekliyorsanız `sse_client`'a `max_sse_event_size` (bayt cinsinden) geçirin. Güvendiğiniz bir sunucu için `None` değeri sınırı kaldırır.

Bir `ClientSessionGroup` içinde sınırı değiştirmek için o bağlantıyı kendiniz açın ve [`connect_with_session`](session-groups.md#adding-and-removing-servers) ile ekleyin.

## `Transport` protokolü {#the-transport-protocol}

`Client` için yukarıdakilerin hepsi aynı şeydir.

Bir **aktarım**, `(read, write)` mesaj akışı çifti veren herhangi bir asenkron bağlam yöneticisidir: resmi olarak `mcp.client` içindeki `Transport` protokolü. `Client`, argümanını türüne göre çözümler: bir `str` `streamable_http_client(url)` olur, bir `StdioServerParameters` `stdio_client(params)` olur, bir sunucu nesnesi süreç içinde bağlanır ve geri kalan her şeye doğrudan bir aktarım olarak girilir. `stdio_client(...)`, `streamable_http_client(...)` ve `sse_client(...)`'in hepsinin aynı yuvaya oturmasının ve kendinizinkini yazabilmenizin nedeni bu son kuraldır.

## Özet {#recap}

* `Client("http://.../mcp")` (bir URL), üretim aktarımı olan Streamable HTTP üzerinden bağlanır.
* `Client(url, auth=...)` kimlik doğrulama ekler. Başlıklar, vekil sunucular ve zaman aşımları, `streamable_http_client(url, http_client=...)`'a geçirdiğiniz bir `httpx2.AsyncClient` üzerinde yer alır. `headers=` anahtar sözcüğü yoktur.
* Her SSE olayının bayt sınırını değiştirmek için `streamable_http_client(url, max_sse_event_size=...)` kullanın.
* Her kullanıcının kendi `Client`'ı olur ve bunlar bir bağlantı havuzunu paylaşabilir. İsteğe özel başlıkları ayarlamak için bir `httpx2` istek kancası kullanın.
* Yönlendirmeler yalnızca URL'nin kendi kökeni içinde (sondaki eğik çizgi için `307`/`308`) ve aynı ana bilgisayarda `http`→`https` için izlenir. Geri kalan her şey `Redirect to … not followed` hatasıyla başarısız olur; nihai URL'yi yapılandırın.
* stdio, `Client(StdioServerParameters(...))` demektir. Onu `stdio_client(...)` ile yalnızca alt sürecin stderr'ini başka yere yönlendirmek için kendiniz sarın.
* Alt süreç sizinkini değil, izin listesine göre oluşturulmuş bir ortam alır; `env=` buna ekleme yapar.
* `Client(mcp)` (sunucu nesnesi) bellek içinde bağlanır. Testlerde ya da bir sunucuyu onu oluşturan uygulamaya gömmek için kullanın.
* Bir aktarım, `async with x as (read, write)` yapabildiğiniz herhangi bir şeydir. `Client`, sunucu nesnesi, URL ya da `StdioServerParameters` olmayan her şeyi doğrudan bu protokole verir.
* Bir `Client` oluşturmak aktarımı seçer. Onu `async with` açar.

Aktarım açıldıktan sonra iki tarafın bir protokol sürümünde anlaşması gerekir. Normalde bunu hiç düşünmezsiniz; düşünmeniz gerektiğinde gidilecek sayfa **[Protokol sürümleri](../protocol-versions.md)**'dir.
