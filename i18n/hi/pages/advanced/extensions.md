---
translation:
  sections: [d3263b27556c70c3, 015d349b2dda83ce, 6e562895b0edf3a0, 23baab78107ff2e3, 79f5223a8739e511, 51848ceb46f5050b, 9a1b13e1f60d8a8a]
  tool: 1
---
# extensions इस्तेमाल करना {#using-extensions}

**extension** MCP में कोई optional feature जोड़ता है। यह feature तब काम करता है जब server और client दोनों इसे support करते हों।

SDK में दो extensions शामिल हैं, और दूसरे extensions आप Python packages के रूप में install कर सकते हैं:

* **[Skills](skills.md)** की मदद से server, agent को किसी काम के लिए निर्देश दे सकता है, जैसे refund संभालने के लिए।
* **[MCP Apps](apps.md)** की मदद से tool, user को interactive HTML interface दिखा सकता है।

extensions default रूप से बंद रहते हैं। किसी extension को चालू करने के लिए server या client बनाते समय उसे `extensions=[...]` में pass करें।

इस page के उदाहरण Skills इस्तेमाल करते हैं, जिसके लिए `skills` extra ज़रूरी है:

```bash
uv add "mcp[cli,skills]"
```

## server पर {#using-an-extension}

extension बनाएँ और उसे `MCPServer` को pass करें:

```python title="server.py" hl_lines="3 6"
--8<-- "docs_src/skills/tutorial001.py"
```

हर extension के अपने arguments होते हैं। `Skills` वह directory लेता है जिसमें आपके skills रखे हैं। वहाँ एक skill बनाएँ:

```markdown title="skills/refunds/SKILL.md"
---
name: refunds
description: Handle a refund. Use when a customer wants to return a book.
---

Call `get_order`. If the book arrived in the last 30 days, call `request_refund`.
```

extension चालू करने से दो चीज़ें बदलती हैं:

* server नई requests संभालता है। उदाहरण के लिए, Skills ऐसी request जोड़ता है जो server के skills की सूची देती है।
* server उस extension को अपनी **capabilities** में शामिल करता है, जिनसे clients को पता चलता है कि server क्या-क्या support करता है।

जो client Skills को support नहीं करता, वह भी जुड़ सकता है और tools को call कर सकता है।

## client पर {#using-a-client-extension}

client जो class इस्तेमाल करता है, वह server वाली class से अलग होती है। Skills के लिए यह `SkillsClientExtension` है:

```python title="client.py" hl_lines="4 8-10"
--8<-- "docs_src/extensions/skills_client.py"
```

* `extensions=[SkillsClientExtension()]` extension को चालू करता है। client, server को बताता है कि वह Skills को support करता है।
* `client.extension(SkillsClientExtension)` आपका चालू किया हुआ extension ढूँढता है और उसकी requests भेजने वाला object लौटाता है: यहाँ
  वह `SkillsClient` है। यह सिर्फ़ `async with` block के अंदर काम करता है।
* `skills.list_skills()` server से उसके skills माँगता है।

server शुरू करें:

```console
uv run mcp run server.py --transport streamable-http
```

फिर दूसरे terminal में `uv run client.py` चलाएँ:

```text
refunds: Handle a refund. Use when a customer wants to return a book.
```

### server में extension का support जाँचना {#checking-that-a-server-supports-an-extension}

हर extension का एक **identifier** होता है, जैसे `io.modelcontextprotocol/skills`। अगर आप ऐसे servers से जुड़ते हैं जो आपके
नियंत्रण में नहीं हैं, तो extension इस्तेमाल करने से पहले server की capabilities में उसका identifier देख लें:

```python
def supports_skills(client: Client) -> bool:
    extensions = client.server_capabilities.extensions or {}
    return "io.modelcontextprotocol/skills" in extensions
```

### बिना client class वाले extensions {#extensions-without-a-client-class}

MCP Apps की कोई client class नहीं है, क्योंकि HTML दिखाने का काम आपका अपना code करता है। server को यह बताने के लिए कि आपका client
MCP Apps को support करता है, `advertise()` इस्तेमाल करें। यह identifier और extension के specification के मुताबिक ज़रूरी settings लेता है, और
`Client` को pass करने के लिए extension लौटाता है:

```python
from mcp import Client
from mcp.client import advertise

apps = advertise("io.modelcontextprotocol/ui", {"mimeTypes": ["text/html;profile=mcp-app"]})
client = Client("http://localhost:8000/mcp", extensions=[apps])
```

## low-level Server पर {#on-the-low-level-server}

**[low-level Server](low-level-server.md)** में `extensions` argument नहीं होता। server शुरू होने से पहले अपने सभी extensions के साथ
`apply_extensions` को एक बार call करें:

```python title="server.py" hl_lines="7"
--8<-- "docs_src/skills/tutorial003.py"
```

tools जोड़ने वाला extension, जैसे MCP Apps, सिर्फ़ `MCPServer` पर काम करता है।

## extension चालू करने से पहले {#what-an-extension-cannot-do}

extension आपके process में चलता है। वह requests और results को पढ़ और बदल सकता है, तब भी जब आपका अपना
**[middleware](middleware.md)** उन्हें जाँच चुका हो। इसलिए सिर्फ़ वही extensions चालू करें जिन पर आपको भरोसा हो।

`client.extension()` और `apply_extensions` [provisional](extension-points.md#provisional-apis) हैं, यानी ये
किसी 2.x minor release में बदल सकते हैं।

## अपना extension लिखना {#writing-your-own}

<span id="the-identifier"></span><span id="contributing-tools"></span><span id="serving-your-own-methods"></span>
<span id="the-client-side"></span><span id="intercepting-toolscall"></span><span id="extension-verbs"></span>
<span id="writing-a-client-extension"></span>
MCP में अपना feature जोड़ने के लिए **[extension लिखना](writing-extensions.md)** देखें।

## सारांश {#recap}

* `MCPServer` या `Client` को `extensions=[...]` में extensions pass करें। low-level `Server` के लिए `apply_extensions` को call करें।
* `client.extension(...)` वह object लौटाता है जो extension की requests भेजता है।
* `client.server_capabilities.extensions` बताता है कि server किन extensions को support करता है।
