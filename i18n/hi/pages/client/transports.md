---
translation:
  sections: [9cac816674181eb0, eb2a7808a8afd6c5, 6993a30c9078a642, 10d151f2cc75317f, 5d4728457f10bbe0, 92742ba36533633d, 2d24a863ee28313e]
  tool: 1
---
# Client transports {#client-transports}

हर `Client` अपने server से एक **transport** के ज़रिए बात करता है: वही चीज़ जो असल में messages ले जाती है।

आप कभी transport को अलग से configure नहीं करते। `Client` सिर्फ़ एक positional argument लेता है और उसके type से transport तय कर लेता है।

हर transport का **server** वाला पक्ष (`mcp.run()` क्या करता है और आप क्या deploy करते हैं) **[अपना server चलाना](../run/index.md)** में है।

## Streamable HTTP {#streamable-http}

URL string पास करें और आपको **Streamable HTTP** मिलता है, वह transport जिसके पीछे आप deploy करते हैं और जिसे सबसे पहले चुनना चाहिए:

```python title="client.py" hl_lines="5"
--8<-- "docs_src/client_transports/tutorial002.py"
```

पूरा production client बस इतना ही है। `Client` आपके लिए URL को `streamable_http_client(...)` में लपेट देता है, एक `httpx2.AsyncClient` के ऊपर जो MCP की ज़रूरत के हिसाब से configure किया गया है: connect/write/pool के लिए 30 सेकंड का timeout, और 300 सेकंड का read timeout, क्योंकि server response stream को खुला रख सकता है।

!!! check
    जो `Client` आपने बनाया है वह connected **नहीं** है। बनाने से सिर्फ़ transport चुना जाता है;
    उसे खोलता `async with` है। enter करने से पहले connection तक पहुँचने की कोशिश करें तो SDK साफ़ बता देता है:

    ```text
    RuntimeError: Client must be used within an async context manager
    ```

    जब आपने `Client("http://...")` लिखा, तब न कुछ resolve हुआ, न fetch, न spawn। वह line मुफ़्त है।

### अपना `httpx2.AsyncClient` लाएँ {#bring-your-own-httpx2asyncclient}

token या OAuth के लिए `Client(url, auth=...)` काफ़ी है: **[OAuth](oauth.md)** देखें।

जैसे ही आपको अपने headers, cookie, proxy, mTLS या कोई अलग timeout चाहिए, `httpx2.AsyncClient` खुद बनाएँ और उसे `streamable_http_client` को दें:

```python title="client.py" hl_lines="8-13"
--8<-- "docs_src/client_transports/tutorial003.py"
```

दो बातें ध्यान देने लायक हैं:

* `httpx2.AsyncClient` आपका है, इसलिए उसे enter और exit भी **आप** ही करते हैं। SDK कभी ऐसे client को बंद नहीं करता जो उसने नहीं बनाया।
* `streamable_http_client(url, http_client=...)` एक transport लौटाता है, और `Client(transport)` उसे किसी भी दूसरी चीज़ की तरह स्वीकार करता है।

`timeout=` को बनाए रखें। यह वही timeout है जो SDK का अपना client इस्तेमाल करता है (30 सेकंड, reads के लिए 300); इसके बिना बने `httpx2.AsyncClient` को `httpx2` का 5 सेकंड का default मिलता है, और उससे ज़्यादा देर चलने वाली tool call read timeout के साथ fail हो जाती है।

