---
translation:
  sections: [9b3d13d43c5f9d2e, 48cac35269e1efdf, 45d6d76a0e8431c1, 8aeed5c49bd91c90, fa102601892d12ba, 115c93b2aec8c2ef, e8bb927474522468, 142a320bcea5ae57]
  tool: 1
---
# OAuth को customise करना {#customising-oauth}

[`BrowserAuth`](oauth.md) और [`OAuthApp`](oauth-many-users.md) अपनी ज़रूरत की जानकारी MCP server से खुद पता कर लेते हैं, इसलिए ज़्यादातर servers के लिए किसी configuration की ज़रूरत नहीं होती।

जब कुछ अलग चाहिए, तो आप किसी एक server की settings, user के sign in करने का तरीका या flow का कोई भी चरण बदल सकते हैं।

## किसी एक server की settings {#settings-for-one-server}

**`server_settings`** pass करें, जो MCP server के हूबहू URL से उसकी `ServerSettings` की mapping है:

```python title="client.py" hl_lines="8-9"
--8<-- "docs_src/oauth_customising/tutorial001.py"
```

* `scopes` MCP server के सुझाए scopes की जगह ले लेता है। अगर authorization server को refresh token (जो user को signed in रखता है) जारी करने के लिए `offline_access` scope चाहिए, तो उसे भी शामिल करें। अगर MCP server बताता है कि किसी request के लिए और scopes चाहिए, तो SDK उन्हें भी माँगता है।
* `authorization_params` authorization URL में parameters जोड़ता है, और `None` देने से parameter हट जाता है। उदाहरण के लिए, `offline_access` माँगते समय SDK `prompt=consent` भेजता है। अगर सिर्फ़ administrator ही सहमति दे सकता है, तो इसे `{"prompt": None}` से हटा दें।
* जो servers mapping में नहीं हैं, वे default settings इस्तेमाल करते हैं।

