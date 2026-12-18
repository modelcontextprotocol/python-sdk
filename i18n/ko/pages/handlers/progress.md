---
translation:
  sections: [5315262fe26b33e1, 9d8e98840f1b78f0, 14771456553b8b84, 8534d8dbb4053a70, 2e9aff14d3a882c0]
  tool: 1
---
# 진행 상황 {#progress}

30초가 걸리는 도구가 30초 내내 아무 소식이 없으면 고장 난 것처럼 보입니다.

**진행 상황 알림**이 이 문제를 해결합니다. 도구는 작업이 얼마나 진행되었는지 보고하고, 클라이언트는 이를 진행 표시줄, 스피너, 로그 한 줄 등 어떤 형태로 보여 줄지 결정합니다.

## 도구에서 보고하기 {#report-it-from-the-tool}

**`Context`** 매개변수를 받아 `report_progress`를 호출하세요.

```python title="server.py" hl_lines="8 11"
--8<-- "docs_src/progress/tutorial001.py"
```

인자는 세 개이며, 각각의 의미는 직접 정합니다.

* `progress`: 지금까지 진행한 정도입니다. 사양에 따라 보고할 때마다 값이 **증가**해야 합니다. 같은 값을 반복하거나 값을 줄여서는 안 됩니다.
* `total`: 전체 분량이며, 알고 있을 때 지정합니다. 선택 사항입니다.
* `message`: **현재** 단계를 사람이 읽을 수 있게 설명한 한 줄입니다. 선택 사항입니다.

`ctx`는 타입 힌트를 기준으로 주입되며 모델에는 전혀 보이지 않습니다. `import_catalog`의 입력 스키마에는 `urls` 속성 하나만 있습니다. 이 객체는 **[Context](context.md)** 페이지에서 자세히 다루며, 진행 상황 보고는 이 객체가 제공하는 기능 중 하나입니다.

## 클라이언트에서 수신하기 {#listen-for-it-from-the-client}

클라이언트는 `call_tool`에 `progress_callback=` 인자를 전달해 **호출 단위로** 수신을 활성화합니다.

```python title="client.py" hl_lines="5 14"
import anyio
from mcp import Client


async def show(progress: float, total: float | None, message: str | None) -> None:
    print(f"{message} ({progress}/{total})")


async def main() -> None:
    async with Client("http://localhost:8000/mcp") as client:
        result = await client.call_tool(
            "import_catalog",
            {"urls": ["https://example.com/a.json", "https://example.com/b.json"]},
            progress_callback=show,
        )
    print(result.structured_content)


anyio.run(main)
```

콜백은 서버가 보고한 `progress`, `total`, `message`를 그대로 받는 `async` 함수입니다.

!!! info
    `Client`에 이 예제처럼 URL을 넘기든, `StdioServerParameters`를 넘기든, 테스트에서 서버 객체를 넘기든
    `progress_callback` 매개변수는 동일합니다. 다만 실제 트랜스포트에서는 타이밍에
    주의하세요. 각 알림은 응답과 별개로 하나씩 전달되므로, 느린
    콜백은 [실행이 겹칠](#keep-updates-in-order) 수 있고 `call_tool`이 반환된 뒤에도 계속 실행 중일 수 있습니다.
    프로세스 내 테스트 연결만 콜백을 인라인으로 실행하여 모든 보고가 먼저 도착하도록 보장합니다.

### 직접 해 보기 {#try-it}

`server.py`를 HTTP로 실행한 다음, 두 번째 터미널에서 클라이언트를 실행하세요.

```console
uv run mcp run server.py --transport streamable-http
```

```console
python client.py
```

```text
Imported https://example.com/a.json (1.0/2.0)
Imported https://example.com/b.json (2.0/2.0)
{'result': 'Imported 2 records.'}
```

서버에서 `await ctx.report_progress(...)`를 호출할 때마다 클라이언트에서 `show`가 한 번씩 순서대로 호출되었습니다. 진행 상황은 결과에 묶여서 오지 않습니다. 도구가 작업하는 동안 스트리밍됩니다.

!!! warning
    `progress_callback`은 `Client`가 아니라 **호출**에 속합니다. 호출마다 필요한 콜백이 다르기 때문에
    생성자에는 해당 인자가 없습니다. 어떤 호출은 다운로드 진행 표시줄을 갱신하고, 다음 호출은
    로그 한 줄을 남기는 식입니다.

!!! check
    이제 `progress_callback=show`를 지우고 다시 실행해 보세요.

    ```text
    {'result': 'Imported 2 records.'}
    ```

    오류도 경고도 없고 결과도 같습니다. `report_progress`는 **호출자가 진행 상황을 요청하지 않았으면
    아무 일도 하지 않으므로**, 수신하는 쪽이 있는지 신경 쓸 필요 없이
    항상 보고하면 됩니다.

### 업데이트 순서 유지하기 {#keep-updates-in-order}

클라이언트는 콜백 하나가 끝나기를 기다리지 않고 다음 콜백을 시작합니다. 콜백이 데이터베이스 쓰기 같은 작업을 await하면, 이전 업데이트가 마지막에 끝나면서 더 최근의 업데이트를 덮어쓸 수 있습니다.

락을 사용해 콜백을 한 번에 하나씩 실행하세요.

```python title="client.py" hl_lines="12 15 19"
--8<-- "docs_src/progress/tutorial003.py"
```

* 콜백에서 다른 작업을 await하기 전에 락부터 획득하세요. 그러면 업데이트가 도착한 순서대로 실행됩니다.
* `Done`이 마지막에 저장되도록 `call_tool` 뒤에서 락을 다시 획득해 남은 업데이트를 기다리세요.

## 전체 분량을 모르는 경우 {#when-you-dont-know-the-total}

`total`은 분모를 알 때 사용합니다. 하지만 피드를 끝까지 읽거나, 커서를 순회하거나, 길이 헤더가 없는 데이터를 다운로드할 때처럼 분모를 모르는 경우도 많습니다.

이럴 때는 생략하세요.

```python title="server.py" hl_lines="20"
--8<-- "docs_src/progress/tutorial002.py"
```

콜백은 `total=None`을 받습니다. 클라이언트는 여전히 **작업 중이라는 사실**("3 imported so far...")을 보여 줄 수 있지만 백분율은 표시할 수 없습니다. 진행 표시줄을 보기 좋게 만들려고 전체 분량을 지어내지 마세요.

!!! tip
    `progress`로 꼭 특정한 대상을 셀 필요는 없습니다. 바이트, 행, 페이지 등 사용자가 알아볼 수 있는
    단위를 고르고, `total`은 보장할 수 있는 값만 지정하세요.

## 요약 {#recap}

* `Context`를 받는 도구라면 어디서든 `await ctx.report_progress(progress, total=None, message=None)` 형태로 호출합니다.
* 클라이언트는 `call_tool`에 `progress_callback=` 인자를 전달합니다. `Client`에 지정하는 것이 아니라 호출마다 전달합니다.
* 콜백은 `async (progress, total, message) -> None` 형태이며 도구가 실행되는 동안 호출됩니다.
* 호출에 콜백이 없으면 `report_progress`는 아무 일도 하지 않습니다. 조건 없이 항상 보고하세요.
* `total`을 모르면 생략하세요. 콜백은 `None`을 받습니다.

진행 상황은 아직 기다리고 있는 클라이언트를 위한 기능입니다. 클라이언트가 더 이상 기다리지 않을 때 도구에서 일어나는 일은 **[취소](cancellation.md)**에서 다룹니다.
