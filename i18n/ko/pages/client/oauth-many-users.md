---
translation:
  sections: [0eaf37e097c20322, a6f7c72e30945644, ff99fab46ad6ec90, 6fd69059c55b635a, d48f63011585c294, a49f73607ba7d060]
  tool: 1
---
# 다중 사용자를 위한 OAuth {#oauth-for-many-users}

웹 애플리케이션은 여러 사용자를 대신해 MCP 서버에 연결하며, 사용자마다 토큰이 따로 있습니다.

**`OAuthApp`**은 이 토큰을 발급받고 저장하고 갱신합니다. 하나만 만들어 모든 사용자와 모든 MCP 서버에 사용합니다.

사용자가 한 명인 스크립트나 CLI라면 이 페이지 대신 **[OAuth](oauth.md)**를 참고하세요.

## 웹 애플리케이션 {#a-web-application}

애플리케이션에는 라우트가 두 개 필요합니다. 이 예제에서 `tools`는 MCP 서버를 호출하고, 사용자가 먼저 인가해야 하는 경우에는 링크를 반환합니다. `callback`은 그 후에 사용자의 브라우저가 돌아오는 곳입니다.

예제에서는 Starlette을 사용하지만 `OAuthApp`은 웹 프레임워크에 의존하지 않습니다. `signed_in`은 애플리케이션의 자체 세션으로 바꾸세요.

```python title="app.py" hl_lines="15-19 31 35-37 44"
--8<-- "docs_src/oauth_many_users/tutorial001.py"
```

