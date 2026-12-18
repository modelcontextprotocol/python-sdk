---
translation:
  sections: [2467763d5c1fe5f1, 6846b4ff55185c2b, 2df3fddd59cb6482, d9b83c73a342726c, f8f071199d8e912d, 106db03ce4844544, c57e35de58b660e3, c2a5c28dc7042b60, 68258173e450a061, c1c5b2037b15ebcd, 67ff79c54c6663c7, 5f181fec18761bd0, 59765abbae95f912, ad754ae768a84e7e]
  tool: 1
---
# extension लिखना {#writing-an-extension}

**extension** कोई ऐसा feature जोड़ता है जो MCP में नहीं है, जैसे नई तरह की request। यह page बताता है कि extension कैसे
लिखें। किसी मौजूदा extension को चालू करने के लिए **[extensions इस्तेमाल करना](extensions.md)** देखें।

extension तभी काम करता है जब **host** (वह program जिससे user बात कर रहा है और जो client चलाता है) भी उसे support करे।
ज़्यादातर features के लिए extension की ज़रूरत नहीं होती:

| क्या करना है | क्या इस्तेमाल करें |
| --- | --- |
| model को कोई काम करने देना | **[tool](../servers/tools.md)** |
| host को पढ़ने के लिए कुछ देना | **[resource](../servers/resources.md)** |
| requests को log करना, सीमित करना या अस्वीकार करना | **[server](middleware.md)** या **[client](../client/middleware.md)** middleware |
| ऐसी request या अतिरिक्त data जोड़ना जिस पर कई servers और hosts सहमत हों | extension |

