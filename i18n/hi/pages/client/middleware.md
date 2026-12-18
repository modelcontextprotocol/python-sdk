---
translation:
  sections: [a44904076ac54679, b82249c9c882e37a, a7422f48bdb124b6, 0dd44fa998d6fb6d, 2b0059a0560667d5, 64a2f2f450577faa, 6c1e542cf5e91956]
  tool: 1
---
# Client middleware {#client-middleware}

**client middleware** ऐसा async function है जो आपके `Client` के भेजे गए requests और notifications को wrap करता है। हर call को log, approve या retry करने के लिए इसका इस्तेमाल करें। इनमें वे calls भी शामिल हैं जो कोई agent framework आपके client से करता है।

यह MCP messages पर काम करता है, इसलिए हर transport पर एक जैसा रहता है। HTTP headers set करने के लिए **[Client transports](transports.md#bring-your-own-httpx2asyncclient)** देखें। servers के लिए **[Middleware](../advanced/middleware.md)** देखें।

!!! warning
    middleware अभी **provisional** है: यह 2.x के किसी minor release में बदल सकता है।

## हर request के साथ conversation ID भेजना {#sending-a-conversation-id-with-every-request}

मान लें आप चाहते हैं कि server के logs में दिखे कि कौन-सी request किस conversation से आई। हर call में `meta=` pass करने के बजाय middleware में ID जोड़ें:

```python title="client.py" hl_lines="12-14 18-19"
--8<-- "docs_src/client_middleware/tutorial001.py"
```

* `message.with_meta(...)` message की copy लौटाता है, जिसमें वे `_meta` entries set होती हैं। server पर tool इन्हें `ctx.request_context.meta` से पढ़ता है।
* `call_next(message)` message भेजता है और result को `dict` के रूप में लौटाता है। अगर server जवाब में error भेजता है, तो `call_next` `MCPError` raise करता है।
* middleware को उसी task के context variables दिखते हैं जिसने call किया था, इसलिए एक साथ चल रहे conversations अपनी-अपनी ID भेजते हैं।

value `None` देने पर entry हट जाती है। यह SDK की जोड़ी हुई entries पर भी काम करता है, जैसे कोई `traceparent` जिसे आप third-party server को नहीं भेजना चाहते।

## tool चलने से पहले user से पूछना {#asking-the-user-before-a-tool-runs}

जब model चुनता है कि कौन-से tools call करने हैं, तो user के पास मना करने का विकल्प होना चाहिए। यह middleware searches को आगे जाने देता है और बाकी हर tool के लिए पूछता है:

```python title="client.py" hl_lines="19-25 29"
--8<-- "docs_src/client_middleware/tutorial002.py"
```

```text
Run 'order_book' with {'title': 'Dune'}? [y/N]
```

* `message` में `method` और `params` होते हैं, और fields के नाम वही रहते हैं जो wire पर होते हैं।
* अगर user मना कर दे, तो `ask_first` `call_next` को call नहीं करता, इसलिए request server तक पहुँचती ही नहीं। `call_tool` error result लौटाता है, जिससे model को पता चलता है कि क्या हुआ।
* user को arguments बदलने देना हो, तो `call_next` को `dataclasses.replace(message, params=...)` pass करें।
* [multi-round-trip request](../handlers/multi-round-trip.md) का हर round middleware से होकर जाता है, इसलिए user से हर round में एक बार पूछा जाता है।

## network error के बाद retry करना {#retrying-after-a-network-error}

Streamable HTTP पर connection टूटने या refuse होने से request fail हो सकती है। इसे दोबारा भेजने के लिए `call_next` को फिर से call करें:

```python title="client.py" hl_lines="18-25 30"
--8<-- "docs_src/client_middleware/tutorial003.py"
```

* [`keep_open_on_network_error=True`](index.md#network-errors) pass करें। इसके बिना, middleware को retry का मौका मिलने से पहले ही network error पूरे client को बंद कर सकता है।
* सिर्फ़ उन्हीं requests को retry करें जिन्हें दोहराना सुरक्षित है। हो सकता है connection टूटने से पहले server tool चला चुका हो, इसलिए `order_book` को retry करने पर दो किताबें order हो सकती हैं।
* `subscriptions/listen` को retry न करें, क्योंकि subscriber को पता नहीं चलेगा कि उससे events छूट गए हैं।

list का पहला middleware सबसे बाहर होता है: उसे request सबसे पहले दिखती है और result सबसे आखिर में। `middleware=[ask_first, retry]` के साथ, retry होने पर user से दोबारा नहीं पूछा जाता। सभी चरणों की सूची **[middleware का क्रम](../advanced/extension-points.md#middleware-order)** में है।

## Caching {#caching}

जिस call का जवाब **[cache](caching.md)** से मिलता है, उस पर कोई middleware नहीं चलता। इसलिए अगर आपने या किसी extension ने कोई भी middleware जोड़ा है, तो cache default रूप से बंद रहता है।

cache चालू करने के लिए `cache=CacheConfig()` pass करें। यह `retry` के साथ सुरक्षित है, लेकिन ऐसे middleware के साथ नहीं जिसकी वजह से एक जैसे calls अलग-अलग results लौटाते हों। उदाहरण के लिए, अगर कोई middleware मौजूदा user को जोड़ता है, तो एक user को दूसरे user का cached result मिल सकता है।

## server से आने वाले notifications filter करना {#filtering-notifications-from-the-server}

client को जो notifications **मिलते** हैं, उन्हें पढ़ने के लिए **[callback](callbacks.md)** इस्तेमाल करें। किसी callback, subscription या cache तक पहुँचने से पहले उन्हें बदलना या हटाना हो, तो `middleware` list में `NotificationFilter(fn)` जोड़ें।

`fn` साधारण `def` है जो `message` लेता है। message को आगे पहुँचाने के लिए वही message या उसकी बदली हुई copy लौटाएँ। उसे हटाने के लिए `None` लौटाएँ।

## सारांश {#recap}

* client middleware का रूप `async (message, call_next) -> result` है, और इसे `Client(middleware=[...])` लिखकर pass किया जाता है।
* `message.with_meta(...)` `_meta` entries जोड़ता, बदलता और हटाता है।
* request को भेजे जाने से रोकने के लिए अपना result लौटाएँ। उसे retry करने के लिए `call_next` को फिर से call करें।
* middleware वाला client तभी cache करता है जब आप `CacheConfig` pass करें।
* `NotificationFilter(fn)` server से आने वाले notifications को बदलता या हटाता है।
