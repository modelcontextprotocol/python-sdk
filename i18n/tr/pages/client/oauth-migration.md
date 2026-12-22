---
translation:
  sections: [5594ce924bb2abd5, 3dbd3d5cbc2b9182, c22912d66c8373fc, a626adceabbeccf1, f50fa93a7896c526, b367f901200b7ce0, fc67a09466450745, ca2b3293fcca6284, 920e6f429a645f41]
  tool: 1
---
# OAuthClientProvider'dan geçiş {#migrating-from-oauthclientprovider}

`OAuthClientProvider` ve `mcp.client.auth` içindeki diğer sağlayıcılar kullanım dışı bırakıldı; yerlerini **[`mcp.client.oauth`](oauth.md)** aldı. Hâlâ çalıştıkları için uygulamanızı parça parça taşıyabilirsiniz.

| Mevcut kullanım | Yeni karşılığı |
| --- | --- |
| Betik, CLI veya masaüstü uygulamasında `OAuthClientProvider` | [`BrowserAuth`](#a-cli) |
| Web uygulamasında `OAuthClientProvider` | [`OAuthApp`](#a-web-application) |
| `ClientCredentialsOAuthProvider` | [`ClientCredentialsAuth`](#a-background-job) |
| `PrivateKeyJWTOAuthProvider` | [`assertion_provider` ile `ClientCredentialsAuth`](#with-a-private-key) |
| `IdentityAssertionOAuthProvider` | [`jwt_bearer` ile `OAuthApp`](#identity-assertion) |

`OAuthClientProvider`'ı değiştirdikten sonra, [token'larını kopyalamazsanız](#keeping-users-signed-in) her kullanıcı bir kez daha giriş yapar. Her iki durumda da son adım olarak `TokenStorage`'ın kaydettiği token'ları silin.

## CLI {#a-cli}

Bu CLI bir kitapçıda arama yapar ve kullanıcının token'larını çalıştırmalar arasında saklar:

```python title="cli.py (before)"
--8<-- "docs_src/oauth_migration/tutorial001.py"
```

Sağlayıcıyı ve iki işleyicisini **`BrowserAuth`** ile, depolama sınıfınızı da **`FileOAuthStore`** ile değiştirin:

```python title="cli.py (after)" hl_lines="10-12"
--8<-- "docs_src/oauth_migration/tutorial002.py"
```

* `BrowserAuth` tarayıcıyı açar ve yönlendirmeyi dinler. Yerel bir callback sunucusu yazdıysanız silin.
* `FileOAuthStore` token'ları şifreler. [Şifreleme anahtarı](oauth.md#the-encryption-key) bölümü, anahtarı nasıl oluşturup kullanıcının anahtar zincirinde saklayacağınızı gösterir.
* CLI'niz SSH üzerinden çalışıyorsa [kullanıcıdan URL'yi yapıştırmasını istemeye devam edebilirsiniz](oauth-customising.md#your-own-sign-in-interface).

## Web uygulaması {#a-web-application}

Bu sohbet asistanı, birçok kullanıcı için kitapçıda arama yapar. `Chat` yerine uygulamanızın kendi oturum sınıfını kullanın.

`OAuthClientProvider` kullanıldığında arama, kullanıcı giriş yaparken bekler. Bu yüzden callback'in aynı sürece ulaşması gerekir:

```python title="assistant.py (before)"
--8<-- "docs_src/oauth_migration/tutorial003.py"
```

**`OAuthApp`** kullanıldığında ise arama, beklemek yerine `AuthorizationRequiredError` fırlatır. Bağlantıyı gönderir, callback'ten sonra aramayı yeniden çalıştırırsınız:

```python title="assistant.py (after)" hl_lines="9-13 24 28-33 41-45 49-50"
--8<-- "docs_src/oauth_migration/tutorial004.py"
```

* Her kullanıcı için ayrı tuttuğunuz sağlayıcı ile `TokenStorage`'ın yerini tek bir `OAuthApp` ve tek bir depo alır. Token'ları kendi veritabanınızda tutmak için [bir `OAuthStore` yazın](oauth-many-users.md#writing-a-store).
* Depoyu paylaşan herhangi bir süreç callback'i işleyebilir. `start_authorization()`'a geçirdiğiniz `data`, `result.data` olarak geri döner.
* Kullanıcı callback sayfasını yeniden yüklerse `result.repeated` true olur. Aracın iki kez çalışmaması için bu değeri kontrol edin.
* Yönlendirme URI'nizin yolunda artık [`{issuer_hash}`](oauth.md#redirect-uris) olması gerekir. SDK buraya her yetkilendirme sunucusu için farklı bir değer yazar; bu yüzden bunu callback rotanızda yol parametresi olarak tanımlayın.
* Yetkilendirme URL'sine yönlendirmek yerine onu bağlantı olarak gösterin, çünkü bu URL'yi MCP sunucusu seçer.

**[Çok sayıda kullanıcı için OAuth](oauth-many-users.md)** sayfasında, rotalar da dahil eksiksiz bir uygulama var.

## Arka plan işi {#a-background-job}

Her gece çalışan bu iş, hangi kitapların stokta kalmadığını raporlar. Kendine ait bir istemci kimliği ve gizli anahtarı var:

```python title="job.py (before)"
--8<-- "docs_src/oauth_migration/tutorial005.py"
```

Sağlayıcıyı, token'ını bellekte tutan **`ClientCredentialsAuth`** ile değiştirin:

```python title="job.py (after)" hl_lines="10-17"
--8<-- "docs_src/oauth_migration/tutorial006.py"
```

* `issuer`, size istemci kimliğini veren yetkilendirme sunucusunun URL'sidir. `scopes`, işin ihtiyaç duyduğu izinleri listeler; eski sağlayıcı bunları MCP sunucusundan alıyordu.
* `token_endpoint_auth_method` geçiriyorduysanız kaldırın. Yöntemi SDK seçer.
* SDK, `SERVER_URL` için token ister. MCP sunucusu farklı bir URL için token bekliyorsa `OAuthError` alırsınız. [`resource` parametresini ne zaman geçirmeniz gerektiğine](oauth.md#machine-to-machine) bakın.

### Özel anahtarla kullanım {#with-a-private-key}

`ClientCredentialsAuth`, `PrivateKeyJWTOAuthProvider`'ın da yerini alır. Gizli anahtar yerine mevcut `assertion_provider`'ınızı geçirin:

```python title="auth.py" hl_lines="11"
--8<-- "docs_src/oauth_migration/tutorial007.py"
```

`SignedJWTParameters` ve `static_assertion_provider` kullanım dışı bırakılmadı.

## Kimlik beyanı {#identity-assertion}

**[Kimlik beyanı](identity-assertion.md)** için `IdentityAssertionOAuthProvider`'ı, **`jwt_bearer`** yetki türünü kullanan bir `OAuthApp` ile değiştirin:

```python title="auth.py" hl_lines="13-14 25-27"
--8<-- "docs_src/oauth_migration/tutorial008.py"
```

* `get_assertion`, `assertion_provider`'ınızın yerini alır. Hedef kitleyi `context.issuer` alanından, kaynağı da `context.resource` alanından okuyun.
* `OAuthApp`'i bir kez oluşturun. Her kullanıcı için `oauth.auth(SERVER_URL, user_id=...)` sonucunu `Client`'a `auth` olarak geçirin.
* İhtiyacınız olan tüm kapsamları listeleyin, çünkü SDK, MCP sunucusunun istediği kapsamları eklemez.

## Diğer seçenekler {#other-options}

Bazı seçenekler artık [`ServerSettings`](oauth-customising.md#settings-for-one-server) içinde. Bunları `BrowserAuth`'a veya `OAuthApp`'e `server_settings={SERVER_URL: ServerSettings(...)}` biçiminde geçirin.

| Mevcut kullanım | Yeni karşılığı |
| --- | --- |
| Elle kaydettiğiniz ve `get_client_info()`'dan döndürdüğünüz istemci kimliği | [`ServerSettings(client=...)`](oauth.md#a-pre-registered-client) |
| `client_metadata_url` | [Aynı argüman](oauth.md#a-client-id-metadata-document); yalnızca yetkilendirme sunucusu `iss` parametresini destekliyorsa kullanılır |
| `redirect_uris` | Yolunda [`{issuer_hash}`](oauth.md#redirect-uris) olan `redirect_uri` |
| `scope="read write"` | `ServerSettings(scopes=["read", "write"])` |
| `logo_uri` gibi diğer `OAuthClientMetadata` alanları | `registration_params={"logo_uri": ...}` |
| `select_scopes` | [`OAuthSteps.select_scopes`](oauth-customising.md#changing-a-step) |
| `generate_state` | `start_authorization(data=...)` |
| `validate_resource_url` | `ServerSettings(resource=...)` |
| `OAuthClientProvider` alt sınıfı | [`OAuthSteps` alt sınıfı](oauth-customising.md#changing-a-step) |

## Dağıtım öncesi {#before-you-deploy}

* **Yeni yönlendirme URI'nizi kaydedin.** [İstemcinizi elle kaydettiyseniz](oauth.md#a-pre-registered-client) veya bir [Client ID Metadata Document](oauth.md#a-client-id-metadata-document) yayımlıyorsanız yeni URI'yi oraya ekleyin. URI'yi değiştiremiyorsanız [Sabit yönlendirme URI'si](oauth.md#a-fixed-redirect-uri) bölümüne bakın.
* **Vekil sunucu ve TLS ayarlarınızı geçirin.** OAuth istekleri artık ayrı bir HTTP istemcisi kullanır. Bu istemciyi `http_client_factory=lambda: httpx2.AsyncClient(...)` ile yapılandırın.
* **[`OAuthError`](oauth.md#handling-errors) istisnasını yakalayın.** Bu istisna, `OAuthFlowError`'ın ve OAuth isteklerinin fırlattığı `httpx2` istisnalarının yerini alır.
* **[`SessionNotFoundError`](oauth.md#handling-errors) sonrasında yeniden bağlanın.** Dynamic Client Registration kullanıldığında yeniden giriş yapmak (örneğin kapsam eklemek için) artık istemci kimliğinizi değiştirebilir. Bu da 2025 neslinden açık bir oturumu sonlandırabilir.
* **`http://` ile başlayan URL olup olmadığını kontrol edin.** `localhost` gibi geri döngü adresleri dışında, bu URL'ler için `ServerSettings` veya `ClientCredentialsAuth` içinde `allow_insecure_http=True` gerekir. `http://` kullanan bir yetkilendirme sunucusu için `issuer` değerini de ayarlayın.
* **Her MCP sunucusuna giriş yapmayı deneyin.** SDK, [PKCE desteğini bildirmeyen](oauth-customising.md#servers-that-dont-advertise-pkce) yetkilendirme sunucularını reddeder.

## Kullanıcı girişlerini koruma {#keeping-users-signed-in}

MCP sunucusuna güveniyor ve kayıtlı token'larınızı hangi yetkilendirme sunucusunun verdiğini biliyorsanız bunları **`set_tokens`** ile yeni depoya kopyalayabilirsiniz. Aksi halde, örneğin kullanıcılar kendi MCP sunucularını ekliyorsa, yeniden giriş yapmalarını sağlayın.

```python title="migrate.py" hl_lines="4 29"
--8<-- "docs_src/oauth_migration/tutorial009.py"
```

* `copy_tokens` fonksiyonunu her kullanıcı ve MCP sunucusu için bir kez çağırın. `auth`'u elde etmek için `BrowserAuth` nesnenizde `.for_server(url)` ya da `OAuthApp` nesnenizde `.auth(url, user_id=...)` metodunu çağırın.
* `ISSUER`, token'ları veren yetkilendirme sunucusudur. Bu değeri `discovery`'den okumak yerine kendiniz ayarlayın; böylece MCP sunucusu artık farklı bir yetkilendirme sunucusu kullanıyorsa `set_tokens`, `OAuthError` fırlatır. Örnek, başka bir yetkilendirme sunucusuyla kaydedilmiş token'ları ve istemcileri atlar.
* Örnek, dinamik olarak kaydedilmiş bir istemci içindir. İstemciniz `ServerSettings` içindeyse `client` argümanını geçirmeyin.
* `overwrite=False`, yeni depoda zaten var olan token'ları korur.

Yenileme token'ı tek kullanımlık olabilir. Bu yüzden token'larını kopyalamadan önce eski sağlayıcıyı kullanmayı bırakın, kopyaladıktan sonra da eski kopyayı silin.

## Özet {#recap}

* Tek kullanıcı için `BrowserAuth`, çok sayıda kullanıcı için `OAuthApp`, bir iş veya hizmet için `ClientCredentialsAuth` kullanın.
* Web uygulaması, callback'i beklemek yerine `AuthorizationRequiredError` istisnasını yakalar.
* Yönlendirme URI'niz değişir; bu yüzden kaydettiğiniz her yerde güncelleyin.
* Token'larını `set_tokens` ile kopyalamazsanız kullanıcılar bir kez daha giriş yapar.
