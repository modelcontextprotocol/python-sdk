---
translation:
  sections: [816faf914657884c, e9cdafe473ce700f, a9fc800843674cd8, 9ce6dad829b7c640, 13175843d3588af4, 252e717889ee2f9c, 1ca0a92153792d95, 758f06399b513c1f, 501acfa2aaf4e2ed]
  tool: 1
---
# OAuthClientProvider {#oauthclientprovider}

!!! warning "지원 중단 예정"
    이 페이지의 provider는 지원 중단 예정(deprecated)이지만 여전히 동작합니다. 새 코드를 작성한다면 **[OAuth](oauth.md)**를 참고하세요.
    기존 코드를 업데이트하려면 **[OAuthClientProvider에서 마이그레이션하기](oauth-migration.md)**를 참고하세요.

일부 MCP 서버는 보호되어 있습니다. 토큰 없이 요청을 보내면 `401 Unauthorized`로 응답합니다.

**`OAuthClientProvider`**는 토큰을 얻는 방법 중 하나입니다. MCP 객체가 전혀 아닙니다. "모든 요청에 어떤 작업을 적용"할 때 쓰는 httpx2의 표준 훅인 `httpx2.Auth`입니다. `httpx2.AsyncClient`에 붙이고 그 클라이언트를 Streamable HTTP 트랜스포트에 넘기면 더는 신경 쓸 필요가 없습니다.

이 페이지는 클라이언트 쪽을 다룹니다. 직접 작성한 서버가 토큰을 요구하게 만드는 방법은 **[인가](../run/authorization.md)**에서 확인하세요.

## provider {#the-provider}

```python title="client.py" hl_lines="44-53"
--8<-- "docs_src/oauth_clients/tutorial001.py"
```

전달할 것은 네 가지입니다.

* `server_url`: 연결할 MCP 엔드포인트입니다. 나머지는 모두 provider가 이 주소를 바탕으로 찾아냅니다.
* `client_metadata`: 인가 서버의 "애플리케이션 등록" 폼에 입력할 만한 내용입니다.
* `storage`: 다음 실행 때까지 토큰을 보관하는 곳입니다.
* `redirect_handler`와 `callback_handler`: 사람이 개입하는 두 순간을 담당합니다.

파일의 나머지 부분에는 OAuth가 전혀 등장하지 않습니다. `main()`은 토큰을 볼 일이 없습니다.

### 클라이언트 메타데이터 {#client-metadata}

