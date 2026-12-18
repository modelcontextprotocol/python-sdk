---
translation:
  sections: [250244bd99956dd0, 17baf110c2a74b9f, f32a14a47df5f5d1, 69317aad2e630b7d, 418dff7bf30b8c2a, 181a6bc60dfc8144, 13bd03950c0a212b, 4805db0d6c48fb0b]
  tool: 1
---
# OAuth {#oauth}

सुरक्षित MCP server तब तक जवाब में `401 Unauthorized` देता है, जब तक आप उसे **access token** नहीं भेजते।

`Client` को `auth=` दें, फिर token का काम SDK खुद संभाल लेता है। उसमें क्या देना है, यह इस पर निर्भर है कि आप क्या बना रहे हैं:

| आपके पास क्या है | क्या इस्तेमाल करें |
| --- | --- |
| script, CLI या desktop application, जिसमें कोई व्यक्ति sign in करेगा | [`BrowserAuth`](#signing-in-with-a-browser) |
| service, जिसके अपने credentials हैं | [`ClientCredentialsAuth`](#machine-to-machine) |
| कहीं और से मिला token | [`BearerAuth`](#a-token-you-already-have) |
| कई users वाला web application | [`OAuthApp`](oauth-many-users.md) |

यह page client side के बारे में है। अपने server को सुरक्षित करने के लिए **[Authorization](../run/authorization.md)** देखें।

## browser से sign in करना {#signing-in-with-a-browser}

```python title="client.py" hl_lines="8-9"
--8<-- "docs_src/oauth/tutorial001.py"
```

`"Bookshop Agent"` आपके application का नाम है, जो user को मंज़ूरी देते समय दिख सकता है।

जब MCP server जवाब में `401` देता है, तो `BrowserAuth`:

1. **authorization server** का पता लगाता है, जो उस MCP server के लिए tokens जारी करता है।
2. उस पर आपका application register करता है।
3. user का browser खोलता है और local port पर उसकी मंज़ूरी का इंतज़ार करता है।
4. tokens लेता है और आपकी request दोबारा भेजता है।

इसके बाद यह ज़रूरत पड़ने पर access token refresh करता रहता है। अगर tokens अब refresh न हो सकें, या किसी request को और **scopes** (अनुमतियाँ, जैसे `books:read`) चाहिए हों, तो browser फिर से खुलता है। अगर user पिछले पाँच मिनट में उस MCP server पर पाँच बार sign in कर चुका है, तो इसके बजाय request `OAuthError` raise करती है।

!!! tip
    `Client` सिर्फ़ URL के साथ ही `auth=` लेता है। अगर आप
    [अपना HTTP client इस्तेमाल करते हैं](transports.md#bring-your-own-httpx2asyncclient), तो वही
    object उस HTTP client को दें: `httpx2.AsyncClient(auth=auth)`। OAuth requests अलग HTTP
    client इस्तेमाल करती हैं, इसलिए proxy या private CA की ज़रूरत हो तो `BrowserAuth` को
    `http_client_factory=lambda: httpx2.AsyncClient(...)` भी दें।

### sign in बनाए रखना {#staying-signed-in}

default रूप से tokens memory में रखे जाते हैं, इसलिए user को हर run में sign in करना पड़ता है। उन्हें एक run से अगले run तक बनाए रखने के लिए **store** दें:

```python title="client.py" hl_lines="8-9 19"
--8<-- "docs_src/oauth/tutorial002.py"
```

* `FileOAuthStore` tokens को encrypt करके उस directory की एक file में रखता है। कई processes इसे साझा कर सकते हैं।
* हर MCP server URL को अपने अलग tokens मिलते हैं, इसलिए सभी servers के लिए एक ही `BrowserAuth` काफ़ी है।
* `for_server()` ऐसा object लौटाता है जो एक server के tokens संभालता है। इसका `authorize()` user को तुरंत sign in कराता है। इसका `delete_tokens()` tokens हटाता है और authorization server से उन्हें revoke करने को कहता है।

tokens कहीं और रखने हों, तो [अपना store लिखें](oauth-many-users.md#writing-a-store)।

### Encryption key {#the-encryption-key}

`secrets.token_hex(32)` से key एक बार बनाएँ, और उसे अपने code और store की directory से बाहर रखें। server पर या container में उसे `os.environ[...]` से पढ़ें। `os.environ.get()` इस्तेमाल न करें, क्योंकि `None` से encryption बंद हो जाता है।

CLI या desktop application में पहले run पर key बनाएँ और उसे operating system के keychain में रखें। यह उदाहरण [`keyring`](https://pypi.org/project/keyring/) package इस्तेमाल करता है, जिसे अलग से install करना होता है:

```python title="store.py"
import secrets

import keyring

from mcp.client.oauth import FileOAuthStore

key = keyring.get_password("bookshop", "store-key")
if key is None:
    key = secrets.token_hex(32)
    keyring.set_password("bookshop", "store-key", key)

store = FileOAuthStore("~/.bookshop", encryption_key=key)
```

जिस machine पर keychain नहीं है, उस पर `keyring` error raise करता है, इसलिए वहाँ environment variable इस्तेमाल करें।

key जोड़ने, बदलने या खो देने पर users को दोबारा sign in करना पड़ता है। पुरानी file हटा दें, क्योंकि store उसमें रखे tokens को न पढ़ सकता है, न revoke कर सकता है।

tokens को बिना encrypt किए रखने के लिए `encryption_key=None` दें। तब जिसके पास भी file की copy हो, वह उन्हें इस्तेमाल कर सकता है।

## client ID पाना {#getting-a-client-id}

authorization server आपके application को उसकी **client ID** से पहचानता है। जब user पहली बार sign in करता है, तब SDK default रूप से Dynamic Client Registration के ज़रिए यह ID माँगता है। इसमें किसी setup की ज़रूरत नहीं होती, लेकिन हर authorization server इसकी अनुमति नहीं देता, इसलिए दो और तरीके हैं: [Client ID Metadata Document](#a-client-id-metadata-document) publish करें, या [खुद register करें](#a-pre-registered-client)। दोनों के लिए अपना redirect URI पता होना ज़रूरी है।

### Redirect URI {#redirect-uris}

user की मंज़ूरी के बाद authorization server उसके browser को एक code के साथ आपके **redirect URI** पर भेजता है, और SDK उस code के बदले tokens लेता है। SDK को यह पता होना ज़रूरी है कि code किस authorization server ने जारी किया, ताकि वह code सिर्फ़ उसी server को भेजे ([RFC 9700](https://datatracker.ietf.org/doc/html/rfc9700#section-4.4.2))।

इसीलिए `redirect_uri` के path में **`{issuer_hash}`** placeholder होना ज़रूरी है। SDK इसकी जगह **issuer** का hash रख देता है, यानी उस URL का जिससे authorization server की पहचान होती है। default रूप से `BrowserAuth` किसी खाली port पर `http://127.0.0.1/{issuer_hash}/callback` इस्तेमाल करता है।

### Client ID Metadata Document {#a-client-id-metadata-document}

MCP specification में इसी तरीके की सलाह दी गई है और Dynamic Client Registration को deprecated बताया गया है। आप किसी HTTPS URL पर अपने application के बारे में JSON document publish करते हैं, और वही URL आपकी client ID है:

```json title="https://app.example.com/client.json"
{
  "client_id": "https://app.example.com/client.json",
  "client_name": "Bookshop Agent",
  "application_type": "native",
  "redirect_uris": ["http://127.0.0.1/cimd/callback"],
  "grant_types": ["authorization_code", "refresh_token"],
  "token_endpoint_auth_method": "none"
}
```

`redirect_uris` में `{issuer_hash}` की जगह `cimd` लिखें। हर authorization server उसी URI पर redirect करता है, इसलिए हर एक को `iss` parameter जोड़कर अपनी पहचान बतानी होती है ([RFC 9207](https://datatracker.ietf.org/doc/html/rfc9207))।

document का URL `client_metadata_url` में दें:

```python title="client.py" hl_lines="8"
--8<-- "docs_src/oauth/tutorial003.py"
```

SDK इसे उन authorization servers के साथ इस्तेमाल करता है जो Client ID Metadata Documents और `iss` parameter को support करते हैं, और बाकी पर dynamic registration करता है।

### पहले से register किया गया client {#a-pre-registered-client}

कुछ authorization servers पर application खुद register करना पड़ता है। उन्हें hash भरकर अपना redirect URI दें। **`issuer_hash()`** यह hash लौटाता है:

```python
from mcp.client.oauth import issuer_hash

value = issuer_hash("https://auth.example.com")
print(f"http://127.0.0.1:3030/{value}/callback")
```

फिर मिली हुई client ID को **`ServerSettings`** में डालें, जिसमें एक MCP server के लिए आपके options रहते हैं:

```python title="client.py" hl_lines="9-13"
--8<-- "docs_src/oauth/tutorial004.py"
```

* `issuer` वह authorization server है जिस पर आपने register किया था। अगर MCP server कोई दूसरा इस्तेमाल करता है, तो `OAuthError` मिलता है।
* `redirect_uri` वही है जो आपने register किया था, बस hash की जगह `{issuer_hash}` लिखा है। `BrowserAuth` खाली port चुनने के बजाय वहीं listen करता है।
* अगर आपको secret मिला है, तो `RegisteredClient` में `client_secret=` जोड़ें, और पता हो तो `token_endpoint_auth_method=` भी।

### तय redirect URI {#a-fixed-redirect-uri}

अगर आप register किया हुआ URI बदल नहीं सकते, या authorization server सिर्फ़ कुछ खास paths की अनुमति देता है, तो उस MCP server के `ServerSettings` में `redirect_uri` और **`allow_fixed_redirect_uri=True`** set करें। इस option से SDK आपका Client ID Metadata Document ऐसे authorization server के साथ भी इस्तेमाल कर पाता है जो `iss` को support नहीं करता। इसे सिर्फ़ भरोसेमंद MCP server के लिए set करें, क्योंकि हो सकता है SDK यह न पहचान पाए कि code किस authorization server ने जारी किया।

## Machine to machine {#machine-to-machine}

हर रात चलने वाले job में sign in करने वाला कोई नहीं होता। वह अपनी client ID और secret के साथ **client credentials** grant इस्तेमाल करता है:

```python title="client.py" hl_lines="10-16"
--8<-- "docs_src/oauth/tutorial005.py"
```

`issuer` वह authorization server है जिसने आपको ये credentials दिए हैं। SDK उसी से access token लेता है, भले ही MCP server कोई दूसरा authorization server बताए, और token expire होने पर उसे बदल देता है।

अगर client के पास secret की जगह private key है, तो [`assertion_provider` दें](oauth-migration.md#with-a-private-key)।

हर MCP server के लिए एक `ClientCredentialsAuth` बनाएँ, और सिर्फ़ वही `scopes` लिखें जिनकी उसे ज़रूरत है। MCP server जो scopes माँगता है, SDK उन्हें नहीं जोड़ता, क्योंकि उन्हें मंज़ूरी देने के लिए कोई user नहीं है।

token का **resource** वह URL है जहाँ वह मान्य होता है। SDK सिर्फ़ MCP server के URL के लिए token माँगता है। अगर server के metadata में कोई दूसरा resource है, जैसे उसका origin (`https://mcp.example.com`), तो `OAuthError` मिलता है। अगर उस origin पर कोई दूसरा अपना server नहीं चलाता, तो आप `resource=` में origin दे सकते हैं।

## पहले से मौजूद token {#a-token-you-already-have}

API key या personal access token के लिए `BearerAuth` इस्तेमाल करें:

```python title="client.py" hl_lines="8"
--8<-- "docs_src/oauth/tutorial006.py"
```

यह हर request के साथ `Authorization: Bearer <token>` भेजता है, और server उसे अस्वीकार कर दे तो `AuthorizationRequiredError` raise करता है। जब तक आप `allow_insecure_http=True` न दें, URL में HTTPS या loopback address होना ज़रूरी है।

अगर token समय के साथ बदलता है, तो उसे लौटाने वाला async function दें। SDK हर request से पहले उस function को call करता है।

## errors संभालना {#handling-errors}

authorization fail होने पर **`OAuthError`** मिलता है। साधारण `except` इसे पकड़ लेता है, चाहे वह `async with Client(...)` के अंदर हो या बाहर:

```python title="client.py" hl_lines="10-11"
--8<-- "docs_src/oauth/tutorial007.py"
```

`error.reason` वजह बताने वाला छोटा नाम है। अगर user मना कर दे, तो यह code `Could not sign in: access_denied` print करता है। [`OAuthError` reference](../api/mcp/client/oauth/index.md#mcp.client.oauth.OAuthError) में उन values की सूची है जिन पर आपका code भरोसा कर सकता है।

`OAuthError` से सिर्फ़ मौजूदा request fail होती है, इसलिए जुड़ा हुआ `Client` खुला रहता है। चार subclasses बताती हैं कि आगे क्या करना है:

| Exception | क्या हुआ | क्या करें |
| --- | --- | --- |
| `AuthorizationRequiredError` | इस्तेमाल के लायक कोई token नहीं है, या उसे और scopes चाहिए। | user से authorize करने को कहें। `BrowserAuth` यह खुद कर देता है। |
| `AuthorizationFailedError` | user ने मना कर दिया, या sign in पूरा नहीं हुआ। | फिर से शुरू करने का विकल्प दें। |
| `OAuthUnavailableError` | कोई server या आपका store कुछ समय के लिए उपलब्ध नहीं है। | बाद में फिर कोशिश करें। store में रखे tokens बने रहते हैं। |
| `PreRegistrationRequiredError` | SDK को client ID नहीं मिल पाई। | `error.issuer` पर [client पहले से register करें](#a-pre-registered-client)। |

अगर MCP server आपकी request स्वीकार कर चुका हो और उसके बाद authorization fail हो, तो इसके बजाय `ConnectionClosedError` या `RuntimeError` मिलता है। हो सकता है tool पहले ही चल चुका हो, इसलिए फिर कोशिश करने पर वह दो बार चल सकता है। [multi-round-trip call](../handlers/multi-round-trip.md) अपने पहले round के बाद भी `OAuthError` raise कर सकता है, क्योंकि हर round नई request है।

Dynamic Client Registration में, user के दोबारा sign in करने पर SDK आम तौर पर वही client ID इस्तेमाल करता है। वह नया client भी register कर सकता है, जैसे तब, जब MCP server को ऐसा scope चाहिए जिसके साथ पुराना client register नहीं हुआ था, या पिछला sign in पूरा न हुआ हो। हो सकता है 2025 के protocol version वाले MCP server ने आपका session पुरानी client ID से जोड़ रखा हो। ऐसा होने पर request [`SessionNotFoundError`](../troubleshooting.md#sessionnotfounderror-session-not-found) raise करती है और आपको दोबारा connect करना पड़ता है।

## MCP server क्या चुनता है {#what-the-mcp-server-chooses}

user के sign in करने पर MCP server को जो token मिलता है, उसका authorization server, resource और scopes वह खुद चुनता है। आप इनमें से हर एक को सीमित कर सकते हैं:

* **authorization server।** अगर आपको पता है कि MCP server को कौन-सा इस्तेमाल करना चाहिए, तो उसके [`ServerSettings`](oauth-customising.md#settings-for-one-server) में `issuer` set करें।
* **resource**, यानी जहाँ token मान्य होता है। MCP server अपना origin चुन सकता है, जैसे `https://mcp.example.com`। अगर उस origin पर कोई दूसरा भी अपना server चलाता है, तो `resource` में MCP server का URL set करें।
* **scopes।** MCP server अपने `ServerSettings` में दिए गए `scopes` से ज़्यादा माँग सकता है। सीमा तय करने के लिए [`select_scopes` को override करें](oauth-customising.md#changing-a-step)।

!!! warning
    SDK इस पर निर्भर है कि authorization server हर token को उसके `resource` तक सीमित रखे, redirect URI का
    हूबहू मिलान करे और `iss` भेजे। वरना MCP server को ऐसा token मिल सकता है जो दूसरी API के लिए भी मान्य हो।

## सारांश {#recap}

* `Client(url, auth=...)` सुरक्षित server से जुड़ता है।
* `BrowserAuth` किसी व्यक्ति को sign in कराता है। एक run से अगले run तक उसका sign in बनाए रखने के लिए `FileOAuthStore` जोड़ें।
* client ID के लिए SDK पहले आपका `ServerSettings` आज़माता है, फिर Client ID Metadata Document, और फिर Dynamic Client Registration।
* `ClientCredentialsAuth` services के लिए है, और `BearerAuth` उस token के लिए जिसे आप खुद संभालते हैं।
* `OAuthError` या उसकी किसी subclass को पकड़ें।

scopes चुनने या कोई चरण बदलने के लिए **[OAuth को customise करना](oauth-customising.md)** देखें। अगर आपका code `mcp.client.auth` से import करता है, तो **[OAuthClientProvider से migrate करना](oauth-migration.md)** देखें।
