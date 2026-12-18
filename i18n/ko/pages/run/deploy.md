---
translation:
  sections: [28221886b198784f, 5d818b225df03626, 2e76f5cb9df15042, ce926d686730b6d0, 3be24f8ad8bb5ab9, aaf489e944ecf5d1, f25a7f860e579ecb, 697b01d95080880d]
  tool: 1
---
# 배포와 확장 {#deploy-scale}

서버는 잘 동작합니다. 이제 실제 호스트 이름과 그 뒤에서 동작할 여러 워커가 필요합니다.

이 가운데 MCP가 관여하는 부분은 거의 없습니다. ASGI 서버, 프로세스 관리자, 로드 밸런서는 직접 준비합니다. 이 페이지에서는 MCP가 **실제로** 관여하는 몇 가지만 다룹니다. 모든 배포에서 거쳐야 하는 설정 하나와 "워커가 둘 이상"일 때 SDK의 동작이 달라지는 두 지점입니다.

## 가장 먼저 확인할 것: Host 허용 목록 {#before-anything-else-the-host-allowlist}

`streamable_http_app()`은 어떤 호스트 이름 뒤에서 실행될지 알 수 없으므로 가장 안전한 localhost를 가정합니다. `transport_security=` 인자가 없으면 앱은 **DNS 리바인딩 보호**를 켜고, `Host` 헤더가 `127.0.0.1:<port>`, `localhost:<port>`, `[::1]:<port>` 중 하나인 요청만 받습니다. `Origin` 헤더가 있다면 같은 주소의 `http://` 형식이어야 합니다. 로컬 컴퓨터에서는 딱 맞는 동작입니다. 악성 웹 페이지가 DNS 이름을 `127.0.0.1`로 리바인딩해 로컬 서버를 조종하는 것을 막아 주기 때문입니다.

실제 호스트 이름 뒤에 배포하면, 따로 설정하기 전까지는 바로 이 기본값이 **모든 요청**을 거부합니다. 이 검사는 어떤 MCP 관련 처리보다도 먼저 실행되므로 요청은 작성한 코드에 닿지도 못합니다.

```text
421 Misdirected Request    Invalid Host header      the Host is not in the allowlist
403 Forbidden              Invalid Origin header    the Origin is not in the allowlist
```

해결책은 `transport_security=`입니다. 실제로 사용하는 주소를 허용 목록에 넣으세요.

```python title="server.py" hl_lines="2 13-17"
--8<-- "docs_src/deploy/tutorial001.py"
```

* `allowed_hosts` 항목은 대소문자를 제외하고 정확히 일치해야 합니다. `"mcp.example.com"` 항목은 포트가 없는 `Host` 헤더와 일치하고, `"mcp.example.com:*"` 항목은 모든 포트와 일치합니다. 둘 다 넣으세요.
* `allowed_origins`는 브라우저에만 의미가 있습니다. 브라우저 외에는 `Origin`을 보내지 않기 때문입니다. **[기존 앱에 추가하기](asgi.md)**에 나오는 CORS 설정과 짝을 이루는 서버 측 설정입니다.
* 브라우저 확장 프로그램의 오리진은 설치할 때마다 달라질 수 있으므로 `allowed_origins`에는 스킴 전체를 지정할 수도 있습니다. `"moz-extension://*"` 항목은 모든 Firefox 확장 프로그램을 허용합니다. `http`나 `https`에는 이 방식이 통하지 않습니다. `"https://app.example.com"`처럼 웹사이트의 오리진을 하나씩 나열하세요.
* `Host` 헤더를 이미 통제하는 리버스 프록시 뒤에서는 이 검사를 끄세요. `allowed_hosts=` 인자를 `validate_host=False`로 바꾸면 됩니다. `Origin`은 계속 검사합니다.
* `validate_origin=False`는 `Origin` 검사만 끕니다. 사양은 서버가 `Origin`을 검증하도록 요구하므로 이 경우에는 직접 검증해야 합니다. 그러지 않으면 CORS가 느슨하고 인증이 없는 서버의 도구를 어떤 웹사이트든 호출할 수 있습니다.
* 다른 곳에서 이미 두 헤더를 모두 검사한다면 `enable_dns_rebinding_protection=False`로 두 검사를 모두 끌 수 있습니다.
* localhost가 아닌 `host=` 값(예: `host="mcp.example.com"`)을 전달해도 그 호스트 이름이 허용 목록에 추가되지는 **않습니다**. localhost 기본값에 따라 보호가 켜지는 것을 막을 뿐이며, 그 결과 모든 Host와 Origin이 허용됩니다. 대신 `transport_security=` 인자로 의도를 명확히 밝히세요.

