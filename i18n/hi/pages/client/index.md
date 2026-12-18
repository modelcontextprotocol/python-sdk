---
translation:
  sections: [ebef1e7a0df854f4, b1aa415b6f2db4b9, f8038e1a3b88c92a, c997859861234b17, 0e844597859e4248, 3a97d9195ddcc92e, 1da08c483e59c141, 84702cc6e0a1fd42, 7f12d8f0741608dd, e93eb763aa5b74ef, 8dee7a31c86ffc5c, fbe03c12d8dab140]
  tool: 1
---
# Client {#the-client}

**`Client`** वह ज़रिया है जिससे Python program किसी MCP server से बात करता है।

यह एक object है जिसका एक ही lifecycle है: इसे बनाएँ, `async with` में enter करें, methods call करें। protocol का हर verb (tools की सूची लेना, किसी tool को call करना, resource पढ़ना, prompt render करना) इस पर एक `async` method है जो typed result लौटाता है।

## आपका पहला client {#your-first-client}

client को बात करने के लिए server चाहिए। इस page का हर उदाहरण इसी Bookshop से connect करता है। इसे `server.py` के नाम से save करें और HTTP पर चलता छोड़ दें:

```python title="server.py"
--8<-- "docs_src/client/tutorial001.py"
```

```console
uv run mcp run server.py --transport streamable-http
```

इससे server `http://localhost:8000/mcp` पर serve होता है। client अपना अलग program है। इसे `client.py` के नाम से save करें और दूसरे terminal में `python client.py` चलाएँ:

```python title="client.py" hl_lines="7-11"
--8<-- "docs_src/client/tutorial001_client.py"
```

* `Client("http://localhost:8000/mcp")` को **URL** दिया गया है, इसलिए यह अभी शुरू किए गए server से Streamable HTTP पर connect करता है।
* `async with` ही **lifecycle** है। इसमें enter करते ही connect और negotiate होता है; बाहर निकलते ही disconnect। कोई `connect()` / `close()` जोड़ी नहीं है, और block खत्म होने के बाद `Client` दोबारा इस्तेमाल नहीं हो सकता।
* block के अंदर connection की जानकारी पहले से सादी properties के रूप में मौजूद है।

### `Client` को क्या दे सकते हैं {#what-you-can-pass-to-client}

`Client` एक positional argument लेता है और उसके type से transport तय करता है:

* URL string (`Client("http://localhost:8000/mcp")`): Streamable HTTP, वह transport जिसके पीछे आप deploy करते हैं। अगर server को token चाहिए, तो `auth=` जोड़ें (**[OAuth](oauth.md)** देखें)।
* `StdioServerParameters`: वह command जो local **subprocess** के रूप में launch होता है, और जिससे उसके stdin और stdout के ज़रिए बात होती है।
* **transport**: कोई भी चीज़ जिसे आप `async with ... as (read, write)` कर सकें, जैसे आपके अपने HTTP client के ऊपर `streamable_http_client(url, http_client=...)`।
* `MCPServer` (या low-level `Server`) instance: **in-process** connect होता है, न subprocess, न port। यह tests के लिए है, और **[Testing](../get-started/testing.md)** इसी पर आगे बढ़ता है।

इस page की बाकी हर चीज़ चारों में एक जैसी है। headers, subprocesses, HTTP timeouts और `Transport` protocol का अपना अलग page है: **[Client transports](transports.md)**।

### connected client पर क्या है {#whats-on-a-connected-client}

चार read-only properties, जो block में enter करते ही भर जाती हैं:

