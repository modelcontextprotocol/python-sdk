---
translation:
  sections: [adf3c545b5be46b6, 916cd3ab1c03f461, 32ef568335dd95a7, 54c684b5a91db504, 6af7e49db9129ec3, 06b0238c174186af, 0abc5ea5cb7ff6b3]
  tool: 1
---
# 클라이언트 콜백 {#client-callbacks}

MCP의 요청은 거의 모두 클라이언트에서 서버로, 한 방향으로 흐릅니다.

서버도 **클라이언트**에 요청할 수 있습니다. 사용자에게 질문하거나, 사용자의 모델로 샘플링하거나, 사용자의 작업 공간 폴더를 나열해 달라는 요청입니다. 이런 요청에는 `Client(...)`에 **콜백**을 전달해서 응답합니다.

## 질문하는 서버 {#a-server-that-asks}

다음 서버의 도구는 혼자서는 작업을 끝낼 수 없습니다.

```python title="server.py" hl_lines="16"
--8<-- "docs_src/client_callbacks/tutorial001.py"
```

* `ctx.elicit(...)` 호출은 `elicitation/create` 요청을 **클라이언트로** 보내고 기다립니다.
* 누군가(폼을 작성하는 사람이나 클라이언트 코드)가 `name`을 제공할 때까지 도구는 결과를 반환하지 않습니다.

여기까지가 서버 쪽이며, **[사용자 입력 요청(elicitation)](../handlers/elicitation.md)** 페이지에서 다룹니다. 이 페이지에서는 통신 채널의 반대쪽을 다룹니다.

## 사용자 입력 요청 콜백 {#the-elicitation-callback}

```python title="client.py" hl_lines="6-10 16-17"
--8<-- "docs_src/client_callbacks/tutorial002.py"
```

* 사용자 입력 요청 콜백은 `async (context, params) -> ElicitResult` 형태입니다.
* `params.message`는 질문입니다. `params.requested_schema`는 서버가 원하는 답변의 JSON Schema입니다. 실제 클라이언트는 이 스키마로 폼을 렌더링하지만, 이 예제는 값을 자동으로 채웁니다.
* `ElicitResult(action="accept", content={...})`, `action="decline"`, `action="cancel"` 중 하나를 반환합니다. 그 밖의 선택지는 `ErrorData(...)`뿐이며, 이를 반환하면 요청이 거부되고 호출 전체가 실패합니다.
* `context`는 `ClientRequestContext`입니다. 현재 연결된 `session`, 서버의 `request_id`, 서버가 첨부한 `meta`(있는 경우)가 들어 있습니다.

!!! tip
    `params`는 두 가지 사용자 입력 요청 모드의 유니온입니다. 여기서는 `params.mode`가 `"form"`이며, `"url"` 요청에는
    스키마 대신 `params.url`이 담깁니다. 콜백 하나가 두 모드를 모두 처리하므로 `params.mode`로 분기하세요.
    전체 패턴은 **[사용자 입력 요청](../handlers/elicitation.md)**에서 확인하세요.

### 직접 해 보기 {#try-it}

`issue_card`를 호출하고 양쪽에서 일어나는 일을 살펴보세요.

콜백은 서버의 질문을 이미 파싱된 상태로 받습니다.

```python
params.mode              # 'form'
params.message           # 'What name should go on the card?'
params.requested_schema  # {'properties': {'name': {'title': 'Name', 'type': 'string'}},
                         #  'required': ['name'], 'title': 'CardHolder', 'type': 'object'}
```

콜백이 응답하면 도구 안에서 `ctx.elicit(...)` 호출이 재개되고 도구 실행이 끝납니다.

```python
result.content  # [TextContent(type='text', text='Card issued to Ada Lovelace.')]
```

클라이언트가 `tools/call`을 한 번 보내고, 반대로 서버가 `elicitation/create`를 한 번 보내고, 작성한 함수가 여기에 응답합니다. 이 모든 과정이 한 번의 도구 호출 안에서 일어납니다.

!!! info
    `Client(...)` 호출의 `mode="legacy"`는 중요한 역할을 합니다. 기본적으로 `Client(...)`는 최신
    프로토콜 경로로 협상하는데, 이 경로에는 서버가 클라이언트로 요청을 보낼 역방향 채널이 없습니다. 그래서 `ctx.elicit` 호출은
    콜백이 실행되기도 전에 실패합니다. 이를 결정하는 것은 트랜스포트가 아니라 협상된
    프로토콜입니다. 클라이언트가 이런 요청에 응답해야 한다면 항상 `mode="legacy"`로
    고정하세요. 이 페이지를 검증하는 테스트도 모두 그렇게 합니다. 자세한 내용은 **[프로토콜 버전](../protocol-versions.md)**에서 확인하세요.

    2026-07-28 세션에서도 콜백은 여전히 쓰이며, 요청을 전달받는 방식만 다릅니다. 도구가
    `ElicitRequest`를 담은 `InputRequiredResult`를 반환하면 `Client`가 그 항목을 동일한
    `elicitation_callback`에 전달하고 호출을 자동으로 재시도합니다. 이 흐름이 **[다중 왕복 요청](../handlers/multi-round-trip.md)**입니다.

