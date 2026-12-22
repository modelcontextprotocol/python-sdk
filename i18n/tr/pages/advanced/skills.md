---
translation:
  sections: [2722d5d7fb74790d, d54f1177c87ab916, 91e9c95830abf522, 42d9894749a7519f, 441ff7210ee07748, 000a1780e3e47260, 9fa6b74cc452c232, be92559917b06ef6]
  tool: 1
---
# Beceriler {#skills}

**Beceri** (skill), ajana tek bir işi nasıl yapacağını öğreten talimatlardan oluşan bir dizindir. Ajan, becerinin adını ve açıklamasını en başta görür, gerisini ise yalnızca ihtiyaç duyduğunda okur.

[Skills uzantısı](https://modelcontextprotocol.io/extensions/skills/overview), sunucunuzun becerileri, anlattıkları araçlarla birlikte sunmasını sağlar.

!!! warning
    Skills API'si **henüz kesinleşmedi** ve 2.x ara sürümlerinden birinde değişebilir. Uzantı
    [Beta](https://modelcontextprotocol.io/extensions/overview#extension-lifecycle) aşamasında olduğundan
    spesifikasyonunda hâlâ uyumluluğu bozan değişiklikler yapılabilir.

Bir YAML ayrıştırıcısı ekleyen `skills` ekstrasını kurun:

```bash
uv add "mcp[cli,skills]"
```

**[Sunucunuzu bir host başlatıyorsa](../get-started/real-host.md)** sunucu, proje ortamınızın dışında çalışır. Bu yüzden `uv run` veya `mcp install` komutuna `--with pyyaml` seçeneğini ekleyin.

## Beceri sunma {#serving-a-skill}

Kitapçı sunucunuzda sipariş sorgulamak ve para iadesi istemek için araçlar var. Ajanın iade politikanızı ve izlenecek adımları da bilmesi gerekir, ancak bunlar bir araç açıklaması için fazla uzun. Bunları kendi dizini olan bir beceriye koyun:

```text
server.py
skills/
└── refunds/
    ├── SKILL.md
    └── references/
        └── policy.md
```

`SKILL.md` dosyası [Agent Skills](https://agentskills.io/) biçimine uyar. Dosyanın YAML **frontmatter** bölümünde, dizin adıyla eşleşmesi gereken bir `name` alanı ile bir `description` alanı var:

```markdown title="skills/refunds/SKILL.md"
--8<-- "docs_src/skills/skills/refunds/SKILL.md"
```

İade politikanızı `references/policy.md` dosyasına yazın, ardından `skills/` dizinini `Skills`'e geçirin:

```python title="server.py" hl_lines="6"
--8<-- "docs_src/skills/tutorial001.py"
```

* Hangi derinlikte olursa olsun, `SKILL.md` içeren her dizin bir beceridir. Birden fazla yoldan beceri yüklemek için `Skills(first, second)` yazın.
* Becerideki her dosya bir kaynağa dönüşür, örneğin `skill://refunds/references/policy.md`. `.env` gibi gizli dosyalar dışarıda bırakılır; sembolik bağlantılarda ise varsayılan olarak `ValueError` fırlatılır.
* Dosyalar başlangıçta bir kez okunur. Yaptığınız bir düzenlemenin yansıması için sunucuyu yeniden başlatın.

Geçersiz bir beceri sunucunun başlamasını engeller; hata da neyi düzeltmeniz gerektiğini söyler:

```text
ValueError: refunds/SKILL.md: name must be 'refunds', to match its directory
```

## Python'da beceri yazma {#writing-a-skill-in-python}

Kodunuzdan veya verilerinizden beceri üretmek için bir `SkillDefinition` oluşturup `Skills`'e geçirin. `SKILL.md` dosyasını SDK yazar ve gövde olarak `instructions` değerini kullanır.

Bu beceri, ajana stok içe aktarma dosyanızı nasıl yazacağını anlatır. Dosyanın JSON Schema tanımını `Book` sınıfınızdan üretmek, ikisinin birbiriyle uyumlu kalmasını sağlar:

```python title="server.py" hl_lines="17-26 28"
--8<-- "docs_src/skills/tutorial002.py"
```

* `files`, her yardımcı dosyanın yolunu o dosyanın metnine veya baytlarına eşler.
* Diğer frontmatter alanlarını ayarlamak için `SkillDefinition`'a `frontmatter={"license": "MIT"}` geçirin.
* Bir dizini ve bir tanım listesini birlikte sunmak için `Skills(directory, *definitions)` yazın.
* `SKILL.md` dosyasının metni zaten elinizdeyse bunun yerine bir sözlük geçirin: `Skills({"refunds/SKILL.md": text})`.

## Becerileri ajanınızda kullanma {#using-skills-in-your-agent}

Ajanı siz geliştiriyorsanız modele hangi becerilerin olduğunu söylemeniz ve bunları okuyan bir araç vermeniz gerekir.

### Becerileri sistem prompt'unda listeleme {#listing-skills-in-the-system-prompt}

`SkillsClientExtension` uzantısını kaydedin ve her becerinin açıklamasını sistem prompt'una ekleyin:

```python title="client.py" hl_lines="10 15-16"
--8<-- "docs_src/skills/tutorial001_client.py"
```

**[Beceri sunma](#serving-a-skill)** bölümündeki sunucuyu `uv run mcp run server.py --transport streamable-http` komutuyla başlatın, ardından `client.py` dosyasını çalıştırın:

```text
The Bookshop MCP server has these skills. To use one, call read_skill with its URI.
- refunds (skill://refunds/SKILL.md): Handle a refund. Use when a customer wants to return a book.
```

`client.extension(SkillsClientExtension)`, becerileri ve dosyalarını bulmak için üç metot sunar:

* `list_skills()` tüm sayfaları getirir, geçersiz becerileri dışarıda bırakır. Her `Skill` bir **kayıttır**: becerinin frontmatter'ını, ayrıca her dosyanın boyutunu ve SHA-256 özet değerini içerir. Hiçbir dosya indirilmez.
* `get_skill(uri)`, sunucu listelemiyor olsa bile tek bir kaydı `SKILL.md` dosyasının URI'siyle getirir.
* `read_directory(uri)`, bunu destekleyen sunucularda `skill://refunds/references` gibi bir dizini listeler.

Yanıtın biçimi bozuksa veya sunucu Skills uzantısını desteklemiyorsa üçü de `ValueError` fırlatır. Skills desteğini denetlemek için `SkillsClientExtension.identifier in (client.server_capabilities.extensions or {})` ifadesini kullanın.

### Modelin beceriyi okumasını sağlama {#letting-the-model-read-a-skill}

`read_skill` aracını uzantının `read_file` metoduyla yazın:

```python title="skill_reader.py" hl_lines="19"
--8<-- "docs_src/skills/tutorial002_client.py"
```

`client.py` dosyasındaki `async with` bloğunun içinde `SkillReader(client)` nesnesini oluşturun ve bu nesnenin `read_skill` metodunu modele araç olarak verin. Bir müşteri para iadesi istediğinde model, `read_skill` aracını önce talimatlar için, sonra bir kez de `references/policy.md` için çağırır.

`read_file` her dosyayı döndürmeden önce **doğrular**. Dosyanın kayıtta listelenip listelenmediğini denetler, boyutunu ve özet değerini kayıttakilerle karşılaştırır. `SKILL.md` için frontmatter'ı da karşılaştırır. Denetimlerden biri başarısız olursa `SkillVerificationError` alırsınız.

Beceri sunucuda değişebilir. Bu yüzden model `SKILL.md` dosyasını her okuduğunda `read_skill` güncel kaydı getirir ve diğer dosyaları bu kayda göre denetler. Becerileri kullanıcılarınız onaylıyorsa `skill.resources` değiştiğinde yeniden onay isteyin.

* `file.content`, görsel gibi dosyalar için ham baytları içerir.
* `resources` değeri `"dynamic"` olan bir becerinin özet değerleri yoktur. Bu yüzden `allow_dynamic=True` geçirmezseniz `read_file`, `SkillVerificationError` fırlatır.
* Önbellekteki bir kopya gibi zaten elinizde olan baytları denetlemek için `mcp.extensions.skills.client` modülündeki `verify_file(skill, path, content)` fonksiyonunu çağırın.
* Boyutu yaklaşık 1 MB'ı aşan dosyalar için **[aktarımdaki](../client/transports.md)** `max_sse_event_size` değerini artırmanız gerekebilir.

!!! warning "Beceriler güvenilmeyen girdidir"
    Özet değerinin eşleşmesi, dosyanın sunucunun tanımladığı dosya olduğunu gösterir; güvenli olduğunu göstermez.
    Becerinin hangi sunucudan geldiğini modele söyleyin; betiklerini çalıştırmadan veya
    `allowed-tools` alanını uygulamadan önce kullanıcıya sorun. Bir host geliştirmeden önce uzantının
    [güvenlik hususlarını](https://modelcontextprotocol.io/extensions/skills/overview#security-considerations)
    okuyun.

## Düşük seviyeli Server üzerinde {#on-the-low-level-server}

Aynı uzantıyı `apply_extensions` ile **[düşük seviyeli Server](low-level-server.md)** üzerinde kaydedin:

```python title="server.py" hl_lines="7"
--8<-- "docs_src/skills/tutorial003.py"
```

Sunucunun kendi kaynak işleyicileri varsa bunlar, beceri dosyası olmayan kaynakları sunmaya devam eder.

## Farklı kullanıcılar için farklı beceriler {#different-skills-for-different-users}

Müşteriler ve personel aynı sunucuyu kullanır, ancak indirim uygulama becerisini yalnızca personel görmelidir.

`Skills(directory)`, `Skills(SkillCatalog(directory))` ifadesinin kısa yazımıdır. **Katalog**, bir grup beceriyi ve bunların dosyalarını bellekte tutar.

Her istek için katalog seçmek üzere `get_catalog` olarak asenkron bir fonksiyon geçirin. Bu sunucuya **[Yetkilendirme](../run/authorization.md)** eklediğinizde, `staff` kapsamıyla çağrı yapanlar ek becerilere erişir:

```python title="server.py" hl_lines="12-14 17"
--8<-- "docs_src/skills/tutorial004.py"
```

Çağıran taraf yalnızca döndürdüğünüz katalogdaki becerileri listeleyebilir ve okuyabilir. Çağıran tarafa hiç beceri vermemek için boş bir `SkillCatalog()` döndürün.

`get_catalog` ile becerileri yeniden başlatmaya gerek kalmadan da güncelleyebilirsiniz: dosyalar değiştiğinde yeni bir katalog oluşturun ve yenisini döndürün.

## Kendi işleyicilerinizi yazma {#writing-your-own-handlers}

Beceriler belleğe sığmıyorsa veya içerikleri her okumada üretiliyorsa `Skills(list_skills=..., get_skill=...)` ile işleyiciler geçirin. Her biri, `(ctx, params)` alan ve `mcp.extensions.skills.types` modülünden bir `ListSkillsResult` veya `GetSkillResult` döndüren asenkron bir fonksiyondur.

* Dosyaları kaynak olarak kendiniz kaydedin. Erişimi kaynak işleyicisinde de denetleyin, çünkü bir beceriyi listenin dışında bırakmak kimsenin onu okumasını engellemez.
* Her kaydı `Skill(uri=..., frontmatter=..., resources=...)` ile oluşturun. `resources` tüm dosyaları listeler; içeriğin sabit bir özet değeri yoksa `"dynamic"` olur.
* `get_skill`, çağıran tarafın kullanabileceği her beceri için, `list_skills` o beceriyi dışarıda bıraksa bile, bir kayıt döndürmek zorundadır.
* İstemcilerin dizinleri listeleyebilmesi için `read_directory=` parametresini de geçirin. Bu işleyici diskten okuyorsa yolu `mcp.shared.path_security.safe_join` ile oluşturun.
* İstemcilerin bir sonucu önbelleğe alabilmesi için o sonucun `ttl_ms` değerini ayarlayın. `cache_scope="public"` ayarını yalnızca sonuç her kullanıcı için aynıysa kullanın.

## Özet {#recap}

* `Skills(directory)`, `MCPServer` veya düşük seviyeli `Server` üzerinde bir dizindeki becerileri sunar.
* `Skills(SkillDefinition(...))`, Python'da yazılmış bir beceriyi sunar.
* `Skills(get_catalog=...)`, her istek için becerileri seçer.
* `Skills(list_skills=..., get_skill=...)` ile her isteği kendiniz yanıtlayabilirsiniz.
* `client.extension(SkillsClientExtension)` sunucunun becerilerini listeler; `read_file` metodu ise bir dosyayı indirir ve doğrular.
