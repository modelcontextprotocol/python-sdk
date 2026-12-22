---
translation:
  sections: [3915ee81a7a7cafa, 42288e2fbd9043b3, d42ec9bbba09d71b, 82cfd88f5a321655]
  tool: 1
---
# Genişletme noktaları {#extension-points}

**Genişletme noktası**, ayrı bir paketin istemciye veya sunucuya davranış eklemesini sağlayan, dışa açık bir
API'dir. [SEP-3371](https://github.com/modelcontextprotocol/modelcontextprotocol/pull/3371) bunlardan
üç tane tanımlar: kayıt, özel metotlar ve middleware (ara katman).

SDK, SEP-3371'i hem istemci hem de sunucu rolü için
[bazı farklarla](#differences-from-the-sep) uygular. Örnekler için **[Uzantıları kullanma](extensions.md)** ve
**[Uzantı yazma](writing-extensions.md)** sayfalarına bakın.

| | Sunucu | İstemci |
| --- | --- | --- |
| **Kayıt** | | |
| Uzantıyı etkinleştirme | `MCPServer(extensions=...)`, `apply_extensions()` | `Client(extensions=...)` |
| Uzantının yeteneğini bildirme | `identifier`, `settings()` | `identifier`, `settings()` |
| Bağımlılıkları bildirme | `requires_extensions`, `requires_capabilities` | `requires_extensions`, `requires_capabilities` |
| Kayıtlı uzantıları listeleme | `server.extensions`, `on_extensions_registered()` | `client.extensions`, `on_extensions_registered()` |
| Karşı tarafın yeteneklerini okuma | `ctx.session` üzerindeki `client_capabilities` | `client.server_capabilities` |
| **Özel metotlar** | | |
| İşleme | `methods()` içinde `Method.server_binding()`, `Server.add_method()` | `notifications()` içinde `Method.client_binding()` |
| Gönderme | `ctx.session.notify()` | `client.request()`, `client.notify()` |
| **Middleware** | | |
| Uygulamadan ekleme | `MCPServer(middleware=...)`, `server.middleware` | `Client(middleware=...)` |
| Uzantıdan ekleme | `middleware_layers()` | `middleware_layers()` |
| İstemcinin mesajlarını sarmalama | `MethodMiddleware`, `async (ctx, call_next)` | `async (message, call_next)` |
| Sunucunun bildirimlerini sarmalama | `OutgoingMiddleware` | `NotificationFilter` |

## Geçici API'ler {#provisional-apis}

**Geçici** bir API, 2.x serisinin bir ara sürümünde değişebilir. Middleware geçici statüdedir. SEP-3371 Final
statüsüne ulaşana kadar şu API'ler de geçicidir:

* `Method`, `client.request()`, `client.notify()`, `ctx.session.notify()` ve `Method` alan
  diğer tüm çağrılar.
* `apply_extensions`, `ResourceProvider`, `MCPServer.extensions`, `ctx.extension_state()`, `ctx.with_meta()`
  ve `client.extension()`.
* Bir uzantının `extension_lifespan`, `requires_extensions`, `requires_capabilities` ve `on_extensions_registered` üyeleri.

Bazılarının kararlı bir alternatifi var:

| Amaç | Kullanılacak API |
| --- | --- |
| Özel bir isteği işleme | `methods()` metodundan döndürülen `MethodBinding(name, params_type, handler)` |
| Özel bir istek gönderme | Bir `Request` alt sınıfıyla `client.session.send_request()` |
| İstemcide özel bir bildirimi işleme | `notifications()` metodundan döndürülen bir `NotificationBinding` |
| Sunucuda araç çağrısından önce ve sonra kod çalıştırma | `Extension.intercept_tool_call()`'u geçersiz kılan bir metot |

## Middleware sırası {#middleware-order}

Her iki tarafta da önce uygulamanın middleware'leri liste sırasıyla çalışır. Ardından her uzantının middleware'leri
gelir; sırayı önce `extensions=[...]`, sonra uzantının kendi listesi belirler. Sonuçlar, hatalar ve
sunucunun bildirimleri bunlardan ters sırayla geçer. Bağımlılıklar sırayı etkilemez.

İstemci bir istek gönderdiğinde:

1. İstemci önbelleğini kontrol eder, parametreleri serileştirir ve izleme bağlamı dahil
   kendi `_meta` girdilerini ekler.
2. Uygulamanın middleware'leri çalışır.
3. Uzantıların middleware'leri çalışır.
4. İstemci istek kimliğini, ilerleme token'ını ve HTTP başlıklarını ekleyip isteği gönderir.
5. Sonuç middleware'lerden geçerek geri döner, ardından istemci sonucu doğrular.

Sunucu bir istek aldığında:

1. Aktarım, yetkilendirmeyi kontrol eder ve JSON-RPC mesajını ayrıştırır.
2. Önce SDK'nın yerleşik middleware'leri, ardından uygulamanınkiler çalışır.
3. Sunucu işleyiciyi bulur ve parametreleri doğrular.
4. Uzantıların middleware'leri çalışır.
5. Önce `intercept_tool_call` hook'ları veya kaynak sağlayıcılar, ardından işleyici çalışır.
6. Sonuç, uzantıların middleware'lerinden geçerek geri döner. Ardından sunucu sonucu doğrular,
   serileştirir ve uygulamanın middleware'lerinden geçirerek döndürür.

Kendi middleware'inizi iki uzantının arasında çalıştırmak için ilk uzantıdan bir alt sınıf türetin ve
`middleware_layers()` metodundan `[*super().middleware_layers(), your_middleware]` döndürün.

Tek bir isteğin yanıt akışındaki mesajların sırası korunur. Sunucu ayrı istekleri
ve bildirimleri eşzamanlı olarak işler; bu yüzden işleyicileri herhangi bir sırayla başlayabilir.

## SEP'ten farklar {#differences-from-the-sep}

Uzantınızı etkileme olasılığı en yüksek farklar şunlar:

* Bir araç adı veya kaynak URI'si zaten kayıtlıysa `MCPServer` hata fırlatmak yerine log'a bir uyarı yazar ve
  ilk kaydı korur. Araçlarınıza ve kaynaklarınıza bir önek verin.
* `NotificationFilter` senkron çalışır ve `call_next` almaz. Özel bir bildirim geldiğinde bir şeyi
  `await` ile beklemek için `Method.client_binding()`'i kullanın.
* İstemci middleware'leri, SDK'nın gönderdiği `notifications/cancelled` bildirimini görmez. İptal edilen bir isteğin
  ardından temizlik yapmak için `call_next`'i bir `try`/`finally` bloğuna alın.
* SDK, çekirdek isteklerde ve sonuçlarda değeri `null` olan `_meta` girdilerini çıkarır. Eksik bir
  girdiyi ve `null` değerini aynı şekilde ele alın.
