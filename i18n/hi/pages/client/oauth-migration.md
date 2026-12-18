---
translation:
  sections: [5594ce924bb2abd5, 3dbd3d5cbc2b9182, c22912d66c8373fc, a626adceabbeccf1, f50fa93a7896c526, b367f901200b7ce0, fc67a09466450745, ca2b3293fcca6284, 920e6f429a645f41]
  tool: 1
---
# OAuthClientProvider से migrate करना {#migrating-from-oauthclientprovider}

`OAuthClientProvider` और `mcp.client.auth` के बाकी providers deprecated हैं, और उनकी जगह अब **[`mcp.client.oauth`](oauth.md)** है। वे अब भी काम करते हैं, इसलिए आप अपने application के हिस्सों को एक-एक करके migrate कर सकते हैं।

| अगर आप यह इस्तेमाल करते हैं | उसकी जगह |
| --- | --- |
| script, CLI या desktop application में `OAuthClientProvider` | [`BrowserAuth`](#a-cli) |
| web application में `OAuthClientProvider` | [`OAuthApp`](#a-web-application) |
| `ClientCredentialsOAuthProvider` | [`ClientCredentialsAuth`](#a-background-job) |
| `PrivateKeyJWTOAuthProvider` | [`assertion_provider` के साथ `ClientCredentialsAuth`](#with-a-private-key) |
| `IdentityAssertionOAuthProvider` | [`jwt_bearer` के साथ `OAuthApp`](#identity-assertion) |

`OAuthClientProvider` को बदलने के बाद, अगर आप users के [tokens copy](#keeping-users-signed-in) नहीं करते, तो हर user को एक बार फिर sign in करना होगा। दोनों ही स्थितियों में, आखिर में वे tokens हटा दें जो आपके `TokenStorage` ने save किए थे।

## CLI {#a-cli}

यह CLI किताबों की दुकान में search करता है, और user के tokens को अगले run के लिए save रखता है:

```python title="cli.py (before)"
--8<-- "docs_src/oauth_migration/tutorial001.py"
```

provider और उसके दोनों handlers की जगह **`BrowserAuth`**, और अपनी storage class की जगह **`FileOAuthStore`** इस्तेमाल करें:

```python title="cli.py (after)" hl_lines="10-12"
--8<-- "docs_src/oauth_migration/tutorial002.py"
```

* `BrowserAuth` browser खोलता है और redirect के लिए listen करता है। अगर आपने local callback server लिखा था, तो उसे हटा दें।
* `FileOAuthStore` tokens को encrypt करता है। key बनाने और उसे user के keychain में रखने का तरीका [encryption key](oauth.md#the-encryption-key) में बताया गया है।
* अगर CLI SSH पर चलता है, तो आप [पहले की तरह user से URL paste करवा सकते हैं](oauth-customising.md#your-own-sign-in-interface)।

## Web application {#a-web-application}

यह chat assistant कई users के लिए किताबों की दुकान में search करता है। `Chat` की जगह अपने application की session class इस्तेमाल करें।

`OAuthClientProvider` के साथ, user के sign in करने तक search रुका रहता है, इसलिए callback का उसी process तक पहुँचना ज़रूरी है:

```python title="assistant.py (before)"
--8<-- "docs_src/oauth_migration/tutorial003.py"
```

**`OAuthApp`** के साथ, search इंतज़ार करने के बजाय `AuthorizationRequiredError` raise करता है। आप link भेजते हैं, और callback के बाद search दोबारा चलाते हैं:

```python title="assistant.py (after)" hl_lines="9-13 24 28-33 41-45 49-50"
--8<-- "docs_src/oauth_migration/tutorial004.py"
```

* पहले हर user के लिए अलग provider और `TokenStorage` होता था, अब उनकी जगह एक `OAuthApp` और एक store है। tokens को अपने database में रखने के लिए [`OAuthStore` लिखें](oauth-many-users.md#writing-a-store)।
* store share करने वाला कोई भी process callback संभाल सकता है। जो `data` आप `start_authorization()` को pass करते हैं, वह `result.data` के रूप में वापस मिलता है।
* अगर user callback page को reload करता है, तो `result.repeated` true होता है। इसे जाँचें ताकि tool दो बार न चले।
* अब redirect URI के path में [`{issuer_hash}`](oauth.md#redirect-uris) होना ज़रूरी है। SDK हर authorization server के लिए इसमें अलग value भरता है, इसलिए अपने callback route में इसे path parameter बनाएँ।
* authorization URL पर redirect करने के बजाय उसे link के रूप में दिखाएँ, क्योंकि उस URL को MCP server चुनता है।

routes समेत पूरा application **[कई users के लिए OAuth](oauth-many-users.md)** में है।

## Background job {#a-background-job}

हर रात चलने वाला यह job बताता है कि कौन-सी किताबें stock में नहीं हैं। इसकी अपनी client ID और अपना secret है:

```python title="job.py (before)"
--8<-- "docs_src/oauth_migration/tutorial005.py"
```

provider की जगह **`ClientCredentialsAuth`** इस्तेमाल करें, जो अपना token memory में रखता है:

```python title="job.py (after)" hl_lines="10-17"
--8<-- "docs_src/oauth_migration/tutorial006.py"
```

* `issuer` उस authorization server का URL है जिसने आपको client ID दी थी। `scopes` उन अनुमतियों की सूची है जिनकी job को ज़रूरत है। पुराना provider इन्हें MCP server से लेता था।
* अगर आप `token_endpoint_auth_method` pass करते थे, तो उसे हटा दें। SDK खुद method चुनता है।
* SDK `SERVER_URL` के लिए token माँगता है। अगर MCP server को किसी दूसरे URL का token चाहिए, तो आपको `OAuthError` मिलता है। देखें कि [`resource` कब pass करना है](oauth.md#machine-to-machine)।

### private key के साथ {#with-a-private-key}

`ClientCredentialsAuth` अब `PrivateKeyJWTOAuthProvider` की जगह भी लेता है। secret के बजाय अपना मौजूदा `assertion_provider` pass करें:

```python title="auth.py" hl_lines="11"
--8<-- "docs_src/oauth_migration/tutorial007.py"
```

`SignedJWTParameters` और `static_assertion_provider` deprecated नहीं हैं।

## Identity assertion {#identity-assertion}

**[Identity assertion](identity-assertion.md)** के लिए, `IdentityAssertionOAuthProvider` की जगह **`jwt_bearer`** grant वाला `OAuthApp` इस्तेमाल करें:

```python title="auth.py" hl_lines="13-14 25-27"
--8<-- "docs_src/oauth_migration/tutorial008.py"
```

* `get_assertion` आपके `assertion_provider` की जगह लेता है। audience को `context.issuer` से और resource को `context.resource` से पढ़ें।
* `OAuthApp` एक ही बार बनाएँ। हर user के लिए, `Client` को `auth` के रूप में `oauth.auth(SERVER_URL, user_id=...)` pass करें।
* अपनी ज़रूरत का हर scope लिखें, क्योंकि MCP server जो scopes माँगता है, उन्हें SDK नहीं जोड़ता।

## दूसरे options {#other-options}

कुछ options अब [`ServerSettings`](oauth-customising.md#settings-for-one-server) में हैं। उन्हें `BrowserAuth` या `OAuthApp` को `server_settings={SERVER_URL: ServerSettings(...)}` के रूप में pass करें।

| अगर आप यह इस्तेमाल करते हैं | उसकी जगह |
| --- | --- |
| खुद register की हुई client ID, जिसे आप `get_client_info()` से लौटाते हैं | [`ServerSettings(client=...)`](oauth.md#a-pre-registered-client) |
| `client_metadata_url` | [वही argument](oauth.md#a-client-id-metadata-document), जो सिर्फ़ तभी इस्तेमाल होता है जब authorization server `iss` को support करता हो |
| `redirect_uris` | `redirect_uri`, जिसके path में [`{issuer_hash}`](oauth.md#redirect-uris) हो |
| `scope="read write"` | `ServerSettings(scopes=["read", "write"])` |
| `OAuthClientMetadata` के दूसरे fields, जैसे `logo_uri` | `registration_params={"logo_uri": ...}` |
| `select_scopes` | [`OAuthSteps.select_scopes`](oauth-customising.md#changing-a-step) |
| `generate_state` | `start_authorization(data=...)` |
| `validate_resource_url` | `ServerSettings(resource=...)` |
| `OAuthClientProvider` की subclass | [`OAuthSteps` की subclass](oauth-customising.md#changing-a-step) |

## deploy करने से पहले {#before-you-deploy}

* **अपना नया redirect URI register करें।** अगर आपने [अपना client खुद register किया था](oauth.md#a-pre-registered-client), या आप [Client ID Metadata Document](oauth.md#a-client-id-metadata-document) publish करते हैं, तो नया URI वहाँ जोड़ें। अगर URI नहीं बदल सकते, तो [तय redirect URI](oauth.md#a-fixed-redirect-uri) देखें।
* **अपनी proxy और TLS settings pass करें।** OAuth requests अब अलग HTTP client इस्तेमाल करती हैं। उसे `http_client_factory=lambda: httpx2.AsyncClient(...)` से configure करें।
* **[`OAuthError`](oauth.md#handling-errors) को catch करें।** यह `OAuthFlowError` और उन `httpx2` exceptions की जगह लेता है जिन्हें OAuth requests raise करती थीं।
* **[`SessionNotFoundError`](oauth.md#handling-errors) के बाद दोबारा connect करें।** Dynamic Client Registration के साथ, दोबारा sign in करने पर अब आपकी client ID बदल सकती है, जैसे कोई scope जोड़ने के लिए। इससे 2025 पीढ़ी का खुला हुआ session खत्म हो सकता है।
* **जाँचें कि कहीं `http://` वाले URL तो नहीं हैं।** `localhost` जैसे loopback address को छोड़कर, इनके लिए `ServerSettings` या `ClientCredentialsAuth` में `allow_insecure_http=True` ज़रूरी है। `http://` वाले authorization server के लिए `issuer` भी set करें।
* **हर MCP server पर sign in करके देखें।** SDK ऐसे authorization server को स्वीकार नहीं करता जो [PKCE advertise नहीं करता](oauth-customising.md#servers-that-dont-advertise-pkce)।

## users को signed in रखना {#keeping-users-signed-in}

अगर आपको MCP server पर भरोसा है और पता है कि save किए हुए tokens किस authorization server ने जारी किए थे, तो आप उन्हें **`set_tokens`** से नए store में copy कर सकते हैं। ऐसा न हो, जैसे जब users खुद अपने MCP servers जोड़ते हों, तो उन्हें दोबारा sign in करने दें।

```python title="migrate.py" hl_lines="4 29"
--8<-- "docs_src/oauth_migration/tutorial009.py"
```

* user और MCP server की हर जोड़ी के लिए `copy_tokens` को एक बार call करें। `auth` पाने के लिए अपने `BrowserAuth` पर `.for_server(url)`, या अपने `OAuthApp` पर `.auth(url, user_id=...)` call करें।
* `ISSUER` वह authorization server है जिसने tokens जारी किए थे। इसे `discovery` से पढ़ने के बजाय खुद set करें, ताकि अगर MCP server अब कोई दूसरा authorization server इस्तेमाल करता हो, तो `set_tokens` `OAuthError` raise करे। यह उदाहरण उन tokens और clients को छोड़ देता है जो किसी दूसरे issuer के साथ save हुए थे।
* यह उदाहरण dynamically register हुए client के लिए है। अगर आपका client `ServerSettings` में है, तो `client` pass न करें।
* `overwrite=False` नए store में पहले से मौजूद tokens को बनाए रखता है।

हो सकता है कि refresh token सिर्फ़ एक बार काम करे, इसलिए पुराने provider के tokens copy करने से पहले उसका इस्तेमाल बंद कर दें, और बाद में tokens की पुरानी प्रति हटा दें।

## सारांश {#recap}

* एक user के लिए `BrowserAuth`, कई users के लिए `OAuthApp`, और job या service के लिए `ClientCredentialsAuth` इस्तेमाल करें।
* web application callback का इंतज़ार करने के बजाय `AuthorizationRequiredError` को catch करता है।
* आपका redirect URI बदल जाता है, इसलिए उसे जहाँ-जहाँ register किया था, वहाँ update करें।
* अगर आप `set_tokens` से users के tokens copy नहीं करते, तो उन्हें एक बार फिर sign in करना होगा।
