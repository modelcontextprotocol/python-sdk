---
translation:
  sections: [9b3d13d43c5f9d2e, 48cac35269e1efdf, 45d6d76a0e8431c1, 8aeed5c49bd91c90, fa102601892d12ba, 115c93b2aec8c2ef, e8bb927474522468, 142a320bcea5ae57]
  tool: 1
---
# OAuth'u özelleştirme {#customising-oauth}

[`BrowserAuth`](oauth.md) ve [`OAuthApp`](oauth-many-users.md), ihtiyaç duydukları bilgileri MCP sunucusundan keşfeder. Bu yüzden çoğu sunucu için yapılandırma gerekmez.

Farklı bir şey gerektiğinde tek bir sunucunun ayarlarını, kullanıcının nasıl oturum açtığını veya akışın herhangi bir adımını değiştirebilirsiniz.

## Tek bir sunucunun ayarları {#settings-for-one-server}

**`server_settings`** parametresine, MCP sunucusunun tam URL'sini o sunucunun `ServerSettings` nesnesine bağlayan bir eşleme geçirin:

```python title="client.py" hl_lines="8-9"
--8<-- "docs_src/oauth_customising/tutorial001.py"
```

* `scopes`, MCP sunucusunun önerdiği kapsamların yerini alır. Yetkilendirme sunucusu, kullanıcının oturumunu açık tutan yenileme token'ını vermek için `offline_access` kapsamına ihtiyaç duyuyorsa bu kapsamı ekleyin. MCP sunucusu bir istek için daha fazla kapsam gerektiğini bildirirse SDK bunları da ister.
* `authorization_params`, yetkilendirme URL'sine parametre ekler; `None` ise bir parametreyi kaldırır. Örneğin SDK, `offline_access` kapsamını isterken `prompt=consent` gönderir. Onayı yalnızca bir yönetici verebiliyorsa bu parametreyi `{"prompt": None}` ile kaldırın.
* Eşlemede yer almayan sunucular varsayılan ayarları kullanır.

