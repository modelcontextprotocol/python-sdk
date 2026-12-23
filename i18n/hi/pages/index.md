---
translation:
  sections: [e81da19630149750, 8ecdd311dd3a1cb2, 32662ab4ec7acd30, 683a41491a442156, a07f3f5b151ab746, bf6e476b712930c0, 6de30c69c075f6ce]
  tool: 1
---
# MCP Python SDK {#mcp-python-sdk}

**MCP servers और clients बनाने के लिए official Python SDK।**

!!! info "यह documentation v2 के लिए है"
    v1 से आ रहे हैं? **[v2 में नया क्या है](whats-new.md)**, **[Migration Guide](migration.md)** या **[v1 docs](https://py.sdk.modelcontextprotocol.io/v1/)** देखें।

## MCP क्या है? {#what-is-mcp}

[Model Context Protocol](https://modelcontextprotocol.io) से आप ऐसे servers बना सकते हैं जो LLM applications को data और functionality सुरक्षित, standardized तरीके से expose करते हैं। इसे web API जैसा समझें, बस यह LLM के साथ होने वाली बातचीत के लिए बना है। इस SDK से आप:

* **MCP servers बना सकते हैं** जो किसी भी MCP host को tools, resources और prompts expose करें।
* **MCP clients बना सकते हैं** जो किसी भी MCP server से जुड़ें।
* हर standard transport में बात कर सकते हैं: stdio, Streamable HTTP और SSE।

## विशेषताएँ {#features}

* **type hints से schemas।** [tools](servers/tools.md), [resources](servers/resources.md) और [prompts](servers/prompts.md) को Python functions की तरह लिखें। SDK schemas generate करता है और arguments validate करता है।
* **हर MCP host के साथ चलता है।** Claude, Cursor, VS Code और बाकियों से [अपना server जोड़ें](get-started/real-host.md)। आपका server मौजूदा protocol version और [पुराने versions](run/legacy-clients.md), दोनों को support करता है।
* **Local या remote।** stdio या Streamable HTTP पर [अपना server चलाएँ](run/index.md), या [उसे किसी FastAPI या Starlette app में जोड़ें](run/asgi.md)।
* **OAuth वाला client।** [किसी भी MCP server से जुड़ें](client/index.md)। [OAuth client](client/oauth.md) आपके लिए access tokens लेता है, store करता है और refresh करता है।
* **Production के लिए तैयार।** [authorization](run/authorization.md) ज़रूरी बनाएँ, [OpenTelemetry](run/opentelemetry.md) से requests trace करें और [कई workers चलाएँ](run/deploy.md)।
* **Extensions।** [MCP Apps](advanced/apps.md) से interactive UIs जोड़ें, [Skills](advanced/skills.md) serve करें या [अपना extension लिखें](advanced/writing-extensions.md)।
* **test करना आसान।** [pytest से अपना server call करें](get-started/testing.md) — memory में, बिना किसी subprocess या port के।

SDK रोज़ाना औसतन 10 million से ज़्यादा बार download होता है। इसका इस्तेमाल करने वाले projects में [Claude Agent SDK](https://github.com/anthropics/claude-agent-sdk-python), [FastMCP](https://github.com/PrefectHQ/fastmcp), [Google ADK](https://github.com/google/adk-python), [OpenAI Agents SDK](https://github.com/openai/openai-agents-python) और [Strands Agents](https://github.com/strands-agents/harness-sdk) शामिल हैं।

SDK काम का लगे तो उसे [GitHub पर star करें](https://github.com/modelcontextprotocol/python-sdk)।

## ज़रूरतें {#requirements}

Python 3.11+।

## Installation {#installation}

=== "uv"

    ```bash
    uv add "mcp[cli]"
    ```

=== "pip"

    ```bash
    pip install "mcp[cli]"
    ```

`[cli]` extra से आपको `mcp` command मिलता है; development के दौरान इसकी ज़रूरत पड़ेगी।
हर dependency किस काम की है, यह [Installation](get-started/installation.md) में देखें।

## उदाहरण {#example}

### इसे बनाएँ {#create-it}

`server.py` नाम की file बनाएँ:

```python title="server.py"
--8<-- "docs_src/index/tutorial001.py"
```

यह पूरा MCP server है।

यह एक **tool**, `add`, और एक templated **resource**, `greeting://{name}` expose करता है।

### इसे चलाएँ {#run-it}

```console
uv run mcp dev server.py
```

इससे server शुरू होता है और [MCP Inspector](https://github.com/modelcontextprotocol/inspector) खुलता है, जो server को परखने के लिए बना interactive UI है। यह जो URL print करता है, उसे खोलें।

!!! note
    Inspector Node.js app है, इसलिए `mcp dev` को आपके `PATH` पर `npx` चाहिए।

### इसे आज़माएँ {#try-it}

Inspector में **Tools** पर जाएँ और `a=1`, `b=2` के साथ `add` को call करें।

आपको `3` वापस मिलता है। ✨

Inspector ने वह form (`a` के लिए एक ज़रूरी integer field, `b` के लिए एक और) आपके type hints से बनाया। Claude और बाकी हर MCP host भी यही करेगा।

अब **Resources** पर जाएँ और `greeting://World` पढ़ें:

```text
Hello, World!
```

### सारांश {#recap}

एक बार फिर देखें कि आपने क्या **नहीं** लिखा:

* कोई JSON Schema नहीं। `a: int, b: int` ही schema है।
* न request parsing, न serialization, न validation code।
* protocol handling बिल्कुल नहीं।

आपने type hints और docstring वाले दो Python functions लिखे। बाकी सब SDK करता है।

## आगे कहाँ जाएँ {#where-to-go-next}

* **[शुरू करें](get-started/index.md)** आपको install से लेकर चलते हुए, test किए हुए server तक ले जाता है।
* ऐसा application बना रहे हैं जो MCP servers **इस्तेमाल** करता है? **[Clients](client/index.md)** से शुरू करें।
* पहले से FastAPI या Starlette app है? **[मौजूदा app में जोड़ें](run/asgi.md)** उसके अंदर MCP server mount करता है।
* कोई ख़ास error message ढूँढ रहे हैं? **[Troubleshooting](troubleshooting.md)** हूबहू text के हिसाब से व्यवस्थित है।
* सोच रहे हैं कि v2 में क्या बदला? **[v2 में नया क्या है](whats-new.md)** पाँच मिनट में सब दिखा देता है।
* v1 से migrate कर रहे हैं? **[Migration Guide](migration.md)** से शुरू करें।
* सोच रहे हैं कि इस SDK का FastMCP से क्या रिश्ता है? **[MCPServer and FastMCP](fastmcp.md)** देखें।
* कोई ख़ास signature ढूँढ रहे हैं? **[API Reference](api/mcp/index.md)** सीधे source से generate होता है।
* LLM के साथ पढ़ रहे हैं? यह documentation [llms.txt](https://llmstxt.org/) format में भी publish होता है:
  [llms.txt](https://py.sdk.modelcontextprotocol.io/llms.txt) pages की सूची है, और
  [llms-full.txt](https://py.sdk.modelcontextprotocol.io/llms-full.txt) में हर page एक ही file में है।
