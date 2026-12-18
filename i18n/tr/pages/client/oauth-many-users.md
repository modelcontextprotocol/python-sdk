---
translation:
  sections: [0eaf37e097c20322, a6f7c72e30945644, ff99fab46ad6ec90, 6fd69059c55b635a, d48f63011585c294, a49f73607ba7d060]
  tool: 1
---
# Çok sayıda kullanıcı için OAuth {#oauth-for-many-users}

Bir web uygulaması MCP sunucularına birçok kişi adına bağlanır ve bu kişilerin her birinin kendi token'ları vardır.

**`OAuthApp`** bu token'ları alır, saklar ve yeniler. Bir tane oluşturur, tüm kullanıcılar ve tüm MCP sunucuları için onu kullanırsınız.

Tek kullanıcılı bir betik veya CLI için bunun yerine **[OAuth](oauth.md)** sayfasına bakın.

## Bir web uygulaması {#a-web-application}

Uygulamanızda iki rota olması gerekir. Bu örnekte `tools`, MCP sunucusunu çağırır; kullanıcının önce yetki vermesi gerekiyorsa bir bağlantı döndürür. `callback` ise kullanıcının tarayıcısının sonrasında geri döndüğü yerdir.

Örnek Starlette kullanır, ancak `OAuthApp` herhangi bir web framework'üne bağımlı değildir. `signed_in` yerine uygulamanızın kendi oturumlarını kullanın.

```python title="app.py" hl_lines="15-19 31 35-37 44"
--8<-- "docs_src/oauth_many_users/tutorial001.py"
```