TLS पर एक बात: `httpx2` certificates को operating system के trust store (
[`truststore`](https://pypi.org/project/truststore/) के ज़रिए) से verify करता है, किसी bundled CA list से नहीं। ऐसे environment में जहाँ
काम का system CA store न हो (कुछ minimal containers), standard `SSL_CERT_FILE`/`SSL_CERT_DIR`
environment variables set करें या अपने `httpx2.AsyncClient` को explicit `verify=ssl_context` पास करें
(पृष्ठभूमि
[`httpx` और `httpx-sse` की जगह `httpx2`](../migration.md#httpx-and-httpx-sse-replaced-by-httpx2) में है)।

### बड़े SSE events {#larger-sse-events}

जब server कोई बड़ा tool result या notification एक ही SSE event में भेजता हो, तब `max_sse_event_size` पास करें:

```python title="client.py" hl_lines="6-9"
--8<-- "docs_src/client_transports/tutorial005.py"
```

default हर event के लिए 1 MiB है, जिसे event के parse होने से पहले bytes में नापा जाता है। यह सीमा
POST responses, GET stream और resume हुए streams पर लागू होती है। POST response या resume हुए
stream में सीमा से बड़ा event उस request को SSE error के साथ fail कर देता है। background GET stream पर client
error को log करता है और stream को retry करता है। जब server पर भरोसा हो और बड़े events चाहिए हों, तो यह सीमा हटाने के लिए
`max_sse_event_size=None` set करें। JSON responses पर इसका असर नहीं पड़ता। अगर आप `ClientSessionGroup` इस्तेमाल करते हैं, तो
यही option `StreamableHttpParameters` पर set करें।

!!! warning
    `streamable_http_client` पहले `headers=` और `timeout=` सीधे लेता था। अब नहीं लेता:
    इसके parameters `url`, `http_client`, `terminate_on_close`, `max_sse_event_size` और
    [`keep_open_on_network_error`](index.md#network-errors) हैं। आदत से `headers=` लिख दें तो यह मिलता है:

    ```text
    TypeError: streamable_http_client() got an unexpected keyword argument 'headers'
    ```

    headers, authentication, proxies और timeouts उसी एक `httpx2.AsyncClient` पर रहते हैं जो आप पास करते हैं।
    `max_sse_event_size` इसके बजाय MCP transport के SSE readers पर लागू होता है।

!!! info
    `httpx2` जानी-पहचानी `httpx` API ही रखता है, इसलिए अगर आप `httpx` जानते हैं तो यहाँ auth,
    proxies, event hooks, retries और connection limits कैसे करने हैं, यह आप पहले से जानते हैं। SDK न ऊपर से कुछ जोड़ता है, न कुछ
    हटाता है, सिवाय [redirect handling](#redirects) के। OAuth भी यहीं जुड़ता है:
    `httpx2.AsyncClient(auth=BrowserAuth(...))`। वह पूरा flow **[OAuth](oauth.md)** में है।

### हर user के लिए अलग token {#a-different-token-for-each-user}

जब आपका application कई users की तरफ़ से किसी server को call करता हो, तो हर user को उसका अपना `Client` दें। वे फिर भी एक ही **connection pool**, यानी `httpx2.AsyncHTTPTransport`, share कर सकते हैं:

```python title="client.py" hl_lines="9-10 17"
--8<-- "docs_src/client_transports/tutorial006.py"
```

Alice की requests में Alice का token जाता है और Bob की requests में Bob का। हर नए `Client` के लिए कुछ requests अलग से लगती हैं, इसलिए जब तक उस user की calls बाकी हों, उसे खुला रखें। ये tokens पाने और refresh करने के लिए **[कई users के लिए OAuth](oauth-many-users.md)** देखें।

* यहाँ `async with` **pool** पर लगता है, हर `httpx2.AsyncClient` पर नहीं। किसी भी `httpx2.AsyncClient` को बंद करने पर shared pool बंद हो जाता है, जिससे हर user की calls बीच में रुक जाती हैं।
* `verify=`, `proxy=` और `limits=` pool पर लगते हैं। `transport=` देने पर `httpx2` `HTTP_PROXY` और `HTTPS_PROXY` को अनदेखा कर देता है, इसलिए ज़रूरत हो तो `proxy=` खुद पास करें।
* 2026 से पहले का server हर connected `Client` के लिए एक connection खुला रख सकता है, इसलिए उदाहरण में pool की 100 connections वाली default सीमा हटा दी गई है।

!!! warning
    एक ही shared `Client` पर tokens की अदला-बदली न करें। उसमें एक ही **[cache](caching.md)** होता है, और cache
    headers नहीं देखता: Alice के लिए पढ़ा गया resource Bob को मिल सकता है।

### हर request के लिए अलग headers {#per-request-headers}

जिस header की value एक call से दूसरी call में बदलती है, जैसे correlation ID, उसकी value `ContextVar` में रखें और उसे **request hook** से जोड़ें:

```python title="client.py" hl_lines="9 12-14 18 24"
--8<-- "docs_src/client_transports/tutorial007.py"
```

hook को **call करने वाले task** के context variables दिखते हैं। दोनों orders एक ही `Client` share करते हैं, और हर order अपना `X-Correlation-ID` भेजता है। अगर आपका web framework पहले से किसी `ContextVar` में request ID रखता है, तो उसी को पढ़ें।

!!! tip
    अगर value सिर्फ़ MCP server को चाहिए, तो header की ज़रूरत नहीं है। call में
    `meta={"com.example/order": "order-1"}` पास करें, और handler को यह value
    `ctx.request_context.meta` में मिल जाती है। यह तरीका हर transport पर काम करता है।

### Redirects {#redirects}

transport उसी URL से जुड़ता है जो आपने दिया, और सिर्फ़ उसी origin से।

* जो `307`/`308` redirect उसी scheme, host और port पर रहता है, उसे follow किया जाता है, और उसी host पर `http://` → `https://` को भी। आम `/mcp` → `/mcp/` वाला trailing-slash redirect इसी में आ जाता है।
* कहीं और जाने वाला redirect follow **नहीं** किया जाता। call इस error के साथ fail होती है:

    ```text
    MCPError: Redirect to https://other.example.com/mcp not followed; use that URL as the endpoint if it is the intended server
    ```

    अगर वह URL वही server है जो आप चाहते थे, तो उसे अपने config में डालें। अगर नहीं, तो server या उसके आगे लगा कोई proxy गलत configure है।

यह आपके पास किए गए किसी भी `httpx2.AsyncClient` पर लागू होता है: MCP requests के लिए उसकी `follow_redirects` setting नहीं देखी जाती, किसी भी दिशा में। SDK के OAuth providers अपनी requests पर यही नियम लागू करते हैं।

!!! tip
    `Redirect to http://… not followed: it would downgrade this HTTPS endpoint to plain HTTP` का मतलब है कि
    server किसी ऐसे TLS-terminating proxy के पीछे है जिसके बारे में उसे पता नहीं, और वह `http://` redirects जारी कर रहा है।
    इसे server पर ठीक किया जाता है (**[Deploy & scale](../run/deploy.md#behind-a-tls-terminating-proxy)**),
    या ठीक वही `https://…/` URL इस्तेमाल करके जो message सुझाता है।

### session खत्म करना {#ending-the-session}

`2026-07-28` से पहले के protocol versions पर server आपके client के लिए session बनाए रख सकता है। `async with` block से बाहर निकलने पर वह session `DELETE` request के ज़रिए खत्म हो जाता है।

ऐसा तब भी होता है जब `anyio.fail_after()` जैसा कोई cancel scope block को बीच में रोक दे। उस स्थिति में client ज़्यादा से ज़्यादा 5 सेकंड तक server के जवाब का इंतज़ार करता है।

यह request न भेजनी हो और session खुला छोड़ना हो, तो `streamable_http_client` को `terminate_on_close=False` पास करें।

## stdio {#stdio}

**stdio** server एक subprocess है। client उसे launch करता है, उसके stdin पर JSON-RPC लिखता है और उसके stdout से JSON-RPC पढ़ता है। desktop host आपकी machine पर server इसी तरह चलाता है: host यही code **है**, बस ऊपर एक UI के साथ, और **[असली host से जुड़ें](../get-started/real-host.md)** यही रिश्ता host की तरफ़ से, एक config file के रूप में दिखाता है।

process को `StdioServerParameters` से बताएँ और उसे `Client` को दें:

```python title="client.py" hl_lines="3-7 11"
--8<-- "docs_src/client_transports/tutorial004.py"
```

block में enter करते ही process spawn हो जाता है। बाहर निकलने पर subprocess बंद हो जाता है: stdin बंद, इंतज़ार, और अटका रहे तो kill। आपको उसे खुद कभी साफ़ नहीं करना पड़ता।

child का stderr आपके stderr पर जाता है। उसे कहीं और भेजना हो तो transport खुद `stdio_client` (`mcp` से) के साथ बनाएँ और वही पास करें: `Client(stdio_client(server, errlog=log_file))`।

अगर किसी result में ऐसे bytes हों जो valid UTF-8 नहीं हैं, तो उनकी जगह replacement character (`U+FFFD`) मिलता है। अगर आप चाहते हैं कि इसके बजाय वह call `MCPError` raise करे, तो `StdioServerParameters` पर `encoding_error_handler="strict"` set करें। server कोई दूसरी encoding इस्तेमाल करता हो, तो `encoding` को उसी के हिसाब से set करें।

!!! warning
    child आपका environment inherit **नहीं** करता। उसे एक minimal allow-list मिलती है (POSIX पर `HOME`, `LOGNAME`,
    `PATH`, `SHELL`, `TERM` और `USER`) ताकि ऐसे process में कुछ भी संवेदनशील leak न हो जिसे शायद
    आपने लिखा ही न हो।

    जिस server को API key चाहिए, उसे वह वहाँ नहीं मिलेगी। उसे `env=` से explicitly पास करें; वे
    variables allow-list के ऊपर merge हो जाते हैं। ऊपर `BOOKSHOP_API_KEY` यही कर रहा है।

Windows पर allow-list में `PATH`, `SYSTEMROOT` और `PROGRAMDATA` जैसे system variables होते हैं। Windows में variables के नाम case-insensitive होते हैं, इसलिए `env=` में दिया गया `Path` inherit हुए पूरे `PATH` की जगह ले लेता है।

## Memory में {#in-memory}

test में न कुछ deploy करना है, न कुछ launch करना। server object ही पास करें:

```python hl_lines="14"
--8<-- "docs_src/client_transports/tutorial001.py"
```

न कोई subprocess, न कोई port, न wire पर कोई bytes। client और server एक ही process में दो objects हैं, और call फिर भी असली protocol layer से होकर जाती है: `search_books` ठीक वैसे ही list, validate और invoke होता है जैसे HTTP पर होता। **[Testing](../get-started/testing.md)** पूरा pattern इसी के इर्द-गिर्द बनाता है।

यही रूप embedding API का काम भी करता है: जो application खुद server बनाता है, वह बिना network hop के उसके tools call कर सकता है।

## SSE {#sse}

`mcp.client.sse` का `sse_client(url)` वह HTTP transport है जिसकी जगह Streamable HTTP ने ली। जो server अब भी इसे बोलता है, उससे बात करने के लिए इसे उसी तरह wrap करें, `Client(sse_client("http://localhost:8000/sse"))`, और इस पर कुछ नया न बनाएँ।

server का हर message एक event के रूप में आता है, जिसकी सीमा default रूप से 1 MiB है। इससे बड़ा event आने पर session खत्म हो जाता है: `async with` block `ExceptionGroup` के साथ exit होता है, जिसमें यह सीमा बताने वाला `httpx2.SSEError` होता है।

अगर इससे बड़े results आने की उम्मीद हो, तो `sse_client` को `max_sse_event_size` (bytes में) पास करें। जिस server पर भरोसा हो, उसके लिए `None` देने से सीमा हट जाती है।

`ClientSessionGroup` में सीमा बदलने के लिए वह connection खुद खोलें और उसे [`connect_with_session`](session-groups.md#adding-and-removing-servers) के ज़रिए जोड़ें।

## `Transport` protocol {#the-transport-protocol}

`Client` के लिए ऊपर की सभी चीज़ें एक ही हैं।

**transport** कोई भी async context manager है जो message streams का `(read, write)` जोड़ा yield करता है: औपचारिक रूप से, `mcp.client` का `Transport` protocol। `Client` अपने argument को type से resolve करता है: `str` `streamable_http_client(url)` बन जाता है, `StdioServerParameters` `stdio_client(params)` बन जाता है, server object in-process जुड़ता है, और बाकी सब कुछ सीधे transport के रूप में enter किया जाता है। यही आख़िरी नियम वजह है कि `stdio_client(...)`, `streamable_http_client(...)` और `sse_client(...)` सब उसी एक slot में बैठते हैं, और यही वजह है कि आप अपना खुद का भी लिख सकते हैं।

## सारांश {#recap}

* `Client("http://.../mcp")` (URL) Streamable HTTP पर जुड़ता है, जो production transport है।
* `Client(url, auth=...)` authentication जोड़ता है। headers, proxies और timeouts उस `httpx2.AsyncClient` पर होने चाहिए जो आप `streamable_http_client(url, http_client=...)` को पास करते हैं। कोई `headers=` keyword नहीं है।
* हर SSE event की byte सीमा बदलने के लिए `streamable_http_client(url, max_sse_event_size=...)` इस्तेमाल करें।
* हर user को अपना `Client` मिलता है, और वे एक connection pool share कर सकते हैं। हर request के लिए अलग headers set करने हों, तो `httpx2` का request hook इस्तेमाल करें।
* redirects सिर्फ़ URL के अपने origin के भीतर follow होते हैं (trailing-slash वाला `307`/`308`), और उसी host पर `http`→`https`। बाकी सब `Redirect to … not followed` के साथ fail होता है; final URL configure करें।
* stdio है `Client(StdioServerParameters(...))`। इसे खुद `stdio_client(...)` में सिर्फ़ तब wrap करें जब child का stderr कहीं और भेजना हो।
* subprocess को allow-list वाला environment मिलता है, आपका नहीं; `env=` उसमें जोड़ता है।
* `Client(mcp)` (server object) memory में जुड़ता है। इसे tests में इस्तेमाल करें, या server को उसी application में embed करने के लिए जिसने उसे बनाया।
* transport वह हर चीज़ है जिस पर आप `async with x as (read, write)` कर सकें। जो कुछ server object, URL या `StdioServerParameters` नहीं है, `Client` उसे सीधे उसी protocol को सौंप देता है।
* `Client` बनाने से transport चुना जाता है। `async with` उसे खोलता है।

transport खुल जाने के बाद दोनों पक्षों को protocol version पर सहमत होना होता है। आम तौर पर आपको इस बारे में सोचना ही नहीं पड़ता; जब पड़े, तो **[Protocol versions](../protocol-versions.md)** वह page है।