`OAuthClientMetadata`는 실제 [RFC 7591](https://datatracker.ietf.org/doc/html/rfc7591) 등록 문서를 Pydantic 모델로 표현한 것입니다.

설정하는 필드는 두 개입니다. 나머지는 기본값으로 채워집니다. `grant_types` 값은 이미 `["authorization_code", "refresh_token"]`이고 `response_types` 값은 이미 `["code"]`이며, 이 provider가 실행하는 흐름과 정확히 일치합니다.

!!! check
    Pydantic 모델이므로 **네트워크로 단 1바이트도 나가기 전에** 검증합니다.
    `redirect_uris`를 빠뜨리면 그 자리에서 생성에 실패하고, 해당 필드 이름이 담긴
    `ValidationError`가 발생합니다.

    ```text
    redirect_uris
      Field required [type=missing, input_value={'client_name': 'Bookshop Agent'}, input_type=dict]
    ```

    브라우저도 열리지 않고, 하다 만 등록이 인가 서버에 남지도 않습니다.

### 토큰 저장소 {#token-storage}

**`TokenStorage`**는 비동기 메서드 네 개로 이루어진 `Protocol`입니다. 아무것도 상속할 필요가 없으며, 메서드만 작성하면 어떤 클래스든 토큰 저장소가 됩니다.

* `get_tokens` / `set_tokens`는 `OAuthToken`을 보관합니다. 여기에는 액세스 토큰, 리프레시 토큰, 만료 시간, 스코프, 그리고 누가 어느 클라이언트에 발급했는지(`bound_issuer`, `bound_client_id`)가 담깁니다. 모든 필드를 저장하세요. `get_tokens`가 `bound_issuer`와 `bound_client_id`가 없는 토큰을 반환하면 provider는 그 토큰을 갱신하지 않으므로, 만료되었을 때 사용자가 다시 로그인해야 합니다.
* `get_client_info` / `set_client_info`은 provider가 클라이언트를 등록할 때 인가 서버가 발급한 `OAuthClientInformationFull`을 보관합니다. `client_id`도 여기에 들어 있습니다.

위의 인메모리 버전도 동작합니다. 다만 프로세스가 종료되면 모든 내용이 사라지므로 다음 실행 때 전체 과정을 다시 거칩니다. 파일이나 플랫폼의 키링에 저장해 두면 다음 실행은 아무것도 묻지 않고 진행됩니다.

!!! tip
    토큰뿐 아니라 `client_info`도 저장하세요. provider는 저장된 `client_info`가 없다는 것을
    처음 확인했을 때 동적으로 등록합니다. 이 정보를 버리면 실행할 때마다 새로 등록하게 됩니다.

### 두 핸들러 {#the-two-handlers}

인가 코드 흐름에는 사람이 정확히 한 번 필요합니다. 누군가 로그인하고 "허용"을 클릭해야 합니다.

* **`redirect_handler`**는 완성된 인가 URL을 인자로 받아 await됩니다. URL에는 `client_id`, `redirect_uri`, `state`, PKCE 챌린지가 이미 들어 있습니다. 브라우저가 그 주소로 가게 하기만 하면 됩니다. 데스크톱 앱이라면 `webbrowser.open`을 호출하고, 이 파일에서는 URL을 출력합니다.
* **`callback_handler`**는 그다음에 await됩니다. 사용자가 `redirect_uri`로 돌아올 때까지 기다렸다가 그 리디렉션의 쿼리 매개변수를 `AuthorizationCodeResult`로 반환합니다.

실제 클라이언트는 `input()`을 호출하는 대신 리디렉션 URI에서 작은 로컬 HTTP 서버를 실행합니다. 구조는 똑같습니다. 리디렉션을 받고 `code`, `state`, `iss`를 돌려줍니다.

!!! warning
    `state`와 `iss`는 받은 그대로 전달하세요. provider는 `state`를 자신이 생성한 값과,
    `iss`를 디스커버리로 찾은 발급자와 비교하고 일치하지 않으면 거부합니다. 두 값은 CSRF와
    서버 믹스업 공격을 막는 수단입니다.

### `Client`에 연결하기 {#into-the-client}

`main()`을 살펴보세요. provider는 **httpx2 클라이언트**에 붙고, httpx2 클라이언트는 `streamable_http_client(url, http_client=...)`에 들어가며, 그 트랜스포트가 `Client`에 들어갑니다.

`streamable_http_client`에는 `auth=` 키워드가 없습니다. HTTP 수준의 설정(인증, 헤더, 타임아웃, 프록시)은 모두 직접 준비한 `httpx2.AsyncClient`에 지정합니다. 이 계층 구조는 **[클라이언트 트랜스포트](transports.md)**에서 설명합니다. 설정할 것이 인증뿐이라면 `Client(url, auth=oauth)` 호출이 HTTP 클라이언트를 대신 만들어 줍니다.

## provider가 대신 처리하는 일 {#what-the-provider-does-for-you}

`Client`가 처음 요청을 보내면 서버는 `401`로 응답합니다. 여기서부터는 provider가 이어받습니다.

1. **디스커버리.** `WWW-Authenticate` 헤더를 읽고, `/.well-known/oauth-protected-resource`에서 서버의 Protected Resource Metadata를 가져와 어느 인가 서버가 이 리소스를 보호하는지 알아낸 다음, **그** 서버의 메타데이터를 가져옵니다. (리소스 메타데이터를 게시하지 않는 구형 서버라면 대신 그 서버의 오리진에 인가 서버 메타데이터를 요청합니다.) 어느 쪽이든 메타데이터의 `issuer`에는 조회 대상이었던 서버가 명시되어 있어야 하며, 그렇지 않으면 거부합니다.
2. **등록.** 저장소에 아무것도 없다면 `OAuthClientMetadata`로 클라이언트를 동적으로 등록하고 결과를 저장합니다.
3. **인가.** PKCE 쌍과 `state`를 생성하고 인가 URL을 만든 뒤 `redirect_handler`를 await하고, 이어서 `callback_handler`를 await하여 코드를 받습니다.
4. **교환.** 코드를 `OAuthToken`으로 교환해 저장하고, `Authorization: Bearer ...` 헤더를 붙여 원래 요청을 다시 보냅니다.

그 뒤로는 눈에 띄지 않게 동작합니다. 토큰은 저장소에서 꺼내 쓰고, 만료된 액세스 토큰은 리프레시 토큰으로 갱신하며, 어느 방법도 통하지 않을 때만 흐름을 다시 실행합니다. 갱신은 클라이언트를 재시작한 뒤에도 동작합니다. MCP 서버가 저장된 토큰을 `401`로 거부하면 provider는 디스커버리를 실행하고, 인가 서버가 여전히 그 토큰을 발급한 서버인지 확인한 다음 토큰을 갱신합니다.

이 모든 요청에는 트랜스포트 규칙 하나가 적용됩니다. 이 요청을 감싸는 MCP 요청과 마찬가지로, 같은 오리진에 머물면서 메서드를 유지하는 리디렉션(예: 끝 슬래시로 인한 307/308)만 따라가고, 그 밖의 리디렉션은 해당 URL이 응답하지 않은 것으로 간주합니다.

이 요청에는 해당 MCP 요청의 `User-Agent`도 함께 실립니다. 인가 서버가 제삼자일 수 있으므로 다른 헤더는 복사하지 않습니다.

이 가운데 직접 작성한 코드는 하나도 없습니다. 나머지 키워드 인자는 선택 사항입니다. `select_scopes`, `client_metadata_url`, `generate_state`는 아래에서 각각 별도의 절로 다룹니다.

### 직접 해 보기 {#try-it}

테스트에서 쓰는 인메모리 `Client(server)`는 여기서 도움이 되지 않습니다. 이 흐름의 핵심은 HTTP `401`인데, 인메모리 클라이언트와 서버 사이에는 HTTP가 없기 때문입니다.

리포지토리에 실제로 동작하는 버전이 들어 있습니다. `examples/servers/simple-auth/` 예제는 독립형 인가 서버와 보호된 MCP 서버를 실행하고, `examples/clients/simple-auth-client/` 예제는 이 페이지의 클라이언트를 작은 CLI로 확장한 것입니다. 필요한 명령 두 개는 예제의 README에 있습니다. 서버를 시작하고 그 서버를 대상으로 클라이언트를 실행하면 네 단계가 진행되는 모습을 볼 수 있습니다.

## 스코프 선택 {#choosing-scopes}

기본적으로 어떤 스코프를 요청할지는 MCP 서버가 결정합니다. provider는 `401` 응답의 `WWW-Authenticate` 헤더에 있는 스코프를 요청하고, 헤더에 없으면 서버의 Protected Resource Metadata에 있는 스코프를 모두 요청합니다. 직접 설정한 `scope`가 있어도 이 스코프로 덮어씁니다.

직접 고르려면 **`select_scopes`**를 전달하세요.

```python title="client.py" hl_lines="44-45 57"
--8<-- "docs_src/oauth_clients/tutorial003.py"
```

이 함수는 provider가 요청하려는 스코프를 받아서 원하는 스코프를 반환합니다. 서버가 `books:read`, `books:write`, `billing:admin`을 지원한다고 알리면 이 클라이언트는 `books:read`만으로 등록하고 로그인합니다. 이미 저장소에 있는 토큰이나 등록 정보는 기존 스코프를 유지합니다.

스코프를 추가하거나, 인자를 무시하고 고정된 목록을 반환할 수도 있습니다. `offline_access`가 있다면 그대로 두세요. 일부 인가 서버는 이 스코프가 없으면 리프레시 토큰을 발급하지 않습니다.

서버가 요청에 `403`으로 응답하며 스코프를 더 요구하면 함수가 다시 실행됩니다. 이때 그 스코프를 빼면 요청은 실패하고 provider는 기존 토큰을 유지합니다.

!!! warning
    빈 목록은 "접근 권한 없음"을 뜻하지 않습니다. `scope`를 아예 보내지 않게 되며, 인가
    서버가 기본 스코프를 부여할 수 있습니다.

MCP 서버가 스코프를 전혀 지정하지 않으면 provider는 **인가 서버**가 나열한 모든 스코프를 대신 사용합니다. 이 대체 동작은 **[지원 중단 예정](../deprecated.md#deprecated-sdk-helpers)**이므로, 그런 서버가 대상이라면 고정된 목록을 반환하세요.

## Client ID Metadata Document {#client-id-metadata-documents}

2026-07-28 사양부터 동적 클라이언트 등록은 지원 중단 예정이며, 대신 **Client ID Metadata Document**(CIMD)가 권장됩니다. 클라이언트는 인가 서버를 만날 때마다 새 등록 정보를 POST하는 대신, 자신을 설명하는 JSON 문서 하나를 고정된 HTTPS URL에 게시합니다. 이 URL이 **곧** `client_id`입니다. 문서는 인가 서버가 가져가며, provider는 전혀 건드리지 않습니다.

SDK는 이미 이 방식을 지원합니다. provider를 생성할 때 URL을 `client_metadata_url=` 인자로 전달하세요. 인가 서버의 메타데이터에 `client_id_metadata_document_supported: true`가 명시되어 있으면 provider는 `/register` 요청을 완전히 건너뜁니다. 흐름에서 URL이 `client_id`로 쓰이고, `client_secret`은 없습니다. 서버가 이를 명시하지 않거나(아직은 대부분 그렇습니다) URL을 전달하지 않으면 provider는 **아무런 안내 없이** 동적 등록으로 전환하며, 모든 것이 위에서 설명한 그대로 동작합니다. 저장된 `client_info`는 여전히 두 방식보다 우선합니다.

URL은 HTTPS여야 하고 루트가 아닌 경로가 있어야 합니다. 그렇지 않으면 네트워크 통신이 일어나기 전, 생성 시점에 `ValueError`가 발생합니다. 함께 제공되는 `examples/clients/simple-auth-client/` 예제는 이 URL을 `MCP_CLIENT_METADATA_URL` 환경 변수로 받습니다.

## 직접 만드는 `state` {#your-own-state}

앱이 리디렉션 URI 하나로 여러 서점의 로그인을 처리한다고 가정해 보세요. 사용자가 그 URI로 리디렉션되면 어느 서점이 로그인 중인지 알아야 합니다.

인가 서버는 `state`를 바꾸지 않고 돌려보내므로 여기에 서점 ID를 넣을 수 있습니다. **`generate_state`**를 전달하세요.

```python title="client.py" hl_lines="17-18 29"
--8<-- "docs_src/oauth_clients/tutorial004.py"
```

provider는 로그인할 때마다 이 함수를 호출합니다. 리디렉션 엔드포인트는 `state`에서 서점 ID를 읽고, 대기 중인 해당 서점의 `callback_handler`에 `code`, `state`, `iss`를 전달합니다. 이때도 provider는 `state`가 함수에서 반환한 값과 정확히 같은지 확인합니다.

!!! warning
    `state`는 CSRF를 막는 수단이므로 추측할 수 없어야 하고 매번 새로운 값이어야 합니다. 항상
    무작위 값을 포함하세요. 또한 URL에 노출되므로 비밀 정보는 넣지 마세요.

    리디렉션 엔드포인트에서는 브라우저 세션이 `state`에 ID가 담긴 서점의 세션인지
    확인하세요. 그러지 않으면 한 서점이 자기 인가 URL을 다른 서점에 보내 그 서점의 토큰을 얻을 수 있습니다.

## 머신 간 통신 {#machine-to-machine}

야간 작업, CI 단계, 다른 서비스에는 브라우저도 없고 "허용"을 클릭할 사람도 없습니다. 이럴 때 쓰는 것이 **클라이언트 자격 증명** 그랜트입니다. `client_id`와 `client_secret`을 이미 가지고 있으며, 토큰 엔드포인트 호출이 흐름의 전부입니다.

`ClientCredentialsOAuthProvider`도 똑같은 `httpx2.Auth`이며, 사람이 개입하는 부분만 빠져 있습니다.

```python title="client.py" hl_lines="4 27-33"
--8<-- "docs_src/oauth_clients/tutorial002.py"
```

달라진 점은 다음과 같습니다.

* `OAuthClientMetadata`도 핸들러도 없습니다. `client_id`와 `client_secret`을 전달하면 provider가 이 값으로 최소한의 `client_credentials` 등록 정보를 만들고 동적 등록은 완전히 건너뜁니다.
* `issuer`는 이 자격 증명을 발급한 인가 서버를 지정합니다. 그 서버의 `/.well-known/oauth-authorization-server` 문서가 반환하는 `issuer` 값을 사용하세요. 디스커버리는 위와 같이 실행되지만, 토큰 요청은 항상 **그** 발급자의 메타데이터로만 만듭니다. MCP 서버가 다른 곳을 가리키면 `OAuthFlowError`가 발생하며 흐름이 멈춥니다. 이 인자를 생략하는 방식은 지원 중단 예정이며, 3.0에서는 필수 인자가 됩니다(**[지원 중단 예정 기능](../deprecated.md#deprecated-sdk-helpers)** 참고). 그때까지는 provider가 경고를 내고 디스커버리로 찾은 인가 서버를 그대로 사용합니다.
* 그 이후는 모두 동일합니다. `TokenStorage`, [`select_scopes`](#choosing-scopes), `httpx2.AsyncClient(auth=...)`, `streamable_http_client`를 똑같이 사용합니다.

기본적으로 시크릿은 토큰 요청에 HTTP Basic 인증으로 실려 갑니다(`client_secret_basic`). 대신 폼 본문에 넣으려면 `token_endpoint_auth_method="client_secret_post"`를 전달하세요. 일부 인가 서버는 둘 중 한 가지 방식만 받습니다.

!!! tip
    `client_secret`은 환경 변수나 시크릿 관리자에서 읽고, 소스 관리 시스템에서는 절대 읽지 마세요.

!!! info
    `mcp.client.auth.extensions.client_credentials`에는 provider가 하나 더 있습니다.
    **`PrivateKeyJWTOAuthProvider`**는 공유 시크릿 대신 JWT로 인증하는
    클라이언트용입니다(`private_key_jwt`, 키 쌍과 워크로드 신원을 쓰는 방식). 사용 패턴은
    같습니다. 인스턴스를 생성해(마찬가지로 선택 사항인 `issuer`를 받습니다) `auth=` 인자에 넣으면 됩니다. 같은 모듈에는
    이 provider의 어서션을 만드는 두 헬퍼인 `SignedJWTParameters`와 `static_assertion_provider`도 들어 있습니다.

사람이 개입하지 않는 상황이 하나 더 있습니다. 클라이언트가 기업에 속해 있고, 접근할 수 있는 MCP 서버를 사용자가 아닌 그 기업의 identity provider가 결정하는 경우입니다. 이는 자체 신뢰 모델이 있는 다른 그랜트이며, 별도의 페이지인 **[신원 어서션](identity-assertion.md)**에서 다룹니다.

## 실패하는 경우 {#when-it-fails}

OAuth 흐름에 문제가 생기면 provider는 `mcp.client.auth`의 `OAuthFlowError`를 발생시킵니다. 이 예외에는 하위 클래스가 두 개 있습니다. `OAuthRegistrationError`는 등록 결과 사용할 수 있는 클라이언트를 얻지 못했다는 뜻입니다. 인가 서버가 등록을 거부했거나, 등록은 했지만 이 흐름에서 쓸 수 없는 자격 증명(예: 이 흐름이 구현하지 않은 인증 방식)을 발급한 경우입니다. `OAuthTokenError`는 토큰을 얻지 못했다는 뜻입니다. 토큰 엔드포인트가 거부했거나, 저장된 클라이언트 레코드에 이 클라이언트가 적용할 수 없는 인증 방식이 들어 있는 경우입니다. 후자는 토큰 요청을 보내지 않고 요청을 만드는 단계에서 보고됩니다. `except OAuthFlowError:` 하나로 디스커버리, 등록, 인가, 교환의 오류를 모두 잡을 수 있습니다.

모든 실패가 흐름 오류인 것은 아닙니다. 네트워크 장애는 여전히 일어날 수 있으며, 이때는 일반적인 `httpx2` 예외가 그대로 전파됩니다.

## 요약 {#recap}

* `OAuthClientProvider`는 `httpx2.Auth`입니다. `httpx2.AsyncClient`에 붙이고 그 클라이언트를 `streamable_http_client(url, http_client=...)`에 전달하면, `Client`는 OAuth가 진행되었다는 사실조차 모릅니다.
* 제공할 것은 서버 URL, `OAuthClientMetadata`, `TokenStorage`, 리디렉션/콜백 핸들러 쌍, 이렇게 네 가지입니다.
* `TokenStorage`는 `Protocol`입니다. 비동기 메서드 네 개만 있으면 되고 베이스 클래스는 없습니다. 토큰과 함께 `client_info`도 영구 저장하세요.
* 디스커버리, 등록(동적 등록 또는 **Client ID Metadata Document** 사용), PKCE, `state`와 `iss` 검사, 토큰 갱신은 provider가 처리하므로 직접 할 필요가 없습니다.
* `select_scopes`를 전달하지 않는 한, 어떤 스코프를 요청할지는 서버가 결정합니다.
* `ClientCredentialsOAuthProvider`는 사람이 개입하지 않는 버전입니다. `client_id` + `client_secret`을 쓰며 핸들러도 브라우저도 없습니다.
* `generate_state`는 `state`에 원하는 데이터를 넣어 줍니다. 여러 로그인이 리디렉션 URI 하나를 공유할 때 사용합니다.
* 모든 OAuth 실패는 `OAuthFlowError`이며, `OAuthRegistrationError`와 `OAuthTokenError`는 그 하위 클래스입니다.

이 핸드셰이크의 나머지 절반, 즉 **서버**가 토큰을 요구하게 만드는 방법은 **[인가](../run/authorization.md)**에서 확인하세요.
