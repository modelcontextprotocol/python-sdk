---
translation:
  sections: [5c82b20cbd65ded0, 9dc22632be79a533, 1fb8f452e990c456, 42666ab914ff0cb1, c4e0cb3667fd5ff9]
  tool: 1
---
# 샘플링과 루트 {#sampling-and-roots}

핸들러는 연결된 클라이언트에 두 가지를 더 요청할 수 있습니다. 클라이언트 자체 모델의 completion(**샘플링**)과 클라이언트의 작업 공간 폴더(**루트**)입니다.

두 기능 모두 SDK가 지원하는 모든 프로토콜 버전에서 여전히 동작합니다. 다만 이를 바탕으로 설계하기 전에 다음 경고를 읽어 보세요.

!!! warning "2026-07-28 사양부터 지원 중단 예정"
    샘플링과 루트는 `2026-07-28` 사양부터 지원 중단 예정입니다([SEP-2577](https://github.com/modelcontextprotocol/modelcontextprotocol/issues/2577)). 여전히 온전히 동작하고 최소 12개월 동안 사양에 유지된 뒤에야 제거 대상이 될 수 있지만, 새 구현은 이 기능을 기반으로 하지 않는 것이 좋습니다. 권장하는 마이그레이션 방법은 샘플링 대신 LLM provider의 API와 직접 연동하고, 루트 대신 도구 매개변수, 리소스 URI 또는 서버 설정으로 디렉터리를 전달하는 것입니다. SDK 전체의 목록은 **[지원 중단 예정 기능](../deprecated.md)**에서 확인하세요.

## 샘플링: 클라이언트의 모델 빌려 쓰기 {#sampling-borrow-the-clients-model}

리졸버가 `Sample(...)`을 반환하면 도구가 completion을 받습니다. **[의존성](dependencies.md)**에서 `Elicit`을 실행할 때와 같은 의존성 메커니즘을 사용합니다.

```python title="server.py" hl_lines="10-15 19"
--8<-- "docs_src/sampling_and_roots/tutorial001.py"
```

* `Sample(messages, max_tokens=...)` 호출은 `sampling/createMessage`의 매개변수를 그대로 따릅니다. 주입되는 값은 클라이언트의 `CreateMessageResult`이며, `tools` 또는 `tool_choice`를 전달하면 대신 `CreateMessageResultWithTools`가 주입됩니다.
* 클라이언트는 `sampling` 지원 기능(`tools` 또는 `tool_choice`를 전달한다면 `sampling.tools`)을 미리 선언해야 합니다. 선언하지 않았다면 클라이언트가 처리할 수 없는 요청을 보내는 대신 호출이 `-32021` 프로토콜 오류로 실패합니다. 백채널이 없는 2026-07-28 이전 버전 세션은 요청을 보낼 통로가 없으므로 평소처럼 백채널이 없다는 오류로 실패합니다.
* `2026-07-28` 사양부터는 요청이 다중 왕복 흐름 안에서 전달되고(**[다중 왕복 요청](multi-round-trip.md)**), `2025-11-25` 버전에서는 독립된 요청으로 클라이언트에 전달됩니다. 어느 쪽이든 코드는 같지만 다중 왕복 규칙에 유의하세요. 요청은 재시도할 때마다 동일하게 만들어져야 하므로 도구의 인자와 그 밖의 변하지 않는 데이터만으로 구성하세요.
* `include_context`는 그대로 두세요. `"none"` 이외의 값은 그 자체로 지원 중단 예정이며(SEP-2596), 여기에 필요한 지원 기능을 선언하는 클라이언트도 거의 없습니다.

## 루트: 저장할 위치 정하기 {#roots-where-should-this-go}

루트는 서버가 작업해도 된다고 클라이언트가 알려 주는 폴더입니다. 참고용 안내일 뿐 접근 제어 메커니즘은 아닙니다. 리졸버는 `ListRoots()`를 반환합니다.

```python title="server.py" hl_lines="10-11 15"
--8<-- "docs_src/sampling_and_roots/tutorial002.py"
```

* 주입되는 `ListRootsResult`에는 `Root` 목록이 담겨 있습니다. 각 항목은 `file://` URI와 선택 사항인 표시 이름으로 이루어집니다.
* 사용 조건은 샘플링과 같습니다. `roots` 지원 기능이 선언되어 있지 않으면 요청을 보내는 대신 호출이 `-32021` 오류로 실패합니다.

통신 채널 반대편의 클라이언트는 기존 콜백인 `sampling_callback`과 `list_roots_callback`으로 두 요청에 응답합니다. 두 콜백은 **[클라이언트 콜백](../client/callbacks.md)**에서 다룹니다.

## 2025-11-25 이하 버전 연결에서의 동작 {#on-2025-era-connections}

세션을 직접 다루는 코드를 위해 `ctx.session.create_message(...)`와 `ctx.session.list_roots()`도 여전히 남아 있습니다. 두 메서드는 백채널이 있는 경우(2025-11-25 이하 버전이면서 무상태가 아닌 연결)에만 동작하며, 호출하면 지원 중단 예정 경고가 발생합니다. 지원되는 방식은 위에서 설명한 리졸버 마커입니다. 리졸버 마커는 협상된 버전에 맞춰 전달 방식을 고르며 경고도 내지 않습니다.

## 요약 {#recap}

* 리졸버에서 `Sample(...)` 또는 `ListRoots()`를 반환하세요. 도구는 다른 의존성과 마찬가지로 `CreateMessageResult` 또는 `ListRootsResult`를 받습니다.
* 클라이언트는 해당 지원 기능을 선언해야 합니다. 그렇지 않으면 요청이 전송되지 않고 호출이 `-32021` 오류로 실패합니다.
* 두 기능 모두 `2026-07-28` 사양부터 지원 중단 예정입니다. 지금은 온전히 동작하지만 새 설계에는 적합하지 않습니다. 샘플링보다는 provider API를, 루트보다는 명시적인 매개변수를 사용하는 것이 좋습니다.

오래 걸리는 도구가 얼마나 진행되었는지 보고하는 방법은 **[진행 상황](progress.md)**에서 확인하세요.