[`ServerSettings`](../api/mcp/client/oauth/index.md#mcp.client.oauth.ServerSettings) में और भी fields हैं, जिनमें [पहले से register किया हुआ client](oauth.md#a-pre-registered-client) भी शामिल है।

अगर आपकी settings database में हैं, तो mapping की जगह async function pass करें। उसे `server_url` और `user_id` वाला `AuthContext` मिलता है, और वह `ServerSettings` लौटाता है, या default settings के लिए `None`। SDK उसे हर request पर call करता है, इसलिए उसे तेज़ रखें।

SDK आपकी लौटाई गई settings पर भरोसा करता है। अगर आपके customers अपनी settings खुद भरते हैं, तो `ServerSettings` के reference में देखें कि वे कौन से fields सुरक्षित रूप से भर सकते हैं।

## PKCE advertise न करने वाले servers {#servers-that-dont-advertise-pkce}

**PKCE** यह पक्का करता है कि जिस application ने sign-in शुरू किया, सिर्फ़ वही उसे पूरा कर सके। MCP specification के मुताबिक clients के लिए ऐसे authorization server को अस्वीकार करना ज़रूरी है जिसके metadata में PKCE दर्ज न हो, इसलिए SDK `OAuthError` raise करता है, जिसमें server के बारे में "does not advertise PKCE with S256" लिखा होता है।

कुछ authorization servers PKCE को support तो करते हैं, पर उसे दर्ज नहीं करते। उनके लिए **`assume_pkce_support`** set करें:

```python title="client.py" hl_lines="5"
--8<-- "docs_src/oauth_customising/tutorial006.py"
```

अगर Microsoft Entra ID का issuer URL `/v2.0` पर खत्म होता है, तो उसके लिए यह setting ज़रूरी है।

!!! warning
    इसे तभी set करें जब authorization server के documentation में लिखा हो कि वह `S256` के साथ PKCE को support करता है। SDK
    PKCE parameters हमेशा भेजता है, लेकिन कोई server उन्हें अनदेखा कर दे तो SDK यह जान नहीं सकता।

## आपका अपना sign-in interface {#your-own-sign-in-interface}

SSH पर चल रहे CLI के पास खोलने के लिए कोई browser नहीं होता। अपना sign-in interface इस्तेमाल करने के लिए `OAuthApp` को **`authorization_handler`** दें:

```python title="client.py" hl_lines="9-13 21"
--8<-- "docs_src/oauth_customising/tutorial002.py"
```

जब किसी request के लिए user का authorize करना ज़रूरी होता है, तो SDK `AuthorizationRequiredError` raise करने के बजाय आपके handler को call करता है। handler के लौटने पर वह request दोबारा भेजता है।

* `auth` वही object है जो आपने `Client` को pass किया था।
* `challenge` या तो MCP server का parse किया हुआ `WWW-Authenticate` header होता है, जो बताता है कि request के लिए क्या चाहिए, या फिर `None`। इसे `start_authorization()` को pass करें।
* `finish_authorization()` वह URL लेता है जिस पर browser को redirect किया गया था। port 3030 पर कुछ भी listen नहीं कर रहा होता, इसलिए page load नहीं होता और user address bar से URL copy कर लेता है।
* सिर्फ़ एक user हो, तो `user_id` कोई भी तय नाम हो सकता है। `BrowserAuth` के साथ tokens साझा करने के लिए `"local"` और वही store इस्तेमाल करें।

desktop application में आपका handler dialog दिखाकर उसके बाद SDK के `authorize_in_browser(auth, challenge)` को await कर सकता है। यह `BrowserAuth` की तरह पूरा flow user के अपने browser में चलाता है। कुछ authorization servers application में embed किए गए browser से sign-in नहीं होने देते।

## JWT के बदले token लेना {#exchanging-a-jwt-for-a-token}

अगर आपका platform पहले से workload को signed JWT देता है, तो आप **JWT bearer grant** ([RFC 7523](https://datatracker.ietf.org/doc/html/rfc7523)) से उसके बदले access token ले सकते हैं। किसी को sign in नहीं करना पड़ता:

```python title="client.py" hl_lines="11-13 17"
--8<-- "docs_src/oauth_customising/tutorial003.py"
```

`grant=jwt_bearer(read_jwt)` sign-in की जगह ले लेता है। जब भी SDK को नए access token की ज़रूरत होती है, वह `read_jwt` को call करता है और `issuer` को JWT भेजता है। यहाँ कोई user नहीं है, इसलिए `user_id` कोई भी तय नाम हो सकता है।

**[Identity assertion](identity-assertion.md)** भी यही grant इस्तेमाल करता है। उसके लिए `client` में अपना `RegisteredClient` set करें, और अपने function से वह JWT (ID-JAG) लौटाएँ जो आपका identity provider `context.user_id`, `context.issuer` और `context.resource` के लिए जारी करता है।

## कोई चरण बदलना {#changing-a-step}

**`OAuthSteps`** में flow के हर चरण के लिए एक method है। जिन्हें बदलना हो उन्हें override करें, और instance को `steps` के रूप में pass करें:

```python title="client.py" hl_lines="5-8 12"
--8<-- "docs_src/oauth_customising/tutorial004.py"
```

`super().select_scopes()` वे scopes लौटाता है जो SDK खुद माँगता, और `discovery` `discover` चरण का नतीजा है। यह override हमेशा `books:read` माँगता है, दो और scopes की अनुमति देता है, और `billing:admin` जैसे बाकी सभी scopes छोड़ देता है। अगर आप खाली list लौटाते हैं, तो authorization server अपने default scopes इस्तेमाल करता है।

| Method | काम |
| --- | --- |
| `discover` | authorization server और उसके endpoints ढूँढता है। |
| `select_scopes` | माँगे जाने वाले scopes चुनता है। |
| `get_client` | client को चुनता या register करता है। |
| `start_authorization` | authorization URL बनाता है। |
| `finish_authorization` | callback को validate करता है और उसके code के बदले tokens लेता है। |
| `refresh` | refresh token के बदले नए tokens लेता है। |
| `request_tokens` | ऐसे grant से tokens लेता है जिसमें sign-in की ज़रूरत नहीं होती। |
| `revoke` | tokens को revoke करता है। |

एक ही instance हर user और MCP server को संभालता है। `ctx.user_id` और `ctx.server_url` बताते हैं कि कोई call किस user और server के लिए है।

## चरणों को खुद call करना {#calling-the-steps-yourself}

ये चरण कुछ भी store नहीं करते। अगर आपके पास पहले से tokens को store और refresh करने वाला system है, तो `OAuthApp` को छोड़ दें और चरणों को सीधे call करें:

```python title="tokens.py" hl_lines="12-15 19 23"
--8<-- "docs_src/oauth_customising/tutorial005.py"
```

`PendingAuthorization` और `Tokens` Pydantic models हैं, इसलिए आप उन्हें `model_dump_json()` से save और `model_validate_json()` से load कर सकते हैं। बाकी ज़िम्मेदारी आपकी है:

* user को `pending.url` का link दिखाएँ, और `pending` को अपने server पर ही रखें। इसे एक ही बार इस्तेमाल करें, और सिर्फ़ उसी browser session के लिए जिसने इसे शुरू किया था।
* हो सकता है कि refresh token सिर्फ़ एक बार काम करे, इसलिए tokens load करने से लेकर नए tokens save हो जाने तक lock लगाए रखें।
* [`BearerAuth`](oauth.md#a-token-you-already-have) के ज़रिए `Client` को `tokens.access_token` दें।

## सारांश {#recap}

* `ServerSettings` से एक MCP server configure होता है। `server_settings` के रूप में mapping या async function pass करें।
* `authorization_handler` आपके अपने interface से user को sign in कराता है, और तब तक request इंतज़ार करती है।
* `grant=jwt_bearer(...)` JWT के बदले access token लेता है।
* कोई चरण बदलने के लिए `OAuthSteps` की subclass बनाएँ, या tokens खुद संभालने के लिए उसके methods call करें।
