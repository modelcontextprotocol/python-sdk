---
translation:
  sections: [5d13c2f0ba42c0d2, c52a1de2b6b32f40, 8e792bf8c7489ec6, f18045abed4c9456]
  tool: 1
---
# 테스트 {#testing}

URL에 연결하거나 서브프로세스를 실행할 때 쓰는 SDK의 `Client` 클래스는 **인메모리**로도 연결할 수 있습니다. 서버 객체를 전달하면 그 서버와 직접 통신합니다.

서브프로세스도, 포트도 없습니다. 통신 채널로 오가는 메시지도 없습니다. FastAPI의 `TestClient`와 같은 개념입니다.

## 기본 사용법 {#basic-usage}

도구가 하나뿐인 간단한 서버가 있다고 가정하겠습니다.

```python title="server.py"
--8<-- "docs_src/testing/tutorial001.py"
```

아래 테스트를 실행하려면 (개발용) 의존성 두 개가 더 필요합니다.

=== "uv"

    ```bash
    uv add --dev pytest inline-snapshot
    ```

=== "pip"

    ```bash
    pip install pytest inline-snapshot
    ```

!!! info
    이 문서는 [`pytest`](https://docs.pytest.org/en/stable/)를 이미 알고 있다고 가정합니다.

    아래 테스트는 [`inline-snapshot`](https://15r10nk.github.io/inline-snapshot/latest/)을 사용해
    결과 객체 전체를 한 줄로 검증합니다. 이 라이브러리는 테스트의 출력을 코드에 보이는
    `snapshot(...)` 리터럴로 기록합니다. 사용하고 싶지 않다면 임포트를 빼고, 다른 테스트에서처럼
    필요한 필드를 검증하세요(`result.content[0].text == "3"`).

테스트 코드는 다음과 같습니다.

```python title="test_server.py"
import pytest
from inline_snapshot import snapshot
from mcp import Client
from mcp.types import CallToolResult, TextContent

from server import mcp


@pytest.fixture
def anyio_backend():  # (1)!
    return "asyncio"


@pytest.fixture
async def client():  # (2)!
    async with Client(mcp, raise_exceptions=True) as c:
        yield c


@pytest.mark.anyio
async def test_call_add_tool(client: Client):
    result = await client.call_tool("add", {"a": 1, "b": 2})
    # Drop the server identity stamp in `_meta`; it is not what this test is about.
    result.meta = None
    assert result == snapshot(
        CallToolResult(
            content=[TextContent(type="text", text="3")],
            structured_content={"result": 3},
        )
    )
```

1. `trio`를 사용한다면 대신 `"trio"`를 반환하세요. 자세한 내용은 [anyio 문서](https://anyio.readthedocs.io/en/stable/testing.html#specifying-the-backends-to-run-on)에서 확인하세요.
2. 이 픽스처는 연결된 클라이언트를 넘겨줍니다. `client`를 받는 테스트마다 같은 서버에 인메모리 연결을 새로 맺습니다.

다 됐습니다. 이제 더 많은 시나리오를 다루도록 테스트를 확장할 수 있습니다.

## `raise_exceptions=True`를 쓰는 이유 {#why-raise_exceptionstrue}

발생할 수 있는 문제는 두 종류이며, 이 플래그는 그중 하나에만 영향을 줍니다.

**작성한 도구** 안에서 발생한 예외는 프로토콜 실패가 아닙니다. 이 예외는
`is_error=True`인 일반적인 결과가 됩니다(`ToolError`였다면 작성한 메시지를 모델이 읽습니다). `raise_exceptions`는
이 동작을 바꾸지 않습니다. 플래그가 있든 없든 `call_tool`은 똑같은 `is_error=True` 결과를 반환합니다. 자세한 내용은
**[오류 처리](../servers/handling-errors.md)**에서 확인하세요.

도구 본문 **밖에서** 일어난 실패는 다릅니다. `Client(mcp)`로 맺은 연결에서는
클라이언트에 전달되기 전에 서버가 세부 내용을 감추고 일반적인 `"Internal server error"` 메시지로 바꿉니다.
예상치 못한 오류의 세부 내용은 원격 호출자에게 절대 노출하지 않는 것이 좋습니다. 하지만 테스트에서는
이 동작이 오히려 **방해**가 되며, `raise_exceptions=True`가 바꾸는 부분이 바로 여기입니다. 테스트에서
세부 내용을 감춘 메시지 대신 실제 메시지를 볼 수 있습니다.

테스트에서는 켜 두세요. 프로덕션 코드에서는 아무 의미가 없습니다.

## 프로토콜 버전에 중립적인 기본 동작 {#era-neutral-by-default}

!!! note
    `Client(mcp)`는 프로세스 안에서 연결하며 기본적으로 **프로토콜 버전에 중립적**입니다. 서버를 먼저 확인한 뒤
    알맞은 프로토콜 경로를 고릅니다. 레거시 고유의 동작(푸시 방식의 샘플링이나 사용자 입력 요청(elicitation),
    `message_handler`)을 테스트한다면 `mode="legacy"`로 고정하고, 이때는 `raise_exceptions=True`를
    빼세요. 레거시 연결에서 이 플래그는 테스트가 아니라 서버 태스크 안에서 예외를 다시
    발생시킵니다. 실제 예외는 서버 로그에 남으며, 테스트가 실패하면 pytest가 이 로그를 출력합니다.

이 문서의 예제가 동작한다고 보장할 수 있는 것도 이 한 줄 덕분입니다. 모든
예제 파일은 SDK 자체 테스트 스위트에서 실행되며, 거의 전부가 바로 이
클라이언트를 거칩니다. SDK가 자체 테스트에 쓰는 도구를 그대로 쓰는 셈입니다.

이제 제대로 동작하고 테스트까지 마친 서버가 생겼습니다. 서버를 실제 애플리케이션(Claude Desktop,
IDE)에 넣는 방법은 **[실제 호스트에 연결하기](real-host.md)**에서, 그 밖의 모든 실행 방법은
**[서버 실행하기](../run/index.md)**에서 확인하세요.
