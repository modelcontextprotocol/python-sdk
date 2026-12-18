---
translation:
  sections: [0eaf37e097c20322, a6f7c72e30945644, ff99fab46ad6ec90, 6fd69059c55b635a, d48f63011585c294, a49f73607ba7d060]
  tool: 1
---
# कई users के लिए OAuth {#oauth-for-many-users}

web application कई लोगों की ओर से MCP servers से जुड़ता है, और उनमें से हर किसी के अपने tokens होते हैं।

**`OAuthApp`** इन tokens को हासिल करता है, store करता है और refresh करता है। इसे एक ही बार बनाएँ, और हर user और हर MCP server के लिए इस्तेमाल करें।

अगर आपके script या CLI का एक ही user है, तो इसकी जगह **[OAuth](oauth.md)** देखें।

## Web application {#a-web-application}

आपके application को दो routes चाहिए। इस उदाहरण में `tools` MCP server को call करता है, या अगर user को पहले authorize करना हो तो link लौटाता है। इसके बाद user का browser `callback` पर वापस आता है।

उदाहरण में Starlette इस्तेमाल हुआ है, लेकिन `OAuthApp` किसी web framework पर निर्भर नहीं है। `signed_in` की जगह अपने application के sessions इस्तेमाल करें।

```python title="app.py" hl_lines="15-19 31 35-37 44"
--8<-- "docs_src/oauth_many_users/tutorial001.py"
```

