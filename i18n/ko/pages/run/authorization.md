---
translation:
  sections: [af8b459d2fd1f994, 80e73abaca6e0652, a5315d109c7b363d, e8c66530f48f7b22, 54a6697833fcc1d9, 6788d41d9204b7ed, 7f1509248a4837f4, 6d72268df19466e0]
  tool: 1
---
# 인가 {#authorization}

Streamable HTTP에서 MCP 서버는 평범한 웹 서비스이므로, 다른 웹 서비스와 마찬가지로 OAuth 2.1 베어러 토큰으로 보호합니다.

OAuth 용어로 이 서버는 **리소스 서버**입니다. 로그인을 처리하지도, 토큰을 발급하지도 않습니다. 하는 일은 하나뿐입니다. 요청마다 `Authorization` 헤더를 보고 그 안의 토큰이 유효한지 판단합니다.

이 페이지는 서버 쪽을 다룹니다. 인가 서버를 찾아 토큰을 가져오는 클라이언트는 **[OAuth](../client/oauth.md)**에서 확인하세요.

## 세 주체 {#the-three-parties}

* **인가 서버**는 사용자 로그인을 처리하고 액세스 토큰을 발급합니다. 직접 작성하는 부분이 아닙니다. 사용 중인 identity provider(Auth0, Keycloak, Entra, 자체 시스템)가 여기에 해당합니다.
* **리소스 서버**는 작성한 MCP 서버입니다. 요청마다 토큰을 검증합니다.
* **클라이언트**는 서버가 신뢰하는 인가 서버를 찾아 토큰을 받은 뒤, `Authorization: Bearer <token>` 형태로 서버에 보냅니다.

세 주체의 관계는 이것이 전부입니다. 이 페이지의 내용은 모두 두 번째 항목에 해당합니다.

## 토큰 검증기 {#a-token-verifier}

SDK는 어떤 토큰이 유효한지 정해 두지 않습니다. **`TokenVerifier`**를 구현해서 직접 알려 주면 됩니다.

```python title="server.py" hl_lines="14-16 21-27"
--8<-- "docs_src/authorization/tutorial001.py"
```

* `TokenVerifier`는 비동기 메서드가 하나뿐인 프로토콜입니다. `verify_token`은 `Authorization` 헤더의 토큰을 그대로 받아, 유효하면 **`AccessToken`**을, 그렇지 않으면 `None`을 반환합니다. 그 밖에 구현할 것은 없습니다.
* 이 검증기는 테이블에서 토큰을 조회하며, 각 항목에는 어느 리소스용으로 발급되었는지가 기록되어 있습니다. 실제 검증기는 JWT 서명을 검증하거나 인가 서버의 토큰 인트로스펙션 엔드포인트를 호출하고, 토큰의 발급 대상(토큰의 `aud`)을 `AccessToken.resource`에 담아 전달합니다. 이 코드는 직접 작성하며, SDK는 호출만 합니다.
* `token_verifier=` 인자와 `auth=` 인자는 항상 함께 전달합니다. 하나만 전달하면 `MCPServer(...)`가 요청을 처리하기도 전에 `ValueError`를 발생시킵니다.

`AuthSettings`에는 리소스 서버가 외부에 공개하는 정보를 담습니다.

