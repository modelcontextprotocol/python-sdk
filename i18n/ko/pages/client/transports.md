---
translation:
  sections: [9cac816674181eb0, eb2a7808a8afd6c5, 6993a30c9078a642, 10d151f2cc75317f, 5d4728457f10bbe0, 92742ba36533633d, 2d24a863ee28313e]
  tool: 1
---
# 클라이언트 트랜스포트 {#client-transports}

모든 `Client`는 메시지를 실제로 전달하는 **트랜스포트**를 통해 서버와 통신합니다.

트랜스포트를 따로 설정할 일은 없습니다. `Client`는 위치 인자 하나를 받아 그 타입으로 트랜스포트를 결정합니다.

각 트랜스포트의 **서버** 쪽 내용(`mcp.run()`이 하는 일과 배포하는 대상)은 **[서버 실행하기](../run/index.md)**에서 다룹니다.

## Streamable HTTP {#streamable-http}

URL 문자열을 전달하면 **Streamable HTTP**를 사용합니다. 배포할 때 쓰는 트랜스포트이자 가장 먼저 고려할 트랜스포트입니다.

```python title="client.py" hl_lines="5"
--8<-- "docs_src/client_transports/tutorial002.py"
```

이것이 프로덕션 클라이언트의 전부입니다. `Client`가 URL을 알아서 `streamable_http_client(...)`로 감싸고, 내부에서는 MCP에 맞게 설정한 `httpx2.AsyncClient`를 사용합니다. 연결/쓰기/풀 타임아웃은 30초이고, 읽기 타임아웃은 서버가 응답 스트림을 계속 열어 둘 수 있으므로 300초입니다.

!!! check
    생성만 한 `Client`는 연결된 상태가 **아닙니다**. 생성할 때는 트랜스포트를 고르기만 하고,
    실제로 여는 것은 `async with`입니다. 블록에 진입하기 전에 연결을 사용하려고 하면 SDK가 다음과 같이 알려 줍니다.

    ```text
    RuntimeError: Client must be used within an async context manager
    ```

    `Client("http://...")`를 작성한 시점에는 주소를 조회하지도, 데이터를 가져오지도, 프로세스를 생성하지도 않습니다. 이 줄에는 비용이 들지 않습니다.

### 직접 만든 `httpx2.AsyncClient` 사용하기 {#bring-your-own-httpx2asyncclient}

토큰이나 OAuth를 쓸 때는 `Client(url, auth=...)`로 충분합니다. **[OAuth](oauth.md)**를 참고하세요.

자체 헤더, 쿠키, 프록시, mTLS 또는 다른 타임아웃이 필요해지면 `httpx2.AsyncClient`를 직접 만들어 `streamable_http_client`에 전달하세요.

```python title="client.py" hl_lines="8-13"
--8<-- "docs_src/client_transports/tutorial003.py"
```

눈여겨볼 점이 두 가지 있습니다.

* `httpx2.AsyncClient`는 만든 쪽이 소유하므로 진입과 종료도 **직접** 처리합니다. SDK는 자신이 만들지 않은 클라이언트를 절대 닫지 않습니다.
* `streamable_http_client(url, http_client=...)`는 트랜스포트를 반환하고, `Client(transport)`는 이를 다른 인자와 똑같이 받습니다.

`timeout=` 설정은 그대로 두세요. SDK 자체 클라이언트가 쓰는 값(30초, 읽기는 300초)입니다. 타임아웃 없이 만든 `httpx2.AsyncClient`에는 `httpx2`의 기본값인 5초가 적용되고, 그보다 오래 걸리는 도구 호출은 읽기 타임아웃으로 실패합니다.

