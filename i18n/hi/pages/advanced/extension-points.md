---
translation:
  sections: [3915ee81a7a7cafa, 42288e2fbd9043b3, d42ec9bbba09d71b, 82cfd88f5a321655]
  tool: 1
---
# Extension points {#extension-points}

**extension point** ऐसी public API है जिससे कोई अलग package किसी client या
server में behaviour जोड़ सकता है। [SEP-3371](https://github.com/modelcontextprotocol/modelcontextprotocol/pull/3371) ऐसे तीन extension points define करता है:
registration, custom methods और middleware।

SDK, client और server दोनों roles के लिए SEP-3371 को
[कुछ अंतरों](#differences-from-the-sep) के साथ implement करता है। उदाहरणों के लिए **[extensions इस्तेमाल करना](extensions.md)** और
**[extension लिखना](writing-extensions.md)** देखें।

| | Server | Client |
| --- | --- | --- |
| **Registration** | | |
| extension enable करना | `MCPServer(extensions=...)`, `apply_extensions()` | `Client(extensions=...)` |
| उसकी capability declare करना | `identifier`, `settings()` | `identifier`, `settings()` |
| dependencies declare करना | `requires_extensions`, `requires_capabilities` | `requires_extensions`, `requires_capabilities` |
| register किए गए extensions की सूची पाना | `server.extensions`, `on_extensions_registered()` | `client.extensions`, `on_extensions_registered()` |
| peer की capabilities पढ़ना | `ctx.session` पर `client_capabilities` | `client.server_capabilities` |
| **Custom methods** | | |
| संभालना | `methods()` में `Method.server_binding()`, `Server.add_method()` | `notifications()` में `Method.client_binding()` |
| भेजना | `ctx.session.notify()` | `client.request()`, `client.notify()` |
| **Middleware** | | |
| application से जोड़ना | `MCPServer(middleware=...)`, `server.middleware` | `Client(middleware=...)` |
| extension से जोड़ना | `middleware_layers()` | `middleware_layers()` |
| client के messages wrap करना | `MethodMiddleware`, `async (ctx, call_next)` | `async (message, call_next)` |
| server के notifications wrap करना | `OutgoingMiddleware` | `NotificationFilter` |

## Provisional API {#provisional-apis}

**provisional** API किसी 2.x minor release में बदल सकती है। middleware provisional है। जब तक SEP-3371 का status
Final नहीं हो जाता, तब तक ये API भी provisional हैं:

* `Method`, `client.request()`, `client.notify()`, `ctx.session.notify()` और ऐसा कोई भी दूसरा call जो
  `Method` लेता है
* `apply_extensions`, `ResourceProvider`, `MCPServer.extensions`, `ctx.extension_state()`, `ctx.with_meta()`
  और `client.extension()`
* extension के `extension_lifespan`, `requires_extensions`, `requires_capabilities` और `on_extensions_registered`

इनमें से कुछ का stable विकल्प मौजूद है:

| काम | तरीका |
| --- | --- |
| custom request संभालना | `methods()` से लौटाई गई `MethodBinding(name, params_type, handler)` |
| custom request भेजना | `Request` की subclass के साथ `client.session.send_request()` |
| client पर custom notification संभालना | `notifications()` से लौटाई गई `NotificationBinding` |
| server पर tool call से पहले और बाद में code चलाना | `Extension.intercept_tool_call()` का override |

## middleware का क्रम {#middleware-order}

दोनों तरफ़ पहले application का middleware list के क्रम में चलता है। इसके बाद हर extension का middleware
चलता है, पहले `extensions=[...]` के क्रम में और फिर उस extension की अपनी list के क्रम में। results, errors और
server के notifications इनसे उलटे क्रम में गुज़रते हैं। dependencies का क्रम पर कोई असर नहीं पड़ता।

जब client कोई request भेजता है:

1. client अपना cache जाँचता है, params serialize करता है, और trace context समेत
   अपनी `_meta` entries जोड़ता है।
2. application का middleware चलता है।
3. extensions का middleware चलता है।
4. client उसमें request ID, progress token और HTTP headers जोड़ता है, और request भेज देता है।
5. result middleware से होकर लौटता है, और फिर client उसे validate करता है।

जब server को कोई request मिलती है:

1. transport authorization जाँचता है और JSON-RPC message को parse करता है।
2. SDK का built-in middleware चलता है, और फिर application का।
3. server handler को ढूँढता है और params validate करता है।
4. extensions का middleware चलता है।
5. `intercept_tool_call` hooks या resource providers चलते हैं, और फिर handler चलता है।
6. result extensions के middleware से होकर लौटता है। फिर server उसे validate और
   serialize करता है, और application के middleware के ज़रिए लौटाता है।

दो extensions के बीच अपना middleware चलाने के लिए, पहले extension की subclass बनाएँ और
`middleware_layers()` से `[*super().middleware_layers(), your_middleware]` लौटाएँ।

किसी एक request के response stream पर messages का क्रम बना रहता है। server अलग-अलग requests
और notifications को साथ-साथ संभालता है, इसलिए उनके handlers किसी भी क्रम में शुरू हो सकते हैं।

## SEP से अंतर {#differences-from-the-sep}

आपके extension पर इन अंतरों का असर पड़ने की संभावना सबसे ज़्यादा है:

* अगर किसी tool का नाम या resource URI पहले से register है, तो `MCPServer` error raise करने के बजाय warning log करता है और
  पहले वाले को बनाए रखता है। अपने tools और resources में prefix लगाएँ।
* `NotificationFilter` synchronous होता है और उसमें `call_next` नहीं होता। custom
  notification आने पर कुछ `await` करना हो, तो `Method.client_binding()` इस्तेमाल करें।
* SDK जो `notifications/cancelled` भेजता है, वह client middleware को नहीं दिखता। cancel हुई request के बाद
  cleanup करने के लिए `call_next` को `try`/`finally` में रखें।
* core requests और results में SDK उन `_meta` entries को हटा देता है जिनकी value `null` है। entry मौजूद न हो
  या `null` हो, दोनों को एक जैसा मानें।