!!! check
    `transport_security=security` 인자를 지운 채로 앱을 배포해 보세요. 앱은 시작되고 `/mcp`도
    라우팅되지만, 모든 요청(단순한 `curl` 요청 포함)에 다음 응답이 돌아옵니다.

    ```text
    HTTP/1.1 421 Misdirected Request

    Invalid Host header
    ```

    클라이언트 쪽에서는 이 문구를 찾을 수 없습니다. `421`은 JSON-RPC 오류가 아니라 일반 텍스트
    HTTP 응답이므로 MCP 클라이언트는 일반적인 트랜스포트 오류를 발생시킵니다. 거부된 호스트 이름은
    **서버** 로그에만 경고 한 건으로 남습니다. 갓 배포한 서버가 모든 연결을 거부한다면
    다른 원인이 밝혀지기 전까지는 Host 허용 목록을 의심하세요.
    **[문제 해결](../troubleshooting.md)**도 여기서 시작합니다.

## TLS 종료 프록시 뒤에서 실행하기 {#behind-a-tls-terminating-proxy}

TLS가 프록시(인그레스, 로드 밸런서, Caddy, nginx)에서 종료되고 uvicorn이 그 뒤에서 평문 HTTP로 실행된다면, uvicorn이 프록시의 `X-Forwarded-*` 헤더를 신뢰하도록 설정하세요.

```console
uvicorn server:app --proxy-headers --forwarded-allow-ips='<proxy address>'
```

이 설정이 없으면 앱은 `http://`로 실행 중이라고 판단하며, 앱이 보내는 리디렉션(보통 `/mcp` → `/mcp/`)은 모두 `http://…` 주소를 가리킵니다. Python 클라이언트는 HTTPS 엔드포인트에서 평문 HTTP로 가는 리디렉션을 따르지 않고 그 이유를 알려 줍니다.

```text
MCPError: Redirect to http://mcp.example.com/mcp/ not followed: it would downgrade this HTTPS endpoint to plain HTTP.
```

클라이언트 쪽의 임시방편은 서버가 제공하는 정확한 URL(슬래시를 포함한 `https://mcp.example.com/mcp/`)을 설정해 리디렉션이 일어나지 않게 하는 것입니다. 근본적인 해결책은 위의 플래그입니다. 환경 변수로는 `FORWARDED_ALLOW_IPS`를 사용합니다. `*` 값은 모든 홉을 신뢰하므로 프록시 외에는 아무것도 uvicorn에 접근할 수 없을 때만 적절합니다.

## 워커와 스티키 세션이 필요한 경우 {#workers-and-who-has-to-be-sticky}

호스트 이름으로 응답이 온다면 그 뒤에 워커를 여러 개 두세요. 이를 위한 SDK 설정은 없습니다. Starlette 앱은 여느 ASGI 앱과 마찬가지로, 프로세스를 포크할 수 있는 프로그램에 앱 객체를 넘겨 확장합니다.

```console
uvicorn server:app --workers 4
```

프로세스는 4개, 소켓은 하나입니다. 이제 어떤 배포에서든 따져 봐야 하는 문제가 생깁니다. 바로 **요청이 직전 요청을 받은 워커에 도달해야 하는지 여부**입니다.

**2026-07-28** 프로토콜을 사용하는 클라이언트라면 그럴 필요가 없습니다. 최신 방식의 요청은 그 자체로 완결된 POST 하나입니다. 요청에 앞선 `initialize` 핸드셰이크도, 응답에 붙는 `Mcp-Session-Id`도, 두 번째 요청이 **되돌아갈 대상**도 없습니다. 아무 워커로나 라우팅하세요.

