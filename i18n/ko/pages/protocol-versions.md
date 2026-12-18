---
translation:
  sections: [d98e337bf28845e0, dd642acbba36f615, f547b3e76da19c94, 149513378588da5c, 4e149ed992046709, f54974398e43ddef, b24443dd78584870]
  tool: 1
---
# 프로토콜 버전 {#protocol-versions}

MCP의 프로토콜 버전은 크게 두 가지로 나뉩니다.

2026-07-28 이전에 출시된 서버는 모든 연결을 **`initialize` 핸드셰이크**로 시작합니다. 클라이언트가 버전을 제안하고, 서버가 사용할 버전으로 답하고, 클라이언트가 이를 확인한 뒤에야 실질적인 첫 요청을 보낼 수 있습니다. **2026-07-28** 버전의 서버에는 핸드셰이크가 없습니다. 클라이언트가 **`server/discover`** 프로브를 한 번 보내면 서버가 결과 하나에 모든 정보를 담아 응답합니다.

`Client`가 알아서 협상하므로 신경 쓸 일은 거의 없습니다. 이 페이지에서는 협상을 제어하는 유일한 생성자 인자인 `mode=` 인자와 이 값을 바꾸는 세 가지 경우를 다룹니다.

이 페이지의 모든 예제 코드는 **[클라이언트](client/index.md)**에 나온 Bookshop `server.py`와 통신하는 `client.py`입니다. 터미널 하나에서 이 서버를 시작하세요.

```console
uv run mcp run server.py --transport streamable-http
```

그런 다음 두 번째 터미널에서 `python client.py`로 각 예제 코드를 실행하세요.

## `mode="auto"` {#modeauto}

```python title="client.py" hl_lines="7-8"
--8<-- "docs_src/protocol_versions/tutorial001.py"
```

`mode`를 전달하지 않았으므로 기본값인 `"auto"`가 적용됩니다. `async with`에 진입하면 이 SDK가 지원하는 가장 최신 버전으로 `server/discover` 프로브를 한 번 보냅니다. 이후 동작은 다음과 같습니다.

* **최신 서버**는 프로브에 응답합니다. 클라이언트는 그 결과를 채택합니다. 왕복 한 번으로 끝납니다.
* **이전 버전 서버**는 `server/discover`를 알지 못하므로 오류를 반환합니다. 클라이언트는 기존 `initialize` 핸드셰이크로 폴백하고, 여기서 협상된 결과를 따릅니다.

어느 쪽이든 연결은 이루어지며, 어느 쪽이었는지는 `client.protocol_version`으로 알 수 있습니다.

```text
2026-07-28
```

이 기능은 이것이 전부입니다. `Client` 하나로 어떤 프로토콜 버전의 서버에든 연결할 수 있고, 코드에서 분기할 필요도 없습니다.

!!! info
    `MCPServer`는 모든 트랜스포트(Streamable HTTP, stdio, 테스트에서 사용하는 프로세스 내 연결)에서
    `server/discover`에 응답하므로, 직접 작성한 서버에 연결하면 `auto`는 항상
    `2026-07-28` 버전을 선택합니다. 폴백은 실제 2026-07-28 이전 버전 서버에 연결할 때만,
    즉 꼭 필요할 때만 작동합니다.

## `mode="legacy"` {#modelegacy}

```python title="client.py" hl_lines="7"
--8<-- "docs_src/protocol_versions/tutorial002.py"
```

`mode="legacy"`는 프로브를 전혀 보내지 않습니다. `initialize` 핸드셰이크를 수행해 2026-07-28 이전 버전 클라이언트와 똑같은 연결을 맺습니다.

```text
2025-11-25
```

서버는 그대로입니다. 이 서버는 `2026-07-28` 버전을 문제없이 지원하지만, 클라이언트가 묻지 않도록 지정했을 뿐입니다.

이 모드는 **푸시 방식** 기능을 사용할 때 필요합니다.

서버가 시작하는 요청이란 서버가 **클라이언트를** 호출하는 것입니다. `ctx.elicit(...)` 호출로 사용자에게 폼을 띄우거나, 도구 호출 도중 샘플링으로 클라이언트의 모델에 completion을 요청하는 경우가 여기에 해당합니다. 이 채널은 2025-11-25 이하 버전의 세션에만 있습니다.

2026-07-28 사양부터는 이 채널이 없습니다. 서버가 질문을 **반환**하면 클라이언트가 답을 담아 호출을 재시도합니다(**[다중 왕복 요청](handlers/multi-round-trip.md)**).

`mode="auto"`는 서버가 너무 오래되어 다른 방법이 없을 때만 핸드셰이크를 수행합니다. `mode="legacy"`는 핸드셰이크를 보장합니다. `Client(...)`에 `sampling_callback`, 요청 방식으로 호출되게 하려는 `elicitation_callback`, 또는 `message_handler`를 전달할 때는 항상 이 모드를 사용하세요. **[클라이언트 콜백](client/callbacks.md)**에서 하나씩 설명합니다.

## 버전 고정 {#pinning-a-version}

`mode`에는 최신 프로토콜 버전 문자열도 전달할 수 있습니다. 현재 사용할 수 있는 값은 `["2026-07-28"]`뿐입니다.

```python title="client.py" hl_lines="7"
--8<-- "docs_src/protocol_versions/tutorial003.py"
```

버전을 고정하면 **아무것도** 보내지 않습니다. 프로브도 핸드셰이크도 없습니다. 클라이언트가 로컬에서 `2026-07-28` 버전을 채택하며, `async with`가 반환되는 즉시 연결을 사용할 수 있습니다.