1. `oauth.auth()`, tek bir kullanıcının erişim token'ını tek bir MCP sunucusuna gönderen bir **`UserAuth`** döndürür. Her kullanıcıya ayrı bir `Client` verin.
2. Kullanıcının kullanılabilir token'ı yoksa veya daha fazla kapsama ihtiyacı varsa istek `AuthorizationRequiredError` fırlatır.
3. `error.start_authorization()`, kullanıcının uygulamanızı onaylayacağı `url` adresini içeren bir nesne döndürür. URL tek kullanımlıktır ve 30 dakika sonra süresi dolar. Bağlantı olarak gösterin veya ön yüzünüzün açmasını sağlayın. **Yanıt olarak bu URL'ye yönlendirme yapmayın.** URL'yi MCP sunucusu seçtiği için rotanız bir [açık yönlendirmeye](https://datatracker.ietf.org/doc/html/rfc9700#section-4.11.1) dönüşür.
4. Yetkilendirme sunucusu tarayıcıyı, [`{issuer_hash}`](oauth.md#redirect-uris) kısmı doldurulmuş `redirect_uri` adresinize gönderir. Orada `finish_authorization()` token'ları alır ve saklar.

`data`, kendi JSON değerlerinizden oluşan isteğe bağlı bir sözlüktür ve size `result.data` olarak geri döner. Örnek, hangi sayfaya dönüleceğini hatırlamak için bunu kullanır.

Kullanıcı giriş yaparken hiçbir isteğin veya görevin çalışmaya devam etmesi gerekmez. Bekleyen yetkilendirme **depoda** durur, bu yüzden depoyu paylaşan herhangi bir süreç callback'i işleyebilir. Her sürece aynı [şifreleme anahtarını](oauth.md#the-encryption-key) verin.

!!! warning
    `user_id` ve `session_id` değerlerini kendi oturumunuzdan alın, asla URL'den almayın. SDK bunları,
    yetkilendirmeyi bitiren tarayıcının onu başlatan tarayıcı olduğunu doğrulamak için kullanır.

`OAuthApp`, `BrowserAuth` ile aynı `client_metadata_url` ve `server_settings` parametrelerini alır. [İstemci kimliği alma](oauth.md#getting-a-client-id) bölümüne, diğer istisnalar için de [Hataları ele alma](oauth.md#handling-errors) bölümüne bakın.

## Bağlanma ve bağlantıyı kesme {#connecting-and-disconnecting}

Ayarlar sayfasında genellikle her MCP sunucusu için bir düğme olur. `oauth.auth()` çağrısından dönen `UserAuth` nesnesinde durumu göstermek, bağlanmak ve bağlantıyı kesmek için metotlar var:

```python title="settings.py" hl_lines="7 12 17"
--8<-- "docs_src/oauth_many_users/tutorial002.py"
```

* `status()` yalnızca depoyu okur, bu yüzden bir yenileme başarısız olana kadar token'ın iptal edildiğini anlayamaz. `"expired"`, token'ların yenilenemediği ve kullanıcının yeniden yetki vermesi gerektiği anlamına gelir.
* `start_authorization()`, bir isteğin başarısız olmasını beklemeden akışı başlatır. Yönlendirme yapmak yerine, verdiği URL'yi sayfaya döndürün. Tarayıcı aynı callback rotasına geri döner.
* `delete_tokens()` token'ları siler ve yetkilendirme sunucusundan bunları iptal etmesini ister.

Bir istek daha fazla kapsam gerektirdiğinde MCP sunucusu bunları bir **challenge** içinde listeler; SDK bu challenge'ı saklamaz. Bu kapsamları daha sonra bir "Yeniden bağlan" düğmesiyle istemek için `AuthorizationRequiredError` istisnasının `challenge` değerini (bir Pydantic modeli) kendi sunucunuza kaydedin ve `auth.start_authorization(challenge, session_id=...)` metodunu çağırın.

Kullanıcının aynı MCP sunucusunda birden fazla hesabı varsa her birine bir etiket verin: `oauth.auth(url, user_id=user_id, account="work")`. Her hesabın kendi token'ları olur.

## Depo yazma {#writing-a-store}

`FileOAuthStore`, tek makinedeki süreçler için uygundur. Birden fazla makine varsa token'ları veritabanınızda tutun.

**`OAuthStore`**, dizeleri saklayan bir anahtar-değer deposudur. Şu iki asenkron metodu içeren bir sınıf yazın ve bir örneğini `store=` olarak geçirin:

* `get(key)` en güncel değeri, değer yoksa veya süresi dolmuşsa `None` döndürür. Değeri önbellekten veya replikadan okumayın.
* `compare_and_set(key, expected, value, ttl)`, `value` değerini yalnızca `get` çağrısı `expected` döndürecekse yazar ve yazıp yazmadığını döndürür. `value` değeri `None` ise anahtar silinir. `ttl`, sürenin dolmasına kalan saniye sayısıdır; süre hiç dolmayacaksa `None` olur.

Bu örnek, değerleri bir SQL tablosunda `str(key)` anahtarı altında tutar. `fetch_value` fonksiyonunu siz sağlarsınız. Bu fonksiyon veritabanı kütüphanenizle tek bir ifade çalıştırır, commit eder ve sonuçtaki tek değeri ya da `None` döndürür:

```python title="store.py" hl_lines="27 30"
--8<-- "docs_src/oauth_many_users/tutorial003.py"
```

Karşılaştırma ve yazma **atomik** olmak zorundadır; böylece bir kullanıcının token'larını aynı anda yalnızca bir süreç yeniler. Örnek, yalnızca satır okunduğundan beri değişmediyse yazar.

Değerler token içerir ve SDK bunları deponuza şifrelenmemiş olarak geçirir; bu yüzden örnek, değerleri şifreler. Şifreleme anahtarını `Fernet.generate_key()` ile bir kez oluşturun ve her sürece aynı anahtarı verin. Aynı değeri iki kez şifrelemek farklı sonuçlar verir, bu yüzden `expected` değerini şifresi çözülmüş değerle karşılaştırın.

Süresi dolan satırları zaman zaman silin.

## Güvenmediğiniz sunucular {#servers-you-dont-trust}

Kullanıcılar kendi MCP sunucularını ekleyebiliyorsa uygulamanızın hangi URL'lere istek göndereceğine o sunucular karar verir. Bu istekleri, özel ağ adreslerini engelleyen bir **çıkış vekil sunucusu** üzerinden gönderin:

```python title="app.py" hl_lines="16 22"
--8<-- "docs_src/oauth_many_users/tutorial004.py"
```

Vekil sunucuyu her iki HTTP istemcisinde de ayarlayın: `OAuthApp` birini OAuth istekleri için, aktarım ise diğerini MCP istekleri için kullanır.

Vekil sunucu, bir sunucunun hangi token'ları isteyebileceğini sınırlamaz. Bunun için [MCP sunucusunun seçtikleri](oauth.md#what-the-mcp-server-chooses) bölümüne bakın.

## Özet {#recap}

* Tek bir `OAuthApp` oluşturun; her kullanıcı ve MCP sunucusu için `oauth.auth(url, user_id=...)` metodunu çağırın.
* `AuthorizationRequiredError` istisnasını yakalayın ve `start_authorization()` çağrısından dönen URL'yi kullanıcıya bağlantı olarak gösterin.
* Yönlendirme URI'nizde `finish_authorization()`'ı, kendi giriş sisteminizden gelen kullanıcı ve oturumla çağırın.
* `status()` kullanıcının bağlı olup olmadığını söyler, `delete_tokens()` ise bağlantısını keser.
* Depo için iki metot gerekir: `get` ve atomik bir `compare_and_set`.
* Kullanıcılar kendi sunucularını ekliyorsa çıkış vekil sunucusu kullanın.

Sunucuya veya müşteriye göre değişen ayarlar için **[OAuth'u özelleştirme](oauth-customising.md)** sayfasına bakın.
