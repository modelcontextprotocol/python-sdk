---
translation:
  sections: [74011e683045eea9, 9b64cc175c18b6a9, 4b41be4824030397, e3b1502da786ec33, 71e41161f143c6a9, 9ec2c1eeb8c36378, b47667184ca5b516, f81491125dcbfe8b]
  tool: 1
---
# 다중 왕복 요청 {#multi-round-trip-requests}

도구가 한 번의 왕복으로 작업을 끝내지 못할 때가 있습니다. 선택, 확인, 자격 증명처럼 사용자만 줄 수 있는 정보가 필요한 경우입니다.

2026-07-28 이전 버전에서는 서버가 클라이언트를 **역으로** 호출해 이 정보를 얻었습니다. 원래 요청을 처리하는 도중에 사용자 입력 요청(elicitation)이나 샘플링 호출 같은 별도의 요청을 클라이언트에 보내는 방식입니다. 2026-07-28 사양부터는 이 역방향 채널을 사용하지 않습니다.

대신 서버는 **반환합니다**.

## 역호출 대신 반환 {#return-dont-call-back}

서버는 `tools/call`에 `CallToolResult` 대신 **`InputRequiredResult`**로 응답합니다. 핵심 필드는 두 가지입니다.

* **`input_requests`**: 서버에 아직 필요한 정보로, 서버가 정한 이름을 키로 쓰는 딕셔너리입니다. 각 값은 `ElicitRequest`, `CreateMessageRequest`, `ListRootsRequest` 중 하나입니다.
* **`request_state`**: 불투명한 토큰입니다. 클라이언트는 재시도할 때 이 토큰을 그대로 돌려보냅니다. 내용을 읽는 것은 서버뿐입니다.

클라이언트는 각 요청을 처리한 뒤, 답변은 `input_responses`에, 토큰은 `request_state`에 담아 **같은 도구를 다시** 호출합니다. 부족했던 정보를 얻은 서버는 이제 일반적인 `CallToolResult`를 반환합니다.

프로토콜은 이것이 전부입니다. 모든 단계는 클라이언트가 서버로 보내는 평범한 요청입니다. 반대 방향으로 가는 요청은 전혀 없습니다.

## 서버 측 {#the-server-side}

`@mcp.tool()`에서는 이 결과를 직접 만들 일이 거의 없습니다. 사용자에게 묻거나(`Elicit`), 클라이언트의 LLM을 샘플링하거나(`Sample`), 클라이언트의 루트를 나열하는(`ListRoots`) 의존성을 선언하면 SDK가 `InputRequiredResult`를 대신 반환합니다. 이 방식은 **[의존성](dependencies.md)** 페이지에서 다룹니다. 두 방식을 섞어 쓸 수는 없습니다. 호출 하나에는 `input_responses`/`request_state` 채널이 하나뿐이므로, `Resolve(...)` 매개변수를 사용하는 도구는 본문에서 `InputRequiredResult`까지 반환할 수 없습니다. `InputRequiredResult` 반환을 선언하면 등록 시점에 거부되고(`InvalidSignature`), 선언하지 않고 반환하면 런타임에 호출이 실패합니다. 수동 방식에는 **저수준** `Server`를 사용하며, 이 서버의 `on_call_tool` 핸들러는 두 결과 타입 중 어느 쪽이든 반환할 수 있습니다.

```python title="server.py" hl_lines="43-46"
--8<-- "docs_src/mrtr/tutorial001.py"
```

* `on_call_tool`의 반환 타입은 `-> CallToolResult | InputRequiredResult`입니다. 두 번째 타입을 반환하는 것이 서버 측 API의 전부입니다.
* 첫 호출에서는 `params.input_responses`가 `None`이므로 가드 조건에 걸려 핸들러가 답하는 대신 질문합니다.
* 재시도할 때는 클라이언트가 보낸 `ElicitResult`가 서버가 `input_requests`에서 사용한 것과 **같은 키**(`"region"`)에 들어 있습니다.

이 파일의 나머지 부분(명시적인 `input_schema`, 직접 만든 `CallToolResult`)은 일반적인 저수준 `Server` 사용법이며 **[저수준 Server](../advanced/low-level-server.md)**에서 다룹니다. 이 페이지에서 추가되는 것은 두 번째 반환 타입뿐입니다.

## 도구 외의 활용 {#beyond-tools}