## 콜백 등록이 곧 지원 기능 선언 {#a-callback-is-a-capability}

클라이언트가 사용자 입력 요청에 응답할 수 있다고 서버에 직접 알린 적은 없습니다. SDK가 대신 알렸습니다.

클라이언트는 연결할 때 서버와 마찬가지로 자신의 `capabilities`를 선언합니다. 이 객체는 직접 작성하지 않습니다. **콜백 등록이 곧 선언입니다.**

| 전달하는 인자 | 클라이언트가 선언하는 내용 |
| --- | --- |
| `elicitation_callback=` | `"elicitation": {"form": {}, "url": {}}` |
| `sampling_callback=` | `"sampling": {}` |
| `list_roots_callback=` | `"roots": {"listChanged": true}` |
| 없음 | `{}` |

샘플링에는 하위 지원 기능이 있습니다. 샘플러가 `tools` / `tool_choice` 매개변수를 처리한다면 `sampling_callback`과 함께 `sampling_capabilities=SamplingCapability(tools=SamplingToolsCapability())` 인자를 전달하세요. 서버가 이 매개변수를 보내려면 먼저 `sampling.tools`가 선언된 것을 확인해야 합니다.

`logging_callback`과 `message_handler`는 표에 없습니다. 이 둘은 알림을 처리하며, 알림에는 지원 기능이 필요하지 않습니다.

서버는 `ctx.session.check_client_capability(...)`로 이 선언을 읽습니다. 선언을 읽는 도구를 추가하세요.

```python title="server.py" hl_lines="23-31"
--8<-- "docs_src/client_callbacks/tutorial003.py"
```

`elicitation_callback`만 전달해 연결한 뒤 이 도구를 호출하세요.

```python
result.structured_content  # {'result': ['elicitation']}
```

콜백 세 개를 모두 전달하면 결과는 `['elicitation', 'sampling', 'roots']`입니다. 하나도 전달하지 않으면 `[]`입니다.

!!! check
    이번에는 일부러 잘못된 방법을 써 보세요. `elicitation_callback` **없이** 연결한 채로 `issue_card`를 호출하세요.

    서버의 `elicitation/create` 요청은 여전히 클라이언트에 도착하지만, 처리할 수 있다고 선언한 적이 없으므로
    SDK가 대신 오류로 응답합니다. 이 오류 때문에 호출 전체가 실패합니다.
    `call_tool`은 `is_error` 결과를 반환하지 않고 예외를 발생시킵니다.

    ```text
    MCPError: Elicitation not supported
    ```

    이 오류는 도구 오류가 아니라 프로토콜 오류(`-32600`, *invalid request*)이므로 모델이
    읽고 재시도할 내용이 없습니다. 그래서 `client_features`가 유용합니다. 올바르게 동작하는 서버는
    요청하기 전에 먼저 확인합니다.

### 사용자 입력 요청 모드 하나만 선언하기 {#declare-only-one-elicitation-mode}

클라이언트가 폼은 표시할 수 있어도 URL을 열 방법은 없을 수 있습니다. 이럴 때는 `elicitation_capabilities`로 알리세요.

```python title="client.py" hl_lines="5 20"
--8<-- "docs_src/client_callbacks/tutorial005.py"
```

이제 클라이언트가 선언하는 내용은 `"elicitation": {"form": {}}`입니다. URL 모드만 선언하려면 `form=` 대신 `url=UrlElicitationCapability()` 인자를 사용하세요.

선언하지 않은 모드로 서버가 사용자 입력 요청을 보내면 콜백은 실행되지 않습니다. SDK가 대신 `-32602`(*invalid params*) 오류로 요청을 거부합니다.

```text
MCPError: Elicitation mode 'url' not supported
```

## 지원 중단 예정인 두 콜백 {#the-deprecated-pair}

`sampling_callback`은 `sampling/createMessage`에 응답합니다. 서버가 **클라이언트 쪽** 모델에 completion을 생성해 달라고 보내는 요청입니다. `list_roots_callback`은 `roots/list`에 응답합니다. 서버가 어느 디렉터리에서 작업할 수 있는지 묻는 요청입니다.

