---
translation:
  sections: [5594ce924bb2abd5, 3dbd3d5cbc2b9182, c22912d66c8373fc, a626adceabbeccf1, f50fa93a7896c526, b367f901200b7ce0, fc67a09466450745, ca2b3293fcca6284, 920e6f429a645f41]
  tool: 1
---
# OAuthClientProvider에서 마이그레이션하기 {#migrating-from-oauthclientprovider}

`OAuthClientProvider`를 비롯한 `mcp.client.auth`의 provider는 지원 중단 예정(deprecated)이며, **[`mcp.client.oauth`](oauth.md)** 모듈이 이를 대체합니다. 기존 provider도 여전히 동작하므로 애플리케이션을 한 부분씩 마이그레이션할 수 있습니다.

| 기존 방식 | 대체 방식 |
| --- | --- |
| 스크립트, CLI, 데스크톱 애플리케이션의 `OAuthClientProvider` | [`BrowserAuth`](#a-cli) |
| 웹 애플리케이션의 `OAuthClientProvider` | [`OAuthApp`](#a-web-application) |
| `ClientCredentialsOAuthProvider` | [`ClientCredentialsAuth`](#a-background-job) |
| `PrivateKeyJWTOAuthProvider` | [`assertion_provider`를 사용하는 `ClientCredentialsAuth`](#with-a-private-key) |
| `IdentityAssertionOAuthProvider` | [`jwt_bearer`를 사용하는 `OAuthApp`](#identity-assertion) |

`OAuthClientProvider`를 교체한 뒤 [토큰을 복사](#keeping-users-signed-in)하지 않으면 각 사용자가 한 번 더 로그인하게 됩니다. 어느 경우든 마지막에는 `TokenStorage`가 저장한 토큰을 삭제하세요.

## CLI {#a-cli}

다음 CLI는 서점을 검색하고, 다시 실행할 때도 쓸 수 있도록 사용자의 토큰을 저장합니다.

```python title="cli.py (before)"
--8<-- "docs_src/oauth_migration/tutorial001.py"
```

provider와 핸들러 두 개는 **`BrowserAuth`**로, 저장소 클래스는 **`FileOAuthStore`**로 교체하세요.

```python title="cli.py (after)" hl_lines="10-12"
--8<-- "docs_src/oauth_migration/tutorial002.py"
```

* `BrowserAuth`는 브라우저를 열고 리디렉션을 기다립니다. 로컬 콜백 서버를 직접 작성했다면 삭제하세요.
* `FileOAuthStore`는 토큰을 암호화합니다. 키를 만들어 사용자의 키체인에 보관하는 방법은 [암호화 키](oauth.md#the-encryption-key)에서 설명합니다.
* CLI를 SSH로 실행한다면 [사용자에게 URL을 붙여 넣도록 요청하는 방식을 유지](oauth-customising.md#your-own-sign-in-interface)할 수 있습니다.

## 웹 애플리케이션 {#a-web-application}

다음 채팅 어시스턴트는 여러 사용자를 대신해 서점을 검색합니다. `Chat`은 애플리케이션에서 사용하는 세션 클래스로 바꾸세요.

`OAuthClientProvider`를 사용하면 사용자가 로그인하는 동안 검색이 대기하므로, 콜백이 같은 프로세스에 도달해야 합니다.

```python title="assistant.py (before)"
--8<-- "docs_src/oauth_migration/tutorial003.py"
```

**`OAuthApp`**을 사용하면 검색이 대기하는 대신 `AuthorizationRequiredError`를 발생시킵니다. 링크를 보내고, 콜백을 받은 뒤 검색을 다시 실행하면 됩니다.

```python title="assistant.py (after)" hl_lines="9-13 24 28-33 41-45 49-50"
--8<-- "docs_src/oauth_migration/tutorial004.py"
```

* 사용자마다 두었던 provider와 `TokenStorage`를 `OAuthApp` 하나와 저장소 하나가 대체합니다. 토큰을 데이터베이스에 보관하려면 [`OAuthStore`를 작성](oauth-many-users.md#writing-a-store)하세요.
* 저장소를 공유하는 프로세스라면 어디서든 콜백을 처리할 수 있습니다. `start_authorization()`에 전달한 `data`는 `result.data`로 돌아옵니다.
* 사용자가 콜백 페이지를 새로 고치면 `result.repeated`가 참이 됩니다. 도구가 두 번 실행되지 않도록 이 값을 확인하세요.
* 이제 리디렉션 URI의 경로에 [`{issuer_hash}`](oauth.md#redirect-uris)가 있어야 합니다. SDK가 인가 서버마다 다른 값을 채워 넣으므로, 콜백 라우트에서 이 부분을 경로 매개변수로 지정하세요.
* 인가 URL은 MCP 서버가 정하므로, 해당 URL로 리디렉션하지 말고 링크로 표시하세요.

라우트를 포함한 전체 애플리케이션은 **[여러 사용자를 위한 OAuth](oauth-many-users.md)**에서 확인하세요.

## 백그라운드 작업 {#a-background-job}

다음 작업은 매일 밤 실행되어 품절된 책을 보고합니다. 이 작업에는 전용 클라이언트 ID와 시크릿이 있습니다.

```python title="job.py (before)"
--8<-- "docs_src/oauth_migration/tutorial005.py"
```

토큰을 메모리에 보관하는 **`ClientCredentialsAuth`**로 provider를 교체하세요.

```python title="job.py (after)" hl_lines="10-17"
--8<-- "docs_src/oauth_migration/tutorial006.py"
```

* `issuer`는 클라이언트 ID를 발급한 인가 서버의 URL입니다. `scopes`에는 작업에 필요한 권한을 나열합니다. 기존 provider는 이 목록을 MCP 서버에서 가져왔습니다.
* `token_endpoint_auth_method`를 전달하고 있었다면 제거하세요. 인증 방식은 SDK가 선택합니다.
* SDK는 `SERVER_URL`용 토큰을 요청합니다. MCP 서버가 다른 URL용 토큰을 요구하면 `OAuthError`가 발생합니다. [`resource`를 전달해야 하는 경우](oauth.md#machine-to-machine)를 참고하세요.

### 개인 키 사용 {#with-a-private-key}

`ClientCredentialsAuth`는 `PrivateKeyJWTOAuthProvider`도 대체합니다. 시크릿 대신 기존 `assertion_provider`를 전달하세요.

```python title="auth.py" hl_lines="11"
--8<-- "docs_src/oauth_migration/tutorial007.py"
```

`SignedJWTParameters`와 `static_assertion_provider`는 지원 중단 예정이 아닙니다.

## 신원 어설션 {#identity-assertion}

**[신원 어설션](identity-assertion.md)**의 경우, `IdentityAssertionOAuthProvider`를 **`jwt_bearer`** 그랜트를 사용하는 `OAuthApp`으로 교체하세요.

```python title="auth.py" hl_lines="13-14 25-27"
--8<-- "docs_src/oauth_migration/tutorial008.py"
```

* `get_assertion`이 기존 `assertion_provider`를 대체합니다. audience는 `context.issuer`에서, 리소스는 `context.resource`에서 읽으세요.
* `OAuthApp`은 한 번만 만드세요. 사용자마다 `oauth.auth(SERVER_URL, user_id=...)` 값을 `Client`에 `auth`로 전달하세요.
* SDK는 MCP 서버가 요구하는 스코프를 추가하지 않으므로, 필요한 스코프를 모두 나열하세요.

## 기타 옵션 {#other-options}

일부 옵션은 이제 [`ServerSettings`](oauth-customising.md#settings-for-one-server)에 있습니다. 이런 옵션은 `server_settings={SERVER_URL: ServerSettings(...)}` 형태로 `BrowserAuth`나 `OAuthApp`에 전달하세요.

| 기존 방식 | 대체 방식 |
| --- | --- |
| 수동으로 등록해 `get_client_info()`에서 반환하는 클라이언트 ID | [`ServerSettings(client=...)`](oauth.md#a-pre-registered-client) |
| `client_metadata_url` | [동일한 인자](oauth.md#a-client-id-metadata-document)(인가 서버가 `iss`를 지원할 때만 사용됩니다) |
| `redirect_uris` | 경로에 [`{issuer_hash}`](oauth.md#redirect-uris)를 넣은 `redirect_uri` |
| `scope="read write"` | `ServerSettings(scopes=["read", "write"])` |
| `logo_uri` 등 그 밖의 `OAuthClientMetadata` 필드 | `registration_params={"logo_uri": ...}` |
| `select_scopes` | [`OAuthSteps.select_scopes`](oauth-customising.md#changing-a-step) |
| `generate_state` | `start_authorization(data=...)` |
| `validate_resource_url` | `ServerSettings(resource=...)` |
| `OAuthClientProvider`의 서브클래스 | [`OAuthSteps`의 서브클래스](oauth-customising.md#changing-a-step) |

## 배포 전 확인 사항 {#before-you-deploy}

* **새 리디렉션 URI를 등록하세요.** [클라이언트를 수동으로 등록](oauth.md#a-pre-registered-client)했거나 [클라이언트 ID 메타데이터 문서](oauth.md#a-client-id-metadata-document)를 게시하고 있다면 그곳에 새 URI를 추가하세요. URI를 바꿀 수 없다면 [고정된 리디렉션 URI](oauth.md#a-fixed-redirect-uri)를 참고하세요.
* **프록시와 TLS 설정을 전달하세요.** 이제 OAuth 요청은 별도의 HTTP 클라이언트를 사용합니다. 이 클라이언트는 `http_client_factory=lambda: httpx2.AsyncClient(...)` 인자로 설정하세요.
* **[`OAuthError`](oauth.md#handling-errors)를 잡아 처리하세요.** 이 예외는 OAuth 요청에서 발생하던 `httpx2` 예외와 `OAuthFlowError`를 대체합니다.
* **[`SessionNotFoundError`](oauth.md#handling-errors)가 발생하면 다시 연결하세요.** 동적 클라이언트 등록을 사용하면 이제 다시 로그인할 때 스코프 추가 등의 이유로 클라이언트 ID가 바뀔 수 있습니다. 그러면 열려 있던 2025-11-25 이하 버전의 세션이 종료될 수 있습니다.
* **`http://` URL이 있는지 확인하세요.** `localhost` 같은 루프백 주소가 아니라면 이런 URL에는 `ServerSettings` 또는 `ClientCredentialsAuth`의 `allow_insecure_http=True` 설정이 필요합니다. 인가 서버가 `http://` 주소를 사용한다면 `issuer`도 설정하세요.
* **각 MCP 서버에 로그인해 보세요.** SDK는 [PKCE를 지원한다고 알리지 않는](oauth-customising.md#servers-that-dont-advertise-pkce) 인가 서버를 거부합니다.

## 사용자 로그인 상태 유지 {#keeping-users-signed-in}

MCP 서버를 신뢰하고 저장된 토큰을 어느 인가 서버가 발급했는지 알고 있다면 **`set_tokens`**로 토큰을 새 저장소에 복사할 수 있습니다. 그렇지 않다면(예를 들어 사용자가 MCP 서버를 직접 추가하는 경우) 사용자가 다시 로그인하게 하세요.

```python title="migrate.py" hl_lines="4 29"
--8<-- "docs_src/oauth_migration/tutorial009.py"
```

* 사용자와 MCP 서버의 조합마다 `copy_tokens`를 한 번씩 호출하세요. `auth`를 얻으려면 `BrowserAuth`의 `.for_server(url)` 메서드나 `OAuthApp`의 `.auth(url, user_id=...)` 메서드를 호출하세요.
* `ISSUER`는 토큰을 발급한 인가 서버입니다. 이 값은 `discovery`에서 읽지 말고 직접 설정하세요. 그래야 MCP 서버가 현재 다른 인가 서버를 사용하는 경우 `set_tokens`가 `OAuthError`를 발생시킵니다. 예제에서는 다른 발급자로 저장된 토큰과 클라이언트를 건너뜁니다.
* 예제는 동적으로 등록된 클라이언트를 기준으로 합니다. 클라이언트를 `ServerSettings`에 지정했다면 `client`를 생략하세요.
* `overwrite=False` 옵션은 새 저장소에 이미 있는 토큰을 그대로 유지합니다.

리프레시 토큰은 한 번만 유효할 수도 있으므로, 토큰을 복사하기 전에 기존 provider 사용을 중단하고 복사한 뒤에는 기존 사본을 삭제하세요.

## 요약 {#recap}

* 사용자가 한 명이면 `BrowserAuth`를, 여러 명이면 `OAuthApp`을, 작업이나 서비스에는 `ClientCredentialsAuth`를 사용하세요.
* 웹 애플리케이션은 콜백을 기다리는 대신 `AuthorizationRequiredError`를 잡아 처리합니다.
* 리디렉션 URI가 바뀌므로 등록해 둔 모든 곳에서 업데이트하세요.
* `set_tokens`로 토큰을 복사하지 않으면 사용자가 한 번 더 로그인하게 됩니다.
