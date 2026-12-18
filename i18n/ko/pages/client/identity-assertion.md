---
translation:
  sections: [9e64816667711e57, 8e6fd6d6f59bb568, 3e5343c02cd7cac1, 0782682bf6ef9124, 1034c653c0bcf1b0]
  tool: 1
---
# 신원 어설션 {#identity-assertion}

일반적인 OAuth provider(**[OAuth](oauth.md)**)는 먼저 MCP 서버에 **어느 인가 서버를 신뢰하는지** 묻습니다. 그 답이 어디를 가리키든 그대로 따라가며, 이어서 사람이 로그인하거나 사전 공유 시크릿이 사람을 대신합니다.

기업은 둘 중 어느 것도 서버마다 따로 결정되기를 원하지 않습니다. 기업은 이미 identity provider(Okta, Microsoft Entra ID, 자체 시스템)를 운영하고 있고, 사용자는 오늘 아침에 이미 그곳에 로그인했으며, 보안 팀은 누가 무엇에 접근할 수 있는지를 그 한곳에서 결정하고 싶어 합니다. **Enterprise-Managed Authorization** 확장인 [SEP-990](https://github.com/modelcontextprotocol/modelcontextprotocol/issues/990)은 이 결정을 그곳으로 옮깁니다. IdP는 수명이 짧은 JWT인 **Identity Assertion JWT Authorization Grant**, 즉 **ID-JAG**에 서명합니다. 여기에는 **이 사용자**가 **이 클라이언트**를 통해 **이 MCP 서버**에 접근할 수 있다는 내용이 담깁니다. 클라이언트는 이를 일반 액세스 토큰으로 교환합니다. 브라우저도, 동의 화면도, 동적 등록도 없습니다.

이 페이지에서는 이 교환의 양쪽을 모두 다룹니다. MCP 서버 자체는 전혀 바뀌지 않습니다. 여전히 **[인가](../run/authorization.md)**에서 설명한 리소스 서버로서, 어떤 토큰이 들어오든 검사할 뿐입니다.

## 두 번의 토큰 요청 {#two-token-requests}

여기에는 서로 다른 두 주체가 관여하며, 둘을 구분할 수 있으면 이 페이지를 거의 다 이해한 셈입니다. **기업 IdP**는 조직의 identity provider입니다. 직원이 누구인지 알고, 정책을 관리하며, ID-JAG를 발급합니다. SDK는 기업 IdP와 전혀 통신하지 않습니다. **MCP 인가 서버**는 **[인가](../run/authorization.md)**에 나온 바로 그 주체입니다. MCP 서버의 메타데이터에 명시된 발급자이며, 해당 MCP 서버가 받아들이는 토큰을 발급합니다. 일반적인 OAuth 흐름에서는 대개 한 시스템이 두 역할을 모두 합니다. 여기서는 둘로 나뉘며, 후자가 전자를 신뢰하기로 하는 것이 이 그랜트의 전부입니다.

클라이언트는 각각에 토큰 요청을 한 번씩 보냅니다.

1. **기업 IdP로 보내는 요청.** 클라이언트는 사용자의 로그인 정보(OpenID Connect ID 토큰)를 ID-JAG로 교환합니다. 이 요청은 [RFC 8693](https://datatracker.ietf.org/doc/html/rfc8693) 토큰 교환으로, 전적으로 IdP의 API에 속하며 **SDK는 이 요청을 보내지 않습니다**. 비동기 콜백 하나 안에서 직접 보냅니다. 정책 결정도 여기서 이루어집니다. IdP가 거부하면 ID-JAG가 발급되지 않으므로 제시할 것도 없습니다.
2. **MCP 인가 서버로 보내는 요청.** 클라이언트는 [RFC 7523](https://datatracker.ietf.org/doc/html/rfc7523) `jwt-bearer` 그랜트(`grant_type=urn:ietf:params:oauth:grant-type:jwt-bearer`, ID-JAG는 `assertion`으로 전달)로 ID-JAG를 제시하고 액세스 토큰을 받습니다. **SDK가 보내는 요청은 바로 이 요청이며**, 이 페이지에서 인가 서버에 추가하는 것도 이 요청을 받아들이는 기능 하나뿐입니다.

아래에서는 두 번째 요청만 다룹니다. 이 요청을 보내는 클라이언트와 이에 응답하는 인가 서버를 살펴봅니다.

## 클라이언트 {#the-client}

!!! warning "지원 중단 예정"
    `IdentityAssertionOAuthProvider`는 지원 중단 예정(deprecated)이지만 여전히 동작합니다. 새 코드에서는
    [`OAuthApp`과 `jwt_bearer` 그랜트](oauth-customising.md#exchanging-a-jwt-for-a-token)를 사용하세요.
    기존 코드를 업데이트하려면 [마이그레이션 가이드](oauth-migration.md#identity-assertion)를 참고하세요.

**`IdentityAssertionOAuthProvider`**는 `mcp.client.auth.extensions.identity_assertion`에 있습니다. **[OAuthClientProvider](oauth-clients.md)**와 마찬가지로 `httpx2.Auth`입니다. 인스턴스를 만들어 `auth=`에 지정하고, `httpx2.AsyncClient`를 트랜스포트에 전달하세요.

```python title="client.py" hl_lines="49-50 53-61"
--8<-- "docs_src/identity_assertion/tutorial001.py"
```

아래쪽부터 읽어 보세요.

* `main()`은 표준 OAuth 클라이언트의 `main()`(**[OAuthClientProvider](oauth-clients.md)**)과 한 줄도 다르지 않습니다. 바로 이 점이 핵심입니다. provider를 만들고 나면 그 이후의 코드는 어떤 그랜트로 토큰을 얻었는지 전혀 알지 못합니다.
* 이 provider는 다른 provider가 디스커버리로 알아낼 수 없는 값을 받습니다. 누군가 인가 서버에 **사전 등록한** `client_id`와 `client_secret`, 그 인가 서버의 `issuer`, 그리고 필요할 때마다 새 ID-JAG를 반환하는 비동기 콜백인 `assertion_provider`입니다.
* `storage`는 동일한 `TokenStorage` 프로토콜입니다. 호출되는 것은 토큰 메서드 두 개뿐입니다. 여기에는 동적 등록이 없으므로 저장해 둘 `client_info`도 없습니다.

### 어설션 provider {#the-assertion-provider}

직접 작성하는 코드는 `fetch_id_jag(audience, resource)`뿐입니다. 이 함수는 토큰 교환마다 한 번씩 await되며, 생성 시점에는 호출되지 않습니다. 또한 인가 서버의 메타데이터를 가져와 검증한 **후에만** 호출되므로, 발급자를 잘못 설정해도 어설션이 유출되지 않습니다. 두 인자는 ID-JAG를 발급할 때 넣어야 하는 클레임 중 두 가지입니다. `audience`는 인가 서버의 발급자(ID-JAG의 `aud`)이고, `resource`는 MCP 서버의 정규 식별자(ID-JAG의 `resource`)입니다. 세 번째는 이미 가지고 있는 값입니다. ID-JAG의 `client_id` 클레임은 provider에 전달한 `client_id`를 가리켜야 합니다. 그렇지 않으면 인가 서버가 교환을 거부합니다.

그 위의 `idp_issue_id_jag`는 **직접 작성할 코드가 아닙니다**. identity provider를 대신해 프로세스 안에서 어설션에 서명하는 함수로, 덕분에 파일이 그 자체로 완결되고 ID-JAG에 담기는 모든 클레임을 살펴볼 수 있습니다. 실제 `fetch_id_jag`는 그 대신 앞 절의 첫 번째 토큰 요청, 즉 IdP를 상대로 한 [RFC 8693](https://datatracker.ietf.org/doc/html/rfc8693) 토큰 교환을 수행합니다. 이 교환은 Identity Assertion JWT Authorization Grant 초안에 정의되어 있으며, [SEP-990](https://github.com/modelcontextprotocol/modelcontextprotocol/issues/990)은 이 초안의 프로파일입니다. 로그인한 사용자의 ID 토큰이 `subject_token`으로 들어가고, `requested_token_type`은 ID-JAG 고유의 URN(`urn:ietf:params:oauth:token-type:id-jag`)이며, `audience`와 `resource`는 그대로 전달되고, 응답에는 ID-JAG가 담깁니다. IdP 문서에서는 이런 이름으로 이 교환을 찾으면 됩니다.

!!! tip
    교환할 때마다 새 ID-JAG를 요청하며, 바로 이 점이 핵심입니다. ID-JAG는 몇 분 동안만 유효한
    일회용 그랜트이고, 이 페이지의 인가 서버는 같은 ID-JAG를 두 번 받아들이지
    않습니다. 캐시하지 마세요. 재사용되는 것은 ID-JAG로 얻은 액세스 토큰입니다.

### 설정으로 지정하는 발급자 {#the-issuer-is-configuration}

여기서 방식이 뒤집힙니다. `OAuthClientProvider`는 어느 인가 서버를 사용할지 리소스 서버에 묻고, 그 답이 어디를 가리키든 그대로 따라갑니다. 이 provider는 그렇게 하지 않습니다. `issuer`는 필수이고, [RFC 8414](https://datatracker.ietf.org/doc/html/rfc8414) 메타데이터는 해당 발급자의 well-known 경로에서 가져오며, 토큰 엔드포인트는 그 발급자의 오리진에 있어야 합니다. 리소스 서버에는 아무것도 묻지 않습니다.

확장에서 요구하는 사항은 아니며, 의도적으로 더 엄격한 방식을 택한 것입니다. 이 클라이언트에는 탈취할 가치가 있는 것이 두 가지 있습니다. 사전 등록된 시크릿과 대상에 바인딩된 어설션입니다. 침해된 MCP 서버가 이끄는 대로 공격자의 인가 서버로 따라가는 클라이언트라면 둘 다 그곳에 전송하게 됩니다. 생성 시점에 발급자를 고정하면 이런 통신 자체가 없어집니다.

!!! warning
    설정한 `issuer`는 RFC 8414 §3.3의 단순 문자열 비교 방식으로 메타데이터 문서의 `issuer` 필드와
    비교됩니다. 정규화 없이, 끝의 슬래시까지 포함해 한 글자씩 비교합니다.
    값을 추측하지 마세요. 인가 서버에서 `/.well-known/oauth-authorization-server`를 가져와
    반환된 `issuer` 값을 복사하세요. 이 페이지의 인가 서버는 발급자를 pydantic URL 객체로 만들었기 때문에
    이 값이 슬래시가 붙은 `https://auth.example.com/`입니다.
    값이 일치하지 않으면 자격 증명이나 어설션을 하나라도 보내기 전에 `OAuthFlowError: Authorization server metadata issuer
    mismatch` 오류로 흐름이 중단됩니다.

### 기밀 클라이언트 {#a-confidential-client}

`client_secret`은 필수이며, 없으면 생성자가 `ValueError`를 발생시킵니다. [SEP-990](https://github.com/modelcontextprotocol/modelcontextprotocol/issues/990)의 기반이 되는 IETF 프로파일은 이 그랜트를 기밀 클라이언트에만 사용하도록 권장하고, [RFC 7521](https://datatracker.ietf.org/doc/html/rfc7521)은 그 정책을 인가 서버에 맡깁니다. 이 SDK는 양쪽 모두에서 보수적인 해석을 따릅니다. 내장 인가 서버는 공유 시크릿이 없는 클라이언트를 거부하고, 이 provider는 공유 시크릿을 반드시 요구합니다. 시크릿을 어디에 실어 보낼지는 `token_endpoint_auth_method`로 정하며, 값은 `client_secret_post`(기본값, 폼 본문) 또는 `client_secret_basic`(HTTP Basic 헤더)입니다. 프로파일은 `private_key_jwt`도 허용하지만 이 provider는 지원하지 않습니다.

!!! tip
    `client_secret`은 환경 변수나 시크릿 관리자에서 읽고, 소스 저장소에서는 절대 읽지 마세요.

### provider가 대신 처리하는 일 {#what-the-provider-does-for-you}

첫 요청은 인증 없이 전송되고, 서버의 `401` 응답으로 흐름이 시작됩니다.

1. **디스커버리.** 설정된 발급자의 [RFC 8414](https://datatracker.ietf.org/doc/html/rfc8414) well-known 경로에서 인가 서버 메타데이터를 가져온 뒤, 문서의 `issuer`가 일치하는지와 토큰 엔드포인트가 발급자의 오리진에 있는지 확인합니다.
2. **어설션.** `assertion_provider`를 await합니다.
3. **교환.** 토큰 엔드포인트에 `jwt-bearer` 그랜트를 POST로 보내고, `OAuthToken`을 저장한 뒤, 원래 요청에 `Authorization: Bearer ...` 헤더를 붙여 다시 보냅니다.

`403` 응답의 `WWW-Authenticate`에 `insufficient_scope`가 명시되어 있으면, 설정한 `scope`와 서버가 요구한 스코프의 합집합으로 2단계와 3단계를 다시 실행합니다. (`scope`는 어디까지나 요청일 뿐입니다. 이 페이지의 인가 서버는 ID-JAG에 적힌 것만 부여합니다.) 이 과정 어디에도 리프레시 토큰은 없습니다. 액세스 토큰이 만료되면 다음 `401` 응답에서 새 ID-JAG를 발급받아 다시 교환하며, **바로 이 과정**이 IdP의 통제 수단입니다. 실패하면 **[OAuthClientProvider](oauth-clients.md)**와 동일한 두 가지 예외가 발생합니다. 디스커버리와 검증에 실패하면 `OAuthFlowError`이고, 토큰 엔드포인트가 거부하면 그 하위 클래스인 `OAuthTokenError`입니다.

## 인가 서버 {#the-authorization-server}

대부분은 여기까지면 충분합니다. MCP 인가 서버는 다른 곳에서 만든 제품이고, ID-JAG를 받아들이는 기능은 그 제품의 설정에서 켜면 되며, [SEP-990](https://github.com/modelcontextprotocol/modelcontextprotocol/issues/990)에서 SDK가 담당하는 부분은 위의 클라이언트입니다.

SDK가 **직접** 인가 서버가 될 수도 있습니다. `create_auth_routes`는 인가 서버의 라우트를 어떤 Starlette 앱에든 마운트할 수 있는 리스트로 반환하며, 저장소의 `examples/servers/simple-auth/` 예제도 이 방식으로 인가 서버를 실행합니다. SEP-990은 이 API에 플래그 하나와 메서드 하나를 추가합니다.

```python title="auth_server.py" hl_lines="48-50 105-107"
--8<-- "docs_src/identity_assertion/tutorial002.py"
```

* `identity_assertion_enabled=True`가 전체 기능의 스위치입니다. 기본값인 꺼진 상태에서는 훅을 구현했더라도 `/token`이 이 그랜트에 `unsupported_grant_type`으로 응답하고, 메타데이터에도 이 그랜트가 나타나지 않습니다. 켜면 메타데이터에 `jwt-bearer` 그랜트 타입이 추가되고, 확장이 지원 여부를 알리는 데 쓰는 필드인 `authorization_grant_profiles_supported`에 `urn:ietf:params:oauth:grant-profile:id-jag` 값이 들어갑니다. (이 SDK의 클라이언트는 이 필드를 읽지 않습니다. 발급자 하나에 맞춰 프로비저닝되어 있으므로 바로 요청할 뿐입니다.)
* **`exchange_identity_assertion`**이 바로 그 훅입니다. 훅이 실행되기 전에 SDK는 클라이언트를 인증하고, 공개 클라이언트를 거부하며, 등록 정보에 이 그랜트가 없는 클라이언트도 거부합니다. 훅에서는 `IdentityAssertionParams`(원본 `assertion`, 요청된 `scopes`와 `resource`)를 받아 일반 `OAuthToken`을 반환합니다.
* 공개 클라이언트를 거부하는 것은 사양의 요구 사항이 아니라 SDK의 정책입니다. 내장 서버는 공유 시크릿으로만 클라이언트를 인증합니다. `private_key_jwt`를 지원하지 않고 Client ID Metadata Document도 조회하지 않으므로([#1801](https://github.com/modelcontextprotocol/python-sdk/issues/1801)), 이 문서로 식별되는 클라이언트는 여기서 이 그랜트를 사용할 수 없습니다. 다른 정책이 필요한 배포 환경에서는 `create_auth_routes`가 반환하는 `/token` 라우트를 자체 라우트로 교체할 수 있습니다.
* 동적 클라이언트 등록은 이 그랜트를 무조건 거부하므로, 여기서 `get_client`는 수동으로 프로비저닝한 클라이언트를 반환합니다. ID-JAG 클라이언트는 스스로 등록할 수 없습니다.
* 클래스의 절반은 거부하는 코드입니다. `OAuthAuthorizationServerProvider`는 인가 서버 **전체**에 해당하므로 인가 코드 흐름도 구현하도록 요구합니다. 사용자 로그인까지 처리하는 서버라면 이 부분을 실제로 구현하지만, 이 서버의 진입 경로는 단 하나뿐입니다.

!!! warning
    SDK는 어설션을 전혀 디코딩하지 않습니다. 어느 IdP를 신뢰하고 그 IdP가 어떤 키를 게시하는지는
    배포 환경만 알기 때문입니다. 따라서 `exchange_identity_assertion` 안의 코드는 하나하나가 모두 필수입니다.
    [RFC 7523](https://datatracker.ietf.org/doc/html/rfc7523) §3에 따라 IdP가 게시한 키(JWKS를 말하며, 여기서 쓴 공유 시크릿은
    데모용입니다)로 서명을 검증하고, `iss`와 `exp`도 검증하세요. JWT 헤더의 `typ` 값이
    `oauth-id-jag+jwt`인지 반드시 확인하세요. 다른 JWT가 그랜트로 재사용되는 것을 막는 프로파일의 보호 장치입니다.
    `aud`가 인가 서버 자신의 발급자인지 반드시 확인하세요. ID-JAG의 `client_id` 클레임이 핸들러가 인증한
    클라이언트와 같은지, `resource` 클레임이 실제로 제공하는 리소스를 가리키는지도 반드시 확인하세요.
    어설션을 한 번만 받아들이도록 어설션의 `exp` 시점까지 `jti`를 추적하세요. 그리고 부여할 스코프와,
    무엇보다 발급할 토큰의 `resource`는 검증된 ID-JAG에서 가져오고, 요청에서는 절대 가져오지
    마세요. `params.resource`는 클라이언트가 임의로 입력한 값입니다. 전체 처리 규칙은
    [Enterprise-Managed Authorization 사양](https://modelcontextprotocol.io/extensions/auth/enterprise-managed-authorization)에 나와 있습니다.

잘못된 어설션은 `TokenError("invalid_grant", ...)` 예외로 거부하세요. 이 흐름에서 쓰는 또 하나의 오류 코드는 `invalid_target`입니다. 제공하지 않는 리소스를 가리키는 ID-JAG는 이 코드로 거부되며, 덕분에 이 서버가 다른 곳의 리소스용 토큰을 발급하는 일이 없습니다. 부여하는 스코프는 ID-JAG의 `scope` 클레임에서 가져옵니다(이 클레임이 없는 어설션도 거부됩니다). 직접 구현할 때는 대신 사용자의 그룹을 매핑할 수도 있습니다.

반환되는 `OAuthToken`에 리프레시 토큰이 없다는 점도 눈여겨보세요. IdP는 다음 ID-JAG의 발급 여부로 이 사용자가 접근 권한을 얼마나 오래 유지할지 결정합니다. 여기서 리프레시 토큰을 발급하면 그 결정권이 모르는 사이에 도로 넘어오게 됩니다.

!!! info
    아직 `auth_server_provider=`로 인가 서버를 내장하는 서버는 `AuthSettings(identity_assertion_enabled=True)` 설정으로
    같은 코드를 사용합니다. 새 서버는 이 방식으로 시작하지 않는 것이 좋습니다.
    그 이유는 **[인가](../run/authorization.md)**에서 설명합니다.

!!! check
    이 페이지의 두 파일을 연결하면 그랜트 전체가 `POST /token` 한 번으로 끝납니다.

    ```text
    grant_type=urn:ietf:params:oauth:grant-type:jwt-bearer
    assertion=eyJhbGciOiJIUzI1NiIsInR5cCI6Im9hdXRoLWlkLWphZytqd3QifQ...
    client_id=finance-agent
    resource=http://localhost:8001/mcp
    scope=notes:read
    client_secret=finance-agent-secret

    HTTP/1.1 200 OK
    {"access_token": "mcp_...", "token_type": "Bearer", "expires_in": 300, "scope": "notes:read"}
    ```

    `/authorize`도, `/register`도, 보호된 리소스 메타데이터 조회도 없습니다. 실제로 주고받는 메시지에서
    요청은 `401` 응답을 받은 요청, well-known 조회, 이 교환, 그리고 그 뒤에 Bearer 토큰을 붙여 보내는
    일반 MCP 트래픽뿐입니다. 또한 검증기가 ID-JAG에서 읽은 `sub` 값은
    도구 안에서 `get_access_token().subject`가 알려 주는 값과 정확히 같습니다.

### 직접 해 보기 {#try-it}

SDK 저장소의 `examples/stories/identity_assertion/` 예제는 이 페이지의 내용을 실제로 실행합니다. 동일한 `exchange_identity_assertion` 검증기, 거기서 발급한 토큰으로 접근을 제한하는 MCP 서버, 모의 IdP, 클라이언트가 스스로 결과를 확인하는 프로그램 하나에 들어 있습니다. `uv run python -m stories.identity_assertion.client --http` 명령은 교환 전체를 실행하고, IdP가 명시한 사용자와 도구에서 보이는 사용자가 같은지 확인합니다.

## 요약 {#recap}

* [SEP-990](https://github.com/modelcontextprotocol/modelcontextprotocol/issues/990)을 사용하면 클라이언트가 어느 MCP 서버에 접근할 수 있는지를 최종 사용자가 아닌 기업의 identity provider가 결정합니다. IdP는 그 결정을 **ID-JAG**에 담아 서명합니다.
* ID-JAG를 얻는 과정은 **조직의 IdP**를 상대로 한 [RFC 8693](https://datatracker.ietf.org/doc/html/rfc8693) 토큰 교환이며, SDK는 이 요청을 보내지 않습니다. ID-JAG를 MCP 인가 서버에 제시하는 과정은 [RFC 7523](https://datatracker.ietf.org/doc/html/rfc7523) `jwt-bearer` 그랜트이며, SDK가 양쪽을 모두 처리합니다.
* `IdentityAssertionOAuthProvider`는 또 하나의 `httpx2.Auth`로, 사전 등록된 기밀 클라이언트, 고정된 `issuer`, `assertion_provider(audience, resource)` 콜백 하나로 구성됩니다. 브라우저도, 등록도, 리프레시 토큰도 없습니다.
* 인가 서버를 리소스 서버에서 알아내는 일은 없습니다. `issuer`는 인가 서버의 메타데이터 문서가 제공하는 문자열과 정확히 같게 설정하세요. 두 값은 한 글자씩 비교됩니다.
* 서버 쪽에서는 `identity_assertion_enabled=True`와 `exchange_identity_assertion`을 사용합니다. SDK는 클라이언트를 인증하고 그랜트 허용 여부를 확인합니다. ID-JAG 검증은 전부 직접 처리하며, 발급된 토큰은 요청이 아닌 ID-JAG의 `resource`에 바인딩됩니다.

이 페이지에서 전혀 손대지 않은 유일한 주체는 MCP 서버입니다. 방금 발급한 토큰으로 MCP 서버가 하는 일은 **[인가](../run/authorization.md)**에서 이미 하던 일 그대로입니다.
