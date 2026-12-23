---
translation:
  sections: [c93a3e1aefd77955, 7851abd5ec54393b, f49d1ca2f330f9cd, 15db9fedd60ec589, 4a0391691a674ae4, 41065528745c98d1]
  tool: 1
---
# 로깅 {#logging}

도구에서도 다른 Python 함수와 똑같이 표준 라이브러리로 로그를 남기세요.

MCP에는 프로토콜 수준의 **로깅 지원 기능**이 있습니다. 서버가 `Context` 객체의 메서드를 통해 로그 메시지를 클라이언트에 알림으로 보내는 방식입니다. 2026-07-28 사양부터 **이 지원 기능은 대체 기능 없이 지원 중단 예정**(deprecated)이므로 이 문서에서는 다루지 않습니다. 지원 중단 예정인 기능의 전체 목록과 대안은 **[지원 중단 예정 기능](../deprecated.md)**에서 확인하세요.

대신 여느 Python 프로그램과 마찬가지로 표준 라이브러리를 사용하면 됩니다.

## 로그를 남기는 도구 {#a-tool-that-logs}

```python title="server.py" hl_lines="1 5 13"
--8<-- "docs_src/logging/tutorial001.py"
```

* `logging.getLogger(__name__)` 호출은 모듈 이름을 딴 로거를 반환합니다. 파일 맨 위에서 한 번만 만드세요.
* 도구 안에서는 다른 함수에서와 똑같이 `logger.info(...)`를 호출합니다. 주입할 것도, `await`할 것도, MCP에만 해당하는 것도 없습니다.

!!! check
    도구를 호출하고 결과 전체를 살펴보세요.

    ```python
    result.content             # [TextContent(text="Found 3 books matching 'dune'.")]
    result.structured_content  # {'result': "Found 3 books matching 'dune'."}
    ```

    결과 어디에도 로그는 없습니다. 로깅은 **서버를 운영하는 사람**을 위한 것입니다. 모델은
    로그를 전혀 보지 못합니다. 모델이 읽어야 할 내용이 있다면 `return`으로 반환하세요.

## 로그 출력 위치 {#where-it-goes}

**stdio** 서버에서는 출력 위치가 특히 중요합니다. 호스트는 서버를 하위 프로세스로 실행하고 서버의 **stdout**에서 MCP 메시지를 읽습니다. 표준 오류는 자유롭게 쓸 수 있습니다.

표준 라이브러리는 이미 올바르게 동작합니다. 로그는 기본적으로 `sys.stderr`로 출력됩니다. `logger.info(...)`로 남긴 로그는 터미널(또는 호스트가 하위 프로세스의 stderr를 수집하는 곳)에 나타나고, 프로토콜 스트림은 깨끗하게 유지됩니다.

!!! tip
    stdio 서버에서는 `print()`를 사용하지 마세요. `print`는 **stdout**에 출력하는데, stdout은 프로토콜 전용입니다.
    실행 중에는 SDK가 실제로 **플러시된** stdout 출력을 stderr로 돌리므로 이 출력이 통신 채널을 손상시키지는
    않습니다. 하지만 블록 버퍼링을 사용하는 프로세스에서는 `print()` 출력이 대개 플러시되지 않은 채 `sys.stdout`의 버퍼에
    남아 있다가, 종료 시 인터프리터가 버퍼를 비울 때 프로토콜 스트림으로 곧장 들어갑니다. stderr로 돌린 경우에도
    출력이 로그 사이에 그대로 섞이며, 레벨도 로거 이름도 없고 필터링할 방법도 없습니다.

    `logger.debug("got here")`도 똑같이 한 줄이면 되고, 올바른 곳으로 출력됩니다.

## 로그 레벨 {#the-level}

`logging.basicConfig()`를 직접 호출할 필요는 없습니다. `MCPServer`를 생성할 때 이미 호출되며, 표준 오류로 출력하는 핸들러와 `log_level=` 인자로 전달한 레벨이 설정됩니다. 따라서 `MCPServer("Bookshop", log_level="DEBUG")`만으로 `logger.debug(...)` 로그를 볼 수 있습니다.

기본값은 `"INFO"`이며, 기본 포매터는 개별 로그 메시지를 4,096자에서 잘라냅니다.

`logging.basicConfig()`는 이미 있는 핸들러를 절대 교체하지 않습니다. 서버를 만들기 전에 로깅을 직접 설정하면 그 설정이 우선합니다.

서버가 로깅을 설정하지 않게 하려면 `log_level=None`을 전달하세요. 그러면 `logging.basicConfig()`를 건너뛰고, HTTP로 실행할 때는 `run()`이 uvicorn의 로깅 설정도 건너뜁니다. 이때 SDK와 uvicorn의 로그 메시지는 직접 설정한 핸들러로 전달되며, 설정 시점은 서버를 만들기 전이든 후든 상관없습니다.

단지 실패를 기록하려고 핸들러마다 `try`/`except`를 넣을 필요도 없습니다. 도구나 리소스 함수에서 예외가 발생하면 SDK가 대신 로그를 남깁니다. 어떤 내용이 어느 레벨로 기록되는지는 **[오류 처리](../servers/handling-errors.md#any-other-exception)**에서 설명합니다.

## 직접 해 보기 {#try-it}

MCP Inspector로 서버를 실행하세요.

```console
uv run mcp dev server.py
```

**Tools** 탭에서 `search_books`를 호출하세요. Inspector가 보여 주는 결과에는 반환값만 있습니다. 로그는 다음과 같습니다.

```text
Searching for 'dune'
```

이 줄은 표준 오류, 즉 통신 채널이 아닌 터미널로 출력되었습니다.

!!! info
    실제로 원하는 것이 **트레이싱**(모든 요청, 소요 시간, 실패 여부)이라면
    로그가 아니라 스팬이 필요합니다. 서버는 이미 스팬을 내보내고 있습니다. SDK가 기본적으로 모든
    메시지를 OpenTelemetry로 트레이싱하기 때문입니다. **[OpenTelemetry](../run/opentelemetry.md)**를 참고하세요.

## 요약 {#recap}

* MCP 프로토콜의 로깅 지원 기능은 2026-07-28 사양부터 지원 중단 예정이며 대체 기능은 없습니다. 이를 기반으로 구현하지 마세요.
* 모듈 수준에 `logger = logging.getLogger(__name__)` 한 줄을 두고, 도구에서 `logger.info(...)`를 호출합니다. 패턴은 이것이 전부입니다.
* 로그 출력은 모델에 절대 전달되지 않습니다. `return`으로 반환한 값만 전달됩니다.
* 표준 오류는 자유롭게 쓸 수 있지만 stdout은 프로토콜 전용입니다. 실행 중에는 stdout으로 잘못 출력되어 플러시된 내용을 SDK가 stderr로 돌립니다. 하지만 플러시되지 않은 `print()` 출력은 종료 시 여전히 통신 채널로 흘러 들어갈 수 있고, stderr로 돌린 줄에는 아무 표시도 붙지 않습니다. 핸들러가 레코드마다 플러시하는 `logging`을 사용하세요.
* `MCPServer(..., log_level="DEBUG")`로 레벨을 설정하며, 먼저 해 둔 로깅 설정은 그대로 유지됩니다. `log_level=None`은 아무것도 설정하지 않습니다.

연결된 클라이언트에 서버의 변경 사항(도구 목록, 리소스)을 알리는 방법은 **[구독](subscriptions.md)**에서 다룹니다.