1. `oauth.auth()` से **`UserAuth`** मिलता है, जो एक user का access token एक MCP server को भेजता है। हर user को उसका अपना `Client` दें।
2. अगर user के पास इस्तेमाल करने लायक tokens नहीं हैं, या उसे और scopes चाहिए, तो request `AuthorizationRequiredError` raise करती है।
3. `error.start_authorization()` एक object लौटाता है, जिसमें वह `url` होता है जहाँ user आपके application को मंज़ूरी देता है। यह URL एक ही बार काम करता है और 30 मिनट बाद expire हो जाता है। इसे link के रूप में दिखाएँ, या अपने frontend से खुलवाएँ। **response में इस पर redirect न करें।** यह URL MCP server चुनता है, इसलिए ऐसा करने पर आपका route [open redirect](https://datatracker.ietf.org/doc/html/rfc9700#section-4.11.1) बन जाएगा।
4. authorization server browser को आपके `redirect_uri` पर भेजता है, जिसमें [`{issuer_hash}`](oauth.md#redirect-uris) भरा होता है। वहाँ `finish_authorization()` tokens हासिल करके उन्हें store करता है।

`data` एक optional dictionary है जिसमें आपकी अपनी JSON values होती हैं, और ये `result.data` के रूप में वापस मिलती हैं। उदाहरण में इसका इस्तेमाल यह याद रखने के लिए हुआ है कि किस page पर लौटना है।

user के sign in करने के दौरान किसी request या task का चलते रहना ज़रूरी नहीं है। pending authorization **store** में रहता है, इसलिए उसी store को इस्तेमाल करने वाला कोई भी process callback संभाल सकता है। हर process को एक ही [encryption key](oauth.md#the-encryption-key) दें।

!!! warning
    `user_id` और `session_id` अपने session से लें, URL से कभी न लें। SDK इन्हीं से
    जाँचता है कि authorization पूरा करने वाला browser वही है जिसने उसे शुरू किया था।

`OAuthApp` वही `client_metadata_url` और `server_settings` लेता है जो `BrowserAuth` लेता है। [client ID पाना](oauth.md#getting-a-client-id) देखें, और बाकी exceptions के लिए [errors संभालना](oauth.md#handling-errors) देखें।

## connect और disconnect करना {#connecting-and-disconnecting}

settings page पर आम तौर पर हर MCP server के लिए एक button होता है। `oauth.auth()` से मिले `UserAuth` में status दिखाने, connect करने और disconnect करने के methods हैं:

```python title="settings.py" hl_lines="7 12 17"
--8<-- "docs_src/oauth_many_users/tutorial002.py"
```

* `status()` सिर्फ़ store पढ़ता है, इसलिए जब तक कोई refresh fail न हो, यह नहीं बता सकता कि token revoke हो चुका है। `"expired"` का मतलब है कि tokens refresh नहीं हो सकते और user को फिर से authorize करना होगा।
* `start_authorization()` किसी request के fail होने का इंतज़ार किए बिना flow शुरू कर देता है। redirect करने के बजाय इसका URL page को लौटाएँ। browser उसी callback route पर वापस आता है।
* `delete_tokens()` tokens हटा देता है और authorization server से उन्हें revoke करने को कहता है।

जब किसी request को और scopes की ज़रूरत होती है, तो MCP server उनकी सूची **challenge** में देता है, जिसे SDK store नहीं करता। बाद में Reconnect button से ये scopes माँगने के लिए `AuthorizationRequiredError` का `challenge` (जो Pydantic model है) अपने server पर save करें, और `auth.start_authorization(challenge, session_id=...)` call करें।

अगर किसी user के एक ही MCP server पर कई accounts हैं, तो हर एक को label दें: `oauth.auth(url, user_id=user_id, account="work")`। हर account के अपने tokens होते हैं।

## store लिखना {#writing-a-store}

`FileOAuthStore` एक ही machine पर चलने वाले processes के लिए काम करता है। कई machines हों, तो tokens अपने database में रखें।

**`OAuthStore`** strings के लिए key-value store है। इन दो async methods वाली class लिखें, और उसका instance `store=` में pass करें:

* `get(key)` सबसे नई value लौटाता है, या value मौजूद न होने या expire हो जाने पर `None` लौटाता है। इसे cache या replica से न पढ़ें।
* `compare_and_set(key, expected, value, ttl)` सिर्फ़ तभी `value` लिखता है जब उस समय `get` का नतीजा `expected` हो, और लौटाता है कि उसने लिखा या नहीं। `value` अगर `None` हो, तो key हट जाती है। `ttl` बताता है कि वह कितने seconds बाद expire होगी, और अगर उसे कभी expire नहीं होना है तो यह `None` होता है।

यह उदाहरण values को SQL table में `str(key)` के तहत रखता है। `fetch_value` आपको देना है। यह function आपकी database library से एक statement चलाता है, commit करता है, और नतीजे में मिली इकलौती value या `None` लौटाता है:

```python title="store.py" hl_lines="27 30"
--8<-- "docs_src/oauth_many_users/tutorial003.py"
```

तुलना करने और लिखने का पूरा काम **atomic** होना ज़रूरी है, ताकि किसी user के tokens एक समय में एक ही process refresh करे। उदाहरण सिर्फ़ तभी लिखता है जब पढ़ने के बाद से row में कोई बदलाव न हुआ हो।

values में tokens होते हैं, और SDK उन्हें बिना encrypt किए आपके store को देता है, इसलिए उदाहरण उन्हें encrypt करता है। `Fernet.generate_key()` से encryption key एक बार बनाएँ, और हर process को वही key दें। एक ही value को दो बार encrypt करने पर अलग-अलग नतीजे मिलते हैं, इसलिए `expected` की तुलना decrypt की गई value से करें।

expired rows को समय-समय पर हटाते रहें।

## जिन servers पर आपको भरोसा नहीं {#servers-you-dont-trust}

अगर users अपने MCP servers खुद जोड़ सकते हैं, तो वे servers तय करते हैं कि आपका application किन URL पर requests भेजेगा। इन requests को ऐसे **egress proxy** के ज़रिए भेजें जो private addresses को block करता हो:

```python title="app.py" hl_lines="16 22"
--8<-- "docs_src/oauth_many_users/tutorial004.py"
```

दोनों HTTP clients पर proxy set करें: एक को `OAuthApp` OAuth requests के लिए इस्तेमाल करता है, और दूसरे को transport MCP requests के लिए।

proxy इस पर कोई रोक नहीं लगाता कि server कौन-से tokens माँग सकता है। इसके लिए [MCP server क्या चुनता है](oauth.md#what-the-mcp-server-chooses) देखें।

## सारांश {#recap}

* एक `OAuthApp` बनाएँ, और हर user और MCP server के लिए `oauth.auth(url, user_id=...)` call करें।
* `AuthorizationRequiredError` को catch करें, और user को `start_authorization()` से मिले URL का link दिखाएँ।
* अपने redirect URI पर `finish_authorization()` call करें, और उसे अपने sign-in से मिले user और session दें।
* `status()` बताता है कि user connected है या नहीं, और `delete_tokens()` उसे disconnect करता है।
* store में दो methods होने ज़रूरी हैं: `get` और atomic `compare_and_set`।
* अगर users अपने servers खुद जोड़ते हैं, तो egress proxy इस्तेमाल करें।

server या customer के हिसाब से बदलने वाली settings के लिए **[OAuth को customise करना](oauth-customising.md)** देखें।