버전 고정은 **개발자가** 하는 약속입니다. 서버가 그 버전을 지원한다는 사실을 이미 알고 있다는 뜻입니다. 클라이언트는 이를 확인하지 않습니다.

!!! check
    버전을 고정하면 서버 정보를 조회하지 않습니다. `client.server_info`를 출력해 보면 그 대가가 바로 드러납니다.

    ```text
    None
    ```

    클라이언트가 서버에 신원을 물은 적이 없으므로 `server_info`는 `None`입니다. `client.server_capabilities`도
    마찬가지로 모든 지원 기능이 `None`입니다. 도구 호출은 여전히 동작하지만(프로토콜에는 이 정보가 전혀 필요 없습니다),
    `server_capabilities`를 읽어 무엇을 제공할지 결정하는 코드는 동작하지 않습니다.

    해결 방법은 다음 섹션에 있습니다.

최신 버전만 고정할 수 있습니다. 2025-11-25 이하 버전의 문자열은 I/O가 일어나기 전인 생성 시점에 거부되며, 대신 무엇을 써야 하는지 오류 메시지가 알려 줍니다.

```text
ValueError: mode must be 'legacy', 'auto', or one of ['2026-07-28']; got '2025-06-18' ('2025-06-18' is a handshake-era version; use mode='legacy')
```

## `prior_discover`를 사용한 재연결 {#reconnecting-with-prior_discover}

프로브는 비용이 적지만 그래도 재연결할 때마다 왕복이 한 번 발생하고, 응답은 거의 바뀌지 않습니다.

그러니 응답을 보관해 두세요. `auto`로 연결하고 나면 `client.session.discover_result`에 서버가 보낸 `DiscoverResult`가 그대로 담깁니다. 여기에는 `supported_versions`, `capabilities`, `instructions`, 그리고 서버가 결과의 `_meta`에 붙인 신원 정보가 들어 있습니다. 다음에 연결할 때 이 값을 `prior_discover=` 인자로 전달하세요.

```python title="client.py" hl_lines="8 10"
--8<-- "docs_src/protocol_versions/tutorial004.py"
```

```text
2026-07-28
Bookshop
```

두 번째 연결은 협상을 위한 왕복을 **한 번도** 하지 않았는데도 통신 상대가 누구인지 정확히 알고 있습니다. 이것이 버전 고정 모드를 제대로 쓰는 방법입니다. `mode=` 인자로 버전을 지정하고, `prior_discover=` 인자로 신원 정보를 제공합니다.

`DiscoverResult`는 Pydantic 모델입니다. `saved.model_dump_json()`의 결과를 파일이나 캐시에 저장해 두면 다음 프로세스에서 `DiscoverResult.model_validate_json(...)`으로 복원할 수 있습니다.

!!! tip
    `prior_discover=` 인자는 `mode`로 버전을 고정했을 때만 효과가 있습니다. `"auto"`에서는 클라이언트가
    어차피 서버에 프로브를 보내고, `"legacy"`에서는 이 인자가 무시됩니다.

## 네 가지 모드 {#the-four-modes}

| 작성하는 코드 | 협상 트래픽 | 결과 |
| --- | --- | --- |
| `Client(target)` | `server/discover` 프로브를 한 번 보내고, 실패하면 `initialize` 핸드셰이크를 수행합니다. | 어느 프로토콜 버전이든 양쪽이 모두 지원하는 가장 최신 버전으로 연결됩니다. |
| `Client(target, mode="legacy")` | `initialize` 핸드셰이크를 수행합니다. | 2025-11-25 이하 버전으로 연결되며, 서버가 시작하는 요청이 동작합니다. |
| `Client(target, mode="2026-07-28")` | 없습니다. | 해당 버전으로 고정되며, `server_info`는 `None`입니다. |
| `Client(target, mode="2026-07-28", prior_discover=saved)` | 없습니다. | 해당 버전으로 고정되며, 지난번에 저장한 신원 정보도 **함께** 얻습니다. |

## 요약 {#recap}

* MCP에는 `2025-11-25` 이하 버전(`initialize` 핸드셰이크)과 `2026-07-28` 버전(`server/discover`)이 있습니다. `Client`가 둘 사이를 이어 줍니다.
* `mode="auto"`가 기본값이며, 프로브를 보내고 실패하면 폴백합니다. 표의 나머지 세 행에 해당하지 않는다면 그대로 두세요.
* 어떤 버전으로 연결되었는지는 언제나 `client.protocol_version`으로 알 수 있습니다.
* `mode="legacy"`는 핸드셰이크를 강제합니다. 서버가 시작하는 요청, 즉 샘플링, 푸시 입력 요청(elicitation), `message_handler`에는 이 모드가 필요합니다.
* 버전을 고정하면(`mode="2026-07-28"`) 협상 트래픽을 전혀 보내지 않는 대신 `client.server_info`가 `None`이 됩니다.
* `prior_discover=` 인자가 이 단점을 해소합니다. `client.session.discover_result`를 저장해 두었다가 이 값으로 재연결하면 두 가지 이점을 모두 얻습니다.

최신 버전의 연결에는 푸시 채널이 없으므로, 2026-07-28 서버는 호출 도중 물어볼 것이 있다면 질문을 반환합니다. 자세한 내용은 **[다중 왕복 요청](handlers/multi-round-trip.md)**에서 확인하세요.
