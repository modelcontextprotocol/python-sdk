---
translation:
  sections: [0cca7ca283e95b40, 59b883c1363f6d63, 812b414557fb0c35, 6859e3451a3d025a, a7bfc888bd48be8f, dec1de370098f8d0, c26345c1fea6dad5, a71241e595dae604, e2e37abf718ac775]
  tool: 1
---
# 미들웨어 {#middleware}

**미들웨어**는 서버가 받는 모든 메시지를 감싸는 비동기 함수 하나입니다.

`async (ctx, call_next)` 형태로 작성해 `server.middleware`에 추가합니다.
타입이 지정된 매개변수와 결과로 메서드 하나를 감싸려면 [`MethodMiddleware`를 상속하세요](#showing-different-tools-to-different-users).
클라이언트 쪽은 **[클라이언트 미들웨어](../client/middleware.md)**를 참고하세요.

!!! warning
    미들웨어 목록은 소스에 **잠정적**이라고 표시되어 있습니다. 시그니처와 동작 방식이
    2.x 마이너 릴리스에서 바뀔 수 있습니다.

`MCPServer`는 생성할 때 이 목록을 받아(`MCPServer(name, middleware=[...])`)
`mcp.middleware`로 노출하고, 저수준 `Server`는 같은 목록을 `server.middleware`로 노출합니다. 일부
예제는 저수준 `Server`를 사용합니다. `Server(name, on_call_tool=...)` 형태가 낯설다면
**[저수준 Server](low-level-server.md)**를 먼저 읽어 보세요.

## 시간 측정 미들웨어 {#a-timing-middleware}

서버 하나, 도구 하나, 그리고 메시지마다 걸린 시간을 로그로 남기는 미들웨어 하나로 이루어진 예제입니다.

```python title="server.py" hl_lines="39-45 49"
--8<-- "docs_src/middleware/tutorial001.py"
```

* `ctx`는 핸들러가 받는 것과 같은 `ServerRequestContext`입니다. `ctx.method`는 원시
  메서드 문자열이고, `ctx.params`는 검증을 거치기 **전**의 원시 매개변수입니다.
* `call_next(ctx)`는 체인의 나머지 단계인 검증, 핸들러 조회, 핸들러를 실행합니다.
  그 반환값을 그대로 반환하면 응답은 바뀌지 않습니다.
* `try`/`finally`는 일부러 넣은 것입니다. 실패는 `call_next`에서 나오는 예외로 미들웨어에
  전달되므로, 예외를 발생시킨 핸들러도 시간이 측정됩니다.
* `server.middleware.append(...)` 호출로 미들웨어를 등록합니다. 목록은 가장 바깥쪽부터 실행되므로
  `middleware[0]` 항목이 통신 채널에 가장 가깝습니다.

### 직접 해 보기 {#try-it}

클라이언트를 연결하고 도구 목록을 조회한 뒤 하나를 호출해 보세요. 로그에 **세** 줄이 남습니다.

```text
server/discover took 18.3 ms
tools/list took 0.1 ms
tools/call took 0.1 ms
```

호출은 두 번 했는데 로그는 세 줄입니다. 첫 줄은 `server/discover`로, 아직 아무것도 요청하지 않은 시점에
클라이언트가 연결을 설정하려고 보낸 요청입니다.

바로 이 점이 핵심입니다. 미들웨어는 들어오는 **모든** 메시지를 감쌉니다.

* 연결 설정을 감쌉니다. `server/discover`, 또는 레거시 세션의 `initialize`와 `notifications/initialized`가
  여기에 해당합니다.
* 서버에 도달하는 모든 요청과 모든 알림을 감쌉니다. 알림에서는
  `ctx.request_id is None`이 참이고 `call_next(ctx)`가 `None`을 반환하며, 미들웨어가 무엇을 반환하든 버려집니다.
  (`2026-07-28` 버전의 Streamable HTTP에서는
  [`Method`](writing-extensions.md#sending-notifications)로 등록된 알림만 서버에 도달합니다.)
* 서버에 핸들러가 없는 메서드까지 감쌉니다. `call_next`가 발생시킨
  `MCPError(-32601, "Method not found")` 예외는 미들웨어를 **거쳐** 클라이언트로 전달됩니다.

## 동시 실행 제한 {#a-concurrency-cap}

미들웨어가 반드시 `call_next(ctx)`를 호출할 필요는 없습니다. 대신 `MCPError`를 발생시키면 그 메시지
하나만 **거부**됩니다. 연결은 유지되고 다음 메시지는 그대로 통과합니다.

검색할 때마다 연결 4개짜리 풀에서 연결 하나를 점유한다고 가정해 보세요. 다음 미들웨어는 도구 호출을
4개까지 동시에 실행하도록 허용하고 다섯 번째는 거부합니다.

```python title="server.py" hl_lines="15-16 40-55 59"
--8<-- "docs_src/middleware/tutorial002.py"
```

* `tools/call`만 세기 때문에, 서버는 도구 호출을 거부하는 동안에도 `server/discover`와 `tools/list`에
  계속 응답합니다.
* MCP에는 "서버 사용 중" 오류 코드가 정의되어 있지 않으므로 `SERVER_BUSY`는 이 서버가 자체적으로 정의한 코드입니다.
* 거부하면 서버가 과부하 상태임을 클라이언트가 바로 알 수 있습니다. 호출자를 기다리게
  하고 싶다면 대신 `call_next(ctx)`를 `anyio.CapacityLimiter`로 감싸세요.

발생한 `MCPError`는 모델이 아니라 클라이언트 애플리케이션으로 전달됩니다. 모델이 메시지를 읽게
하려면 대신 `is_error=True`인 도구 결과를 반환하세요. 아래에서 설명하는 **응답**이 바로 이 방식입니다.

## 사용자마다 다른 도구 보여 주기 {#showing-different-tools-to-different-users}

손님과 직원이 같은 서버를 사용하지만 `restock`은 직원만 보거나 호출할 수 있게 하려는 상황을 가정해 보세요.

`MethodMiddleware`를 상속하세요. 이 클래스에는 매개변수와 결과에 타입이 지정된 **훅**이 메서드마다 있습니다. 다음
두 훅은 호출자의 [액세스 토큰](../run/authorization.md#the-callers-identity)에
`staff` 스코프가 있는지 확인합니다.

```python title="server.py" hl_lines="18 25-28 36-39 42"
--8<-- "docs_src/middleware/tutorial004.py"
```

* 목록이 사용자마다 다르므로 `on_list_tools`는 `cache_scope`를 `"private"` 값으로 설정합니다. 이렇게 하면
  [공유 캐시](../client/caching.md)가 한 사용자의 목록을 다른 사용자에게 반환하지 않습니다.
* 클라이언트는 목록에 없는 도구도 호출할 수 있으므로 `on_call_tool`에서도 확인합니다. `ToolError`는 도구 안에서만
  동작하므로 이 훅은 오류 결과를 반환합니다.
* **[인가](../run/authorization.md)**를 설정하기 전에는 토큰을 가진 호출자가 없으므로 누구에게나
  `search_books`만 보입니다.

프롬프트와 리소스에도 훅이 있습니다. 어떤 훅이든 `params`나 결과를 수정하거나, 자체 결과를 반환하거나,
`MCPError`를 발생시켜 거부할 수 있습니다.

| 기능 | 훅 |
| --- | --- |
| 도구 | `on_list_tools`, `on_call_tool` |
| 프롬프트 | `on_list_prompts`, `on_get_prompt` |
| 리소스 | `on_list_resources`, `on_list_resource_templates`, `on_read_resource` |
| 자동 완성 | `on_completion` |
| 구독 | `on_subscriptions_listen` |

!!! warning
    호출자가 읽을 수 있는 URI나 전달할 수 있는 인자를 제한하려면 핸들러에서 확인하세요.
    `MCPServer`는 미들웨어가 실행된 뒤에 URI와 인자를 디코딩하기 때문입니다. `files://payroll.csv`를 차단하는 훅도 `files://payroll%2Ecsv`는 그대로 허용합니다.

## 도구 결과 크기 제한하기 {#limiting-the-size-of-tool-results}

범위가 넓은 검색은 한 번만으로도 모델의 컨텍스트 윈도를 가득 채울 만큼 많은 텍스트를 반환할 수 있습니다. 모든 도구에
같은 한도를 적용하려면 `on_call_tool`에서 결과를 확인하세요.

```python title="server.py" hl_lines="14-20 23"
--8<-- "docs_src/middleware/tutorial005.py"
```

`Book`을 검색하면 제목 10,000개가 모두 일치하므로, 모델은 오류를 받고 범위를 좁힌 검색어로 다시 시도할 수 있습니다.

`isinstance` 검사를 넣은 이유는 도구 호출이 `InputRequiredResult`나 확장에서 나온
`Result`도 반환할 수 있기 때문입니다. `on_get_prompt`와 `on_read_resource`에도 비슷한 검사가 필요합니다.

!!! warning
    이메일 주소를 가릴 때처럼 결과를 교체하지 않고 수정한다면
    `content`와 `structured_content`를 모두 바꾸세요. 도구의 출력은 양쪽에 다 들어 있습니다.

## 사용자가 접근 권한을 잃었을 때 알림 중단하기 {#stopping-notifications-when-a-user-loses-access}

`subscriptions/listen` 스트림은 몇 시간씩 열려 있을 수 있습니다. 권한을
[스트림이 열릴 때](../handlers/subscriptions.md#deciding-who-may-watch)만 확인하면, 리소스 접근 권한을 잃은 사용자도
리소스가 바뀔 때마다 계속 알림을 받습니다.

알림을 보내기 전에 매번 확인하려면 `OutgoingMiddleware`를 추가하세요.

```python title="server.py" hl_lines="17-20 23"
--8<-- "docs_src/middleware/tutorial003.py"
```

`subject`에 사용자 이름을 넣는 토큰 검증기로 [인가](../run/authorization.md)를 설정하면
Alice와 Bob 모두 보고서를 구독할 수 있습니다.
`READERS`에서 Bob을 제거하면 다음 판매 알림은 Alice만 받습니다.

* `check_access`는 서버가 요청의 결과에 앞서 보내는 메시지를 하나하나 받습니다. 구독
  이벤트, 진행 상황 업데이트, 사용자 정의 알림이 여기에 해당합니다. `message.context`는 그 요청의 `ctx`입니다.
* `call_next(message)`는 알림을 보냅니다. 이를 호출하지 않고 반환하면 알림은 버려지고
  스트림은 열린 채로 유지됩니다.
* `get_access_token()`은 구독자가 스트림을 열 때 사용한 토큰을 반환합니다. 이 토큰의 스코프는
  최신이 아닐 수 있으므로 `can_read`는 사용자의 현재 권한을 조회합니다.

## 미들웨어 안에서 할 수 있는 일 {#what-you-can-do-inside-one}

`(ctx, call_next)` 함수가 할 수 있는 일은 네 가지입니다. 부담이 적은 것부터 나열하면 다음과 같습니다.

* **관찰.** 시간을 재고, 횟수를 세고, 로그를 남깁니다. 위의 시간 측정 미들웨어가 그 예입니다.
* **거부.** `call_next(ctx)`를 호출하는 **대신** `MCPError`를 발생시키면 그 메시지 하나에만
  JSON-RPC 오류로 응답합니다. 연결은 유지되고 다음 메시지는 그대로 통과합니다. 위의
  동시 실행 제한이 그 예입니다. 서버가 호출자별로 `subscriptions/listen` 접근을 제어할 때도 이 방법을 씁니다.
  구독 페이지의 **[구독을 허용할 대상 정하기](../handlers/subscriptions.md#deciding-who-may-watch)**에서
  차근차근 설명합니다.
* **재작성.** `ctx`는 데이터클래스입니다. `await call_next(dataclasses.replace(ctx, params=...))` 호출은
  클라이언트가 보낸 것과 다른 매개변수를 체인의 나머지 단계에 넘깁니다. `_meta`를 바꾸려면 대신
  `ctx.with_meta({key: value})` 값을 전달하세요. 값을 `None`으로 지정하면 해당 항목이 제거됩니다. `initialize`는
  절대 재작성하지 마세요. 클라이언트가 돌려받는 결과는 재작성한 매개변수로 만들어지지만,
  서버는 실제로 주고받은 메시지의 원래 매개변수로 연결 상태를 확정합니다. 그러면 양쪽이
  협상 내용을 서로 다르게 이해한 채 핸드셰이크를 끝낼 수 있습니다.
* **응답.** `call_next(ctx)`를 호출하지 않고 결과를 반환하면 그 결과가 응답으로 클라이언트에
  전달됩니다. `call_next`는 완성된 프로토콜상 형식을 넘겨주고 파이프라인은 미들웨어의 반환값에
  전혀 손대지 않으므로, 결과 메시지 전체를 직접 다룹니다. 2026-07-28 연결에서는
  `_meta`의 `serverInfo` 신원 정보도 여기에 포함됩니다. SDK는 이 정보를 핸들러의 결과에는 추가하지만 미들웨어가 만든 결과에는 추가하지 않습니다.

!!! check
    `initialize`도 미들웨어가 감싸는 대상이며, 여기에 쓸 수 있는 훅은 미들웨어가
    **유일**합니다. `add_request_handler`로 직접 맡으려고 하면 SDK가 거부합니다.

    ```text
    ValueError: 'initialize' is handled by the server runner and cannot be overridden;
    use Server.middleware to observe or wrap initialization
    ```

!!! warning
    `initialize`는 인라인으로 처리됩니다. 즉, 미들웨어 체인이 반환할 때까지 서버는 들어오는 메시지를
    더 읽지 않습니다. 따라서 `initialize`를 처리하는 도중에 `ctx.session.send_request(...)` 호출이나
    사용자 입력 요청(elicitation)처럼 서버가 클라이언트로 보내는 요청을 기다리면 **연결이 교착 상태에 빠집니다**.
    기다리는 응답을 끝내 읽을 수 없기 때문입니다. 응답을 기다리지 않는 알림은 괜찮습니다.

## 기본으로 켜져 있는 유일한 미들웨어 {#the-one-middleware-that-ships-on-by-default}

모든 서버의 목록에는 미들웨어 하나가 이미 들어 있습니다. 메시지마다
OpenTelemetry 스팬을 내보내는 미들웨어입니다. 직접 추가할 필요가 없고, 대개는
신경 쓸 일도 없습니다. 익스포터를 설치하기 전에는 아무 동작도 하지 않으며, 별도의
**[OpenTelemetry](../run/opentelemetry.md)** 페이지에서 다룹니다.

!!! info
    ASGI 미들웨어를 작성해 본 적이 있다면 이미 익숙한 형태입니다. Starlette의
    `(scope, receive, send)`가 `(ctx, call_next)`로 바뀌었고, 트랜스포트를 거친 **뒤**에
    원시 HTTP 요청이 아닌 디코딩된 메시지를 대상으로 실행됩니다. 둘은 함께 쓸 수 있습니다. `streamable_http_app()`에
    적용한 Starlette 미들웨어는 HTTP를 다루고, 이 미들웨어는 MCP를 다룹니다.

## 요약 {#recap}

* 미들웨어는 `async (ctx, call_next) -> result` 형태입니다. `MCPServer(middleware=[...])` 형태로 전달하거나
  `mcp.middleware`에 추가하며, 저수준 `Server`에서는 `server.middleware`에 추가합니다.
* 서버에 도달하는 **모든** 메시지(`server/discover`, `initialize`,
  요청, 알림, 알 수 없는 메서드)를 감싸며 가장 바깥쪽부터 실행됩니다.
* 타입이 지정된 매개변수와 결과로 메서드 하나를 감싸려면 `MethodMiddleware`를 상속하세요.
* 알림과 요청은 `ctx.request_id is None`으로 구분합니다.
* 메시지 하나를 거부하려면 `call_next`를 호출하는 대신 예외를 발생시키세요. 연결은 유지됩니다.
* `OutgoingMiddleware(fn)`은 핸들러가 결과에 앞서 보내는 메시지를 감쌉니다.
* 확장의 미들웨어는 직접 작성한 미들웨어의 안쪽에서 실행됩니다. 전체 단계는 **[미들웨어 순서](extension-points.md#middleware-order)**에
  나와 있습니다.
* SDK 자체의 OpenTelemetry 트레이싱도 미들웨어이며, 이미 목록에 들어 있습니다.
  **[OpenTelemetry](../run/opentelemetry.md)**를 참고하세요.
* 미들웨어는 잠정적이므로 2.x 마이너 릴리스에서 바뀔 수 있습니다.

요청을 감싸는 요소는 이것이 전부입니다. 요청을 애초에 실행할지 말지는 **[인가](../run/authorization.md)**가
결정합니다.
