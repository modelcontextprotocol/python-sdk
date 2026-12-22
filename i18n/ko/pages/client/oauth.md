---
translation:
  sections: [250244bd99956dd0, 17baf110c2a74b9f, f32a14a47df5f5d1, 69317aad2e630b7d, 418dff7bf30b8c2a, 181a6bc60dfc8144, 13bd03950c0a212b, 4805db0d6c48fb0b]
  tool: 1
---
# OAuth {#oauth}

보호된 MCP 서버는 **액세스 토큰**을 받기 전까지 `401 Unauthorized`로 응답합니다.

`Client`에 `auth=`를 전달하면 SDK가 토큰을 알아서 처리합니다. 전달할 값은 무엇을 만드는지에 따라 달라집니다.

| 상황 | 사용할 클래스 |
| --- | --- |
| 사람이 로그인하는 스크립트, CLI 또는 데스크톱 애플리케이션 | [`BrowserAuth`](#signing-in-with-a-browser) |
| 자체 자격 증명이 있는 서비스 | [`ClientCredentialsAuth`](#machine-to-machine) |
| 다른 곳에서 받은 토큰 | [`BearerAuth`](#a-token-you-already-have) |
| 여러 사용자가 쓰는 웹 애플리케이션 | [`OAuthApp`](oauth-many-users.md) |

이 페이지는 클라이언트 쪽을 다룹니다. 직접 작성한 서버를 보호하려면 **[인가](../run/authorization.md)** 페이지를 참고하세요.

## 브라우저로 로그인하기 {#signing-in-with-a-browser}

```python title="client.py" hl_lines="8-9"
--8<-- "docs_src/oauth/tutorial001.py"
```

`"Bookshop Agent"`는 애플리케이션 이름으로, 사용자가 승인할 때 화면에 표시될 수 있습니다.

MCP 서버가 `401`로 응답하면 `BrowserAuth`는 다음 순서로 동작합니다.

1. 해당 MCP 서버용 토큰을 발급하는 **인가 서버**를 찾습니다.
2. 인가 서버에 애플리케이션을 등록합니다.
3. 사용자의 브라우저를 열고, 사용자가 승인할 때까지 로컬 포트에서 기다립니다.
4. 토큰을 받아 요청을 다시 보냅니다.

그 뒤로는 필요할 때마다 액세스 토큰을 갱신합니다. 토큰을 더 이상 갱신할 수 없거나 요청에 **스코프**(`books:read` 같은 권한)가 더 필요하면 브라우저가 다시 열립니다. 사용자가 최근 5분 동안 해당 MCP 서버에 이미 다섯 번 로그인했다면 브라우저가 열리는 대신 요청에서 `OAuthError`가 발생합니다.

!!! tip
    `Client`는 URL과 함께 쓸 때만 `auth=`를 받습니다.
    [직접 만든 HTTP 클라이언트를 사용](transports.md#bring-your-own-httpx2asyncclient)한다면 같은
    객체를 `httpx2.AsyncClient(auth=auth)`처럼 그 HTTP 클라이언트에 전달하세요. OAuth 요청은 별도의 HTTP
    클라이언트를 사용하므로, 프록시나 사설 CA가 필요하다면
    `BrowserAuth`에 `http_client_factory=lambda: httpx2.AsyncClient(...)`도 전달하세요.

### 로그인 상태 유지하기 {#staying-signed-in}

토큰은 기본적으로 메모리에 보관되므로 사용자는 실행할 때마다 로그인하게 됩니다. 다음 실행에서도 토큰을 유지하려면 **저장소**를 전달하세요.

```python title="client.py" hl_lines="8-9 19"
--8<-- "docs_src/oauth/tutorial002.py"
```

* `FileOAuthStore`는 토큰을 암호화해 해당 디렉터리의 파일에 보관합니다. 여러 프로세스가 함께 사용할 수 있습니다.
* 토큰은 MCP 서버 URL마다 따로 관리되므로, `BrowserAuth` 하나를 모든 서버에 쓸 수 있습니다.
* `for_server()`는 서버 하나의 토큰을 관리하는 객체를 반환합니다. 이 객체의 `authorize()`는 사용자 로그인을 바로 진행합니다. `delete_tokens()`는 토큰을 삭제하고 인가 서버에 토큰 폐기를 요청합니다.

토큰을 다른 곳에 보관하려면 [저장소를 직접 작성하세요](oauth-many-users.md#writing-a-store).

### 암호화 키 {#the-encryption-key}

키는 `secrets.token_hex(32)`로 한 번만 생성하고, 코드나 저장소 디렉터리에는 두지 마세요. 서버나 컨테이너에서는 `os.environ[...]` 구문으로 읽으세요. 값이 `None`이면 암호화가 꺼지므로 `os.environ.get()`은 사용하지 마세요.

CLI나 데스크톱 애플리케이션에서는 처음 실행할 때 키를 생성해 운영 체제의 키체인에 보관하세요. 다음 예제는 별도로 설치하는 [`keyring`](https://pypi.org/project/keyring/) 패키지를 사용합니다.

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

키체인이 없는 머신에서는 `keyring`이 오류를 발생시키므로 환경 변수를 사용하세요.

키를 추가하거나 바꾸거나 잃어버리면 사용자는 다시 로그인하게 됩니다. 기존 파일에 든 토큰은 저장소가 읽을 수도 폐기할 수도 없으므로 그 파일을 삭제하세요.

토큰을 암호화하지 않고 저장하려면 `encryption_key=None`을 전달하세요. 이 경우 파일 사본이 있는 사람은 누구나 토큰을 사용할 수 있습니다.

## 클라이언트 ID 얻기 {#getting-a-client-id}

인가 서버는 **클라이언트 ID**로 애플리케이션을 식별합니다. 기본적으로 SDK는 사용자가 처음 로그인할 때 동적 클라이언트 등록으로 클라이언트 ID를 요청합니다. 이 방식은 설정이 필요 없지만 모든 인가 서버가 허용하지는 않으므로 다른 방법이 두 가지 더 있습니다. [클라이언트 ID 메타데이터 문서](#a-client-id-metadata-document)를 게시하거나 [수동으로 등록](#a-pre-registered-client)하는 방법입니다. 두 방법 모두 리디렉션 URI를 알아야 합니다.

### 리디렉션 URI {#redirect-uris}

사용자가 승인하면 인가 서버는 코드와 함께 사용자의 브라우저를 **리디렉션 URI**로 보내고, SDK는 이 코드를 토큰으로 교환합니다. SDK가 코드를 발급한 서버에만 그 코드를 보내려면 어느 인가 서버가 발급했는지 알아야 합니다([RFC 9700](https://datatracker.ietf.org/doc/html/rfc9700#section-4.4.2)).

그래서 `redirect_uri`의 경로에는 **`{issuer_hash}`** 플레이스홀더가 있어야 합니다. SDK는 이 플레이스홀더를 **발급자**의 해시로 바꿉니다. 발급자는 인가 서버를 식별하는 URL입니다. 기본적으로 `BrowserAuth`는 비어 있는 포트에서 `http://127.0.0.1/{issuer_hash}/callback`을 사용합니다.

### 클라이언트 ID 메타데이터 문서 {#a-client-id-metadata-document}

MCP 사양은 이 방법을 권장하며, 동적 클라이언트 등록은 지원 중단 예정(deprecated)으로 지정하고 있습니다. 애플리케이션을 설명하는 JSON 문서를 HTTPS URL에 게시하면 그 URL이 클라이언트 ID가 됩니다.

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

`redirect_uris`에는 `{issuer_hash}` 대신 `cimd`를 쓰세요. 모든 인가 서버가 이 URI 하나로 리디렉션하므로, 각 인가 서버는 `iss` 매개변수를 추가해 자신이 어느 서버인지 밝혀야 합니다([RFC 9207](https://datatracker.ietf.org/doc/html/rfc9207)).

문서의 URL을 `client_metadata_url`로 전달하세요.

```python title="client.py" hl_lines="8"
--8<-- "docs_src/oauth/tutorial003.py"
```

SDK는 클라이언트 ID 메타데이터 문서와 `iss` 매개변수를 지원하는 인가 서버에는 이 URL을 사용하고, 나머지 인가 서버에는 동적으로 등록합니다.

### 사전 등록된 클라이언트 {#a-pre-registered-client}

일부 인가 서버에서는 애플리케이션을 수동으로 등록해야 합니다. 이때는 해시를 채워 넣은 리디렉션 URI를 제출하세요. 해시는 **`issuer_hash()`** 함수가 반환합니다.

```python
from mcp.client.oauth import issuer_hash

value = issuer_hash("https://auth.example.com")
print(f"http://127.0.0.1:3030/{value}/callback")
```

그런 다음 발급받은 클라이언트 ID를 **`ServerSettings`** 객체에 넣으세요. MCP 서버 하나에 적용할 옵션을 담는 객체입니다.

```python title="client.py" hl_lines="9-13"
--8<-- "docs_src/oauth/tutorial004.py"
```

* `issuer`는 애플리케이션을 등록한 인가 서버입니다. MCP 서버가 다른 인가 서버를 사용하면 `OAuthError`가 발생합니다.
* `redirect_uri`는 등록한 URI이며, 해시 부분은 `{issuer_hash}`로 씁니다. `BrowserAuth`는 비어 있는 포트를 고르는 대신 이 주소에서 수신 대기합니다.
* 시크릿을 발급받았다면 `RegisteredClient`에 `client_secret=`을 추가하고, `token_endpoint_auth_method=` 값도 알고 있다면 함께 추가하세요.

### 고정 리디렉션 URI {#a-fixed-redirect-uri}

이미 등록한 URI를 바꿀 수 없거나 인가 서버가 특정 경로만 허용한다면, 해당 MCP 서버의 `ServerSettings`에 `redirect_uri`와 **`allow_fixed_redirect_uri=True`** 옵션을 설정하세요. 이 옵션을 켜면 SDK는 `iss`를 지원하지 않는 인가 서버에도 클라이언트 ID 메타데이터 문서를 사용할 수 있습니다. 어느 인가 서버가 코드를 발급했는지 SDK가 구분하지 못할 수 있으므로, 신뢰하는 MCP 서버에만 설정하세요.

## 머신 간 통신 {#machine-to-machine}

매일 밤 실행되는 작업에는 로그인할 사람이 없습니다. 이런 작업은 자체 클라이언트 ID와 시크릿으로 **클라이언트 자격 증명** 그랜트를 사용합니다.

```python title="client.py" hl_lines="10-16"
--8<-- "docs_src/oauth/tutorial005.py"
```

`issuer`는 이 자격 증명을 발급한 인가 서버입니다. MCP 서버가 다른 인가 서버를 명시하더라도 SDK는 이 인가 서버에서 액세스 토큰을 받고, 토큰이 만료되면 새것으로 교체합니다.

클라이언트에 시크릿 대신 개인 키가 있다면 [`assertion_provider`를 전달하세요](oauth-migration.md#with-a-private-key).

`ClientCredentialsAuth`는 MCP 서버마다 하나씩 만들고, 필요한 `scopes`만 나열하세요. 승인할 사용자가 없으므로 SDK는 MCP 서버가 요청하는 스코프를 추가하지 않습니다.

토큰의 **리소스**는 그 토큰이 유효한 URL입니다. SDK는 MCP 서버의 URL만을 대상으로 토큰을 요청합니다. 서버의 메타데이터에 오리진(`https://mcp.example.com`) 같은 다른 리소스가 명시되어 있으면 `OAuthError`가 발생합니다. 그 오리진에서 서버를 운영하는 다른 사람이 없다면 오리진을 `resource=`로 전달할 수 있습니다.

## 이미 가지고 있는 토큰 {#a-token-you-already-have}

API 키나 개인 액세스 토큰에는 `BearerAuth`를 사용하세요.

```python title="client.py" hl_lines="8"
--8<-- "docs_src/oauth/tutorial006.py"
```

요청마다 `Authorization: Bearer <token>` 헤더를 보내며, 서버가 이를 거부하면 `AuthorizationRequiredError`를 발생시킵니다. `allow_insecure_http=True`를 전달하지 않는 한, URL은 HTTPS나 루프백 주소를 사용해야 합니다.

시간이 지나면서 토큰이 바뀐다면 토큰을 반환하는 비동기 함수를 전달하세요. SDK는 요청을 보내기 전에 매번 이 함수를 호출합니다.

## 오류 처리 {#handling-errors}

인가에 실패하면 **`OAuthError`** 예외가 발생합니다. `async with Client(...)` 안에서든 밖에서든 일반 `except`로 잡을 수 있습니다.

```python title="client.py" hl_lines="10-11"
--8<-- "docs_src/oauth/tutorial007.py"
```

`error.reason`은 원인을 나타내는 짧은 이름입니다. 사용자가 거절하면 이 코드는 `Could not sign in: access_denied`를 출력합니다. 코드에서 믿고 사용할 수 있는 값은 [`OAuthError` 레퍼런스](../api/mcp/client/oauth/index.md#mcp.client.oauth.OAuthError)에 나와 있습니다.

`OAuthError`가 발생해도 현재 요청만 실패하므로, 연결된 `Client`는 열린 상태로 유지됩니다. 다음에 할 일은 네 가지 하위 클래스로 알 수 있습니다.

| 예외 | 발생한 상황 | 대처 방법 |
| --- | --- | --- |
| `AuthorizationRequiredError` | 사용할 수 있는 토큰이 없거나 토큰에 스코프가 더 필요합니다. | 사용자에게 인가를 요청하세요. `BrowserAuth`는 이 과정을 알아서 처리합니다. |
| `AuthorizationFailedError` | 사용자가 거절했거나 로그인이 완료되지 않았습니다. | 다시 시작할 수 있도록 안내하세요. |
| `OAuthUnavailableError` | 서버나 저장소를 일시적으로 사용할 수 없습니다. | 나중에 다시 시도하세요. 저장된 토큰은 유지됩니다. |
| `PreRegistrationRequiredError` | SDK가 클라이언트 ID를 얻지 못했습니다. | `error.issuer`에 [클라이언트를 사전 등록](#a-pre-registered-client)하세요. |

MCP 서버가 요청을 수락한 뒤에 인가에 실패하면 대신 `ConnectionClosedError`나 `RuntimeError`가 발생합니다. 도구가 이미 실행되었을 수 있으므로 다시 시도하면 두 번 실행될 수도 있습니다. [다중 왕복 호출](../handlers/multi-round-trip.md)은 각 왕복이 새 요청이므로 첫 번째 왕복이 끝난 뒤에도 `OAuthError`가 발생할 수 있습니다.

동적 클라이언트 등록을 사용하면 SDK는 사용자가 다시 로그인할 때 보통 클라이언트 ID를 재사용합니다. 다만 기존 클라이언트를 등록할 때 없던 스코프를 MCP 서버가 요구하거나 이전 로그인이 완료되지 않은 경우 등에는 새 클라이언트를 등록할 수도 있습니다. 2025년 프로토콜 버전을 사용하는 MCP 서버는 세션을 기존 클라이언트 ID에 묶어 두었을 수 있습니다. 이 경우 요청에서 [`SessionNotFoundError`](../troubleshooting.md#sessionnotfounderror-session-not-found)가 발생하며, 다시 연결해야 합니다.

## MCP 서버가 선택하는 항목 {#what-the-mcp-server-chooses}

사용자가 로그인할 때 MCP 서버는 자신이 받을 토큰의 인가 서버, 리소스, 스코프를 선택합니다. 각 항목은 다음과 같이 제한할 수 있습니다.

* **인가 서버.** MCP 서버가 사용할 인가 서버를 알고 있다면 해당 서버의 [`ServerSettings`](oauth-customising.md#settings-for-one-server)에 `issuer`를 설정하세요.
* **리소스.** 토큰이 유효한 곳을 뜻합니다. MCP 서버는 `https://mcp.example.com` 같은 자신의 오리진을 선택할 수 있습니다. 그 오리진에서 다른 사람도 서버를 운영한다면 `resource`를 MCP 서버의 URL로 설정하세요.
* **스코프.** MCP 서버는 `ServerSettings`의 `scopes`보다 많은 스코프를 요청할 수 있습니다. 제한을 두려면 [`select_scopes`를 재정의하세요](oauth-customising.md#changing-a-step).

!!! warning
    SDK는 인가 서버가 각 토큰을 해당 `resource`로 제한하고, 리디렉션 URI가 정확히 일치하는지
    비교하며, `iss`를 보낸다고 전제합니다. 그렇지 않으면 MCP 서버가 다른 API에도 유효한 토큰을 받을 수 있습니다.

## 요약 {#recap}

* `Client(url, auth=...)` 형태로 보호된 서버에 연결합니다.
* `BrowserAuth`는 사용자 로그인을 처리합니다. 다음 실행에서도 로그인 상태를 유지하려면 `FileOAuthStore`를 추가하세요.
* SDK는 클라이언트 ID를 얻을 때 `ServerSettings`, 클라이언트 ID 메타데이터 문서, 동적 클라이언트 등록 순으로 시도합니다.
* `ClientCredentialsAuth`는 서비스에, `BearerAuth`는 직접 관리하는 토큰에 사용합니다.
* `OAuthError`나 그 하위 클래스를 잡아 처리하세요.

스코프를 선택하거나 특정 단계를 바꾸려면 **[OAuth 사용자 정의하기](oauth-customising.md)** 페이지를 참고하세요. `mcp.client.auth`에서 임포트하는 코드가 있다면 **[OAuthClientProvider에서 마이그레이션하기](oauth-migration.md)** 페이지를 참고하세요.