이는 따로 켜는 모드가 아닙니다. `stateless_http=True`가 그 스위치처럼 보이지만, 트랜스포트는 `MCP-Protocol-Version` 요청 헤더를 기준으로 라우팅해 최신 방식의 요청을 최신 핸들러에 넘기고 **반환합니다**. `stateless_http`를 읽는 줄은 그 반환문 **뒤에** 있습니다. 2026-07-28 경로에서는 이 플래그를 무시하는 것이 아니라 아예 거기까지 도달하지 않습니다. `stateless_http`는 **레거시** 경로 전용 설정이며, 최신 경로에는 구조상 세션이 없습니다.

사양 버전 2025-11-25 이하를 사용하는 레거시 클라이언트라면 이 플래그에 따라 답이 달라집니다.

| 클라이언트의 프로토콜 버전 | 세션 | 로드 밸런서가 해야 할 일 |
| --- | --- | --- |
| **2026-07-28** | 없습니다. `Mcp-Session-Id`는 설정되지 않습니다. | 없습니다. 어느 워커든 모든 요청을 처리합니다. |
| **2025-11-25 이하**(기본값) | `Mcp-Session-Id`를 사용하며, 한 워커의 메모리에 보관됩니다. | **스티키 세션**이 필요합니다. 후속 요청이 다른 워커에 도달하면 `404` *"Session not found"* 응답을 받습니다. |
| **2025-11-25 이하**, `stateless_http=True` 사용 | 없습니다. | 없습니다. 대신 서버에서 클라이언트로 가는 백채널(샘플링, 푸시 입력 요청(elicitation), `roots/list`)과 재개 기능을 잃습니다. |

스티키 세션과 레거시 경로에 따르는 비용은 별도 페이지인 **[레거시 클라이언트 지원](legacy-clients.md)**에서, 두 프로토콜 버전 자체는 **[프로토콜 버전](../protocol-versions.md)**에서 다룹니다. 여기서 중요한 것은 결론입니다. **2026-07-28 버전에서는 이미 무상태이므로 설정할 것이 없습니다.**

이 페이지의 나머지 부분에서는 무상태만으로는 해결되지 **않는** 두 가지를 다룹니다.

## 워커 간 `requestState` {#requeststate-across-workers}

**[다중 왕복](../handlers/multi-round-trip.md)** 도구는 클라이언트가 받아 와야 하는 정보(확인, 선택, 자격 증명)가 필요하므로, 답 대신 질문을 반환하고 재시도 때 작업을 마칩니다. 두 라운드 사이에 클라이언트는 서버가 발급한 불투명한 `request_state` 토큰을 보관합니다. 재시도 때 서버는 이 토큰을 다시 열어야 합니다.

관건은 **봉인에 사용한 키**입니다. 기본적으로는 서버가 생성될 때 `os.urandom(32)` 호출로 만든 키를 사용합니다. `--workers 4` 옵션으로 실행하면 프로세스 4개에서 서버가 각각 생성되므로 서로 다른 키가 4개 생깁니다. 이 키는 어디에도 기록되지 않고 공유되지도 않으며 재시작하면 사라집니다.

다음은 아무것도 설정하지 않은 서버에서, 작업 전에 먼저 묻는 도구의 예입니다.

```python title="server.py" hl_lines="14 20"
--8<-- "docs_src/deploy/tutorial002.py"
```

첫 번째 라운드가 워커 A에 도달합니다. 워커 A는 `refund:120` 값을 **자신의** 키로 봉인하고 토큰을 반환합니다. 클라이언트는 사용자에게 질문을 보여 주고 동의를 받은 뒤 재시도합니다. 이 재시도는 완전히 새로운 HTTP 요청입니다.

