---
translation:
  sections: [0cca7ca283e95b40, 59b883c1363f6d63, 812b414557fb0c35, 6859e3451a3d025a, a7bfc888bd48be8f, dec1de370098f8d0, c26345c1fea6dad5, a71241e595dae604, e2e37abf718ac775]
  tool: 1
---
# Middleware {#middleware}

**middleware** एक async function है जो server को मिलने वाले हर message को wrap करता है।

इसे आप `async (ctx, call_next)` के रूप में लिखते हैं और `server.middleware` में append करते हैं।
किसी एक method को typed params और results के साथ wrap करने के लिए [`MethodMiddleware` को subclass करें](#showing-different-tools-to-different-users)।
clients के लिए **[Client middleware](../client/middleware.md)** देखें।

!!! warning
    middleware list source में **provisional** के रूप में चिह्नित है: इसका signature और semantics
    किसी 2.x minor release में बदल सकते हैं।

`MCPServer` यह list construction के समय लेता है (`MCPServer(name, middleware=[...])`) और इसे
`mcp.middleware` के रूप में उपलब्ध कराता है; low-level `Server` वही list `server.middleware` के रूप में देता है। कुछ
उदाहरण low-level `Server` इस्तेमाल करते हैं; अगर `Server(name, on_call_tool=...)` आपके लिए नया है, तो पहले
**[Low-level Server](low-level-server.md)** पढ़ें।

## Timing middleware {#a-timing-middleware}

एक server, एक tool, एक middleware जो log करता है कि हर message में कितना समय लगा:

```python title="server.py" hl_lines="39-45 49"
--8<-- "docs_src/middleware/tutorial001.py"
```

* `ctx` वही `ServerRequestContext` है जो आपके handlers को मिलता है। `ctx.method` raw
  method string है; `ctx.params` raw params हैं, किसी भी validation से **पहले**।
* `call_next(ctx)` बाकी chain चलाता है: validation, handler lookup, आपका handler।
  जो उसने लौटाया वही लौटा दें, तो response जस का तस रहता है।
* `try`/`finally` जानबूझकर है: जो handler raise करता है उसका समय भी मापा जाता है, क्योंकि failure
  आपके middleware तक `call_next` से निकले exception के रूप में पहुँचता है।
* `server.middleware.append(...)` इसे register करता है। list outermost-first चलती है, इसलिए
  `middleware[0]` वह है जो wire के सबसे नज़दीक है।

### इसे आज़माएँ {#try-it}

client connect करें, tools की सूची लें, एक को call करें। आपके log में **तीन** lines हैं:

```text
server/discover took 18.3 ms
tools/list took 0.1 ms
tools/call took 0.1 ms
```

आपने दो calls किए और तीन lines मिलीं। पहली `server/discover` है: वह request जो
client ने connection तैयार करने के लिए भेजी, आपके कुछ माँगने से पहले।

यही असली बात है। middleware **हर** inbound message को wrap करता है:

* connection setup: `server/discover`, या legacy session पर `initialize` और `notifications/initialized`।
* हर request और हर notification जो server तक पहुँचे। notification के लिए `ctx.request_id is None` होता है,
  `call_next(ctx)` `None` लौटाता है, और आप जो भी लौटाएँ वह फेंक दिया जाता है।
  (`2026-07-28` में Streamable HTTP पर कोई notification server तक तभी पहुँचता है जब उसे
  [`Method`](writing-extensions.md#sending-notifications) के रूप में register किया गया हो।)
* वह method भी जिसके लिए server के पास कोई handler नहीं है: `call_next`
  `MCPError(-32601, "Method not found")` को client की ओर जाते हुए आपके middleware के **बीच से** raise करता है।

## concurrency की सीमा {#a-concurrency-cap}

middleware के लिए `call_next(ctx)` call करना ज़रूरी नहीं है। इसकी जगह `MCPError` raise करें और वह एक
message **अस्वीकार** कर दिया जाता है: connection बना रहता है और अगला message निकल जाता है।

मान लें कि हर search चार connections वाले pool का एक connection थामे रखता है। यह middleware चार tool calls को
एक साथ चलने देता है और पाँचवें को अस्वीकार कर देता है:

```python title="server.py" hl_lines="15-16 40-55 59"
--8<-- "docs_src/middleware/tutorial002.py"
```

* सिर्फ़ `tools/call` गिना जाता है, इसलिए tool calls अस्वीकार करते समय भी server `server/discover` और `tools/list`
  का जवाब देता रहता है।
* MCP कोई "server busy" error code define नहीं करता, इसलिए `SERVER_BUSY` इस server का अपना है।
* अस्वीकार करने से client को तुरंत पता चल जाता है कि server overloaded है। अगर आप callers को इंतज़ार कराना
  बेहतर समझते हैं, तो इसकी जगह `call_next(ctx)` के चारों ओर `anyio.CapacityLimiter` hold करें।

raise किया गया `MCPError` client application को जाता है, model को नहीं। अगर message model को पढ़ना चाहिए,
तो इसकी जगह `is_error=True` वाला tool result लौटाएँ: यही नीचे वाला **जवाब दें** है।

## अलग-अलग users को अलग-अलग tools दिखाना {#showing-different-tools-to-different-users}

मान लें कि ग्राहक और staff एक ही server इस्तेमाल करते हैं, लेकिन `restock` देखने या call करने की अनुमति सिर्फ़ staff को होनी चाहिए।

`MethodMiddleware` को subclass करें, जिसमें हर method के लिए typed params और results वाला एक **hook** है। ये
दो hooks caller के [access token](../run/authorization.md#the-callers-identity) में
`staff` scope खोजते हैं:

```python title="server.py" hl_lines="18 25-28 36-39 42"
--8<-- "docs_src/middleware/tutorial004.py"
```

* सूची user के हिसाब से बदलती है, इसलिए `on_list_tools` `cache_scope` को `"private"` पर set करता है। इससे
  [shared cache](../client/caching.md) एक user की सूची दूसरे को नहीं दे पाता।
* client ऐसे tool को भी call कर सकता है जो सूची में नहीं है, इसलिए `on_call_tool` भी जाँच करता है। यह error result लौटाता है,
  क्योंकि `ToolError` सिर्फ़ tool के अंदर काम करता है।
* जब तक आप **[Authorization](../run/authorization.md)** set up नहीं करते, किसी caller के पास token नहीं होता, इसलिए सबको
  सिर्फ़ `search_books` दिखता है।

prompts और resources के भी hooks हैं। कोई भी hook `params` या result में बदलाव कर सकता है, अपना result लौटा सकता है,
या अस्वीकार करने के लिए `MCPError` raise कर सकता है।

| Feature | Hooks |
| --- | --- |
| Tools | `on_list_tools`, `on_call_tool` |
| Prompts | `on_list_prompts`, `on_get_prompt` |
| Resources | `on_list_resources`, `on_list_resource_templates`, `on_read_resource` |
| Completions | `on_completion` |
| Subscriptions | `on_subscriptions_listen` |

!!! warning
    caller कौन से URI पढ़ सकता है या कौन से arguments दे सकता है, इसे सीमित करना हो तो उन्हें handler में जाँचें, क्योंकि
    `MCPServer` दोनों को middleware चलने के बाद decode करता है। जो hook `files://payroll.csv` को रोकता है, वह `files://payroll%2Ecsv` को फिर भी जाने देता है।

## tool results का size सीमित करना {#limiting-the-size-of-tool-results}

बड़े दायरे वाला एक ही search इतना text लौटा सकता है कि model का context window भर जाए। अपने सभी
tools के लिए एक ही सीमा तय करनी हो तो `on_call_tool` में result जाँचें:

```python title="server.py" hl_lines="14-20 23"
--8<-- "docs_src/middleware/tutorial005.py"
```

`Book` search करने पर सभी 10,000 titles match होते हैं, इसलिए model को error मिलता है और वह छोटे दायरे वाली query आज़मा सकता है।

`isinstance` की जाँच इसलिए है कि tool call `InputRequiredResult` या किसी extension का
`Result` भी लौटा सकता है। `on_get_prompt` और `on_read_resource` में भी ऐसी ही जाँच ज़रूरी है।

!!! warning
    अगर आप result को replace करने के बजाय उसमें बदलाव करते हैं, जैसे ईमेल पते छिपाने के लिए, तो
    `content` और `structured_content` दोनों बदलें। tool का output दोनों में होता है।

## user का access हटने पर notifications रोकना {#stopping-notifications-when-a-user-loses-access}

`subscriptions/listen` stream घंटों खुला रह सकता है। अगर आप अनुमतियाँ सिर्फ़
[उसके खुलते समय](../handlers/subscriptions.md#deciding-who-may-watch) जाँचते हैं, तो किसी resource का access हट जाने के बाद भी
user को उसके हर बदलाव की सूचना मिलती रहती है।

हर notification भेजे जाने से पहले जाँच करने के लिए `OutgoingMiddleware` जोड़ें:

```python title="server.py" hl_lines="17-20 23"
--8<-- "docs_src/middleware/tutorial003.py"
```

[authorization](../run/authorization.md) को ऐसे token verifier के साथ set up करें जो `subject` में user का नाम set करता हो,
फिर Alice और Bob दोनों report को subscribe कर सकते हैं।
Bob को `READERS` से हटा दें, तो अगली बिक्री का notification सिर्फ़ Alice को मिलता है।

* `check_access` को हर वह message मिलता है जो server किसी request के result से पहले भेजता है: subscription
  events, progress updates और custom notifications। `message.context` उसी request का `ctx` है।
* `call_next(message)` notification भेजता है। इसे call किए बिना लौटने पर notification drop हो जाता है, और
  stream खुला रहता है।
* `get_access_token()` वह token लौटाता है जिससे subscriber ने stream खोला था। हो सकता है उसके scopes
  पुराने पड़ चुके हों, इसलिए `can_read` user की मौजूदा अनुमतियाँ देखता है।

## इसके अंदर आप क्या कर सकते हैं {#what-you-can-do-inside-one}

`(ctx, call_next)` function चार काम कर सकता है। इस क्रम में कि आपको कितना हिचकना चाहिए, कम से ज़्यादा की ओर:

* **देखें।** समय मापें, गिनें, log करें। ऊपर वाला timing middleware।
* **अस्वीकार करें।** `call_next(ctx)` call करने के **बजाय** `MCPError` raise करें और उस एक message का
  जवाब JSON-RPC error से दिया जाता है। connection बना रहता है; अगला message निकल जाता है। ऊपर वाली
  concurrency की सीमा। server हर caller के लिए `subscriptions/listen` को भी इसी तरह gate करता है:
  Subscriptions page पर **[यह तय करना कि कौन देख सकता है](../handlers/subscriptions.md#deciding-who-may-watch)**
  इसे चरण दर चरण समझाता है।
* **फिर से लिखें।** `ctx` dataclass है: `await call_next(dataclasses.replace(ctx, params=...))`
  बाकी chain को client के भेजे params से अलग params देता है। `_meta` बदलने के लिए इसकी जगह
  `ctx.with_meta({key: value})` दें; value `None` हो तो entry हट जाती है। `initialize` को कभी फिर से न लिखें:
  client को जो result वापस मिलता है वह आपके बदले हुए params से बनता है, लेकिन
  server अपनी connection state मूल wire params से commit करता है। दोनों पक्ष
  handshake इस असहमति के साथ पूरा कर सकते हैं कि उन्होंने क्या negotiate किया।
* **जवाब दें।** `call_next(ctx)` call किए बिना result लौटाएँ और वह आपके response के रूप में client को
  जाता है। `call_next` आपको तैयार wire form देता है, और pipeline आप जो लौटाते हैं उसे कभी patch नहीं करता,
  इसलिए पूरा envelope आपका है: 2026 पीढ़ी के connection पर इसमें
  `serverInfo` का `_meta` stamp शामिल है, जिसे SDK handler results में जोड़ता है पर आपके results में नहीं।

!!! check
    `initialize` उन चीज़ों में से एक है जिन्हें middleware wrap करता है, और इसके लिए आपको मिलने वाला यह **एकमात्र** hook है।
    `add_request_handler` से इसे अपने हाथ में लेने की कोशिश करें तो SDK मना कर देता है:

    ```text
    ValueError: 'initialize' is handled by the server runner and cannot be overridden;
    use Server.middleware to observe or wrap initialization
    ```

!!! warning
    `initialize` inline संभाला जाता है: जब तक आपकी middleware chain लौट नहीं आती, server आगे कोई inbound
    message नहीं पढ़ता। इसलिए `initialize` संभालते समय server-to-client request (`ctx.session.send_request(...)`,
    कोई elicitation) को await करना **connection को deadlock कर देता है**: जिस
    response का आप इंतज़ार कर रहे हैं वह कभी पढ़ा ही नहीं जा सकता। fire-and-forget notifications ठीक हैं।

## वह एक middleware जो default रूप से चालू आता है {#the-one-middleware-that-ships-on-by-default}

एक middleware हर server की list में पहले से होता है: वह जो
हर message के लिए OpenTelemetry span emit करता है। आप इसे append नहीं करते, और ज़्यादातर समय
इसके बारे में सोचते भी नहीं। जब तक आप कोई exporter install नहीं करते यह no-op है, और इसका अपना page है:
**[OpenTelemetry](../run/opentelemetry.md)**।

!!! info
    अगर आपने ASGI middleware लिखा है, तो यह आकार आप पहले से जानते हैं। Starlette का
    `(scope, receive, send)` यहाँ `(ctx, call_next)` बन गया, और यह transport के **बाद** चलता है,
    raw HTTP request की जगह decoded message पर। दोनों साथ मिलकर काम करते हैं: `streamable_http_app()` पर
    Starlette middleware HTTP देखता है; यह MCP देखता है।

## सारांश {#recap}

* middleware `async (ctx, call_next) -> result` है, जिसे `MCPServer(middleware=[...])` के रूप में pass किया जाता है (या
  `mcp.middleware` में append किया जाता है), और low-level `Server` पर `server.middleware` में append किया जाता है।
* यह server तक पहुँचने वाले **हर** inbound message को wrap करता है (`server/discover`, `initialize`, requests,
  notifications, अनजान methods) और outermost-first चलता है।
* किसी एक method को typed params और results के साथ wrap करने के लिए `MethodMiddleware` को subclass करें।
* `ctx.request_id is None` से आप notification और request में फ़र्क करते हैं।
* एक message को अस्वीकार करने के लिए `call_next` call करने के बजाय raise करें; connection बचा रहता है।
* `OutgoingMiddleware(fn)` उन messages को wrap करता है जो handler अपने result से पहले भेजता है।
* extensions का middleware आपके middleware के अंदर चलता है। **[middleware का क्रम](extension-points.md#middleware-order)**
  में हर चरण दिया गया है।
* SDK की अपनी OpenTelemetry tracing भी एक middleware है, जो पहले से list में है। देखें
  **[OpenTelemetry](../run/opentelemetry.md)**।
* middleware provisional है: यह किसी 2.x minor release में बदल सकता है।

request को wrap करने वाली हर चीज़ बस इतनी ही है। **[Authorization](../run/authorization.md)** वह है जो तय करता है कि request
को चलने दिया जाए भी या नहीं।