1. `oauth.auth()`는 **`UserAuth`**를 반환합니다. 이 객체는 사용자 한 명의 액세스 토큰을 MCP 서버 하나에 보냅니다. 사용자마다 별도의 `Client`를 사용하세요.
2. 사용자에게 쓸 수 있는 토큰이 없거나 스코프가 더 필요하면 요청에서 `AuthorizationRequiredError`가 발생합니다.
3. `error.start_authorization()`이 반환하는 객체에는 사용자가 애플리케이션을 승인할 `url`이 들어 있습니다. 이 URL은 한 번만 쓸 수 있고 30분 후에 만료됩니다. 링크로 보여 주거나 프런트엔드에서 열도록 하세요. **이 URL로 리디렉션하는 응답을 보내지 마세요.** URL을 MCP 서버가 정하므로 라우트가 [오픈 리디렉션](https://datatracker.ietf.org/doc/html/rfc9700#section-4.11.1)이 됩니다.
4. 인가 서버는 [`{issuer_hash}`](oauth.md#redirect-uris) 값이 채워진 `redirect_uri`로 브라우저를 보냅니다. 여기서 `finish_authorization()`이 토큰을 발급받아 저장합니다.

`data`는 원하는 JSON 값을 담는 선택적 딕셔너리이며, `result.data`로 돌려받습니다. 예제에서는 돌아갈 페이지를 기억하는 데 사용합니다.

사용자가 로그인하는 동안 요청이나 태스크를 계속 실행해 둘 필요는 없습니다. 대기 중인 인가는 **저장소**에 있으므로 저장소를 공유하는 어느 프로세스든 콜백을 처리할 수 있습니다. 모든 프로세스에 같은 [암호화 키](oauth.md#the-encryption-key)를 제공하세요.

!!! warning
    `user_id`와 `session_id`는 자체 세션에서 가져오고, 절대 URL에서 가져오지 마세요. SDK는 이 값으로
    인가를 마치는 브라우저가 인가를 시작한 브라우저와 같은지 확인합니다.

`OAuthApp`은 `BrowserAuth`와 동일한 `client_metadata_url`과 `server_settings`를 받습니다. [클라이언트 ID 얻기](oauth.md#getting-a-client-id)를 참고하고, 그 밖의 예외는 [오류 처리](oauth.md#handling-errors)에서 확인하세요.

## 연결과 연결 해제 {#connecting-and-disconnecting}

설정 페이지에는 보통 MCP 서버마다 버튼이 하나씩 있습니다. `oauth.auth()`가 반환하는 `UserAuth`에는 상태를 보여 주고, 연결하고, 연결을 해제하는 메서드가 있습니다.

```python title="settings.py" hl_lines="7 12 17"
--8<-- "docs_src/oauth_many_users/tutorial002.py"
```

* `status()`는 저장소를 읽기만 하므로 갱신에 실패하기 전까지는 토큰이 취소되었는지 알 수 없습니다. `"expired"`는 토큰을 갱신할 수 없어 사용자가 다시 인가해야 한다는 뜻입니다.
* `start_authorization()`은 요청이 실패할 때까지 기다리지 않고 인가 흐름을 시작합니다. 리디렉션하지 말고 URL을 페이지에 반환하세요. 브라우저는 같은 콜백 라우트로 돌아옵니다.
* `delete_tokens()`는 토큰을 삭제하고 인가 서버에 토큰 취소를 요청합니다.

요청에 스코프가 더 필요하면 MCP 서버는 필요한 스코프를 **챌린지**에 나열하는데, SDK는 이 챌린지를 저장하지 않습니다. 나중에 다시 연결 버튼으로 해당 스코프를 요청하려면 `AuthorizationRequiredError`의 `challenge`(Pydantic 모델)를 애플리케이션 서버에 저장해 두었다가 `auth.start_authorization(challenge, session_id=...)` 메서드를 호출하세요.

사용자가 한 MCP 서버에서 계정을 여러 개 쓴다면 `oauth.auth(url, user_id=user_id, account="work")`처럼 계정마다 레이블을 붙이세요. 토큰은 계정마다 따로 있습니다.

## 저장소 작성하기 {#writing-a-store}

`FileOAuthStore`는 한 머신에서 실행되는 프로세스에 사용할 수 있습니다. 머신이 여러 대라면 토큰을 데이터베이스에 보관하세요.

**`OAuthStore`**는 문자열을 담는 키-값 저장소입니다. 다음 두 비동기 메서드가 있는 클래스를 작성하고, 인스턴스를 `store=` 인자로 전달하세요.

* `get(key)` 메서드는 최신 값을 반환하며, 값이 없거나 만료되었으면 `None`을 반환합니다. 캐시나 복제본에서 읽지 마세요.
* `compare_and_set(key, expected, value, ttl)` 메서드는 `get`이 반환할 값이 `expected`일 때만 `value`를 쓰고, 실제로 썼는지를 반환합니다. `value`가 `None`이면 키를 삭제합니다. `ttl`은 만료까지 남은 시간(초)이며, 만료되지 않는 경우에는 `None`입니다.

이 예제는 `str(key)`를 키로 삼아 SQL 테이블에 값을 보관합니다. `fetch_value`는 직접 제공합니다. 이 함수는 사용 중인 데이터베이스 라이브러리로 SQL 문 하나를 실행하고 커밋한 뒤, 결과에 담긴 단일 값이나 `None`을 반환합니다.

```python title="store.py" hl_lines="27 30"
--8<-- "docs_src/oauth_many_users/tutorial003.py"
```

한 번에 한 프로세스만 사용자의 토큰을 갱신하도록 비교와 쓰기는 **원자적**으로 수행해야 합니다. 예제는 행을 읽은 뒤로 그 행이 바뀌지 않았을 때만 값을 씁니다.

값에는 토큰이 들어 있고 SDK는 이 값을 암호화하지 않은 채 저장소에 전달하므로, 예제에서는 값을 암호화합니다. 암호화 키는 `Fernet.generate_key()`로 한 번만 만들고 모든 프로세스에 같은 키를 제공하세요. 같은 값을 두 번 암호화하면 결과가 서로 다르므로 `expected`는 복호화한 값과 비교하세요.

만료된 행은 때때로 삭제하세요.

## 신뢰할 수 없는 서버 {#servers-you-dont-trust}

사용자가 MCP 서버를 직접 추가할 수 있다면 애플리케이션이 어떤 URL로 요청을 보낼지 그 서버가 결정하게 됩니다. 이런 요청은 사설 주소를 차단하는 **이그레스 프록시**를 거쳐 보내세요.

```python title="app.py" hl_lines="16 22"
--8<-- "docs_src/oauth_many_users/tutorial004.py"
```

두 HTTP 클라이언트 모두에 프록시를 설정하세요. 하나는 `OAuthApp`이 OAuth 요청에 사용하고, 다른 하나는 트랜스포트가 MCP 요청에 사용합니다.

프록시는 서버가 어떤 토큰을 요구할 수 있는지는 제한하지 않습니다. 이를 제한하려면 [MCP 서버가 정하는 것](oauth.md#what-the-mcp-server-chooses)을 참고하세요.

## 요약 {#recap}

* `OAuthApp`을 하나 만들고, 사용자와 MCP 서버마다 `oauth.auth(url, user_id=...)` 메서드를 호출하세요.
* `AuthorizationRequiredError`를 잡고, `start_authorization()`에서 받은 URL을 사용자에게 링크로 보여 주세요.
* 리디렉션 URI에서는 자체 로그인에서 얻은 사용자와 세션으로 `finish_authorization()`을 호출하세요.
* `status()`는 사용자가 연결되어 있는지 알려 주고, `delete_tokens()`는 연결을 해제합니다.
* 저장소에는 `get`과 원자적인 `compare_and_set`, 두 메서드가 필요합니다.
* 사용자가 서버를 직접 추가한다면 이그레스 프록시를 사용하세요.

서버나 클라이언트 기업마다 달라지는 설정은 **[OAuth 맞춤 설정](oauth-customising.md)**에서 확인하세요.