!!! check
    이 재시도가 워커 B에 도달하게 해 보세요. B는 자신이 발급하지 않은 토큰의 봉인을 풀려다 실패하고
    라운드 전체를 거부합니다. `refund`는 호출되지 않으며, 클라이언트는 JSON-RPC 오류를 받습니다.

    ```json
    {
      "code": -32602,
      "message": "Invalid or expired requestState",
      "data": {"reason": "invalid_request_state"}
    }
    ```

    이 메시지는 **고정되어** 있습니다. 토큰이 만료되었든, 변조되었든, 다른 인자로 재사용되었든,
    다른 워커에서 봉인되었든(실제 배포에서 단연 가장 흔한 원인) 클라이언트는 매번 같은 메시지를
    받습니다. 따라서 실제로 주고받는 메시지에서는 어떤 검사가 실패했는지 드러나지 않습니다. 진짜 이유는
    서버 로그에 `WARNING` 한 건으로 남습니다.

    ```text
    requestState rejected on tools/call: unknown key
    ```

    워커가 하나일 때는 잘 동작하던 다중 왕복 도구가 둘로 늘리자 **간헐적으로** 실패하기 시작했다면
    바로 이 문제입니다. 두 라운드는 여전히 같은 프로세스에 도달해야 하므로, 로드 밸런서가
    둘을 갈라놓을 때마다 실패합니다.