TLS와 관련해 한 가지 참고할 점이 있습니다. `httpx2`는 내장 CA 목록이 아니라 운영 체제의 신뢰 저장소를 기준으로
인증서를 검증합니다([`truststore`](https://pypi.org/project/truststore/) 사용). 사용할 수 있는
시스템 CA 저장소가 없는 환경(일부 최소 구성 컨테이너)에서는 표준 `SSL_CERT_FILE`/`SSL_CERT_DIR`
환경 변수를 설정하거나 `httpx2.AsyncClient`에 `verify=ssl_context`를 명시적으로
전달하세요(배경 설명은
[`httpx`와 `httpx-sse`를 `httpx2`로 대체](../migration.md#httpx-and-httpx-sse-replaced-by-httpx2) 참고).

### 더 큰 SSE 이벤트 {#larger-sse-events}

서버가 큰 도구 결과나 알림을 SSE 이벤트 하나로 보낸다면 `max_sse_event_size`를 전달하세요.

```python title="client.py" hl_lines="6-9"
--8<-- "docs_src/client_transports/tutorial005.py"
```

기본값은 이벤트당 1MiB이며, 이벤트를 파싱하기 전의 바이트 수로 측정합니다. 이 제한은
POST 응답, GET 스트림, 재개된 스트림에 적용됩니다. POST 응답이나 재개된 스트림에서 이벤트가 제한을 넘으면
해당 요청이 SSE 오류로 실패합니다. 백그라운드 GET 스트림에서는 클라이언트가 오류를 로그에 남기고
스트림 연결을 다시 시도합니다. 서버를 신뢰할 수 있고 더 큰 이벤트가 필요하다면 `max_sse_event_size=None`으로 설정해
제한을 해제하세요. JSON 응답은 영향을 받지 않습니다. `ClientSessionGroup`을 사용한다면
`StreamableHttpParameters`에 같은 옵션을 설정하세요.

!!! warning
    예전에는 `streamable_http_client`가 `headers=` 및 `timeout=` 인자를 직접 받았지만 이제는 받지 않습니다.
    매개변수는 `url`, `http_client`, `terminate_on_close`, `max_sse_event_size`,
    [`keep_open_on_network_error`](index.md#network-errors)입니다. 습관대로 `headers=` 인자를 쓰면 다음 오류가 발생합니다.

    ```text
    TypeError: streamable_http_client() got an unexpected keyword argument 'headers'
    ```

    헤더, 인증, 프록시, 타임아웃은 모두 전달하는 `httpx2.AsyncClient` 하나에 설정합니다.
    반면 `max_sse_event_size`는 MCP 트랜스포트의 SSE 리더에 적용됩니다.

!!! info
    `httpx2`는 익숙한 `httpx` API를 그대로 유지하므로, `httpx`를 안다면 여기서 인증,
    프록시, 이벤트 훅, 재시도, 연결 수 제한을 다루는 방법도 이미 아는 셈입니다. SDK는
    [리디렉션 처리](#redirects) 외에는 아무것도 더하거나 빼지 않습니다. OAuth도
    `httpx2.AsyncClient(auth=BrowserAuth(...))` 형태로 여기에 연결합니다. 전체 흐름은 **[OAuth](oauth.md)**에서 확인하세요.

### 사용자마다 다른 토큰 {#a-different-token-for-each-user}

애플리케이션이 여러 사용자를 대신해 서버를 호출한다면 사용자마다 `Client`를 따로 만드세요. 이렇게 해도 **연결 풀**인 `httpx2.AsyncHTTPTransport` 하나를 공유할 수 있습니다.

```python title="client.py" hl_lines="9-10 17"
--8<-- "docs_src/client_transports/tutorial006.py"
```

Alice의 요청에는 Alice의 토큰이, Bob의 요청에는 Bob의 토큰이 담깁니다. 새 `Client`마다 요청이 몇 번 더 발생하므로, 해당 사용자의 호출이 남아 있는 동안에는 열어 두세요. 이 토큰을 발급받고 갱신하는 방법은 **[여러 사용자를 위한 OAuth](oauth-many-users.md)**를 참고하세요.

* 여기서는 `async with`를 각 `httpx2.AsyncClient`가 아니라 **풀**에 사용합니다. `httpx2.AsyncClient`를 하나라도 닫으면 공유 풀이 닫혀 모든 사용자의 호출이 중단됩니다.
* `verify=`, `proxy=`, `limits=` 옵션은 풀에 설정합니다. `transport=` 옵션을 쓰면 `httpx2`가 `HTTP_PROXY`와 `HTTPS_PROXY`를 무시하므로, 프록시가 필요하다면 `proxy=` 옵션을 직접 전달하세요.
* 2026-07-28 이전 버전의 서버는 접속한 `Client`마다 연결을 하나씩 열어 둘 수 있으므로, 예제에서는 풀의 기본 연결 수 제한(100개)을 해제합니다.

!!! warning
    `Client` 하나를 공유하면서 토큰만 바꿔 쓰지 마세요. **[캐시](caching.md)**가 하나뿐이고 이 캐시는
    헤더를 확인하지 않으므로, Alice를 위해 읽은 리소스가 Bob에게 반환될 수 있습니다.

### 요청별 헤더 {#per-request-headers}

상관관계 ID처럼 호출마다 값이 바뀌는 헤더는 값을 `ContextVar`에 보관하고 **요청 훅**에서 추가하세요.

```python title="client.py" hl_lines="9 12-14 18 24"
--8<-- "docs_src/client_transports/tutorial007.py"
```

훅에서는 **호출을 수행한 태스크**의 컨텍스트 변수가 보입니다. 두 주문은 `Client` 하나를 공유하면서 각자의 `X-Correlation-ID`를 보냅니다. 웹 프레임워크가 이미 요청 ID를 `ContextVar`에 보관하고 있다면 그 값을 읽으세요.

!!! tip
    값이 MCP 서버에만 필요하다면 헤더를 쓰지 않아도 됩니다. 호출에
    `meta={"com.example/order": "order-1"}` 인자를 전달하면 핸들러가
    `ctx.request_context.meta`에서 값을 찾을 수 있습니다. 이 방법은 모든 트랜스포트에서 동작합니다.

### 리디렉션 {#redirects}

트랜스포트는 전달받은 URL에 연결하며, 그 오리진 밖으로는 연결하지 않습니다.

* 스킴, 호스트, 포트가 그대로인 `307`/`308` 리디렉션은 따라가며, 같은 호스트의 `http://` → `https://` 리디렉션도 따라갑니다. 끝에 슬래시를 붙이는 흔한 `/mcp` → `/mcp/` 리디렉션이 여기에 포함됩니다.
* 그 밖의 위치로 가는 리디렉션은 따라가지 **않습니다**. 호출은 다음 오류로 실패합니다.

    ```text
    MCPError: Redirect to https://other.example.com/mcp not followed; use that URL as the endpoint if it is the intended server
    ```

    이 URL이 의도한 서버라면 설정에 넣으세요. 그렇지 않다면 서버나 그 앞단의 프록시가 잘못 설정된 것입니다.

이 규칙은 어떤 `httpx2.AsyncClient`를 전달해도 똑같이 적용됩니다. `follow_redirects` 설정은 켜져 있든 꺼져 있든 MCP 요청에 반영되지 않습니다. SDK의 OAuth provider도 자체 요청에 같은 규칙을 적용합니다.

!!! tip
    `Redirect to http://… not followed: it would downgrade this HTTPS endpoint to plain HTTP` 메시지는
    서버가 TLS 종료 프록시 뒤에 있으면서도 그 사실을 모른 채 `http://` 리디렉션을 보내고 있다는 뜻입니다.
    서버에서 수정하거나(**[배포와 확장](../run/deploy.md#behind-a-tls-terminating-proxy)**),
    메시지가 제안하는 `https://…/` URL을 그대로 사용하면 해결됩니다.

### 세션 종료 {#ending-the-session}

`2026-07-28` 이전 프로토콜 버전에서는 서버가 클라이언트의 세션을 유지할 수 있습니다. `async with` 블록을 벗어나면 `DELETE` 요청으로 세션을 종료합니다.

`anyio.fail_after()` 같은 취소 스코프가 블록을 중단할 때도 마찬가지입니다. 이 경우 클라이언트는 서버의 응답을 최대 5초 동안 기다립니다.

이 요청을 생략하고 세션을 열어 두려면 `streamable_http_client`에 `terminate_on_close=False`를 전달하세요.

## stdio {#stdio}

**stdio** 서버는 서브프로세스입니다. 클라이언트가 서버를 실행한 뒤 서버의 stdin에 JSON-RPC를 쓰고 stdout에서 JSON-RPC를 읽습니다. 데스크톱 호스트가 로컬 컴퓨터에서 서버를 실행하는 방식이 이것입니다. 이 코드에 UI를 더한 것이 **바로** 호스트이며, **[실제 호스트에 연결하기](../get-started/real-host.md)**에서는 같은 관계를 호스트 관점에서 설정 파일 형태로 살펴봅니다.

`StdioServerParameters`로 프로세스를 정의해 `Client`에 전달하세요.

```python title="client.py" hl_lines="3-7 11"
--8<-- "docs_src/client_transports/tutorial004.py"
```

블록에 진입하면 프로세스가 생성됩니다. 블록을 벗어나면 서브프로세스가 종료됩니다. stdin을 닫고 기다린 뒤, 그래도 남아 있으면 강제 종료하는 순서입니다. 직접 정리할 일은 없습니다.

자식 프로세스의 stderr 출력은 부모 프로세스의 stderr로 전달됩니다. 다른 곳으로 보내려면 `mcp`의 `stdio_client`로 트랜스포트를 직접 만들어 `Client(stdio_client(server, errlog=log_file))`처럼 대신 전달하세요.

결과에 유효한 UTF-8이 아닌 바이트가 있으면 그 자리에 대체 문자(`U+FFFD`)가 들어갑니다. 대신 해당 호출에서 `MCPError`가 발생하게 하려면 `StdioServerParameters`에 `encoding_error_handler="strict"`를 설정하세요. 서버가 다른 인코딩을 사용한다면 `encoding`을 그에 맞게 설정하세요.

!!! warning
    자식 프로세스는 부모의 환경 변수를 상속하지 **않습니다**. 최소한의 허용 목록(POSIX에서는 `HOME`, `LOGNAME`,
    `PATH`, `SHELL`, `TERM`, `USER`)만 받으므로, 직접 작성하지 않았을 수도 있는 프로세스로 민감한 정보가
    새어 나가지 않습니다.

    서버에 API 키가 필요해도 이 환경에서는 찾을 수 없습니다. `env=` 옵션으로 명시적으로 전달하세요. 이렇게 전달한
    변수는 허용 목록 위에 병합됩니다. 위 예제의 `BOOKSHOP_API_KEY`가 바로 이 경우입니다.

Windows에서는 허용 목록에 `PATH`, `SYSTEMROOT`, `PROGRAMDATA` 같은 시스템 변수가 들어 있습니다. Windows의 변수 이름은 대소문자를 구분하지 않으므로, `env=` 옵션에 `Path`를 넣으면 상속된 `PATH` 전체를 대체합니다.

## 인메모리 {#in-memory}

테스트에서는 배포할 것도, 실행할 것도 없습니다. 서버 객체를 그대로 전달하세요.

```python hl_lines="14"
--8<-- "docs_src/client_transports/tutorial001.py"
```

서브프로세스도, 포트도, 통신 채널을 오가는 바이트도 없습니다. 클라이언트와 서버는 같은 프로세스 안의 두 객체이지만, 호출은 여전히 실제 프로토콜 계층을 거칩니다. `search_books`의 목록 조회, 검증, 호출이 HTTP를 쓸 때와 똑같이 이루어집니다. **[테스트](../get-started/testing.md)**에서는 이 방식을 중심으로 전체 패턴을 구성합니다.

같은 형태를 서버 내장용 API로도 쓸 수 있습니다. 서버를 직접 생성하는 애플리케이션은 네트워크를 거치지 않고 그 서버의 도구를 호출할 수 있습니다.

## SSE {#sse}

`mcp.client.sse`의 `sse_client(url)`은 Streamable HTTP로 대체된 HTTP 트랜스포트입니다. 아직 이 트랜스포트를 쓰는 서버와 통신하려면 `Client(sse_client("http://localhost:8000/sse"))`처럼 같은 방식으로 감싸되, 새로 개발할 때는 사용하지 마세요.

서버가 보내는 메시지는 각각 이벤트 하나로 도착하며, 크기는 기본적으로 1MiB로 제한됩니다. 이보다 큰 메시지가 오면 세션이 종료됩니다. 이때 `async with` 블록은 `ExceptionGroup`을 발생시키며 끝나고, 그 안에는 제한 값을 알려 주는 `httpx2.SSEError`가 들어 있습니다.

더 큰 결과가 예상된다면 `sse_client`에 `max_sse_event_size`(바이트 단위)를 전달하세요. 신뢰하는 서버라면 `None`으로 제한을 해제할 수 있습니다.

`ClientSessionGroup`에서 제한을 변경하려면 해당 연결을 직접 연 뒤 [`connect_with_session`](session-groups.md#adding-and-removing-servers)으로 추가하세요.

## `Transport` 프로토콜 {#the-transport-protocol}

`Client` 입장에서는 위의 방식이 모두 같습니다.

메시지 스트림 쌍 `(read, write)`를 내주는 비동기 컨텍스트 매니저는 무엇이든 **트랜스포트**입니다. 정식으로는 `mcp.client`의 `Transport` 프로토콜입니다. `Client`는 타입에 따라 인자를 해석합니다. `str` 값은 `streamable_http_client(url)`이 되고, `StdioServerParameters`는 `stdio_client(params)`가 되며, 서버 객체는 프로세스 안에서 연결됩니다. 그 밖의 값은 트랜스포트로 간주해 바로 진입합니다. 이 마지막 규칙 덕분에 `stdio_client(...)`, `streamable_http_client(...)`, `sse_client(...)`를 모두 같은 자리에 넣을 수 있고, 트랜스포트를 직접 작성할 수도 있습니다.

## 요약 {#recap}

* `Client("http://.../mcp")`처럼 URL을 전달하면 프로덕션용 트랜스포트인 Streamable HTTP로 연결합니다.
* `Client(url, auth=...)`는 인증을 추가합니다. 헤더, 프록시, 타임아웃은 `streamable_http_client(url, http_client=...)`에 전달하는 `httpx2.AsyncClient`에 설정합니다. `headers=` 키워드는 없습니다.
* SSE 이벤트당 바이트 제한을 변경하려면 `streamable_http_client(url, max_sse_event_size=...)`를 사용하세요.
* 사용자마다 `Client`를 따로 두며, 연결 풀은 공유할 수 있습니다. 요청별 헤더를 설정하려면 `httpx2` 요청 훅을 사용하세요.
* 리디렉션은 URL과 같은 오리진 안에서 이루어지는 경우(끝에 슬래시를 붙이는 `307`/`308`)와 같은 호스트의 `http`→`https`만 따라갑니다. 그 밖에는 `Redirect to … not followed` 오류로 실패하므로 최종 URL을 설정하세요.
* stdio는 `Client(StdioServerParameters(...))`로 사용합니다. 자식 프로세스의 stderr 출력을 다른 곳으로 보낼 때만 `stdio_client(...)`로 직접 감싸세요.
* 서브프로세스는 부모의 환경이 아니라 허용 목록에 있는 환경 변수만 받으며, `env=` 옵션으로 여기에 변수를 추가합니다.
* `Client(mcp)`처럼 서버 객체를 전달하면 인메모리로 연결합니다. 테스트할 때나 서버를 생성한 애플리케이션에 그 서버를 내장할 때 사용하세요.
* `async with x as (read, write)` 형태로 쓸 수 있으면 무엇이든 트랜스포트입니다. `Client`는 서버 객체, URL, `StdioServerParameters`가 아닌 값을 모두 이 프로토콜로 바로 넘깁니다.
* `Client`를 생성하면 트랜스포트가 정해집니다. 트랜스포트를 여는 것은 `async with`입니다.

트랜스포트가 열리면 양쪽이 프로토콜 버전에 합의해야 합니다. 보통은 신경 쓸 일이 없지만, 필요할 때는 **[프로토콜 버전](../protocol-versions.md)**을 참고하세요.