* `issuer_url`: 토큰을 발급하는 인가 서버입니다.
* `resource_server_url`: 이 MCP 엔드포인트의 공개 URL입니다. 토큰이 **어느** 리소스용인지 식별하며, SDK는 이 값으로 [Protected Resource Metadata](#discovery) URL을 만듭니다.
* `required_scopes`: 모든 토큰에 이 스코프가 전부 들어 있어야 합니다.
* `validate_token_resource`: `AccessToken.resource`가 `resource_server_url`과 다른 토큰을 모두 거부합니다. `resource_server_url`을 설정한 상태에서 이 값을 설정하지 않으면 경고(`MCPDeprecationWarning`)가 발생하고 `False`로 동작합니다. 3.0부터는 리소스 서버의 기본값이 `True`가 됩니다.
  * 인가 서버가 클라이언트에서 요청한 `resource`에 토큰을 바인딩한다면 이 옵션을 켜세요. MCP 클라이언트는 이 값을 항상 보냅니다. `resource_server_url`은 클라이언트가 연결하는 URL과 정확히 같게 유지하세요.
  * 인가 서버가 자체 대상 식별자(Auth0 API 식별자, Entra 애플리케이션 ID)를 사용한다면 이 옵션을 꺼 두세요. 대신 검증기에서 `aud` 값을 확인하고, 이 서버용이 아닌 토큰에는 `None`을 반환하세요.
  * `aud` 값이 리스트라면 `resource_server_url`과 일치하는 항목을 `resource`에 넣으세요.

!!! tip
    SDK 저장소의 `examples/servers/simple-auth/`에는 실제 인가 서버의 [RFC 7662](https://datatracker.ietf.org/doc/html/rfc7662) 엔드포인트를 호출하는
    `IntrospectionTokenVerifier`가 있습니다. 프로덕션용 검증기는 대부분 이런 형태입니다.

## HTTP에서 제공되는 기능 {#what-you-get-over-http}

인가는 HTTP 헤더로 이루어지므로 HTTP 트랜스포트에만 존재합니다. 배포에 사용하는 트랜스포트로 실행하세요. `mcp.run(transport="streamable-http")`를 호출하면 서버가 `http://127.0.0.1:8000/mcp`에서 실행되며, 나머지 내용은 **[서버 실행](index.md)**에서 확인할 수 있습니다. 이제 앱에는 라우트가 두 개 있습니다.

```text
/mcp
/.well-known/oauth-protected-resource/mcp
```

직접 등록한 것은 도구 하나입니다. 두 번째 라우트는 SDK가 추가한 것입니다.

### 디스커버리 {#discovery}

이 well-known 경로로 `GET` 요청을 보내면 `AuthSettings`를 그대로 반영한 **[RFC 9728](https://datatracker.ietf.org/doc/html/rfc9728) Protected Resource Metadata**가 돌아옵니다.

```json
{
  "resource": "http://127.0.0.1:8000/mcp",
  "authorization_servers": ["https://auth.example.com/"],
  "scopes_supported": ["notes:read"],
  "bearer_methods_supported": ["header"]
}
```

서버를 전혀 모르는 클라이언트도 이 문서로 접근 방법을 알아냅니다. `authorization_servers`를 읽고 해당 인가 서버에서 토큰을 받는 방식입니다. 이 문서에서 직접 작성한 부분은 하나도 없습니다.

!!! check
    토큰 없이 `/mcp`를 호출하면 서버가 요청을 거부합니다.

    ```text
    HTTP/1.1 401 Unauthorized
    WWW-Authenticate: Bearer resource_metadata="http://127.0.0.1:8000/.well-known/oauth-protected-resource/mcp"

    {"error": "invalid_token", "error_description": "Authentication required"}
    ```

    아무것도 파싱되지 않았고 도구도 실행되지 않았습니다. 그리고 `WWW-Authenticate`에 담긴 `resource_metadata` 주소 덕분에
    디스커버리가 401 -> 메타데이터 문서 -> 인가 서버 -> 토큰 -> 재시도 순서로 자동 진행됩니다.

    검증기가 `None`을 반환한 토큰도 같은 401 응답을 받으며, 이때는 헤더에도 `error="invalid_token"` 값이
    들어갑니다. 유효하지만 `notes:read`가 없는 토큰은 403 응답을 받고, `scope="notes:read"` 값이 무엇을 요청해야 하는지 클라이언트에 알려 줍니다.

!!! warning
    이 중 어느 것도 `stdio`를 보호하지 않습니다. 파이프에는 `Authorization` 헤더가 없으므로 `token_verifier`가 전혀
    호출되지 않습니다. `stdio` 서버의 보안 경계는 그 서버를 실행한 프로세스입니다. 테스트에서
    사용하는 인메모리 `Client(mcp)`도 마찬가지입니다. 서버 객체에 직접 연결하므로
    인가를 포함한 HTTP 계층을 건너뜁니다.

## 호출자의 신원 {#the-callers-identity}

어떤 핸들러에서든 **`get_access_token()`**을 호출하면 현재 요청에서 검증기가 반환한 `AccessToken`을 얻습니다.

```python title="server.py" hl_lines="4 35-38"
--8<-- "docs_src/authorization/tutorial002.py"
```

* 도구, 리소스, 프롬프트에서 모두 동작하며 따로 전달할 것도 없습니다. 인증 미들웨어가 요청마다 토큰을 컨텍스트 변수에 저장하기 때문입니다.
* **검증기가 만든 바로 그 객체**가 돌아옵니다. `client_id`, `scopes`, `subject`, `expires_at` 필드와 추가로 붙인 `claims`가 모두 들어 있습니다. 도구별 규칙은 여기서 적용합니다. 스코프를 읽고 거부하면 됩니다.
* 인증된 HTTP 요청 밖에서는 `None`을 반환합니다. 인메모리와 `stdio`에서는 항상 `None`입니다.

`Authorization: Bearer alice-token` 헤더와 함께 `whoami`를 호출하면 모델은 다음 내용을 읽습니다.

```text
alice (scopes: notes:read)
```

## 선택적 스코프 {#optional-scopes}

클라이언트는 로그인할 때 Protected Resource Metadata에 명시된 스코프를 요청합니다. 기본적으로는 `required_scopes`에 지정한 스코프입니다.

스코프를 모든 요청에 요구하지 않고 알리기만 하려면 **`scopes_supported`**를 설정하세요.

```python title="server.py" hl_lines="30-31 40-42"
--8<-- "docs_src/authorization/tutorial003.py"
```

이제 클라이언트는 두 스코프를 모두 요청하고, 서버는 `notes:read`만 있는 토큰도 여전히 받아들입니다. SDK는 `required_scopes`만 확인하므로 `notes:write`는 `add_note`가 직접 확인합니다.

SDK는 `scopes_supported`를 Protected Resource Metadata에 넣고, 401 또는 403 응답의 `WWW-Authenticate` 헤더에도 `scope="notes:read notes:write"` 형태로 넣습니다.

SDK는 이 목록에 `required_scopes`를 추가하지 않으므로, 서버가 받아들이는 토큰을 얻기 위해 클라이언트가 요청해야 하는 스코프를 포함하세요. 또한 목록은 짧게 유지하세요. 클라이언트는 목록에 있는 **모든** 스코프를 요청합니다.

!!! tip
    같은 스코프라도 목록마다 이름이 다를 수 있습니다. Microsoft Entra에서는 클라이언트가
    `api://<app-id>/read`를 요청하면 스코프가 `read`인 토큰을 받습니다. 긴 이름은
    `scopes_supported`에, 짧은 이름은 `required_scopes`에 넣으세요.

## SDK가 담당하지 않는 절반 {#the-half-the-sdk-doesnt-do}

SDK는 리소스 서버 쪽 절반, 즉 검증하고 알리고 거부하는 기능을 제공합니다. 로그인 페이지, 동의 화면, 토큰은 제공하지 않습니다.

세 주체가 함께 동작하는 모습을 보려면 SDK 저장소의 `examples/servers/simple-auth/` 예제(작은 인가 서버, 그리고 이 페이지와 똑같이 구성한 리소스 서버)를 실행한 다음, 여기에 `examples/clients/simple-auth-client/` 예제를 연결해 디스커버리부터 토큰 발급까지 전 과정을 확인하세요.

!!! info
    또 다른 생성자 인자로 `auth_server_provider=`도 있으며, 이 인자는 MCP 서버 안에 완전한 인가
    서버를 내장합니다. MCP 인가 사양의 토대인 AS/RS 분리가 도입되기 전에
    만들어진 기능입니다. 새 서버에서는 사용하지 않는 것이 좋습니다.

    이 내장 서버에서 `token_endpoint_auth_method="none"`으로 등록하는 클라이언트는
    **공개 클라이언트**이며 시크릿을 받지 않습니다. 인증 방식을 생략한 클라이언트에는
    `client_secret_post`가 적용되고 시크릿이 발급되며, 클라이언트는 이 시크릿을 보내야 합니다.

    이미 `auth_server_provider=` 인자를 사용 중이고 새 스코프를 알린다면, provider가 저장해 둔 각 클라이언트의 `scope`
    필드에 그 스코프를 추가하세요. 그러지 않으면 해당 클라이언트의 로그인이 `invalid_scope`로 실패합니다.
    `ClientRegistrationOptions.valid_scopes`를 설정했다면 여기에도 추가하세요. 그러지 않으면 등록이 실패합니다.

인가 서버는 사용자가 동의 화면을 거치게 하는 대신 기업용 identity provider가 서명한 어설션을 받아들일 수도 있으며, SDK는 이 교환의 양쪽을 모두 지원합니다. 해당 그랜트와 이를 제시하는 클라이언트는 **[신원 어설션](../client/identity-assertion.md)**에서 확인하세요.

## 요약 {#recap}

* Streamable HTTP에서 서버는 OAuth 2.1 **리소스 서버**입니다. 토큰을 검증할 뿐 발급하지는 않습니다.
* 연동에 필요한 인터페이스는 `TokenVerifier`가 전부입니다. 비동기 메서드 하나가 토큰을 받아 `AccessToken | None`을 반환합니다.
* `token_verifier=` 인자와 `auth=AuthSettings(issuer_url=..., resource_server_url=..., required_scopes=[...])` 인자는 항상 함께 전달합니다.
* SDK는 `/.well-known/oauth-protected-resource/...` 경로에 [RFC 9728](https://datatracker.ietf.org/doc/html/rfc9728) Protected Resource Metadata를 게시하고, 인증되지 않은 요청에는 `WWW-Authenticate` 헤더가 이 문서를 가리키는 401 응답을 보냅니다. 디스커버리는 이것이 전부입니다.
* 어떤 핸들러에서든 `get_access_token()`으로 호출자가 누구인지 알 수 있습니다.
* 인가는 HTTP의 영역입니다. `stdio`와 인메모리 테스트 클라이언트는 인가를 전혀 거치지 않습니다.

클라이언트 쪽 절반(인가 서버를 찾고 토큰을 대신 가져오는 부분)은 **[OAuth](../client/oauth.md)**에서 확인하세요. 사용자에게 신원을 묻는 대신 신원을 **어설션으로 제시하는** 클라이언트는 **[신원 어설션](../client/identity-assertion.md)**에서 다룹니다.