두 라운드는 서로 독립된 HTTP 요청이며, 여러 흔한 상황에서 갈라집니다. 프록시가 요청 단위로 부하를 분산하거나, 도중에 연결이 끊기거나, 배포 또는 재시작이 일어나거나, 클라이언트가 `request_state`를 저장해 두었다가 완전히 다른 프로세스에서 재개하는 경우(**[루프 직접 제어하기](../handlers/multi-round-trip.md#driving-the-loop-yourself)**)가 그렇습니다. 어느 경우든 "다른 워커"에 해당합니다.

해결책은 인자 하나입니다. 다만 챙길 부분은 **두** 가지입니다.

```python title="server.py" hl_lines="1 12 14"
--8<-- "docs_src/deploy/tutorial003.py"
```

* **`keys=[...]`** 설정은 누구나 찾아내는 부분입니다. 모든 인스턴스에 같은 시크릿(32바이트 이상)을 주면 어느 인스턴스가 발급한 토큰이든 모든 인스턴스가 봉인을 풀 수 있습니다. 봉인에는 `keys[0]` 키를 쓰고 봉인을 풀 때는 목록의 모든 키를 쓰므로, 이 목록이 키 교체용 링이 됩니다. 중단 없이 교체하는 방법은 **[키 교체](../handlers/multi-round-trip.md#rotating-keys)**에서 확인하세요.
* **서버 이름**은 거의 모두가 놓치는 부분이며, 키를 공유한 뒤에도 인스턴스 간 재시도가 실패하는 원인입니다. 봉인된 모든 토큰에는 서버의 `name`이 **audience 클레임**으로 담기고, 토큰이 돌아올 때 이를 엄격하게 검사합니다. 같은 코드로 만든 두 인스턴스는 이름이 같으므로 이 검사가 드러날 일이 없습니다. 이름을 서로 다르게 지으면(`MCPServer(f"billing-{POD}")` 같은 코드는 관측 가능성 면에서 좋은 습관처럼 보입니다) 키 공유 여부와 관계없이 인스턴스 간 재시도가 모두 위와 똑같이 거부됩니다. 로그에는 `unknown key` 대신 `audience`가 기록되지만 클라이언트는 차이를 알 수 없습니다.

시크릿은 한 번만 생성하고 모든 인스턴스에 같은 값을 전달하세요. 다음은 32바이트 미만을 전달했을 때 SDK의 오류 메시지가 실행하라고 안내하는 명령입니다.

```console
python -c "import secrets; print(secrets.token_hex(32))"
```

!!! warning "같은 키, **그리고** 같은 이름"
    다중 인스턴스 배포에서는 둘 다 공유해야 합니다. 인스턴스별 이름이 꼭 필요하다면
    대신 `RequestStateSecurity(keys=[...], audience="billing")`처럼 전체 인스턴스에 하나의 audience를 명시하세요.
    그러면 모든 인스턴스가 이름과 관계없이 `"billing"`으로 토큰을 발급하고 받아들입니다.

봉인에 관한 나머지 내용은 **[`requestState` 보호하기](../handlers/multi-round-trip.md#protecting-requeststate)**에서 확인하세요. 봉인이 바인딩하는 대상, 라운드별 `ttl`(기본값 600초), 직접 만든 코덱을 사용하는 방법, `stdio`에서는 아무것도 설정하지 않은 기본값이 딱 맞는 이유를 다룹니다. 이 페이지에서 덧붙일 내용은 **같은 키, 같은 이름**이라는 두 항목짜리 체크리스트가 전부입니다.

!!! info
    `InputRequiredResult`를 한 번도 써 본 적이 없어도 이 내용은 적용됩니다. 매개변수에
    `Resolve(...)`(**[의존성](../handlers/dependencies.md)**)를 사용하는 도구는 다중 왕복 도구이며,
    SDK가 그 도구의 `request_state`를 대신 발급하고 봉인합니다. 기본 키도, 워커 간에 생기는
    실패도, 해결책도 같습니다.

## 레플리카 간 변경 알림 {#change-notifications-across-replicas}

클라이언트의 `subscriptions/listen` 스트림은 오래 유지되는 하나의 응답이므로 끝날 때까지 한 레플리카에 고정됩니다. **다른** 레플리카에서 발행한 `ctx.notify_resource_updated(...)` 알림도 이 스트림에 도달해야 합니다.

둘을 이어 주는 것이 `SubscriptionBus`입니다. 발행은 모두 서버에 전달한 버스로 들어가고 열린 스트림도 모두 그 버스에서 수신하므로, 모든 레플리카에 같은 버스를 전달하세요.

```python title="server.py" hl_lines="2 7 9"
--8<-- "docs_src/deploy/tutorial004.py"
```

팬아웃은 스트림이 어느 서버 객체에 연결되어 있는지와 무관합니다. `InMemorySubscriptionBus` 하나를 공유하는 두 서버는 이미 이렇게 동작합니다. 한쪽에서 수신 스트림을 열고 다른 쪽에서 `edit_note`를 호출하면 스트림에 알림이 옵니다. 다만 이 인메모리 버스는 한 프로세스 안의 서버 객체만 연결하므로, 원리를 보여 줄 뿐 실제 배포용은 아닙니다.

* 실제로 프로세스가 나뉜 환경에서 **쓸 수 있는 버스는 SDK에 들어 있지 않습니다.** `SubscriptionBus`는 메서드가 두 개(`publish`와 `subscribe`)인 `Protocol`입니다. 자체 pub/sub 백엔드(Redis, NATS 등 이미 운영 중인 것) 위에 직접 구현해 `MCPServer(subscriptions=...)` 형태로 전달합니다. 구현 개요와 지켜야 할 규약은 **[구독](../handlers/subscriptions.md#scaling-past-one-process)**에서 확인하세요.
* 버스는 타입이 지정된 작은 이벤트 네 가지만 전달하며 JSON-RPC는 전달하지 않습니다. 확인 응답, 필터링, 스트림 생명 주기는 SDK가 계속 담당하므로 직접 만든 버스가 프로토콜을 깨뜨릴 수는 없습니다. 프로세스 사이에서 이벤트를 옮길 수 있을 뿐입니다.
* 스트림은 재개할 수 **없고** 이벤트는 재전송되지 **않습니다**. 레플리카가 사라지면 그 스트림도 끊기며, 클라이언트는 수신을 다시 시작하고 데이터를 다시 가져옵니다. 공유할 이벤트 저장소도, 따로 설정할 것도 없습니다. 말 그대로 같은 것을 늘리기만 하면 수평 확장이 되는 유일한 부분입니다.
* 변경 알림이 필요 없는 서버는 버스를 생략합니다. **[변경 알림을 끄세요](../handlers/subscriptions.md#turning-it-off)**.

## SDK가 제공하지 않는 것 {#what-the-sdk-does-not-give-you}

`MCPServer`는 프로토콜 구현체이지 애플리케이션 서버가 아닙니다. 다음으로 찾게 될 배포 설정은 의도적으로 빠져 있습니다.

* **`workers=` 옵션이 없습니다.** `mcp.run("streamable-http")` 호출은 uvicorn 프로세스를 정확히 하나만 시작하며, 그 이상 시작하는 일은 없습니다. 다중 프로세스로 실행하려면 `uvicorn --workers`, gunicorn, 플랫폼의 프로세스 관리자 등 이미 ASGI 배포에 쓰고 있는 프로그램에 `streamable_http_app()`을 넘기면 됩니다. 각각의 사용법은 이 페이지에서 일부러 다루지 않습니다. 여기에 옮겨 적은 내용보다 해당 문서가 더 낫기 때문입니다.
* **헬스 체크 라우트가 없습니다.** `@mcp.custom_route("/health", methods=["GET"])` 하나면 충분하며, 서버의 나머지 부분에 인증이 적용되어 있어도 이 라우트에는 절대 적용되지 않습니다. 활성 프로브에는 알맞지만 비공개 정보에는 맞지 않습니다. 예제는 **[기존 앱에 추가하기](asgi.md#custom-routes)**에서 확인하세요.
* **프로덕션 설정 객체가 없습니다.** `MCPServer`에는 타임아웃, TLS, 정상 종료, 연결 수 제한을 지정할 곳이 없습니다. 어느 것도 이 클래스의 역할이 아니기 때문입니다. 모두 ASGI 서버의 몫이므로 그쪽에서 설정합니다. 생성자가 **실제로** 받는 몇 가지 설정은 **[서버 실행하기](index.md)**에서 다룹니다.
* **기본 제공되는 `EventStore`가 없으며, 2026-07-28 버전에서는 쓸 일도 없습니다.** 재개는 상태를 유지하는 레거시 경로의 기능입니다. 최신 방식의 통신은 POST 하나와 응답 하나로 끝나므로 재개할 것이 없습니다.

## 요약 {#recap}

* 기본적으로 이 앱은 localhost로 오는 요청만 받습니다. `transport_security=TransportSecuritySettings(allowed_hosts=[...], allowed_origins=[...])` 설정은 운영을 시작하기 위한 필수 조건입니다. 이를 전달하기 전까지는 실제 호스트 이름으로 오는 모든 요청이 `421` 응답을 받고, 그 이유는 서버 로그에만 남습니다.
* TLS 종료 프록시 뒤에서는 uvicorn을 `--proxy-headers --forwarded-allow-ips=...` 옵션으로 실행하세요. 그러지 않으면 리디렉션이 `http://` 주소를 가리키고 클라이언트가 이를 거부합니다.
* 2026-07-28 버전에는 세션이 없으므로 로드 밸런서가 고정할 대상도 없습니다. 최신 방식의 요청은 플래그를 읽기도 전에 라우팅과 응답이 끝나므로 `stateless_http=True`는 레거시 전용 설정입니다.
* 기본 `requestState` 키는 프로세스마다 생성되는 `os.urandom(32)` 값입니다. 다중 왕복 재시도가 다른 워커에 도달하면 `-32602` *"Invalid or expired requestState"* 오류로 실패합니다.
* 해결책은 모든 인스턴스에 `RequestStateSecurity(keys=[...])` 설정과 같은 서버 이름을 **함께** 적용하는 것입니다. 이 이름이 토큰의 기본 audience 클레임입니다. 같은 키, 같은 이름을 기억하세요.
* 변경 알림은 공유하는 `SubscriptionBus` 하나를 통해 레플리카 간에 전달됩니다. SDK의 유일한 구현체는 프로세스 안에서만 동작하므로, 메서드가 두 개인 `Protocol`을 자체 pub/sub 위에 직접 구현해야 합니다.
* `workers=` 옵션도, 헬스 체크 라우트도, 프로덕션 설정 객체도 없습니다. ASGI 서버는 직접 준비하세요.

실제 호스트 이름 앞단에 필요한 또 한 가지는 토큰입니다. **[인가](authorization.md)**에서 확인하세요.
