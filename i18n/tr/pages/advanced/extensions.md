---
translation:
  sections: [d3263b27556c70c3, 015d349b2dda83ce, 6e562895b0edf3a0, 23baab78107ff2e3, 79f5223a8739e511, 51848ceb46f5050b, 9a1b13e1f60d8a8a]
  tool: 1
---
# Uzantıları kullanma {#using-extensions}

**Uzantı**, MCP'ye isteğe bağlı bir özellik ekler. Bu özellik, hem sunucu hem de istemci desteklediğinde çalışır.

SDK iki uzantıyla birlikte gelir; diğerlerini Python paketi olarak kurabilirsiniz:

* **[Skills](skills.md)**, sunucunun bir ajana, örneğin para iadesi yapma gibi bir görev için talimat vermesini sağlar.
* **[MCP Apps](apps.md)**, bir aracın kullanıcıya etkileşimli bir HTML arayüzü göstermesini sağlar.

Uzantılar varsayılan olarak kapalıdır. Bir uzantıyı etkinleştirmek için sunucuyu veya istemciyi oluştururken `extensions=[...]` içinde geçirin.

Bu sayfadaki örnekler, `skills` ekstrasını gerektiren Skills'i kullanır:

```bash
uv add "mcp[cli,skills]"
```

## Sunucuda {#using-an-extension}

Uzantıyı oluşturun ve `MCPServer`'a geçirin:

```python title="server.py" hl_lines="3 6"
--8<-- "docs_src/skills/tutorial001.py"
```

Her uzantı kendine özgü argümanlar alır. `Skills`, becerilerinizi içeren dizini alır. Bu dizinde bir beceri oluşturun:

```markdown title="skills/refunds/SKILL.md"
---
name: refunds
description: Handle a refund. Use when a customer wants to return a book.
---

Call `get_order`. If the book arrived in the last 30 days, call `request_refund`.
```

Uzantıyı etkinleştirmek iki şeyi değiştirir:

* Sunucu yeni istekleri işler. Örneğin Skills, sunucunun becerilerini listeleyen bir istek ekler.
* Sunucu, uzantıyı **yetenekleri** arasında listeler. Yetenekler, sunucunun neleri desteklediğini istemcilere bildirir.

Skills'i desteklemeyen bir istemci yine de bağlanıp araçları çağırabilir.

## İstemcide {#using-a-client-extension}

İstemci, sunucudakinden farklı bir sınıf kullanır. Skills için bu sınıf `SkillsClientExtension`'dır:

```python title="client.py" hl_lines="4 8-10"
--8<-- "docs_src/extensions/skills_client.py"
```

* `extensions=[SkillsClientExtension()]` uzantıyı etkinleştirir. İstemci, Skills'i desteklediğini sunucuya bildirir.
* `client.extension(SkillsClientExtension)`, etkinleştirdiğiniz uzantıyı bulur ve uzantının isteklerini gönderen nesneyi döndürür: bu örnekte
  bir `SkillsClient`. Yalnızca `async with` bloğunun içinde çalışır.
* `skills.list_skills()` sunucudan becerilerini ister.

Sunucuyu başlatın:

```console
uv run mcp run server.py --transport streamable-http
```

Ardından ikinci bir terminalde `uv run client.py` komutunu çalıştırın:

```text
refunds: Handle a refund. Use when a customer wants to return a book.
```

### Sunucunun bir uzantıyı destekleyip desteklemediğini denetleme {#checking-that-a-server-supports-an-extension}

Her uzantının `io.modelcontextprotocol/skills` gibi bir **tanımlayıcısı** vardır. Sizin yönetmediğiniz sunuculara
bağlanıyorsanız uzantıyı kullanmadan önce sunucunun yeteneklerinde bu tanımlayıcıyı arayın:

```python
def supports_skills(client: Client) -> bool:
    extensions = client.server_capabilities.extensions or {}
    return "io.modelcontextprotocol/skills" in extensions
```

### İstemci sınıfı olmayan uzantılar {#extensions-without-a-client-class}

HTML'yi kendi kodunuz görüntülediği için MCP Apps'in istemci sınıfı yoktur. İstemcinizin MCP Apps'i desteklediğini
sunucuya bildirmek için `advertise()`'ı kullanın. Bu fonksiyon, tanımlayıcıyı ve varsa uzantı spesifikasyonunun gerektirdiği ayarları alır,
`Client`'a geçireceğiniz bir uzantı döndürür:

```python
from mcp import Client
from mcp.client import advertise

apps = advertise("io.modelcontextprotocol/ui", {"mimeTypes": ["text/html;profile=mcp-app"]})
client = Client("http://localhost:8000/mcp", extensions=[apps])
```

## Düşük seviyeli Server'da {#on-the-low-level-server}

**[Düşük seviyeli Server](low-level-server.md)** sınıfında `extensions` argümanı yoktur. Sunucu başlamadan önce
`apply_extensions`'ı tüm uzantılarınızla birlikte bir kez çağırın:

```python title="server.py" hl_lines="7"
--8<-- "docs_src/skills/tutorial003.py"
```

MCP Apps gibi araç ekleyen uzantılar yalnızca `MCPServer`'da çalışır.

## Bir uzantıyı etkinleştirmeden önce {#what-an-extension-cannot-do}

Uzantı, uygulamanızla aynı süreçte çalışır. İstekleri ve sonuçları, kendi yazdığınız
**[middleware](middleware.md)** bunları denetledikten sonra bile okuyup değiştirebilir. Bu yüzden yalnızca güvendiğiniz uzantıları etkinleştirin.

`client.extension()` ve `apply_extensions` [henüz kesinleşmedi](extension-points.md#provisional-apis), yani
2.x ara sürümlerinden birinde değişebilir.

## Kendi uzantınızı yazma {#writing-your-own}

<span id="the-identifier"></span><span id="contributing-tools"></span><span id="serving-your-own-methods"></span>
<span id="the-client-side"></span><span id="intercepting-toolscall"></span><span id="extension-verbs"></span>
<span id="writing-a-client-extension"></span>
MCP'ye kendi özelliğinizi eklemek için **[Uzantı yazma](writing-extensions.md)** sayfasına bakın.

## Özet {#recap}

* Uzantıları `extensions=[...]` içinde `MCPServer`'a veya `Client`'a geçirin. Düşük seviyeli `Server` için `apply_extensions`'ı çağırın.
* `client.extension(...)`, bir uzantının isteklerini gönderen nesneyi döndürür.
* `client.server_capabilities.extensions`, sunucunun hangi uzantıları desteklediğini gösterir.