`tools/call`만 특별한 것은 아닙니다. 2026-07-28 사양부터 서버는 `prompts/get`과 `resources/read`에도 같은 방식으로 응답할 수 있습니다. `MCPServer`에서는 `@mcp.prompt()` 함수나 `@mcp.resource()` **템플릿** 함수가 `InputRequiredResult`를 직접 반환하고, 재시도에 담긴 답변을 컨텍스트에서 읽습니다.

```python title="server.py" hl_lines="20 22 24"
--8<-- "docs_src/mrtr/tutorial004.py"
```

* 첫 라운드에서는 `InputRequiredResult`를 반환합니다. 재시도할 때는 `ctx.input_responses`에 같은 키로 답변이 들어 있고, 함수는 평소의 결과를 반환합니다. 여기서는 프롬프트 메시지이고, 템플릿 리소스라면 리소스 콘텐츠입니다.
* 직접 설정한 `request_state`도 서버의 다른 모든 상태와 마찬가지로 실제로 주고받는 메시지에 실리기 전에 봉인되고, 돌아올 때 검증됩니다. 봉인이 무엇을 보장하고 언제 키를 설정해야 하는지는 아래의 **[`requestState` 보호](#protecting-requeststate)**에서 다룹니다.
* 의존성 방식이 맞지 않을 때는 `@mcp.tool()` 함수도 같은 방법으로 이 결과를 직접 반환할 수 있습니다.
* 정적 `@mcp.resource()` 함수는 해당하지 않습니다. `Context`를 받지 않으므로 재시도 내용을 읽을 방법이 없기 때문입니다. 리소스 중에서는 템플릿 리소스만 질문할 수 있습니다.
* 아래의 프로토콜 버전 규칙도 그대로 적용됩니다. 2026-07-28 이전 버전의 세션에서 `InputRequiredResult`를 반환하면 경고에서 설명하는 것과 같은 `-32603` 오류가 발생합니다.

## 클라이언트 측 {#the-client-side}

루프는 `Client`가 대신 실행합니다.

서버가 요청할 수 있는 콜백(`elicitation_callback`, `sampling_callback`, `list_roots_callback`)을 등록하고 도구를 호출하세요. `InputRequiredResult`가 도착하면 `Client`는 `input_requests`의 각 항목을 해당하는 콜백에 전달하고, 답변과 받은 그대로의 `request_state`를 담아 재시도하며, `CallToolResult`가 돌아올 때까지 이 과정을 반복합니다.

```python title="client.py" hl_lines="11 12"
--8<-- "docs_src/mrtr/tutorial003.py"
```

* 이 `elicitation_callback`은 2026-07-28 이전 버전의 서버가 역방향 채널로 `elicitation/create`를 보낼 때 호출되는 바로 그 콜백입니다. `sampling/createMessage`의 `sampling_callback`과 `roots/list`의 `list_roots_callback`도 마찬가지입니다. 2026-07-28 사양부터 서버가 클라이언트로 보내는 독립적인 RPC는 사라졌지만, 동일한 `ElicitRequest` / `CreateMessageRequest` / `ListRootsRequest` 페이로드가 `input_requests`에 담겨 같은 세 콜백으로 전달됩니다. 콜백 한 세트로 두 프로토콜 버전을 모두 지원합니다.
* `call_tool`은 평범한 `CallToolResult`를 반환합니다. 중간 라운드는 호출자에게 보이지 않습니다.
* `get_prompt`와 `read_resource`도 같은 루프를 실행합니다.

!!! check
    콜백을 등록하지 않으면 루프는 첫 라운드에서 실패합니다. SDK의 기본 콜백이
    모든 사용자 입력 요청에 오류로 응답하고, `call_tool`은 *"Elicitation not supported"* 메시지와 함께
    `MCPError`를 발생시킵니다.

루프에는 상한이 있습니다. 기본 상한은 `Client(..., input_required_max_rounds=10)`이며, 서버가 이를 넘겨서도 `InputRequiredResult`를 계속 반환하면 `call_tool`이 예외를 발생시킵니다. 라운드에 `input_requests` 없이 `request_state`만 담겨 있으면 `Client`는 잠시 대기한 뒤(50ms에서 시작해 최대 250ms까지 두 배씩 증가) 재시도합니다. 따라서 "아직 끝나지 않았음"만 알리는 서버를 쉴 새 없이 폴링하지 않습니다.

### 루프 직접 제어하기 {#driving-the-loop-yourself}

단일 프로세스 클라이언트에는 자동 루프로 충분합니다. 다음과 같은 경우에는 루프를 직접 제어하세요.

* 클라이언트가 **분산**되어 있는 경우입니다. 사용자에게 질문을 보여 주는 프로세스가 `call_tool`을 호출한 프로세스와 달라서 다른 워커가 재시도를 보냅니다. `request_state`는 자체 저장소에 보관해 프로세스 경계 너머로 전달할 수 있는 토큰이고, `input_responses`는 반대편에서 이 토큰과 함께 돌려보내는 값입니다.
* 각 라운드를 **검사**하려는 경우입니다. 모든 `input_requests` 항목을 로그에 남기거나 감사하고, 특정 종류의 요청을 거부하거나, 단계 사이에 자체 백오프를 적용할 수 있습니다.
* 라운드 횟수가 아닌 **실제 경과 시간**으로 제한하려는 경우입니다. `input_required_max_rounds`에 의존하는 대신 직접 작성한 루프를 `anyio.fail_after(...)`로 감싸세요.

한 단계 아래의 세션을 사용하세요. 여기서 `allow_input_required=True`를 지정하면 유니온 타입을 그대로 받을 수 있습니다.

```python title="client.py" hl_lines="12 13 19"
--8<-- "docs_src/mrtr/tutorial002.py"
```

* `client.session.call_tool(..., allow_input_required=True)` 호출은 반환 타입을 `CallToolResult | InputRequiredResult`로 넓힙니다. 이를 다시 좁히는 것이 `isinstance`입니다.
* 이제 `request_state`를 직접 관리합니다. 단계 사이에 저장해 두면 새 프로세스에서 대화를 재개할 수 있습니다.
* `input_requests`의 항목마다 `input_responses`의 **같은 키**에 `InputResponse`를 넣습니다. `fulfil`은 UI가 들어갈 자리이며, 이 예제에서는 답변을 하드코딩했습니다.
* 모든 단계에서 도구 이름도 같고 `arguments`도 같습니다. 재시도는 새로운 메서드가 아니라 원래 호출을 다시 수행하는 것입니다.

## `requestState` 보호 {#protecting-requeststate}

지금까지는 `request_state`를 그대로 돌려받는 값으로 다뤘고, 실제로 주고받는 메시지에서도 그것이 전부입니다. 하지만 단계 사이에는 클라이언트가 이 값을 가지고 있으므로(앞 절에서 허용한 것이 바로 이 값을 저장해 프로세스 간에 넘기는 일입니다), 돌아오는 값은 **클라이언트가 제공한 입력**입니다. 수정되었거나, 만료되었거나, 전혀 다른 호출에서 가져온 값일 수 있습니다. 사양에 따르면 이 상태가 인가, 리소스 접근, 비즈니스 로직에 영향을 줄 수 있는 경우 서버는 항상 상태의 무결성을 보호하고, 검증에 실패하면 해당 라운드를 거부해야 합니다.

`MCPServer`는 기본적으로 이 상태를 보호합니다. 모든 서버는 프로세스 시작 시 생성한 키로 나가는 `requestState`를 봉인하고 돌아오는 값을 모두 검증합니다. 리졸버 상태든 직접 만든 상태든 마찬가지입니다. 아무 설정 없이 평문을 쓰고 평문을 읽으면 되며, 실제로 주고받는 메시지에는 항상 암호화된 불투명한 토큰만 실립니다.

기본 키는 프로세스와 함께 생성되고 사라집니다. 단일 프로세스를 넘어 배포하기 전에 이 한 가지는 반드시 알아야 합니다.

```python
from mcp.server.mcpserver import MCPServer, RequestStateSecurity

# Multi-instance or restart-surviving: one or more shared secret keys (>= 32 bytes each).
mcp = MCPServer("fleet", request_state_security=RequestStateSecurity(keys=[key]))
```

* **기본값(설정 없음)**은 단일 프로세스, 즉 stdio를 쓰거나 HTTP 워커가 정확히 하나인 경우에 적합합니다. 재시도가 다른 워커, 로드 밸런서 뒤의 다른 인스턴스, 또는 재시작한 같은 서버에 도착하면 그 프로세스에는 봉인에 쓰인 키가 없습니다. 이때 클라이언트는 아래에 나오는 고정된 거부 응답을 받고 흐름을 처음부터 다시 시작해야 합니다.
* **`keys=[...]`** 설정은 재시도가 **다른 인스턴스**에 도달할 수 있거나(다중 워커 `uvicorn`, 로드 밸런싱된 HTTP) 재시작 후에도 유효해야 할 때 필수입니다. 이렇게 하면 어느 인스턴스가 발급한 토큰이든 모든 인스턴스가 검증합니다. 메커니즘은 같고, 자동 생성된 비밀 키 대신 직접 지정한 비밀 키를 쓸 뿐입니다.
* KMS나 기존 토큰 서비스 같은 자체 암호화를 사용하려면 `keys` 대신 `RequestStateSecurity(codec=...)` 설정을 전달하세요. 지켜야 할 규약은 아래의 **[자체 암호화 사용](#bring-your-own-crypto)**에서 다룹니다.

### 봉인에 담기는 정보 {#what-the-seal-carries}

기본값을 쓰든 직접 설정하든, 실제로 주고받는 메시지에서 `requestState`는 암호화되고 인증된 토큰입니다. 작성한 코드에서 이 토큰을 볼 일은 없습니다. 핸들러와 리졸버는 평문을 쓰고 평문을 읽으며(`ctx.request_state`), SDK가 내보낼 때 봉인하고 받을 때 검증합니다. 무결성 보호에 더해 각 토큰은 다음 항목에 바인딩됩니다.

* **유효 시간.** 라운드마다 새 만료 시각으로 다시 봉인하므로, `RequestStateSecurity(ttl=...)` 값(기본 600초)은 전체 흐름이 아니라 라운드별로 답변에 쓸 수 있는 시간을 제한합니다.
* **인증된 주체.** 요청에 SDK가 검증한 OAuth 액세스 토큰이 있으면 상태는 그 토큰의 클라이언트, 발급자, subject에 바인딩됩니다. 두 사용자가 하나의 OAuth 클라이언트를 공유하더라도, 한 사용자에게 발급된 상태를 다른 사용자가 쓰면 실패합니다. 검증기가 subject를 제공하지 않으면 바인딩이 클라이언트 신원만 확인하는 수준으로 약해지는데, URL 기반 클라이언트 ID에서는 해당 클라이언트 소프트웨어의 모든 사용자가 이 신원을 공유합니다. 인증이 SDK 바깥(앞단의 프록시)에서 끝나거나 트랜스포트에 인증이 없으면 바인딩할 주체가 없으므로, `RequestStateSecurity(bind_principal=...)` 설정으로 자체 신원 정보에서 주체를 제공하지 않는 한 이 검사는 동작하지 않습니다. 토큰 검증기는 어떤 구성 요소를 제공하든 일관되게 제공해야 합니다. 검증기가 어떤 요청에는 subject를 포함하고 어떤 요청에는 생략하면 흐름 도중에 주체가 바뀌어 진행 중인 라운드가 거부됩니다.
* **원래 요청.** 메서드, 도구나 프롬프트의 이름(또는 리소스 URI), 인자의 다이제스트입니다. 토큰을 다른 도구, 다른 인자, 다른 메서드에 재사용하면 실패합니다.
* **실제로 물어본 질문.** 리졸버의 모든 답변은 렌더링되어 클라이언트에 표시된 질문에 고정됩니다. 답변이 처음 도착한 라운드에서도, 기록된 답변을 나중에 재사용할 때도 마찬가지입니다. 메시지 문구나 스키마를 바꿔 다시 배포하면 서버는 오래된 답변을 사용하지 않고 다시 질문합니다. 반대로 이 고정 때문에 주의할 점도 있습니다. 메시지는 호출마다 달라지는 데이터가 아니라 도구의 인자로 만드세요. 타임스탬프나 실시간 시세로 만든 메시지는 라운드마다 다르게 렌더링되므로 기록된 답변이 모두 오래된 것으로 보이고, 서버는 클라이언트의 라운드 상한에 걸려 호출이 끝날 때까지 계속 다시 질문합니다.

이 모든 것은 SDK가 처리합니다. 직접 처리할 필요가 없고, 자체 코덱을 사용하더라도 코덱이 할 일이 아닙니다.

### 키 교체 {#rotating-keys}

새 상태는 `keys[0]` 키로 봉인하고, 검증에는 목록의 모든 키를 사용합니다. 무중단 교체는 세 단계로 이루어지며, 각 단계를 완전히 배포한 뒤 다음 단계로 넘어갑니다.

```python
RequestStateSecurity(keys=[OLD, NEW])  # 1: every instance learns to verify NEW; OLD still mints
RequestStateSecurity(keys=[NEW, OLD])  # 2: NEW mints; in-flight OLD state keeps verifying
RequestStateSecurity(keys=[NEW])       # 3: one ttl after phase 2 is fully out, retire OLD
```

절대로 발급용 키부터 바꾸지 마세요. 일부 인스턴스가 아직 검증하지 못하는 키로 발급하면 배포 도중에 진행 중인 라운드가 끊깁니다.

키의 적용 범위는 서비스 하나입니다. 봉인된 토큰에는 서버 이름도 audience 클레임으로 담기므로, 우연히 같은 비밀 키를 쓰는 다른 서비스가 발급한 토큰도 거부됩니다. 이 클레임은 이름이 고유한 만큼만 구별되므로, 정책을 명시적으로 지정한 서버는 제대로 된 이름을 갖거나 `RequestStateSecurity(audience=...)` 값을 설정해야 합니다. 이름이 없는 서버는 생성 시점에 예외를 발생시킵니다. `audience=` 옵션은 한 서비스가 발급한 상태를 다른 서비스가 받아들이도록 의도적으로 설계한 다중 서비스 구성도 지원합니다. (설정 없는 기본값에는 이 요건이 적용되지 않습니다. 키가 프로세스 밖으로 나가지 않으므로 audience 클레임으로 더 얻을 것이 없기 때문입니다.)

### 자체 암호화 사용 {#bring-your-own-crypto}

`RequestStateSecurity(codec=...)`에는 `seal(bytes) -> str` 및 `unseal(str) -> bytes` 메서드가 있고, 자신이 발급하지 않은 모든 토큰에 `InvalidRequestState`를 발생시키는 객체라면 무엇이든 전달할 수 있습니다. 대표적인 형태는 KMS를 이용한 봉투 암호화로, 시작할 때 데이터 키를 한 번 복호화해 두고 토큰별 암호 연산은 로컬에서 수행합니다.

```python title="server.py" hl_lines="12 26-27 34-35 38"
--8<-- "docs_src/mrtr/tutorial005.py"
```

TTL, 주체 바인딩, 요청 바인딩은 코덱이 할 일이 **아닙니다**. 어떤 코덱을 쓰든 SDK가 `seal` 전에 이 정보를 페이로드에 붙이고 `unseal` 후에 다시 검증합니다. 코덱이 책임질 것은 무결성(변조되었으면 예외 발생), 그리고 가능하다면 기밀성뿐입니다.

### 검증 실패 시 동작 {#when-verification-fails}

들어온 토큰이 변조되었든, 만료되었든, 다른 요청이나 주체에 재사용되었든, 이 서버가 모르는 키로 봉인되었든 모든 실패에는 같은 응답이 돌아갑니다.

```json
{"code": -32602, "message": "Invalid or expired requestState"}
```

원인과 관계없이 고정된 메시지 하나만 쓰므로, 실제로 주고받는 메시지에서는 어느 검사가 실패했는지 드러나지 않습니다. 진짜 원인은 서버 로그에 남습니다. `tools/call`, `prompts/get`, `resources/read`로 들어오는 `requestState`는 모두 검사하며, 상태를 전혀 발급하지 않는 핸들러로 오는 값도 예외가 아닙니다. 실무에서 가장 흔한 거부 원인은 공격자가 아닙니다. 기본값인 프로세스 로컬 키를 쓰는 서버에 재시작 전이나 다른 인스턴스에서 비롯된 재시도가 도착하는 경우입니다. 이때 클라이언트는 흐름을 다시 시작하며, 이것이 문제가 된다면 `keys=[...]` 설정으로 해결할 수 있습니다.

### 직접 만든 상태 {#hand-built-state}

도구, 프롬프트, 리소스 템플릿 함수에서 `InputRequiredResult`를 반환하며 직접 설정한 `request_state`도 코드 변경 없이 리졸버 상태와 같은 메커니즘으로 봉인되고 검증됩니다. 평문을 쓰고 평문을 읽으면 되며, 위의 모든 바인딩이 적용됩니다.

설정을 하더라도 SDK가 대신 고정할 수 없는 것이 하나 있는데, 바로 질문의 동일성입니다. SDK는 상태에 담긴 답변이 **직접 작성한** 질문 중 어느 것에 해당하는지 알지 못합니다. 질문을 키로 삼아 답변을 저장한다면 상태에 자체 질문 식별자를 넣고 재시도 때 확인하세요.

저수준 `Server`는 편의 기능이 기본으로 제공되지 않는 계층입니다. `MCPServer`와 달리 보호 경계를 직접 추가하기 전에는 아무것도 봉인되지 않으며, 그전까지 `request_state`는 작성한 그대로 실제로 주고받는 메시지에 실립니다. 한 줄로 활성화하는 방법은 **[저수준 Server](../advanced/low-level-server.md#the-other-handlers)**에 나와 있습니다.

## 2026-07-28 전용 결과 {#a-2026-07-28-result}

`InputRequiredResult`는 프로토콜 버전 **2026-07-28**에만 있습니다. `Client`의 기본값인 `mode="auto"`는 어떤 연결에서든 이 버전을 감지합니다. 연결한 뒤에는 `client.protocol_version`으로 어떤 버전이 정해졌는지 확인할 수 있습니다.

!!! warning
    2026-07-28 이전 버전의 세션에는 `InputRequiredResult`를 담을 곳이 없습니다. `mode="legacy"` 연결에서
    핸들러가 이 결과를 반환하면 러너가 협상된 버전으로 직렬화하지 못하고,
    클라이언트는 `-32603` *"Handler returned an invalid result"* 오류를 받습니다. 두 프로토콜 버전을 모두
    지원하는 서버는 이 결과를 사용하기 전에 `ctx.protocol_version`을 확인해야 합니다.

!!! info
    2026-07-28 연결에서는 **URL 모드 입력 요청**도 바로 이 메커니즘을 사용합니다.
    `input_requests`의 항목은 매개변수가 `ElicitRequestURLParams`인 `ElicitRequest`이며, 사용자가
    외부에서 진행되는 흐름을 마치면 클라이언트가 호출을 재시도합니다. 루프는 같고 새로운 API도 없습니다.
    고수준 서버 쪽 내용은 **[사용자 입력 요청](elicitation.md)**에서 다룹니다.

## 요약 {#recap}

* 2026-07-28 사양부터 호출 도중에 입력이 필요한 서버는 `InputRequiredResult`를 **반환합니다**. 클라이언트에 요청을 보내는 일은 없습니다.
* `input_requests`는 서버에 필요한 정보입니다. `request_state`는 서버만 읽는 불투명한 재개 토큰입니다.
* 재시도 루프는 `Client`가 대신 실행합니다. `elicitation_callback` / `sampling_callback` / `list_roots_callback`을 등록하면 `call_tool`이 평범한 `CallToolResult`를 반환합니다. 루프의 상한은 `input_required_max_rounds`(기본값 10)로 정합니다.
* 라운드를 검사하거나 저장하려면 `client.session.call_tool(..., allow_input_required=True)` 호출을 사용하고 `while isinstance(result, InputRequiredResult)` 루프를 직접 제어하세요.
* `@mcp.tool()`에서는 사용자에게 묻는 의존성이 이 결과를 대신 만들어 줍니다(**[의존성](dependencies.md)**). 수동 방식에는 **저수준** `Server`를 사용합니다.
* 프롬프트와 리소스에서도 사용할 수 있습니다. `@mcp.prompt()` 함수나 템플릿 `@mcp.resource()` 함수가 `InputRequiredResult`를 직접 반환하고 재시도 때 `ctx.input_responses`를 읽습니다.
* `requestState`는 클라이언트가 제공한 입력으로 돌아오므로, `MCPServer`는 리졸버 상태든 직접 만든 상태든 기본적으로 프로세스 로컬 키로 봉인합니다. 다중 인스턴스 배포에서는 `RequestStateSecurity(keys=[...])` 설정(또는 자체 코덱)을 전달해 다른 인스턴스가 발급한 토큰도 모든 인스턴스가 검증할 수 있게 합니다. 봉인은 모든 토큰을 유효 시간과 원래 요청에 바인딩하며, 요청에 SDK가 검증한 인증 정보가 있거나 `bind_principal=` 옵션으로 자체 신원 정보를 제공하면 인증된 주체에도 바인딩합니다(**[`requestState` 보호](#protecting-requeststate)**).

이 메커니즘은 서버가 시작하는 샘플링을 비롯한 푸시 방식의 역방향 채널 전체를 대체합니다. **[지원 중단 예정 기능](../deprecated.md)**을 참고하세요.
