---
translation:
  sections: [e81da19630149750, 8ecdd311dd3a1cb2, 32662ab4ec7acd30, 683a41491a442156, a07f3f5b151ab746, bf6e476b712930c0, 6de30c69c075f6ce]
  tool: 1
---
# MCP Python SDK {#mcp-python-sdk}

**MCP sunucuları ve istemcileri oluşturmak için resmi Python SDK'sı.**

!!! info "Bu belgeler v2 içindir"
    v1'den mi geliyorsunuz? **[v2'deki yenilikler](whats-new.md)**, **[Geçiş kılavuzu](migration.md)** ya da **[v1 belgeleri](https://py.sdk.modelcontextprotocol.io/v1/)** sayfalarına bakın.

## MCP nedir? {#what-is-mcp}

[Model Context Protocol](https://modelcontextprotocol.io), LLM uygulamalarına veri ve işlevsellik sunan sunucular oluşturmanızı sağlar; hem de güvenli ve standart bir biçimde. Bunu bir web API'si gibi düşünün, ancak LLM etkileşimleri için tasarlanmış. Bu SDK ile:

* Herhangi bir MCP host'una araçlar, kaynaklar ve prompt'lar sunan **MCP sunucuları oluşturabilirsiniz**.
* Herhangi bir MCP sunucusuna bağlanan **MCP istemcileri oluşturabilirsiniz**.
* Tüm standart aktarımları konuşabilirsiniz: stdio, Streamable HTTP ve SSE.

## Özellikler {#features}

* **Tür ipuçlarından şemalar.** [Araçları](servers/tools.md), [kaynakları](servers/resources.md) ve [prompt'ları](servers/prompts.md) Python fonksiyonu olarak yazın. Şemaları SDK üretir, argümanları da o doğrular.
* **Her MCP host'uyla çalışır.** [Sunucunuzu](get-started/real-host.md) Claude, Cursor, VS Code ve diğerlerine bağlayın. Sunucunuz güncel protokol sürümünü ve [daha eski sürümleri](run/legacy-clients.md) destekler.
* **Yerel ya da uzak.** [Sunucunuzu](run/index.md) stdio veya Streamable HTTP üzerinden çalıştırın ya da [bir FastAPI veya Starlette uygulamasına ekleyin](run/asgi.md).
* **OAuth'lu bir istemci.** [Herhangi bir MCP sunucusuna bağlanın](client/index.md). [OAuth istemcisi](client/oauth.md) erişim token'larını sizin için alır, saklar ve yeniler.
* **Üretime hazır.** [Yetkilendirme](run/authorization.md) zorunlu kılın, istekleri [OpenTelemetry](run/opentelemetry.md) ile izleyin ve [birden fazla worker çalıştırın](run/deploy.md).
* **Uzantılar.** [MCP Apps](advanced/apps.md) ile etkileşimli arayüzler ekleyin, [Skills](advanced/skills.md) sunun ya da [kendi uzantınızı yazın](advanced/writing-extensions.md).
* **Test etmesi kolay.** [Sunucunuzu pytest'ten çağırın](get-started/testing.md): bellek içinde, alt süreç ya da port olmadan.

SDK günde ortalama 10 milyonun üzerinde indirme alır. SDK'yı kullanan projeler arasında [Claude Agent SDK](https://github.com/anthropics/claude-agent-sdk-python), [FastMCP](https://github.com/PrefectHQ/fastmcp), [Google ADK](https://github.com/google/adk-python), [OpenAI Agents SDK](https://github.com/openai/openai-agents-python) ve [Strands Agents](https://github.com/strands-agents/harness-sdk) var.

SDK'yı faydalı buluyorsanız lütfen [GitHub'da yıldız verin](https://github.com/modelcontextprotocol/python-sdk).

## Gereksinimler {#requirements}

Python 3.11+.

## Kurulum {#installation}

=== "uv"

    ```bash
    uv add "mcp[cli]"
    ```

=== "pip"

    ```bash
    pip install "mcp[cli]"
    ```

`[cli]` eki size `mcp` komutunu kazandırır; geliştirme sırasında buna ihtiyacınız olacak.
Her bağımlılığın ne işe yaradığını görmek için [Kurulum](get-started/installation.md) sayfasına bakın.

## Örnek {#example}

### Oluşturun {#create-it}

`server.py` adında bir dosya oluşturun:

```python title="server.py"
--8<-- "docs_src/index/tutorial001.py"
```

Bu, eksiksiz bir MCP sunucusu.

Bir **araç** (`add`) ve bir şablonlu **kaynak** (`greeting://{name}`) sunar.

### Çalıştırın {#run-it}

```console
uv run mcp dev server.py
```

Bu komut sunucuyu başlatır ve onu kurcalamanız için etkileşimli bir arayüz olan [MCP Inspector](https://github.com/modelcontextprotocol/inspector)'ı açar. Yazdırdığı URL'yi açın.

!!! note
    Inspector bir Node.js uygulaması olduğundan `mcp dev`, `PATH`'inizde `npx` bulunmasını gerektirir.

### Deneyin {#try-it}

Inspector'da **Tools** sekmesine gidin ve `add` aracını `a=1`, `b=2` ile çağırın.

Geriye `3` döner. ✨

Inspector bu formu (`a` için zorunlu bir tamsayı alanı, `b` için bir diğeri) tür ipuçlarınızdan oluşturdu. Claude da, diğer tüm MCP host'ları da aynısını yapar.

Şimdi **Resources** sekmesine gidin ve `greeting://World` kaynağını okuyun:

```text
Hello, World!
```

### Özet {#recap}

Neleri **yazmadığınıza** bir daha bakın:

* JSON Schema yok. `a: int, b: int` şemanın *ta kendisi*.
* İstek ayrıştırma yok, serileştirme yok, doğrulama kodu yok.
* Protokol işleme hiç yok.

Tür ipuçları ve bir docstring içeren iki Python fonksiyonu yazdınız. Gerisini SDK halleder.

## Sırada ne var {#where-to-go-next}

* **[Başlarken](get-started/index.md)** sizi kurulumdan çalışan, test edilmiş bir sunucuya götürür.
* MCP sunucularını *kullanan* bir uygulama mı geliştiriyorsunuz? **[İstemciler](client/index.md)** ile başlayın.
* Hâlihazırda bir FastAPI veya Starlette uygulamanız mı var? **[Mevcut bir uygulamaya ekleme](run/asgi.md)** sayfası içine bir MCP sunucusu bağlar.
* Belirli bir hata mesajının peşinde misiniz? **[Sorun giderme](troubleshooting.md)** sayfası birebir metne göre düzenlenmiştir.
* v2'de nelerin değiştiğini mi merak ediyorsunuz? **[v2'deki yenilikler](whats-new.md)** beş dakikalık bir tur.
* v1'den mi geçiyorsunuz? **[Geçiş kılavuzu](migration.md)** ile başlayın.
* Bu SDK'nın FastMCP ile ilişkisini mi merak ediyorsunuz? **[MCPServer ve FastMCP](fastmcp.md)** sayfasına bakın.
* Belirli bir imzanın peşinde misiniz? **[API referansı](api/mcp/index.md)** kaynak koddan üretilir.
* Bir LLM ile mi okuyorsunuz? Bu belgeler [llms.txt](https://llmstxt.org/) biçiminde de yayımlanır:
  [llms.txt](https://py.sdk.modelcontextprotocol.io/llms.txt) sayfaların bir dizinidir,
  [llms-full.txt](https://py.sdk.modelcontextprotocol.io/llms-full.txt) ise tüm sayfaları tek bir dosyada içerir.
