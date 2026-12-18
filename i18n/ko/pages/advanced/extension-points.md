---
translation:
  sections: [3915ee81a7a7cafa, 42288e2fbd9043b3, d42ec9bbba09d71b, 82cfd88f5a321655]
  tool: 1
---
# 확장 지점 {#extension-points}

**확장 지점**은 별도의 패키지가 클라이언트나 서버에 동작을 추가할 수 있게 해 주는 공개
API입니다. [SEP-3371](https://github.com/modelcontextprotocol/modelcontextprotocol/pull/3371)은
등록, 사용자 정의 메서드, 미들웨어라는 세 가지 확장 지점을 정의합니다.

SDK는 클라이언트와 서버 역할 모두에서 SEP-3371을 구현하며,
[몇 가지 차이점](#differences-from-the-sep)이 있습니다. 예제는 **[확장 사용하기](extensions.md)**와
**[확장 작성하기](writing-extensions.md)**에서 확인하세요.

| | 서버 | 클라이언트 |
| --- | --- | --- |
| **등록** | | |
| 확장 활성화 | `MCPServer(extensions=...)`, `apply_extensions()` | `Client(extensions=...)` |
| 확장의 지원 기능 선언 | `identifier`, `settings()` | `identifier`, `settings()` |
| 의존성 선언 | `requires_extensions`, `requires_capabilities` | `requires_extensions`, `requires_capabilities` |
| 등록된 확장 목록 조회 | `server.extensions`, `on_extensions_registered()` | `client.extensions`, `on_extensions_registered()` |
| 상대측의 지원 기능 조회 | `ctx.session`의 `client_capabilities` | `client.server_capabilities` |
| **사용자 정의 메서드** | | |
| 처리 | `methods()` 안의 `Method.server_binding()`, `Server.add_method()` | `notifications()` 안의 `Method.client_binding()` |
| 전송 | `ctx.session.notify()` | `client.request()`, `client.notify()` |
| **미들웨어** | | |
| 애플리케이션에서 추가 | `MCPServer(middleware=...)`, `server.middleware` | `Client(middleware=...)` |
| 확장에서 추가 | `middleware_layers()` | `middleware_layers()` |
| 클라이언트의 메시지 감싸기 | `MethodMiddleware`, `async (ctx, call_next)` | `async (message, call_next)` |
| 서버의 알림 감싸기 | `OutgoingMiddleware` | `NotificationFilter` |

## 잠정적 API {#provisional-apis}

**잠정적** API는 2.x 마이너 릴리스에서 변경될 수 있습니다. 미들웨어는 잠정적 API입니다. 다음 API도
SEP-3371이 Final 상태가 될 때까지는 잠정적입니다.

* `Method`, `client.request()`, `client.notify()`, `ctx.session.notify()` 및 그 밖에
  `Method`를 받는 모든 호출
* `apply_extensions`, `ResourceProvider`, `MCPServer.extensions`, `ctx.extension_state()`, `ctx.with_meta()`,
  `client.extension()`
* 확장의 `extension_lifespan`, `requires_extensions`, `requires_capabilities`, `on_extensions_registered`

이 중 일부에는 안정적인 대안이 있습니다.

| 목적 | 사용할 API |
| --- | --- |
| 사용자 정의 요청 처리 | `methods()`에서 반환하는 `MethodBinding(name, params_type, handler)` |
| 사용자 정의 요청 전송 | `Request` 하위 클래스와 함께 사용하는 `client.session.send_request()` |
| 클라이언트에서 사용자 정의 알림 처리 | `notifications()`에서 반환하는 `NotificationBinding` |
| 서버에서 도구 호출 전후에 코드 실행 | `Extension.intercept_tool_call()` 재정의 |

## 미들웨어 순서 {#middleware-order}

양쪽 모두 애플리케이션의 미들웨어가 목록 순서대로 먼저 실행됩니다. 이어서 각 확장의 미들웨어가
`extensions=[...]` 순서대로 실행되며, 한 확장 안에서는 그 확장의 목록 순서를 따릅니다. 결과, 오류,
서버의 알림은 역순으로 통과합니다. 의존성은 순서에 영향을 주지 않습니다.

클라이언트가 요청을 보낼 때의 순서는 다음과 같습니다.

1. 클라이언트가 캐시를 확인하고 매개변수를 직렬화한 뒤, 트레이스 컨텍스트를 포함한 자체 `_meta` 항목을
   추가합니다.
2. 애플리케이션의 미들웨어가 실행됩니다.
3. 확장의 미들웨어가 실행됩니다.
4. 클라이언트가 요청 ID, 진행 상황 토큰, HTTP 헤더를 추가하고 요청을 보냅니다.
5. 결과가 미들웨어를 거쳐 돌아오면 클라이언트가 결과를 검증합니다.

서버가 요청을 받을 때의 순서는 다음과 같습니다.

1. 트랜스포트가 인가 여부를 확인하고 JSON-RPC 메시지를 파싱합니다.
2. SDK의 내장 미들웨어가 실행된 다음 애플리케이션의 미들웨어가 실행됩니다.
3. 서버가 핸들러를 찾고 매개변수를 검증합니다.
4. 확장의 미들웨어가 실행됩니다.
5. `intercept_tool_call` 훅이나 리소스 provider가 실행된 다음 핸들러가 실행됩니다.
6. 결과가 확장의 미들웨어를 거쳐 돌아옵니다. 그러면 서버가 결과를 검증하고
   직렬화한 뒤 애플리케이션의 미들웨어를 거쳐 반환합니다.

직접 작성한 미들웨어를 두 확장 사이에서 실행하려면 첫 번째 확장의 하위 클래스를 만들고
`middleware_layers()`에서 `[*super().middleware_layers(), your_middleware]` 목록을 반환하세요.

한 요청의 응답 스트림 안에서는 메시지 순서가 유지됩니다. 서로 다른 요청과
알림은 서버가 동시에 처리하므로 각 핸들러는 어떤 순서로든 시작될 수 있습니다.

## SEP와의 차이점 {#differences-from-the-sep}

확장에 영향을 줄 가능성이 가장 큰 차이점은 다음과 같습니다.

* 도구 이름이나 리소스 URI가 이미 등록되어 있으면 `MCPServer`는 오류를 발생시키는 대신 경고를 로그에 남기고
  먼저 등록된 항목을 유지합니다. 도구와 리소스에는 접두사를 붙이세요.
* `NotificationFilter`는 동기 방식이며 `call_next`가 없습니다. 사용자 정의 알림이 도착했을 때
  작업을 `await`로 기다리려면 `Method.client_binding()`을 사용하세요.
* SDK가 보내는 `notifications/cancelled`는 클라이언트 미들웨어를 거치지 않습니다. 요청이 취소된 뒤
  정리 작업을 하려면 `call_next`를 `try`/`finally`로 감싸세요.
* 코어 요청과 결과에서는 값이 `null`인 `_meta` 항목을 SDK가 제거합니다. 항목이 없는 경우와
  `null`인 경우를 똑같이 처리하세요.
