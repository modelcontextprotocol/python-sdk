---
translation:
  sections: [250244bd99956dd0, 17baf110c2a74b9f, f32a14a47df5f5d1, 69317aad2e630b7d, 418dff7bf30b8c2a, 181a6bc60dfc8144, 13bd03950c0a212b, 4805db0d6c48fb0b]
  tool: 1
---
# OAuth {#oauth}

Korumalı bir MCP sunucusu, siz bir **erişim token'ı** gönderene kadar `401 Unauthorized` yanıtını verir.

`Client`'a `auth=` parametresini geçirin, token'ı sizin yerinize SDK yönetir. Ne geçireceğiniz, ne geliştirdiğinize bağlı:

| Elinizdeki | Kullanılacak sınıf |
| --- | --- |
| Bir kişinin giriş yapacağı betik, CLI veya masaüstü uygulaması | [`BrowserAuth`](#signing-in-with-a-browser) |
| Kendi kimlik bilgileri olan bir servis | [`ClientCredentialsAuth`](#machine-to-machine) |
| Başka bir yerden alınmış bir token | [`BearerAuth`](#a-token-you-already-have) |
| Çok kullanıcılı bir web uygulaması | [`OAuthApp`](oauth-many-users.md) |

Bu sayfa istemci tarafını anlatır. Kendi sunucunuzu korumak için **[Yetkilendirme](../run/authorization.md)** sayfasına bakın.

## Tarayıcıyla giriş yapma {#signing-in-with-a-browser}

```python title="client.py" hl_lines="8-9"
--8<-- "docs_src/oauth/tutorial001.py"
```

`"Bookshop Agent"` uygulamanızın adıdır; kullanıcı uygulamayı onaylarken bu adı görebilir.

MCP sunucusu `401` yanıtını verdiğinde `BrowserAuth`:

1. O MCP sunucusu için token veren **yetkilendirme sunucusunu** keşfeder.
2. Uygulamanızı bu sunucuya kaydeder.
3. Kullanıcının tarayıcısını açar ve yerel bir portta onay vermesini bekler.
4. Token'ları alır ve isteğinizi yeniden gönderir.

Bundan sonra erişim token'ını gerektikçe yeniler. Token'lar artık yenilenemiyorsa veya bir istek daha fazla **kapsam** (`books:read` gibi izinler) gerektiriyorsa tarayıcı yeniden açılır. Kullanıcı son beş dakika içinde o MCP sunucusuna zaten beş kez giriş yapmışsa istek bunun yerine `OAuthError` fırlatır.

!!! tip
    `Client`, `auth=` parametresini yalnızca bir URL ile birlikte kabul eder.
    [Kendi HTTP istemcinizi kullanıyorsanız](transports.md#bring-your-own-httpx2asyncclient) aynı
    nesneyi o istemciye geçirin: `httpx2.AsyncClient(auth=auth)`. OAuth istekleri ayrı bir HTTP
    istemcisi kullanır. Bu yüzden vekil sunucuya veya özel bir CA'ya ihtiyacınız varsa `BrowserAuth`'a ayrıca
    `http_client_factory=lambda: httpx2.AsyncClient(...)` geçirin.

### Girişi kalıcı kılma {#staying-signed-in}

Token'lar varsayılan olarak bellekte tutulur, bu yüzden kullanıcı her çalıştırmada giriş yapar. Token'ları çalıştırmalar arasında saklamak için bir **depo** geçirin:

```python title="client.py" hl_lines="8-9 19"
--8<-- "docs_src/oauth/tutorial002.py"
```

* `FileOAuthStore` token'ları şifreler ve o dizindeki bir dosyada saklar. Birden fazla süreç bu depoyu paylaşabilir.
* Her MCP sunucusu URL'sinin kendi token'ları olur, yani tüm sunucularınız için tek bir `BrowserAuth` yeter.
* `for_server()`, tek bir sunucunun token'larını yöneten bir nesne döndürür. Bu nesnenin `authorize()` metodu kullanıcıya hemen giriş yaptırır. `delete_tokens()` metodu ise token'ları siler ve yetkilendirme sunucusundan bunları iptal etmesini ister.

Token'ları başka bir yerde saklamak için [kendi deponuzu yazın](oauth-many-users.md#writing-a-store).

### Şifreleme anahtarı {#the-encryption-key}

Anahtarı `secrets.token_hex(32)` ile bir kez üretin; kodunuzun ve depo dizininin dışında tutun. Sunucuda veya konteynerde anahtarı `os.environ[...]` ile okuyun. `os.environ.get()` kullanmayın, çünkü `None` şifrelemeyi kapatır.

CLI veya masaüstü uygulamasında anahtarı ilk çalıştırmada üretin ve işletim sisteminin anahtar zincirinde saklayın. Bu örnek, ayrıca kuracağınız [`keyring`](https://pypi.org/project/keyring/) paketini kullanır:

```python title="store.py"
import secrets

import keyring

from mcp.client.oauth import FileOAuthStore

key = keyring.get_password("bookshop", "store-key")
if key is None:
    key = secrets.token_hex(32)
    keyring.set_password("bookshop", "store-key", key)

store = FileOAuthStore("~/.bookshop", encryption_key=key)
```

`keyring`, anahtar zinciri olmayan makinelerde hata fırlatır; bu yüzden böyle makinelerde ortam değişkeni kullanın.

Anahtarı ekler, değiştirir veya kaybederseniz kullanıcılar yeniden giriş yapar. Eski dosyayı silin, çünkü depo bu dosyadaki token'ları ne okuyabilir ne de iptal edebilir.

Token'ları şifrelemeden saklamak için `encryption_key=None` geçirin. Bu durumda elinde dosyanın kopyası olan herkes token'ları kullanabilir.

## İstemci kimliği alma {#getting-a-client-id}

Yetkilendirme sunucusu uygulamanızı **istemci kimliğinden** tanır. Varsayılan olarak SDK, kullanıcı ilk kez giriş yaptığında Dynamic Client Registration ile bir kimlik ister. Bu yöntem kurulum gerektirmez, ancak her yetkilendirme sunucusu buna izin vermez. Bu yüzden iki yol daha var: bir [Client ID Metadata Document](#a-client-id-metadata-document) yayımlamak veya [elle kayıt yapmak](#a-pre-registered-client). İkisi için de yönlendirme URI'nizi bilmeniz gerekir.

### Yönlendirme URI'leri {#redirect-uris}

Kullanıcı onay verdikten sonra yetkilendirme sunucusu, tarayıcıyı bir kodla birlikte **yönlendirme URI'nize** gönderir; SDK da bu kod karşılığında token'ları alır. SDK, kodu hangi yetkilendirme sunucusunun verdiğini bilmek zorundadır; böylece kodu yalnızca o sunucuya gönderir ([RFC 9700](https://datatracker.ietf.org/doc/html/rfc9700#section-4.4.2)).

Bu yüzden `redirect_uri` değerinin yol kısmında **`{issuer_hash}`** yer tutucusu olmalıdır. SDK bunun yerine **issuer** değerinin, yani yetkilendirme sunucusunu tanımlayan URL'nin hash'ini koyar. Varsayılan olarak `BrowserAuth`, boş bir portta `http://127.0.0.1/{issuer_hash}/callback` adresini kullanır.

### Client ID Metadata Document {#a-client-id-metadata-document}

MCP belirtimi bu yolu önerir ve Dynamic Client Registration'ı kullanım dışı bırakır. Uygulamanızı tanıtan bir JSON belgesini bir HTTPS URL'sinde yayımlarsınız, bu URL de istemci kimliğiniz olur:

```json title="https://app.example.com/client.json"
{
  "client_id": "https://app.example.com/client.json",
  "client_name": "Bookshop Agent",
  "application_type": "native",
  "redirect_uris": ["http://127.0.0.1/cimd/callback"],
  "grant_types": ["authorization_code", "refresh_token"],
  "token_endpoint_auth_method": "none"
}
```

`redirect_uris` alanında `{issuer_hash}` yerine `cimd` yazın. Tüm yetkilendirme sunucuları aynı URI'ye yönlendirir, bu yüzden her biri `iss` parametresi ekleyerek kendini tanıtmak zorundadır ([RFC 9207](https://datatracker.ietf.org/doc/html/rfc9207)).

Belgenin URL'sini `client_metadata_url` olarak geçirin:

```python title="client.py" hl_lines="8"
--8<-- "docs_src/oauth/tutorial003.py"
```

SDK bunu, Client ID Metadata Document'ları ve `iss` parametresini destekleyen yetkilendirme sunucularıyla kullanır; diğerlerine dinamik olarak kaydolur.

### Önceden kaydedilmiş istemci {#a-pre-registered-client}

Bazı yetkilendirme sunucuları uygulamanızı elle kaydetmenizi ister. Bu sunuculara yönlendirme URI'nizi, hash'i yerine yazılmış olarak verin. Hash'i **`issuer_hash()`** döndürür:

```python
from mcp.client.oauth import issuer_hash

value = issuer_hash("https://auth.example.com")
print(f"http://127.0.0.1:3030/{value}/callback")
```

Ardından size verilen istemci kimliğini, tek bir MCP sunucusuna ait seçeneklerinizi tutan **`ServerSettings`** nesnesine koyun:

```python title="client.py" hl_lines="9-13"
--8<-- "docs_src/oauth/tutorial004.py"
```

* `issuer`, kaydolduğunuz yetkilendirme sunucusudur. MCP sunucusu başka birini kullanıyorsa `OAuthError` alırsınız.
* `redirect_uri`, kaydettiğiniz URI'dir; hash kısmı `{issuer_hash}` olarak yazılır. `BrowserAuth` boş bir port seçmek yerine bu adresi dinler.
* Size bir gizli anahtar verildiyse `RegisteredClient`'a `client_secret=` parametresini, biliyorsanız `token_endpoint_auth_method=` parametresini de ekleyin.

### Sabit yönlendirme URI'si {#a-fixed-redirect-uri}

Kaydettiğiniz bir URI'yi değiştiremiyorsanız veya yetkilendirme sunucusu yalnızca belirli yollara izin veriyorsa o MCP sunucusunun `ServerSettings` nesnesinde `redirect_uri` ve **`allow_fixed_redirect_uri=True`** seçeneklerini ayarlayın. Bu seçenek, SDK'nın Client ID Metadata Document'ınızı `iss` desteği olmayan bir yetkilendirme sunucusuyla kullanmasına da izin verir. Seçeneği yalnızca güvendiğiniz bir MCP sunucusu için açın, çünkü SDK bir kodu hangi yetkilendirme sunucusunun verdiğini ayırt edemeyebilir.

## Makineler arası iletişim {#machine-to-machine}

Her gece çalışan bir işte giriş yapacak kimse yoktur. Böyle bir iş, kendi istemci kimliği ve gizli anahtarıyla **istemci kimlik bilgileri** (client credentials) akışını kullanır:

```python title="client.py" hl_lines="10-16"
--8<-- "docs_src/oauth/tutorial005.py"
```

`issuer`, bu kimlik bilgilerini size veren yetkilendirme sunucusudur. MCP sunucusu farklı bir yetkilendirme sunucusu listelese bile SDK erişim token'ını buradan alır ve süresi dolduğunda yenisiyle değiştirir.

İstemcinizde gizli anahtar yerine özel anahtar varsa [`assertion_provider` geçirin](oauth-migration.md#with-a-private-key).

Her MCP sunucusu için ayrı bir `ClientCredentialsAuth` oluşturun ve yalnızca ihtiyaç duyduğu `scopes` değerlerini listeleyin. SDK, MCP sunucusunun istediği kapsamları eklemez, çünkü bunları onaylayacak bir kullanıcı yoktur.

Bir token'ın **kaynağı**, geçerli olduğu URL'dir. SDK yalnızca MCP sunucusunun URL'si için token ister. Sunucunun meta verilerinde farklı bir kaynak, örneğin sunucunun origin'i (`https://mcp.example.com`) varsa `OAuthError` alırsınız. O origin'de başka kimse sunucu çalıştırmıyorsa origin'i `resource=` olarak geçirebilirsiniz.

## Elinizde zaten olan bir token {#a-token-you-already-have}

API anahtarı veya kişisel erişim token'ı için `BearerAuth` kullanın:

```python title="client.py" hl_lines="8"
--8<-- "docs_src/oauth/tutorial006.py"
```

Bu sınıf her istekle birlikte `Authorization: Bearer <token>` gönderir, sunucu bunu reddederse `AuthorizationRequiredError` fırlatır. `allow_insecure_http=True` geçirmediğiniz sürece URL, HTTPS veya bir loopback adresi kullanmak zorundadır.

Token zamanla değişiyorsa token'ı döndüren asenkron bir fonksiyon geçirin. SDK bu fonksiyonu her istekten önce çağırır.

## Hataları ele alma {#handling-errors}

Yetkilendirme başarısız olduğunda **`OAuthError`** alırsınız. Sıradan bir `except`, bu hatayı `async with Client(...)` bloğunun içinde de dışında da yakalar:

```python title="client.py" hl_lines="10-11"
--8<-- "docs_src/oauth/tutorial007.py"
```

`error.reason`, hatanın nedenini belirten kısa bir addır. Kullanıcı reddederse bu kod `Could not sign in: access_denied` yazdırır. [`OAuthError` referansı](../api/mcp/client/oauth/index.md#mcp.client.oauth.OAuthError), kodunuzun güvenebileceği değerleri listeler.

`OAuthError` yalnızca o anki isteği başarısız kılar, yani bağlı bir `Client` açık kalır. Dört alt sınıf, bundan sonra ne yapmanız gerektiğini söyler:

| İstisna | Durum | Yapılması gereken |
| --- | --- | --- |
| `AuthorizationRequiredError` | Kullanılabilir token yok veya token için daha fazla kapsam gerekiyor. | Kullanıcıdan yetki vermesini isteyin. `BrowserAuth` bunu sizin yerinize yapar. |
| `AuthorizationFailedError` | Kullanıcı reddetti veya giriş tamamlanmadı. | Baştan başlamayı önerin. |
| `OAuthUnavailableError` | Bir sunucu veya deponuz geçici olarak kullanılamıyor. | Daha sonra yeniden deneyin. Saklanan token'lar korunur. |
| `PreRegistrationRequiredError` | SDK istemci kimliği alamadı. | `error.issuer` sunucusuna [önceden bir istemci kaydedin](#a-pre-registered-client). |

Yetkilendirme, MCP sunucusu isteğinizi kabul ettikten sonra başarısız olursa bunun yerine `ConnectionClosedError` veya `RuntimeError` alırsınız. Araç zaten çalışmış olabilir, bu yüzden yeniden denemek aracı iki kez çalıştırabilir. [Çok turlu bir çağrı](../handlers/multi-round-trip.md) (multi-round-trip) ise ilk turundan sonra da `OAuthError` fırlatabilir, çünkü her tur yeni bir istektir.

Dynamic Client Registration ile SDK, kullanıcı yeniden giriş yaptığında genellikle aynı istemci kimliğini kullanır. Ancak örneğin MCP sunucusu eski istemcinin kaydında olmayan bir kapsam gerektiriyorsa veya önceki giriş tamamlanmadıysa yeni bir istemci kaydedebilir. 2025 protokol sürümlerinden birini kullanan bir MCP sunucusu, oturumunuzu eski istemci kimliğine bağlamış olabilir. Bu durumda istek [`SessionNotFoundError`](../troubleshooting.md#sessionnotfounderror-session-not-found) fırlatır ve yeniden bağlanmanız gerekir.

## MCP sunucusunun seçtikleri {#what-the-mcp-server-chooses}

Kullanıcı giriş yaptığında MCP sunucusu, alacağı token'ın yetkilendirme sunucusunu, kaynağını ve kapsamlarını seçer. Bunların her birini kısıtlayabilirsiniz:

* **Yetkilendirme sunucusu.** MCP sunucusunun hangisini kullanması gerektiğini biliyorsanız o sunucunun [`ServerSettings`](oauth-customising.md#settings-for-one-server) nesnesinde `issuer` değerini ayarlayın.
* **Kaynak**, yani token'ın geçerli olduğu yer. MCP sunucusu kendi origin'ini, örneğin `https://mcp.example.com` adresini seçebilir. O origin'de başka biri de sunucu çalıştırıyorsa `resource` değerini MCP sunucusunun URL'si olarak ayarlayın.
* **Kapsamlar.** MCP sunucusu, `ServerSettings` nesnesindeki `scopes` değerlerinden fazlasını isteyebilir. Sınır koymak için [`select_scopes` metodunu geçersiz kılın](oauth-customising.md#changing-a-step).

!!! warning
    SDK, yetkilendirme sunucusunun her token'ı kendi `resource` değeriyle sınırlayacağına, yönlendirme URI'lerini
    birebir karşılaştıracağına ve `iss` göndereceğine güvenir. Aksi halde bir MCP sunucusu, başka API'ler için geçerli bir token alabilir.

## Özet {#recap}

* `Client(url, auth=...)` korumalı bir sunucuya bağlanır.
* `BrowserAuth` bir kişinin giriş yapmasını sağlar. Girişin çalıştırmalar arasında korunması için `FileOAuthStore` ekleyin.
* SDK, istemci kimliği için önce `ServerSettings` nesnenizi, sonra Client ID Metadata Document'ınızı, ardından Dynamic Client Registration'ı dener.
* `ClientCredentialsAuth` servisler için, `BearerAuth` ise kendi yönettiğiniz bir token içindir.
* `OAuthError`'ı veya alt sınıflarından birini yakalayın.

Kapsamları seçmek veya bir adımı değiştirmek için **[OAuth'u özelleştirme](oauth-customising.md)** sayfasına bakın. Kodunuz `mcp.client.auth` modülünden içe aktarma yapıyorsa **[OAuthClientProvider'dan geçiş](oauth-migration.md)** sayfasına bakın.
