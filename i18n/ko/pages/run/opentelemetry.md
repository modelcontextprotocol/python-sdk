---
translation:
  sections: [bc0227014724fa49, 15738c2f7fd67d86, a2c17bbe3f707e2f, abfa71661ff3b256, 23a901c7a62ffe95, 902e33e17564a607]
  tool: 1
---
# OpenTelemetry {#opentelemetry}

서버에는 이미 트레이싱이 적용되어 있습니다. 아무것도 추가할 필요가 없습니다.

모든 서버는 처리하는 메시지마다 [OpenTelemetry](https://opentelemetry.io/) 스팬을
내보냅니다. 따로 코드를 작성하지도, 임포트하지도 않습니다. `MCPServer(...)`를
호출하는 순간 바로 적용됩니다.

```python title="server.py"
--8<-- "docs_src/opentelemetry/tutorial001.py"
```

이것으로 트레이싱까지 갖춘 서버가 완성됩니다. `search_books`를 호출하면 해당 호출의 스팬이 생성됩니다.
저수준 `Server`도 마찬가지입니다. 트레이싱은 양쪽 모두에 들어 있습니다.

## 기본으로 제공되는 정보 {#what-you-get}

들어오는 메시지는 모두 메서드와 대상의 이름을 딴 `SERVER` 스팬이 됩니다. 따라서
`search_books`를 호출하는 `tools/call`은 `tools/call search_books` 스팬이 되고, 대상이 없는 `tools/list`는
그대로 `tools/list`가 됩니다.

각 스팬에는 몇 가지 속성이 담깁니다.

* `mcp.method.name`과 `mcp.protocol.version`은 모든 스팬에 있습니다.
* `jsonrpc.request.id`는 요청에 있습니다(알림에는 없습니다).
* 핸들러가 예외를 발생시키면 스팬 상태가 오류로 설정됩니다. 도구 결과가 `is_error=True`일 때도 마찬가지입니다.

도구 호출은 트레이싱할 일이 워낙 많기 때문에 `tools/call` 스팬은
OpenTelemetry의 [GenAI 시맨틱 컨벤션](https://opentelemetry.io/docs/specs/semconv/gen-ai/)을 따릅니다.

* `gen_ai.operation.name`은 `"execute_tool"`로 설정됩니다.
* `gen_ai.tool.name`은 호출되는 도구의 이름으로 설정됩니다.

같은 취지로 `prompts/get` 스팬에는 `gen_ai.prompt.name`이 붙습니다. 목록 조회 메서드에는
이름을 기록할 대상이 없으므로 `gen_ai.*` 키가 없습니다.

!!! tip
    이 GenAI 속성 덕분에 트레이싱 UI는 서버의 도구 호출을 다른 에이전트의 도구 호출과 같은 방식으로
    묶어 줍니다. 코드를 추가하지 않아도 저절로 묶입니다.

## 필요할 때까지 비용 없음 {#it-costs-nothing-until-you-want-it}

"기본으로 켜져 있는" 설정이 부담스럽지 않은 이유는 다음과 같습니다.

SDK는 OpenTelemetry의 두 부분 중 가벼운 쪽인 `opentelemetry-api`에만 의존합니다. OpenTelemetry SDK와
익스포터가 설치되어 있지 않으면 스팬을 생성해도 아무 동작도 하지 않습니다. 따라서 지금 서버가 내보내는
스팬에는 비용이 거의 들지 않으며, 어디에서도 스팬을 수집하지 않습니다.

스팬을 **직접 보고** 싶어지면 나머지 부분을 설치하고 보낼 곳을 지정하면 됩니다.

```console
uv add opentelemetry-sdk opentelemetry-exporter-otlp
```

일반적인 OpenTelemetry 방식대로 익스포터를 설정하면 SDK가 보이지 않게
만들고 있던 스팬이 모두 나타납니다. 서버 코드는 단 한 줄도 바뀌지 않습니다.

!!! info
    [Pydantic Logfire](https://logfire.pydantic.dev/)는 이런 백엔드 중 하나로, 설정까지
    대신 해 줍니다. `pip install logfire`와 `logfire.configure()`만 실행하면 MCP 스팬이
    라이브 뷰에 나타납니다. OpenTelemetry 기반이므로 아래 내용도 모두 똑같이 적용됩니다.

## 실제로 주고받는 메시지를 따라 이어지는 트레이스 {#traces-that-cross-the-wire}

트레이스는 클라이언트에서 서버까지 요청을 따라가며 하나로 이어진 흐름을
보여 줄 때 가장 유용합니다.

클라이언트와 서버가 모두 SDK를 사용하면 이 흐름이 자동으로 이어집니다. 클라이언트가 요청에
[W3C 트레이스 컨텍스트](https://www.w3.org/TR/trace-context/)를 주입하고 서버가 이를
읽어 내므로, 서버 스팬이 같은 트레이스 안에서 클라이언트 스팬 아래에 중첩됩니다. 이 동작이 바로
[SEP-414](https://github.com/modelcontextprotocol/modelcontextprotocol/pull/414)이며, 따로 설정하지 않아도
적용됩니다.

SDK를 사용하지 않는 클라이언트가 보낸 요청처럼 들어오는 메시지에 트레이스 컨텍스트가 없으면,
서버 스팬은 고립된 트레이스를 새로 시작하는 대신 서버에서 현재 활성화되어 있는 스팬을
그대로 부모로 삼습니다.

실패한 도구 호출은 양쪽 모두에 나타납니다. 결과가 `is_error=True`이면 클라이언트 스팬과
서버 스팬이 모두 오류 상태가 되고, `error.type`은 `"tool_error"`로 설정됩니다.

## 트레이싱 끄기 {#turning-it-off}

트레이싱은 미들웨어이며, 서버의 미들웨어 목록에서 첫 번째 항목입니다. 스팬을 전혀 내보내지 않는
서버가 꼭 필요하다면 목록에서 제거하세요.

```python title="server.py" hl_lines="4"
--8<-- "docs_src/opentelemetry/tutorial002.py"
```

!!! warning
    이 줄은 첫 번째 미들웨어가 무엇이든 제거하므로 서버를 만든 직후에 한 번만
    실행하세요. 다시 실행하면
    [`requestState`를 보호하는](../handlers/multi-round-trip.md#protecting-requeststate) 미들웨어가 아무 경고 없이 제거됩니다.

    [미들웨어 목록](../advanced/middleware.md)은 잠정적이므로 앞으로 바뀔 것을
    염두에 두는 것이 좋습니다. 트레이싱을 꺼야 할 일은 거의 없습니다. 익스포터가 설치되어 있지 않으면 스팬에
    비용이 들지 않으므로, 보통은 켜 둔 채 익스포터를 설치하지 않으면 됩니다.

## 요약 {#recap}

* 모든 `MCPServer`와 저수준 `Server`는 기본적으로 들어오는 메시지마다 `SERVER` 스팬을 하나씩
  내보냅니다. 따로 작성할 코드는 없습니다.
* 스팬에는 `mcp.method.name`과 `mcp.protocol.version`이 담깁니다. `tools/call`과 `prompts/get`에는
  GenAI 속성도 담기므로 도구 호출이 다른 에이전트의 도구 호출과 같은 방식으로 묶입니다.
* OpenTelemetry SDK와 익스포터를 설치하기 전에는 비용이 들지 않으며, 설치하고 나면 서버를
  바꾸지 않아도 스팬이 나타납니다.
* 양쪽 모두 SDK를 사용하면 트레이스 컨텍스트가 클라이언트에서 서버로 자동 전파됩니다.

요청의 실행 여부 자체를 결정하는 것은 **[인가](authorization.md)**입니다.