둘 다 동작하며, 둘 다 위의 규칙을 따릅니다. 그리고 둘 다 **2026-07-28 사양부터 제거되는** RPC를 처리합니다. 최신 서버는 요청 처리 도중에 클라이언트를 역으로 호출하지 않고, 요청을 도구 결과에 담아 돌려줍니다(**[다중 왕복 요청](../handlers/multi-round-trip.md)**). 콜백 자체는 여전히 쓰입니다. `InputRequiredResult`에 `CreateMessageRequest`나 `ListRootsRequest`가 담겨 있으면 `Client`의 자동 루프가 여기서 등록한 바로 그 `sampling_callback`이나 `list_roots_callback`에 요청을 전달합니다. 전체 목록은 **[지원 중단 예정 기능](../deprecated.md)**에서 확인하세요.

아직 전환하지 않은 서버와 통신하려면 여전히 이 콜백이 필요합니다. 시그니처는 다음과 같습니다.

```python title="client.py"
--8<-- "docs_src/client_callbacks/tutorial004.py"
```

* 샘플링 콜백은 `CreateMessageRequestParams` 전체(`messages`, `model_preferences`, `max_tokens`)를 받아 `CreateMessageResult`를 반환합니다. 모델은 원하는 방식으로 **직접** 실행하며, SDK는 요청을 전달하기만 합니다.
* 루트 콜백은 요청 매개변수를 전혀 받지 않으며 `ListRootsResult`를 반환합니다.
* 두 콜백 모두 결과 대신 `ErrorData(...)`를 반환해 요청을 거부할 수 있습니다.

`elicitation_callback`과 똑같은 방식으로 `Client(...)`에 전달하세요.

## 알림 콜백 {#the-notification-callbacks}

콜백이 두 개 더 있습니다. 둘 다 아무것도 선언하지 않습니다.

`logging_callback`은 서버가 보내는 `notifications/message`를 `LoggingMessageNotificationParams`(`level`, `logger`, `data`) 형태로 받습니다. 프로토콜 로깅 자체가 2026-07-28 사양부터 지원 중단 예정이므로(대안은 **[로깅](../handlers/logging.md)**에서 확인하세요), 이 콜백은 아직 프로토콜 로그를 내보내는 서버를 위한 것입니다. 2026-07-28 연결에서는 콜백만으로는 아무것도 받지 못합니다. 2026-07-28 서버는 옵트인한 요청에만 로그 메시지를 보내기 때문입니다. `Client(...)`에 `log_level="info"`(또는 다른 레벨) 인자를 전달하면 모든 요청에 옵트인 정보가 붙고 해당 레벨 이상의 로그를 받습니다. 2026-07-28 이전 버전 서버는 이 설정을 무시하고 기존 `logging/setLevel` 동작을 유지합니다.

`message_handler`는 모든 것을 받는 핸들러입니다. 세션이 노출하는 서버 알림은 모두 전용 콜백뿐 아니라 이 핸들러에도 전달되며, 스트림 기반 트랜스포트에서는 트랜스포트 수준의 `Exception`도 모두 전달됩니다. 다만 두 가지는 전달되지 않습니다. `notifications/cancelled`는 SDK가 노출하지 않고 직접 적용하며, 활성 상태인 `listen()` 스트림의 구독 확인은 해당 스트림이 소비합니다. 매개변수에는 `IncomingMessage`(`ServerNotification | Exception`, `mcp.client`에서 제공) 어노테이션을 붙이세요. 알아 둘 만한 패턴은 `if isinstance(message, Exception): raise message` 하나입니다. 이렇게 하면 연결이 끊겼을 때 오류가 묻히지 않고 분명하게 드러납니다.

## 요약 {#recap}

* 서버는 클라이언트에 요청을 보낼 수 있습니다. 이 요청에는 `Client(...)`에 전달한 콜백으로 응답합니다.
* 현행 기능에 해당하는 것은 사용자 입력 요청 콜백입니다. `async (context, params) -> ElicitResult` 형태의 함수 하나로 폼 모드와 URL 모드를 모두 처리합니다.
* **콜백 등록이 곧 지원 기능 선언입니다.** 콜백이 없으면 SDK가 서버의 요청을 대신 거부하고 호출 전체가 `MCPError`로 실패합니다.
* 서버는 요청하기 전에 `ctx.session.check_client_capability(...)`로 지원 여부를 확인합니다.
* `sampling_callback`과 `list_roots_callback`도 같은 방식으로 동작하지만 지원 중단 예정인 기능을 처리합니다. 최신 서버는 그 대신 다중 왕복 요청을 사용합니다.
* `logging_callback`과 `message_handler`는 알림을 받습니다. 아무것도 선언하지 않습니다.

`Client(...)`의 첫 번째 인자가 트랜스포트를 결정합니다. **[클라이언트 트랜스포트](transports.md)**에서 모든 종류를 다룹니다.