[`ServerSettings`](../api/mcp/client/oauth/index.md#mcp.client.oauth.ServerSettings) sınıfında, [önceden kaydedilmiş istemci](oauth.md#a-pre-registered-client) dahil başka alanlar da var.

Ayarlarınız bir veritabanındaysa eşleme yerine asenkron bir fonksiyon geçirin. Bu fonksiyon, `server_url` ve `user_id` değerlerini içeren bir `AuthContext` alır; bir `ServerSettings` ya da varsayılan ayarlar için `None` döndürür. SDK bu fonksiyonu her istekte çağırır, bu yüzden hızlı çalışmasını sağlayın.

SDK, döndürdüğünüz ayarlara güvenir. Müşterileriniz kendi ayarlarını giriyorsa hangi alanları güvenle doldurabileceklerini görmek için `ServerSettings` referansına bakın.

## PKCE desteğini duyurmayan sunucular {#servers-that-dont-advertise-pkce}

**PKCE**, oturum açma işlemini yalnızca onu başlatan uygulamanın tamamlayabilmesini sağlar. MCP spesifikasyonu, istemcilerin meta verilerinde PKCE'yi listelemeyen yetkilendirme sunucularını reddetmesini zorunlu kılar. Bu yüzden SDK, böyle bir sunucu için "does not advertise PKCE with S256" mesajını içeren bir `OAuthError` fırlatır.

Bazı yetkilendirme sunucuları PKCE'yi destekler ama listelemez. Bunlar için **`assume_pkce_support`** ayarını etkinleştirin:

```python title="client.py" hl_lines="5"
--8<-- "docs_src/oauth_customising/tutorial006.py"
```

Microsoft Entra ID, issuer URL'si `/v2.0` ile bitiyorsa bu ayarı gerektirir.

!!! warning
    Bu ayarı yalnızca yetkilendirme sunucusunun belgelerinde `S256` ile PKCE'nin desteklendiği yazıyorsa etkinleştirin. SDK,
    PKCE parametrelerini her zaman gönderir ancak sunucunun bunları yok sayıp saymadığını anlayamaz.

## Kendi oturum açma arayüzünüz {#your-own-sign-in-interface}

SSH üzerinden çalışan bir CLI aracının açabileceği bir tarayıcı yoktur. Kendi oturum açma arayüzünüzü kullanmak için `OAuthApp`'e bir **`authorization_handler`** verin:

```python title="client.py" hl_lines="9-13 21"
--8<-- "docs_src/oauth_customising/tutorial002.py"
```

Bir istek için kullanıcının yetki vermesi gerektiğinde SDK, `AuthorizationRequiredError` fırlatmak yerine işleyicinizi çağırır. İşleyici döndüğünde isteği yeniden gönderir.

* `auth`, `Client`'a geçirdiğiniz nesnedir.
* `challenge`, MCP sunucusundan gelen ve isteğin neye ihtiyaç duyduğunu belirten ayrıştırılmış `WWW-Authenticate` başlığı ya da `None` değeridir. Bunu `start_authorization()` metoduna geçirin.
* `finish_authorization()`, tarayıcının yönlendirildiği URL'yi alır. 3030 numaralı portu dinleyen bir şey olmadığından sayfa yüklenemez; kullanıcı da URL'yi adres çubuğundan kopyalar.
* Tek bir kullanıcı varsa `user_id` herhangi bir sabit ad olabilir. Token'ları bir `BrowserAuth` ile paylaşmak için `"local"` değerini ve aynı depoyu kullanın.

Bir masaüstü uygulamasında işleyiciniz bir iletişim kutusu gösterip ardından SDK'nın `authorize_in_browser(auth, challenge)` fonksiyonunu await ile çağırabilir. Bu fonksiyon, `BrowserAuth` gibi tüm akışı kullanıcının kendi tarayıcısında yürütür. Bazı yetkilendirme sunucuları, uygulamaya gömülü bir tarayıcıdan oturum açılmasını engeller.

## JWT karşılığında token alma {#exchanging-a-jwt-for-a-token}

Platformunuz iş yükünüze zaten imzalı bir JWT veriyorsa **JWT bearer yetki türü** ([RFC 7523](https://datatracker.ietf.org/doc/html/rfc7523)) ile bunun karşılığında bir erişim token'ı alabilirsiniz. Kimsenin oturum açması gerekmez:

```python title="client.py" hl_lines="11-13 17"
--8<-- "docs_src/oauth_customising/tutorial003.py"
```

`grant=jwt_bearer(read_jwt)`, oturum açmanın yerini alır. SDK, yeni bir erişim token'ına her ihtiyaç duyduğunda `read_jwt` fonksiyonunu çağırır ve JWT'yi `issuer` adresine gönderir. Kullanıcı olmadığından `user_id` herhangi bir sabit ad olabilir.

**[Kimlik beyanı](identity-assertion.md)** da aynı yetki türünü kullanır. Bunun için `client` değerini kendi `RegisteredClient` nesneniz olarak ayarlayın. Fonksiyonunuzdan da kimlik sağlayıcınızın `context.user_id`, `context.issuer` ve `context.resource` için verdiği JWT'yi (bir ID-JAG) döndürün.

## Bir adımı değiştirme {#changing-a-step}

**`OAuthSteps`** sınıfında akışın her adımı için bir metot var. Değiştirmek istediklerinizi geçersiz kılın ve sınıfın bir örneğini `steps` olarak geçirin:

```python title="client.py" hl_lines="5-8 12"
--8<-- "docs_src/oauth_customising/tutorial004.py"
```

`super().select_scopes()`, SDK'nın normalde isteyeceği kapsamları döndürür; `discovery` ise `discover` adımının sonucudur. Buradaki geçersiz kılma her zaman `books:read` kapsamını ister, iki kapsama daha izin verir ve `billing:admin` gibi diğer tüm kapsamları dışarıda bırakır. Boş bir liste döndürürseniz yetkilendirme sunucusu kendi varsayılan kapsamlarını kullanır.

| Metot | İşlevi |
| --- | --- |
| `discover` | Yetkilendirme sunucusunu ve endpoint'lerini bulur. |
| `select_scopes` | İstenecek kapsamları seçer. |
| `get_client` | İstemciyi seçer veya kaydeder. |
| `start_authorization` | Yetkilendirme URL'sini oluşturur. |
| `finish_authorization` | Callback'i doğrular ve içindeki kod karşılığında token'ları alır. |
| `refresh` | Yenileme token'ı karşılığında yeni token'lar alır. |
| `request_tokens` | Oturum açma gerektirmeyen bir yetki türüyle token'ları alır. |
| `revoke` | Token'ları iptal eder. |

Tüm kullanıcılara ve MCP sunucularına tek bir örnek hizmet verir. `ctx.user_id` ve `ctx.server_url`, çağrının hangi kullanıcı ve sunucu için yapıldığını gösterir.

## Adımları doğrudan çağırma {#calling-the-steps-yourself}

Adımlar hiçbir şey saklamaz. Token'ları saklayan ve yenileyen bir sisteminiz zaten varsa `OAuthApp`'i atlayıp adımları doğrudan çağırın:

```python title="tokens.py" hl_lines="12-15 19 23"
--8<-- "docs_src/oauth_customising/tutorial005.py"
```

`PendingAuthorization` ve `Tokens` birer Pydantic modelidir; yani bunları `model_dump_json()` ile kaydedip `model_validate_json()` ile yükleyebilirsiniz. Gerisi size düşer:

* Kullanıcıya `pending.url` adresine giden bir bağlantı gösterin, `pending` nesnesinin kendisini ise sunucunuzda tutun. Bu nesneyi tek bir kez ve yalnızca onu başlatan tarayıcı oturumu için kullanın.
* Yenileme token'ı tek kullanımlık olabilir. Bu yüzden token'ları yüklediğiniz andan yenilerini kaydedene kadar bir kilit tutun.
* `tokens.access_token` değerini [`BearerAuth`](oauth.md#a-token-you-already-have) ile `Client`'a verin.

## Özet {#recap}

* `ServerSettings` tek bir MCP sunucusunu yapılandırır. `server_settings` olarak bir eşleme veya asenkron bir fonksiyon geçirin.
* `authorization_handler`, istek beklerken kullanıcının sizin arayüzünüzle oturum açmasını sağlar.
* `grant=jwt_bearer(...)`, JWT karşılığında bir erişim token'ı alır.
* Bir adımı değiştirmek için `OAuthSteps`'ten alt sınıf türetin ya da token'ları kendiniz yönetmek için metotlarını çağırın.