* `client.server_info`: server की पहचान, या `None` अगर 2026 पीढ़ी का server इसे report नहीं करता (python-sdk servers default रूप से करते हैं)। यहाँ `server_info.name` `"Bookshop"` है, और `server_info.version` वही है जो server report करता है।
* `client.server_capabilities`: server क्या कर सकता है (`tools`, `resources`, `prompts`, `completions`, ...)। जो capability server के पास नहीं है वह `None` होती है। जिन capabilities के लिए `ServerCapabilities` में कोई field नहीं है, जैसे MCP Events की `events`, वे `client.server_capabilities.model_extra` में मिलती हैं।
* `client.protocol_version`: वह protocol version जिस पर दोनों पक्ष सहमत हुए। यहाँ यह `"2026-07-28"` है।
* `client.instructions`: server की `instructions=` string, या `None` अगर उसने कोई set नहीं की (**[Server instructions](../servers/tools.md#server-instructions)** देखें)।

आपने कोई protocol version नहीं चुना। default रूप से `Client` server को probe करता है और पुराने servers पर पुराने classic handshake पर लौट आता है, इसलिए एक ही client किसी भी पीढ़ी के server के साथ काम करता है। जब इसे नियंत्रित करने की ज़रूरत हो, पूरी जानकारी **[Protocol versions](../protocol-versions.md)** में है।

!!! tip
    `client.session` अंदर का `ClientSession` है, low-level escape hatch।
    इस page की किसी भी चीज़ के लिए आपको इसकी ज़रूरत नहीं पड़ेगी।

## tools की सूची लेना {#listing-tools}

```python title="client.py" hl_lines="8-13"
--8<-- "docs_src/client/tutorial002.py"
```

`list_tools()` एक `ListToolsResult` लौटाता है; tools `.tools` में हैं। हर एक वह पूरी definition है जो host किसी model को देगा। यह पहला है:

```python
tool.name          # 'search_books'
tool.title         # 'Search the catalog'
tool.description   # 'Search the catalog by title or author.'
```

और `tool.input_schema` वह JSON Schema है जो server ने function के type hints से निकाला:

```json
{
  "type": "object",
  "properties": {
    "query": {"type": "string"},
    "limit": {"default": 10, "type": "integer"}
  },
  "required": ["query"]
}
```

UI को argument form दिखाने के लिए, और model को valid arguments बनाने के लिए, जो कुछ चाहिए वह सब इसी schema में है।

दूसरा tool, `lookup_book`, बिना `title=` के register हुआ था, इसलिए उसका `tool.title` `None` है।

!!! tip
    `title` optional है, इसलिए किसी इंसान को tools दिखाने वाले UI को चुनना पड़ता है: `title` हो तो वही,
    नहीं तो `name`। `from mcp.shared.metadata_utils import get_display_name` ठीक यही करता है,
    tools, resources, resource templates और prompts के लिए।

## tool call करना {#calling-a-tool}

`call_tool(name, arguments)` tool चलाता है और आपको `CallToolResult` वापस देता है।

```python title="client.py" hl_lines="9-16"
--8<-- "docs_src/client/tutorial003.py"
```

server का `lookup_book` एक Pydantic `Book` लौटाता है। client को यह दिखता है:

```python
result.content             # [TextContent(type='text', text='{"title":"Dune","author":"Frank Herbert","year":1965}')]
result.structured_content  # {'title': 'Dune', 'author': 'Frank Herbert', 'year': 1965}
result.is_error            # False
```

एक return value, पढ़ने की तीन चीज़ें। हर एक को पढ़ने वाला अलग है।

### `content`: जो model पढ़ता है {#content-what-the-model-reads}

`content` **content blocks** की एक `list` है, और content block एक union है: `TextContent`, `ImageContent`, `AudioContent`, `ResourceLink`, या `EmbeddedResource`। एक tool कई blocks लौटा सकता है, अलग-अलग तरह के।

इसीलिए `main` `block.text` को छूने से पहले `isinstance(block, TextContent)` से narrow करता है। ध्यान दें कि `isinstance` के बाहर कहीं `.text` नहीं है: type checker इसकी अनुमति नहीं देगा, क्योंकि `ImageContent` में `.data` है, `.text` नहीं। tool आपको क्या भेज सकता है, इस बारे में union ईमानदार है; आपका code भी होना चाहिए।

### `structured_content`: जो आपका application पढ़ता है {#structured_content-what-your-application-reads}

`structured_content` tool की return value JSON के रूप में है, जो tool के declared `output_schema` से मेल खाती है। न string parsing, न अंदाज़ा।

जब दोनों मौजूद हों तो वे जानबूझकर एक ही बात दो बार कहते हैं: `content` model के लिए है, `structured_content` code के लिए। structured वाला हिस्सा कहाँ से आता है, और उसे कैसे नियंत्रित करें, यह **[Structured output](../servers/structured-output.md)** page पर है।

`call_tool` जाँचता है कि `structured_content` `output_schema` से मेल खाता है या नहीं, और मेल न खाने पर `RuntimeError` raise करता है। अगर आपने अभी तक उस tool को list नहीं किया है, तो यह schema लेने के लिए `tools/list` request भेजता है।

यह जाँच और वह request, दोनों छोड़ने के लिए `Client(url, validate_tool_results=False)` इस्तेमाल करें। यह तब काम आता है जब server का schema पुराना हो चुका हो, या जब आप results को सिर्फ़ आगे भेज रहे हों।

### `is_error`: tool fail हुआ या नहीं {#is_error-whether-the-tool-failed}

जो tool raise करता है वह आपके client में raise **नहीं** होता। वह `is_error=True` के साथ एक साधारण result के रूप में लौटता है।

!!! check
    `lookup_book` से `"Solaris"` माँगें (ऐसा title जो catalog में नहीं है) और function
    `ToolError` raise करता है। call फिर भी सामान्य रूप से लौटता है:

    ```python
    result.is_error            # True
    result.content             # [TextContent(type='text', text="Error executing tool lookup_book: No book titled 'Solaris' in the catalog.")]
    result.structured_content  # None
    ```

    `ToolError` का message `content` में पहुँचा, जहाँ **model** उसे पढ़कर दोबारा कोशिश कर सकता है। यह
    जानबूझकर है: tool error बातचीत का हिस्सा है, crash नहीं। (अगर tool किसी और exception से crash
    हुआ होता, तो `content` में सिर्फ़ `Error executing tool lookup_book` लिखा होता।) `structured_content`
    पर भरोसा करने से पहले हमेशा `is_error` देखें।

!!! warning
    `is_error=True` सिर्फ़ आपके अपने `raise` तक सीमित नहीं है। ऐसा tool माँगें जो server के पास है ही नहीं
    (`call_tool("does_not_exist", {})`) और कुछ raise नहीं होता। आपको वही shape वापस मिलता है,
    `is_error=True` और `content` में `Unknown tool: does_not_exist`। `Client` का कोई method
    `MCPError` तब raise करता है जब server result की जगह JSON-RPC **error** से जवाब दे, और
    server कब क्या भेजता है यह **[errors संभालना](../servers/handling-errors.md)** में बताया गया है।

## Resources {#resources}

resource verbs जोड़ियों में आते हैं: सूची लेने के दो तरीके, पढ़ने का एक।

```python title="client.py" hl_lines="9-18"
--8<-- "docs_src/client/tutorial004.py"
```

* `list_resources()` **concrete** resources लौटाता है, जिनका URI तय है। यहाँ: `['catalog://genres']`।
* `list_resource_templates()` **parameterised** वाले लौटाता है। यहाँ: `['catalog://genres/{genre}']`। ये दो अलग सूचियाँ हैं क्योंकि template तब तक पढ़ा नहीं जा सकता जब तक आप उसे भर न दें।
* `read_resource(uri)` एक सादा `str` URI लेता है और दोनों पर काम करता है: `"catalog://genres/poetry"` दें और server उसे template से match कर लेता है।

`read_resource` `contents` लौटाता है, `TextResourceContents` या `BlobResourceContents` की सूची। वही तरीका जो tool content का है: `isinstance` से narrow करें, फिर `.text` (या `.blob`) पढ़ें।

client को यह भी बताया जा सकता है कि कोई resource कब बदला। 2025 पीढ़ी के connections पर यह `subscribe_resource(uri)` / `unsubscribe_resource(uri)` है - methods की ऐसी जोड़ी जिसे `MCPServer` implement नहीं करता, इसलिए 2026-07-28 wire पर (जहाँ ये verbs अब मौजूद नहीं हैं) request का जवाब `-32601`, *Method not found* आता है। 2026 में इसकी जगह `subscriptions/listen` stream है, जिसे `MCPServer` serve **करता है** - वहाँ `server_capabilities.resources.subscribe` `True` है - और उसे `client.listen(...)` से consume करना इस section का **[Subscriptions](subscriptions.md)** page है।

## Prompts {#prompts}

```python title="client.py" hl_lines="8-13"
--8<-- "docs_src/client/tutorial005.py"
```

`list_prompts()` बताता है कि server क्या देता है और हर prompt को क्या चाहिए:

```python
prompt.name        # 'recommend'
prompt.title       # 'Recommend a book'
prompt.arguments   # [PromptArgument(name='genre', required=True)]
```

`get_prompt(name, arguments)` उसे render करता है। arguments dict `str -> str` है: prompt arguments हमेशा strings होते हैं। result `messages` है, `PromptMessage` की सूची, जिनमें हर एक का `role` और एक `content` block है:

```python
message.role     # 'user'
message.content  # TextContent(type='text', text='Recommend one poetry book from the catalog and say why.')
```

host ये messages सीधे model को दे देता है। पूरा feature बस इतना ही है।

## Completions {#completions}

जिस server में completion handler हो वह user के type करते-करते prompt और resource-template arguments autocomplete कर सकता है।

```python title="client.py" hl_lines="9-13"
--8<-- "docs_src/client/tutorial006.py"
```

* `ref` बताता है कि आप **कौन-सा** prompt या template भर रहे हैं: `PromptReference` या `ResourceTemplateReference`।
* `argument` `{"name": ..., "value": ...}` है: argument और user ने अब तक जो type किया है।

जवाब `result.completion.values` में है। `"p"` type करें और server `['poetry']` लौटाता है। server वाला पक्ष, और handler पहले से भरे **बाकी** arguments का इस्तेमाल अपने सुझाव कम करने के लिए कैसे करता है, यह **[Completions](../servers/completions.md)** page पर है।

## Pagination {#pagination}

हर `list_*` method एक `cursor=` keyword लेता है और हर result में `next_cursor` होता है। जब `next_cursor` `None` हो, आपके पास सब कुछ है।

```python title="client.py" hl_lines="7-15"
--8<-- "docs_src/client/tutorial007.py"
```

`list_all_tools` हर server के साथ सही है। `MCPServer` सब कुछ एक ही page में लौटाता है, इसलिए `next_cursor` `None` होता है और loop एक बार चलता है, यही वजह है कि ज़्यादातर code इसे कभी लिखता ही नहीं। जो servers सच में page करते हैं, और cursors जिन नियमों का पालन करते हैं, वे **[Pagination](../advanced/pagination.md)** में हैं।

## Timeouts {#timeouts}

default रूप से call की **कोई समय सीमा नहीं** होती। अगर tool अटक जाए, तो `call_tool` इंतज़ार करता रहता है।

`read_timeout_seconds` से सीमा तय करें:

```python title="client.py" hl_lines="8 10 15"
--8<-- "docs_src/client/tutorial008.py"
```

* `Client` पर यह तय करता है कि हर request अपने response का कितनी देर इंतज़ार करे। यहाँ `30` सेकंड।
* `call_tool` पर यह एक call के लिए उस सीमा की जगह लेता है। search को `120` मिलते हैं।
* समय खत्म होने पर call `RequestTimeoutError` raise करता है, जिसमें `Request 'tools/call' timed out` जैसा message होता है। client इसके बाद भी इस्तेमाल हो सकता है।

progress notifications से timeout reset नहीं होता, इसलिए इसे इतना लंबा रखें कि पूरे call के लिए काफ़ी हो।

timeout होने पर client request को cancel भी करता है, लेकिन हो सकता है tool फिर भी अपना काम पूरा कर ले, इसलिए कुछ बदलने वाले tool को retry करते समय सावधान रहें। server पर क्या होता है, यह **[Cancellation](../handlers/cancellation.md)** में समझाया गया है।

!!! info
    HTTP client का अपना अलग read timeout होता है, जो URL देने पर 300 सेकंड है। server जब भी data भेजता है,
    चाहे keep-alives ही हों, यह reset हो जाता है। अगर आपका server इससे ज़्यादा देर तक बिना कुछ भेजे रह सकता है,
    तो **[अपने `httpx2.AsyncClient`](transports.md#bring-your-own-httpx2asyncclient)** पर `timeout=` भी बढ़ाएँ।

## timeout, connection और session errors {#timeout-connection-and-session-errors}

`RequestTimeoutError` उन तीन exceptions में से एक है जो बताते हैं कि request का क्या हुआ। तीनों `mcp` से import होते हैं:

* `RequestTimeoutError`: `read_timeout_seconds` का समय खत्म हो गया। आप client का इस्तेमाल जारी रख सकते हैं।
* `ConnectionClosedError`: response आने से पहले ही stdio server बंद हो गया, या खुला हुआ SSE stream खत्म हो गया। आप चाहें तो इसे दूसरे [network errors](#network-errors) के लिए भी चालू कर सकते हैं।
* `SessionNotFoundError`: server के पास अब आपका session नहीं है (session सिर्फ़ 2025 पीढ़ी के HTTP connections में होता है), आम तौर पर इसलिए कि server restart हुआ या session expire हो गया। `async with` block से बाहर निकलें और नए `Client` से connect करें।

तीनों `MCPError` की subclasses हैं, इसलिए इन्हें पहले catch करें।

exception की **class** जाँचें, `error.code` नहीं। server अपने errors के लिए भी यही codes इस्तेमाल कर सकता है, और वे errors सादे `MCPError` के रूप में आते हैं।

!!! warning
    response न मिला हो, तब भी हो सकता है कि tool चल चुका हो। सिर्फ़ उसी call को retry करें जिसे दोहराना सुरक्षित हो।

### Network errors {#network-errors}

Streamable HTTP पर connection टूटने या refuse होने से **पूरा client** बंद हो जाता है, सिवाय तब जब server अपना response stream करना शुरू कर चुका हो। `httpx2` का अपना error `ExceptionGroup` के अंदर `async with` block से बाहर आता है, इसलिए उसे block के बाहर `except* httpx2.TransportError` से catch करें।

network error से सिर्फ़ वही call fail हो जिस पर असर पड़ा है, इसके लिए `keep_open_on_network_error=True` दें:

```python title="client.py" hl_lines="10 15"
--8<-- "docs_src/client/tutorial009.py"
```

* call `ConnectionClosedError` raise करता है, जिसके `__cause__` में `httpx2` का error होता है।
* client खुला रहता है। बाकी calls चलते रहते हैं, और आप नए calls भी कर सकते हैं।
* कुछ भी retry नहीं होता। अगर client किसी [callback](callbacks.md) का result न भेज पाए, तो server उसका इंतज़ार करता रहता है, इसलिए [timeout](#timeouts) भी set करें।
* connect न हो पाने पर exception अब भी `async with` से raise होता है। उसे `except* ConnectionClosedError` से catch करें।

अगर आप [transport खुद बनाते हैं](transports.md#bring-your-own-httpx2asyncclient), तो इसके बजाय यह keyword `streamable_http_client` को दें।

## tests में {#in-tests}

इस page की हर `client.py` HTTP के ज़रिए `server.py` तक पहुँची। test में आप network छोड़ देते हैं और `Client` को server object ही दे देते हैं: `from server import mcp`, फिर `Client(mcp)`। न process, न port, और ऊपर का हर method वैसे ही काम करता है।

इसी के लिए एक constructor flag बना है: `Client(mcp, raise_exceptions=True)`। इसका असर सिर्फ़ in-process connections पर होता है, और **[Testing](../get-started/testing.md)** वह page है जो इसे समझाता है और इसके चारों ओर पूरा pattern बनाता है।

## सारांश {#recap}

* `Client(x)` URL string से Streamable HTTP पर connect होता है, `StdioServerParameters` के लिए subprocess launch करता है, transport में सीधे enter करता है, और tests में server object ही ले लेता है।
* `async with` ही पूरा lifecycle है। इसके अंदर `server_capabilities` और `protocol_version` पहले से भरे होते हैं; server दे तो `server_info` और `instructions` भी।
* `list_tools()` आपको हर tool का `name`, `title`, `description` और `input_schema` देता है।
* `call_tool()` model के लिए `content`, आपके code के लिए `structured_content`, और `is_error` लौटाता है। raise करने वाला tool एक result है, exception नहीं।
* `content` block types का union है; पढ़ने से पहले `isinstance` से narrow करें।
* `list_resources` / `list_resource_templates` / `read_resource`, `list_prompts` / `get_prompt`, और `complete` बाकी verbs पूरे करते हैं।
* हर `list_*` `cursor=` लेता है; `next_cursor` के `None` होने तक loop करें।
* जब तक आप `Client` पर या किसी एक `call_tool` पर `read_timeout_seconds` set न करें, call की कोई समय सीमा नहीं होती।
* `RequestTimeoutError`, `ConnectionClosedError` और `SessionNotFoundError`, तीनों `MCPError` की subclasses हैं, इसलिए इन्हें `MCPError` से पहले catch करें।
* `keep_open_on_network_error=True` देने पर network error से client बंद होने के बजाय सिर्फ़ एक call fail होता है।

server *client* से जो चीज़ें माँग सकता है, और आप उनका जवाब कैसे देते हैं, वह **[Client callbacks](callbacks.md)** है।