!!! warning
    इस page की ज़्यादातर API [provisional](extension-points.md#provisional-apis) हैं और 2.x के किसी
    minor release में बदल सकती हैं।

## extension कैसे काम करता है {#how-an-extension-works}

आप `Extension` की subclass लिखते हैं और उसके कुछ methods **override** करते हैं। जब कोई आपका extension
`MCPServer(extensions=[...])` को देता है, तो SDK उन methods को call करके पता करता है कि server में क्या जोड़ना है। आप उन्हें
खुद कभी call नहीं करते।

base class में ये methods कुछ नहीं जोड़ते, इसलिए सिर्फ़ उन्हीं को override करें जिनकी ज़रूरत हो:

| क्या override करें | क्या लौटाएँ | SDK इसे कब call करता है |
| --- | --- | --- |
| [`methods()`](#your-first-extension) | नई requests और उनके handlers | server बनते समय |
| [`settings()`](#sending-settings-to-clients) | dict, जिसे clients पढ़ सकते हैं | server बनते समय |
| [`middleware_layers()`](#changing-existing-requests-and-results) | जोड़ा जाने वाला middleware | server बनते समय |
| [`tools()`, `resources()`](#adding-tools-and-fixed-resources) | जोड़े जाने वाले tools और resources | server बनते समय |
| [`extension_lifespan()`](#sharing-an-http-client-or-a-database-pool) | async context manager | server शुरू होते समय |

client की अपनी base class [`ClientExtension`](#writing-a-client-extension) है, जो इसी तरह काम करती है।

## आपका पहला extension {#your-first-extension}

मान लें कि आपका host resources दिखाता है और आप उसमें Save button जोड़ना चाहते हैं। MCP में resource पढ़ने की request तो है, लेकिन
लिखने की कोई नहीं। tool यहाँ ठीक नहीं बैठता, क्योंकि उसे model भी call कर सकता है।

इसलिए आप नई request `com.example/editing/save` जोड़ते हैं। MCP में request के नाम को उसका **method** कहते हैं, और `Method`
और `methods()` के नाम यहीं से आए हैं।

### extension लिखें {#write-the-extension}

```python title="mcp_editing.py" hl_lines="15 19 24-25 32-35"
--8<-- "docs_src/extensions/mcp_editing.py"
```

इसके चार हिस्से हैं:

1. **`SAVE` request का ब्योरा देता है।** `Method` में request का नाम, उसके params का Pydantic model और
   उसके result का Pydantic model होता है। server और client दोनों इसे इस्तेमाल करते हैं।
2. **`identifier` extension का unique नाम है।** अपना कोई domain उलटे क्रम में लिखें, फिर slash और कोई नाम। हर
   request का नाम identifier से शुरू करें।
3. **`handle_save` handler है**, यानी वह `async` function जिसे request आने पर server call करता है। इसे
   `ServerRequestContext` (tool के `Context` का lower-level रूप) और params मिलते हैं। यह result लौटाता है, या
   जवाब में error भेजने के लिए `MCPError` raise करता है।
4. **`methods()` वह override है जो server को आपका handler देता है।** `SAVE.server_binding(self.handle_save)`
   `MethodBinding` लौटाता है, यानी ऐसी dataclass जिसमें `SAVE` और `self.handle_save` होते हैं। server हर उस `MethodBinding` को register करता है जिसे
   `methods()` लौटाता है। इसके बाद जब भी `SAVE` request आती है, server `handle_save` को call करता है।

### इसे server में जोड़ें {#add-it-to-a-server}

```python title="server.py" hl_lines="1 7"
--8<-- "docs_src/extensions/tutorial001.py"
```

`MCPServer(...)` आपके `methods()` को call करता है और handler register करता है। यह आपका `identifier` server की
**capabilities** में भी जोड़ता है, जो clients को बताती हैं कि server क्या support करता है।

### request भेजें {#send-the-request}

`client.request()` को `Method` और उसके params दें। इसके लिए client को `extensions=[...]` की ज़रूरत नहीं है:

```python title="client.py" hl_lines="9"
--8<-- "docs_src/extensions/tutorial001_client.py"
```

तीनों files एक ही directory में रखें और server शुरू करें:

```console
uv run mcp run server.py --transport streamable-http
```

फिर दूसरे terminal में `uv run client.py` चलाएँ:

```text
Saved. The previous text was: Open 9 to 5.
```

client ने `com.example/editing/save` request भेजी। server ने params को `SaveParams` के हिसाब से validate करके
`handle_save` को call किया, और `client.request()` ने उसका `SaveResult` लौटाया।

!!! warning
    कोई भी जुड़ा हुआ client यह request भेज सकता है। असली server पर handler में
    [caller का access token](../run/authorization.md#the-callers-identity) जाँचें।

यह पूरा extension है। बाकी page में optional features बताए गए हैं, इसलिए सिर्फ़ वही हिस्से पढ़ें जिनकी ज़रूरत हो।

## clients को settings भेजना {#sending-settings-to-clients}

extension की **settings** एक dict होती हैं, जिसे server clients को भेजता है। मान लें कि host को जानना है कि कौन से resources
edit किए जा सकते हैं। उनकी सूची देने के लिए [`Editing` class](#write-the-extension) में `settings()` override करें:

```python
# Overrides Extension.settings().
def settings(self) -> dict[str, list[str]]:
    return {"uris": list(self.documents)}
```

SDK `settings()` को एक बार call करता है और dict को server की capabilities में आपके identifier के तहत रख देता है। जुड़ा हुआ
client इसे पढ़ सकता है:

```python
print(client.server_capabilities.extensions)
# {'com.example/editing': {'uris': ['shop://hours']}}
```

## client extension लिखना {#writing-a-client-extension}

`client.request()` आपकी request `ClientExtension` के बिना भी भेज सकता है। इसे तब लिखें जब developers को ज़्यादा आसान API देनी हो,
servers को बताना हो कि client आपका feature support करता है, या client का व्यवहार बदलना हो।

`ClientExtension` की subclass बनाएँ, उसे वही `identifier` दें जो server की class का है, और ज़रूरत के methods define करें:

| क्या define करें | क्या लौटाएँ | SDK इसे कब call करता है |
| --- | --- | --- |
| [`bind(client)`](#adding-a-client-api) | आपकी requests भेजने वाला object | पहले `client.extension()` call पर |
| [`settings()`](#checking-that-a-client-has-your-extension) | dict, जिसे servers पढ़ सकते हैं | client बनते समय |
| [`middleware_layers()`](#on-the-client) | जोड़ा जाने वाला middleware | client बनते समय |
| [`notifications()`](#from-the-server-to-the-client) | notifications और उनके handlers | client बनते समय |
| [`claims()`](#handling-a-new-type-of-tool-result) | नए result types और उनके handlers | client बनते समय |

### client API जोड़ना {#adding-a-client-api}

आपका extension इस्तेमाल करने वाले developers request बनाने के बजाय `editor.save(uri, text)` लिखना पसंद करेंगे। `save` को किसी
साधारण class में रखें और `bind()` से उसका instance लौटाएँ:

```python title="mcp_editing_client.py" hl_lines="18-20"
--8<-- "docs_src/extensions/mcp_editing_client.py"
```

host इस extension को ऐसे इस्तेमाल करता है:

```python
async def main() -> None:
    async with Client("http://localhost:8000/mcp", extensions=[EditingClientExtension()]) as client:
        editor = client.extension(EditingClientExtension)
        await editor.save("shop://hours", "Open 9 to 8.")
```

`client.extension(EditingClientExtension)` जुड़े हुए client के साथ आपके `bind()` को call करता है, और वही लौटाता है जो `bind()` ने लौटाया, यानी
`Editor`।

दो classes इसलिए हैं कि `EditingClientExtension()` client के बनने से पहले बनता है, जबकि `Editor` को requests भेजने के लिए
client चाहिए।

### जाँचना कि client के पास आपका extension है {#checking-that-a-client-has-your-extension}

client अपने extensions के identifiers server को भेजता है। अगर उनमें आपका identifier है, तो यह function `True` लौटाता है।
इसे request handler से call करें:

```python
from mcp.types import ClientCapabilities


def supports_editing(ctx: ServerRequestContext) -> bool:
    wanted = ClientCapabilities(extensions={"com.example/editing": {}})
    return ctx.session.check_client_capability(wanted)
```

जिन clients के पास यह extension नहीं है, उन्हें अस्वीकार करने के लिए इसकी जगह `require_client_extension(ctx, "com.example/editing")` call करें, जो ऐसे clients के लिए
`MCPError` raise करता है। इसे `mcp.server.mcpserver` से import करें।

client के `settings()` से आया dict `ctx.session.client_capabilities.extensions` में आपके identifier के तहत मिलता है।

## मौजूदा requests और results बदलना {#changing-existing-requests-and-results}

`methods()` सिर्फ़ नई requests और notifications जोड़ता है। MCP में पहले से मौजूद किसी request, जैसे `tools/call`, को बदलने के लिए
**middleware** इस्तेमाल करें, यानी वह code जो हर request से पहले और उसके बाद चलता है। `middleware_layers()` को override करके
middleware की list लौटाएँ, और SDK उसे
[server या client के अपने middleware के बाद](extension-points.md#middleware-order) जोड़ देता है।

मान लें कि tools चलाने में credits लगते हैं, और आप चाहते हैं कि हर server लागत एक ही तरीके से बताए, ताकि hosts users को दिखा सकें कि
उन्होंने कितना खर्च किया है।

### server पर {#on-the-server}

यह extension लागत को हर result के `_meta` में रखता है। MCP यह field अतिरिक्त data के लिए देता है:

```python title="mcp_costs.py" hl_lines="16-20 29-31"
--8<-- "docs_src/extensions/mcp_costs.py"
```

* `AddCost` **[middleware](middleware.md)** है। इसकी base class `MethodMiddleware` में ऐसे methods हैं जिन्हें आप
  खास requests के लिए override करते हैं। server हर tool call पर `on_call_tool` को call करता है।
* `call_next(ctx, params)` tool चलाता है और उसका result लौटाता है। `result.meta` ही `_meta` field है।
* `Costs` extension है। यह `middleware_layers()` से `AddCost` लौटाता है, और server उसे install कर देता है।
  `ExtensionMiddleware` उस list के items का type hint है।

`extensions=[Costs({"translate": 5})]` के साथ server अपने `translate` tool के हर call की लागत 5 credits बताता है।

अगर सिर्फ़ tool calls से पहले और उनके बाद code चलाना है, तो आप इसकी जगह
`Extension.intercept_tool_call(params, ctx, call_next)` override कर सकते हैं, जो provisional नहीं है। इसमें `await call_next(ctx)`
tool चलाता है और उसका result लौटाता है।

### client पर {#on-the-client}

यह extension कुल लागत जोड़ता है:

```python title="mcp_costs_client.py" hl_lines="12-15 17-19"
--8<-- "docs_src/extensions/mcp_costs_client.py"
```

**[client middleware](../client/middleware.md)** एक function होता है, जिसका नाम कुछ भी हो सकता है। client जो भी message भेजता है, उसके लिए
`add_to_total` को call करता है। `call_next` message भेजता है और result को dict के रूप में लौटाता है।

host extension को variable में रखता है, ताकि कुल लागत पढ़ सके:

```python
async def main() -> None:
    costs = CostTracker()
    async with Client("http://localhost:8000/mcp", extensions=[costs]) as client:
        await client.call_tool("translate", {"title": "Dune"})
        await client.call_tool("translate", {"title": "Emma"})
    print(costs.total)  # 10
```

client middleware जोड़ने से [client का default cache बंद हो जाता है](../client/middleware.md#caching)।

## notifications भेजना {#sending-notifications}

**notification** ऐसा message है जिसका कोई response नहीं आता। इसका ब्योरा देने के लिए बिना result model वाला `Method` बनाएँ।

### client से server को {#from-the-client-to-the-server}

आपके host में हर tool result पर thumbs-up और thumbs-down buttons हैं, और server बनाने वालों को ये ratings चाहिए। server
notification को request की तरह ही संभालता है, फ़र्क बस इतना है कि handler कुछ नहीं लौटाता:

```python title="mcp_feedback.py" hl_lines="15 21-22"
--8<-- "docs_src/extensions/mcp_feedback.py"
```

host इसे `client.notify()` से भेजता है:

```python
async def on_thumbs_down(client: Client, tool: str) -> None:
    await client.notify(RATED, Rating(tool=tool, helpful=False))
```

### server से client को {#from-the-server-to-the-client}

कोई server tool call के दौरान user को चेतावनी देना चाहता है कि उसके credits खत्म होने वाले हैं। यह notification पाने के लिए
client extension में `notifications()` override करें:

```python title="mcp_billing.py" hl_lines="19-21"
--8<-- "docs_src/extensions/mcp_billing.py"
```

`LOW_BALANCE.client_binding(self.show_warning)` `NotificationBinding` लौटाता है, यानी ऐसी dataclass जिसमें
notification का नाम, उसका params model और आपका handler होता है। जब भी वह notification आता है, client `show_warning` को
call करता है।

server यह notification `ctx.session.notify()` से भेजता है। यहाँ इसे tool के अंदर से भेजा गया है:

```python
from mcp.server.mcpserver import Context


@mcp.tool()
async def translate(title: str, ctx: Context) -> str:
    """Translate a book."""
    await ctx.session.notify(LOW_BALANCE, Balance(credits=3))
    return f"Translated {title}."
```

[`json_response=True` के साथ चलने वाला](../run/index.md) server इन notifications को drop कर देता है।

## HTTP client या database pool साझा करना {#sharing-an-http-client-or-a-database-pool}

अपने handlers के बीच एक ही HTTP client या database pool साझा करने के लिए `extension_lifespan()` override करें। `yield` से पहले का code
server शुरू होने पर चलता है, और बाकी code server बंद होने पर।

[ratings extension](#from-the-client-to-the-server) का यह version हर rating को analytics service पर post करता है:

```python title="mcp_analytics.py" hl_lines="16-20 23"
--8<-- "docs_src/extensions/mcp_analytics.py"
```

`ctx.extension_state(self)` वही value लौटाता है जो आपने yield की थी। उस value को `self` पर न रखें, क्योंकि कुछ transports
हर MCP client के लिए `extension_lifespan()` अलग से चलाते हैं।

## tools और स्थिर resources जोड़ना {#adding-tools-and-fixed-resources}

extension की पहुँच `MCPServer` तक नहीं होती, इसलिए वह `@mcp.tool()` इस्तेमाल नहीं कर सकता। इसकी जगह `tools()` override करें।
model credits खर्च करने से पहले कीमत देख सके, इसके लिए [`Costs` class](#on-the-server) में यह जोड़ें:

```python
def get_price(self, tool: str) -> int:
    """Look up how many credits a tool costs."""
    return self.prices.get(tool, 0)


# Overrides Extension.tools().
def tools(self) -> list[ToolBinding]:
    return [ToolBinding(self.get_price)]
```

`ToolBinding` में एक function होता है। server उस function को tool के रूप में जोड़ता है, ठीक वैसे ही जैसे `@mcp.tool()` जोड़ता।

resources जोड़ने के लिए `resources()` override करें और `ResourceBinding` की list लौटाएँ। हर एक में
**[resource](../servers/resources.md)** object होता है, जैसे `TextResource`। `ToolBinding` और `ResourceBinding` को
`mcp.server.extension` से import करें।

## बदलते रहने वाले resources serve करना {#serving-resources-that-change}

SDK `resources()` को सिर्फ़ एक बार call करता है। अगर आपका extension server के चलते समय resources बनाता है, तो इसकी जगह
`ResourceProvider` की subclass बनाएँ। यह ऐसा `Extension` है जिसमें override करने के लिए एक और method `read_resource()` है। जब भी कोई client
resource पढ़ता है, server इस method को call करता है।

इस extension से host किसी resource के पिछले versions दिखा सकता है। यह ऐसी request जोड़ता है जो सभी versions के URI की सूची देती है,
और host किसी version को `client.read_resource()` से पढ़ता है:

```python title="mcp_history.py" hl_lines="19 39-45"
--8<-- "docs_src/extensions/mcp_history.py"
```

* जो URI आपका नहीं है, उसके लिए `None` लौटाएँ। तब server हमेशा की तरह resource खोजता है।
* जब तक आप `list_resources()` भी override न करें, ये resources `client.list_resources()` में नहीं दिखते।
* इन्हें कोई भी client पढ़ सकता है। अगर आपके resources निजी हैं, तो `read_resource()` में caller की जाँच करें।

## नए type का tool result संभालना {#handling-a-new-type-of-tool-result}

मान लें कि कोई server धीमे tool call के जवाब में tool के result की जगह job ID भेजता है, जैसा आधिकारिक
[Tasks extension](https://modelcontextprotocol.io/extensions/tasks/overview) करता है। आप चाहते हैं कि `client.call_tool()` job का इंतज़ार करे
और असली result लौटाए। इस हिस्से में सिर्फ़ client की बात है।

result का `resultType` field बताता है कि वह किस type का result है, और client जिस type को नहीं जानता उसे अस्वीकार कर देता है। किसी type को
**claim** करने का मतलब है कि उसे आपका extension संभालता है। इसके लिए client extension में `claims()` override करें:

```python title="mcp_jobs.py" hl_lines="11 38-40"
--8<-- "docs_src/extensions/mcp_jobs.py"
```

* `ResultClaim` में result type, उसका model और call किया जाने वाला function होता है। जब किसी tool result का type
  `com.example/job` होता है, तो client उसे `JobStarted` के रूप में parse करके `wait` को दे देता है।
* job पूरा होने तक `wait` `GET_JOB` requests भेजता रहता है। `ctx.session.request()` वैसे ही काम करता है जैसे `client.request()`, और
  `ctx.read_timeout_seconds` वह timeout है जो host ने `client.call_tool()` को दिया था।
* `client.call_tool()` वही result लौटाता है जो `wait` से मिलता है।

नए result types के लिए protocol version 2026-07-28 या उसके बाद का version ज़रूरी है।

## dependencies declare करना {#declaring-dependencies}

अगर आपके extension को MCP के किसी feature या किसी दूसरे extension की ज़रूरत है, तो दो class attributes से यह बताएँ। skills edit करने वाले
इस extension को resources और **[Skills](skills.md)** extension चाहिए:

```python
class SkillEditing(Extension):
    identifier = "com.example/skill-editing"
    requires_capabilities = ["resources"]
    requires_extensions = ["io.modelcontextprotocol/skills"]
```

अगर इनमें से कोई dependency server में मौजूद नहीं है, तो वह शुरू होते समय `RuntimeError` raise करता है। `ClientExtension` में यही
attributes बताते हैं कि खुद client के पास क्या होना ज़रूरी है, जैसे `"elicitation"`।

## extension publish करना {#publishing-an-extension}

extension साधारण Python package ही होता है। इसमें server और client की classes रखें, और declare करें कि यह SDK के कौन से versions
support करता है:

```toml title="pyproject.toml"
[project]
name = "mcp-editing"
version = "1.0.0"
dependencies = ["mcp>=2.4,<2.5"]
```

सिर्फ़ उन्हीं minor versions की अनुमति दें जिन्हें आपने test किया है, क्योंकि [provisional API](extension-points.md#provisional-apis) एक minor version से
दूसरे में बदल सकती हैं।

अपना identifier कहीं register करने की ज़रूरत नहीं है। `io.modelcontextprotocol/` prefix
[आधिकारिक extensions](https://modelcontextprotocol.io/extensions/overview) के लिए reserved है।

## सारांश {#recap}

* server के लिए `Extension` की और client के लिए `ClientExtension` की subclass बनाएँ, और दोनों को एक ही `identifier` दें।
* सिर्फ़ वही override करें जिसकी ज़रूरत हो। SDK आपके overrides को call करके पता करता है कि क्या जोड़ना है।
* `Method` नई request या notification का ब्योरा देता है। `server_binding()` उसे handler के साथ जोड़कर `MethodBinding` बनाता है,
  जिसे आप `methods()` से लौटाते हैं।
* client `client.request()` से request भेजता है और `client.notify()` से notification।
