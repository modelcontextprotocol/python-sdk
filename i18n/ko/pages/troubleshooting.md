---
translation:
  sections: [3d58228e81b99543, e651736db1e5e6b7, ef9ccfa6e48eff7e, 17d61fad0a50d62b, 2938cd3e40caa7a5, 8a6e351ec756904d, 137454d469c867f5, fcf984fa0615ed11, c5f3ecb92cff4302, 41126fa9c4fe432f, 84d341ba3171984d, 4d45df89fe104f1a, ebbed3449c499db4, aa7e535076d8e278, 81ef1a8a63242bd7, 30fd31be74169d9a, 1e384f1728234e4b, c2dc3b1007d2e987, 0501f971f60f7238, d6eabf60cc366341, f798e815252852c2, 0cba47bae78d04eb, cf10439777b5605f]
  tool: 1
---
# 문제 해결 {#troubleshooting}

이 페이지의 제목은 모두 SDK가 내는 오류 문구 그대로이며, 제목 아래에 오류의 의미와 한 번에 고치는 방법이 이어집니다. 브라우저의 페이지 내 찾기로 트레이스백(또는 서버 로그)의 마지막 줄을 검색하고 해당 항목만 읽으세요.

여러 항목에서 다음 서버 하나를 사용합니다. 도구 하나와 템플릿 리소스 하나가 있으며, 둘 다 모르는 도시를 받으면 예외를 발생시킵니다.

```python title="server.py"
--8<-- "docs_src/troubleshooting/tutorial001.py"
```

해당 항목에서는 `http://localhost:8000/mcp`로 서버에 접속하므로 HTTP로 실행해 두세요.

```console
uv run mcp run server.py --transport streamable-http
```

이 페이지에 인용된 오류는 실제 오류입니다. SDK의 자체 테스트 스위트가 하나도 빠짐없이 재현합니다.

## `ModuleNotFoundError: No module named 'mcp.server.fastmcp'` {#modulenotfounderror-no-module-named-mcpserverfastmcp}

이 SDK의 v1용으로 작성된 코드인데 설치된 버전은 v2인 경우입니다. v2에서는 `FastMCP`가 `MCPServer`로 이름이 바뀌었습니다.

직접 작성한 코드라면 임포트와 클래스 이름을 바꾸세요.

```python
from mcp.server import MCPServer

mcp = MCPServer("Weather")
```

v2에서 달라진 나머지 사항은 **[마이그레이션 가이드](migration.md)**에 정리되어 있습니다.

코드를 그대로 실행하려면 `uv add "mcp<2"` 또는 `pip install "mcp<2"`로 v1을 설치하세요. 다른 사람이 만든 서버를 `uvx`로 시작한다면 `--with` 옵션을 추가하세요.

```console
uvx --with "mcp<2" <package>
```

## `ExceptionGroup: unhandled errors in a TaskGroup (1 sub-exception)` {#exceptiongroup-unhandled-errors-in-a-taskgroup-1-sub-exception}

MCP 오류가 아닙니다. anyio가 덧붙인 출력일 뿐이며, 실제 오류는 출력의 **마지막 줄**에 있습니다.

`Client.__aenter__`는 태스크 그룹을 시작합니다. anyio는 태스크 그룹을 벗어나는 예외를 모두 `ExceptionGroup`으로 감쌉니다. 따라서 `async with Client(...)` 블록을 빠져나가는 예외는 [`OAuthError`](client/oauth.md#handling-errors)를 제외하고 **모두** 이 그룹에 담겨 전달됩니다.

```python
async def main() -> None:
    async with Client("http://localhost:8000/mcp") as client:
        await client.read_resource("weather://Atlantis")
```

```text
  + Exception Group Traceback (most recent call last):
  |   ...
  | ExceptionGroup: unhandled errors in a TaskGroup (1 sub-exception)
  +-+---------------- 1 ----------------
    | Exception Group Traceback (most recent call last):
    |   ...
    | ExceptionGroup: unhandled errors in a TaskGroup (1 sub-exception)
    +-+---------------- 1 ----------------
      | Traceback (most recent call last):
      |   ...
      | mcp.shared.exceptions.MCPError: No forecast for 'Atlantis'.
      +------------------------------------
```

이때 할 일은 두 가지입니다.

1. **맨 아래를 읽으세요.** `MCPError: No forecast for 'Atlantis'.` 줄이 실제 오류입니다. 이 페이지에서 **그 오류의** 문구를 찾으세요.
2. **블록 안에서 잡으세요.** `ExceptionGroup`은 예외가 `async with`를 **벗어날** 때만 나타납니다. 블록 안에서 잡으면 같은 오류가 그룹 없이 평범한 `MCPError`로 잡힙니다.

```python
async def main() -> None:
    async with Client("http://localhost:8000/mcp") as client:
        try:
            await client.read_resource("weather://Atlantis")
        except MCPError as e:
            print(e)  # No forecast for 'Atlantis'.
```

!!! tip
    **연결** 도중에 생긴 오류(잘못된 URL, 실행 중이 아닌 서버, 이 페이지 아래쪽에서 다루는
    `421`)는 `async with` 자체에서 발생하므로 예외를 잡을 "블록 안"이 없습니다.
    이런 경우에는 그룹의 맨 아래를 읽으세요.

## `RuntimeError: Client must be used within an async context manager` {#runtimeerror-client-must-be-used-within-an-async-context-manager}

`Client(...)`는 객체를 만들기만 합니다. `async with`에 진입하기 전에는 연결되지 않으므로 모든 메서드가 호출을 거부합니다.

```python
async def main() -> None:
    client = Client("http://localhost:8000/mcp")
    tools = await client.list_tools()  # RuntimeError
```

블록에 진입하세요. `__aenter__`가 곧 연결입니다.

```python
async def main() -> None:
    async with Client("http://localhost:8000/mcp") as client:
        tools = await client.list_tools()
```

`__aexit__` 메서드가 곧 연결 해제이므로, 깜빡하고 빠뜨릴 `client.close()`도 없습니다. **[테스트](get-started/testing.md)**도 바로 이 패턴을 기반으로 합니다.

## `RuntimeError: Attempted to exit cancel scope in a different task than it was entered in` {#runtimeerror-attempted-to-exit-cancel-scope-in-a-different-task-than-it-was-entered-in}

한 태스크에서 연 `Client`를 다른 태스크에서 닫은 경우입니다. 또는 아예 닫지 않아서 Python이 대신 정리하려고 한 경우입니다.

열려 있는 `Client`는 anyio 태스크 그룹을 유지하며, 여기에는 두 가지 규칙이 따릅니다. 클라이언트 **호출**은 어느 태스크에서든 할 수 있지만, **클라이언트를 연 태스크가 직접 닫아야 합니다**. 그리고 여러 개를 연 태스크는 **역순으로** 닫아야 합니다. 두 번째 규칙을 어기면 다음 오류가 발생합니다.

```text
RuntimeError: Attempted to exit a cancel scope that isn't the current tasks's current cancel scope
```

`ClientSession`에도, `stdio_client` 같은 트랜스포트에도 같은 규칙이 적용됩니다.

흔한 원인은 `AsyncExitStack`이나 `__aenter__()`로 직접 만든 `connect()`와 `close()` 쌍입니다. `connect()`를 `asyncio.gather()`로 실행하거나, 한 웹 요청에서 실행하고 `close()`는 다른 요청에서 실행하면 태스크가 둘이 됩니다.

이 쌍을 없애고 클라이언트를 사용하는 코드를 `async with` 하나로 감싸세요. 웹 앱에서는 lifespan이 그 자리입니다.

```python
async def main() -> None:
    url = "http://localhost:8000/mcp"
    async with Client(url) as first, Client(url) as second:
        await first.call_tool("forecast", {"city": "London"})
        await second.call_tool("forecast", {"city": "Cairo"})
```

클라이언트를 따로따로 열고 닫아야 한다면 클라이언트마다 전용 태스크를 두세요.

```python title="client.py" hl_lines="14-17 31-32 35"
--8<-- "docs_src/troubleshooting/tutorial009.py"
```

* `tg.start()`는 클라이언트가 연결되면 반환하고, 연결할 수 없으면 예외를 발생시킵니다.
* 이벤트를 설정하면 `keep_open`이 담당하는 클라이언트를 닫습니다. 어느 태스크에서든, 어떤 순서로든 설정할 수 있습니다.
* `except`는 연결 하나가 끊겼을 때 다른 클라이언트까지 취소되는 것을 막습니다.
* 태스크 그룹은 모든 클라이언트가 닫힐 때까지 기다리므로, 그룹을 벗어나기 전에 이벤트를 모두 설정하세요.

!!! warning
    오래 유지되는 클라이언트는 서버가 다시 살아나더라도 `MCPError: Connection closed` 오류에서
    복구되지 않습니다. 호출하는 곳에서 예외를 잡고 새 `Client`를 여세요.

    대신 클라이언트를 계속 열어 두려면 **[네트워크 오류](client/index.md#network-errors)**를 참고하세요.

## `Error executing tool <name>: <message>`, `Error executing tool <name>`, `Unknown tool: <name>` {#error-executing-tool-name-message-error-executing-tool-name-and-unknown-tool-name}

지금 보고 있는 것은 예외가 아니라 **결과**입니다. `call_tool`은 예외를 발생시키지 않았으며, 도구가 실패했다고 해서 예외를 발생시키는 일은 없습니다.

서버가 모르는 도시로 `forecast`를 호출하면, 요청은 **성공**으로 표시된 채 도구가 발생시킨 `ToolError`가 돌아옵니다.

```python
result.is_error  # True
result.content   # [TextContent(text="Error executing tool forecast: No forecast for 'Atlantis'.")]
result.structured_content  # None
```

서버에 등록되지 않은 이름으로 호출하면 `Unknown tool: get_forecast`가 같은 형태로 돌아옵니다. 잘못된 인자도 함수가 실행되기 전에 도구의 입력 스키마 검사에서 같은 방식으로 거부됩니다.

고칠 곳은 클라이언트입니다. **`result.is_error`를 확인하세요**. `call_tool`을 `try/except`로 감싸도 잡을 예외가 없으므로 어느 것도 잡히지 않습니다. 의도된 동작이며, 이 페이지에서 익혀 두면 가장 유용한 내용입니다. 호출을 선택한 것은 **모델**이므로 메시지와 다시 시도할 기회도 모델이 받습니다. **실제로** 예외가 발생하는 `MCPError` 경로를 포함해, 자세한 내용은 **[오류 처리](servers/handling-errors.md)**에서 확인하세요.

메시지 없이 `Error executing tool <name>`만 나온다면 도구가 **비정상 종료**했다는 뜻입니다. 예상하지 못한 예외가 도구 밖으로 빠져나온 경우(또는 반환 값이 출력 스키마를 통과하지 못한 경우)이며, 그 예외의 문구는 실제로 주고받는 메시지에 담기지 않습니다. 트레이스백은 **서버 로그**에 `ERROR` 레벨의 `Tool '<name>' raised an unexpected exception` 메시지로 남습니다.

## `TypeError: The @tool decorator was used incorrectly. Did you forget to call it? Use @tool() instead of @tool` {#typeerror-the-tool-decorator-was-used-incorrectly-did-you-forget-to-call-it-use-tool-instead-of-tool}

`@mcp.tool()` 대신 `@mcp.tool`이라고 쓴 경우입니다. `tool()`은 데코레이터 **팩토리**이므로, 괄호가 없으면 Python이 함수를 `name=` 매개변수에 전달합니다.

```python
@mcp.tool  # <- missing ()
def forecast(city: str) -> str:
    """Today's forecast for one city."""
    return f"{city}: Rain."
```

```text
TypeError: The @tool decorator was used incorrectly. Did you forget to call it? Use @tool() instead of @tool
```

괄호를 추가하세요. `@mcp.resource(...)`와 `@mcp.prompt()`도 같은 실수에 같은 오류를 냅니다.

!!! note
    이 예외는 클라이언트가 연결하기 전, 모듈을 **임포트**할 때 발생합니다. 따라서 호스트가 서버를
    도구 없이 연결된 상태가 아니라 **시작 실패**(또는 **연결 끊김**) 상태로 표시한다면 이 유형에
    해당합니다. `python server.py`를 직접 실행해 트레이스백을 읽으세요. 함수는 유효한 `name=` 값이
    아니므로 타입 검사기도 이 실수를 잡아냅니다.

## `InvalidSignature: Tool '<name>' has an invalid x-mcp-header annotation: <reason>` {#invalidsignature-tool-name-has-an-invalid-x-mcp-header-annotation-reason}

도구 인자에 사양이 허용하지 않는 방식으로 `x-mcp-header`를 표시한 경우이며, 어떤 규칙을 어겼는지는 `<reason>`에 나옵니다. `2026-07-28` 버전의 클라이언트는 이런 도구를 목록에서 제외하므로 SDK가 등록을 거부합니다.

`str`, `int`, `bool` 인자에만 표시할 수 있으며, `str | None`은 이 중 어디에도 해당하지 않습니다. 선택적 인자를 작성하는 방법은 **[헤더 매개변수](advanced/header-parameters.md)**에 나와 있습니다.

위 항목과 마찬가지로 이 예외도 클라이언트가 연결하기 전, 모듈을 **임포트**할 때 발생합니다.

## `Tool already exists: <name>` {#tool-already-exists-name}

같은 도구 이름으로 두 번 등록한 경우입니다. **첫 번째** 등록이 유지되고 두 번째는 오류 없이 버려지며, **서버 로그**에 남는 이 경고가 유일한 단서입니다.

```python title="server.py" hl_lines="6 12"
--8<-- "docs_src/troubleshooting/tutorial002.py"
```

```text
WARNING mcp.server.mcpserver.tools.tool_manager: Tool already exists: forecast
```

`tools/list`에는 `forecast`가 하나만 나오며, 그 도구는 `forecast_today`입니다. 둘 중 하나의 이름을 바꾸세요. `MCPServer(..., warn_on_duplicate_tools=False)` 설정은 결과는 그대로 둔 채 경고만 끄므로, 경고는 켜 두세요. 리소스와 프롬프트도 규칙과 로그가 같습니다(`Resource already exists:`, `Prompt already exists:`).

리소스 템플릿만 다릅니다. **마지막** 등록이 유지되고, 로그에는 `Resource template already exists, replacing it:` 메시지가 남습니다.

## 호스트에 도구가 하나도 표시되지 않는 문제 {#my-host-lists-zero-tools}

이 문제에는 오류 문구가 없어서 검색하기가 어렵습니다. SDK는 등록된 도구를 `tools/list`에서 빼는 일이 없으므로, 안쪽부터 바깥쪽으로 차례로 점검하세요.

* **서버가 시작되기는 했는지 확인하세요.** 괄호 없는 `@mcp.tool`은 임포트 시점에 예외를 발생시키며, 일부 호스트에서는 비정상 종료한 서버가 빈 서버와 매우 비슷하게 보입니다. `python server.py`를 직접 실행해 보세요.
* **호스트가 실행하는 `mcp`에 도구가 등록되어 있는지 확인하세요.** 다른 모듈에 있는 두 번째 `MCPServer(...)`는 별개의 빈 서버입니다. 호스트의 명령이 실제로 어느 객체를 임포트하는지 살펴보세요.
* **이름이 같은 도구가 둘 있는지 확인하세요.** 그렇다면 둘 중 하나는 사라진 상태입니다. 서버 로그에서 `Tool already exists:` 메시지를 찾아보세요.
* **호스트의 목록이 오래된 것은 아닌지 확인하세요.** 시작 후에 추가한 도구는 `notifications/tools/list_changed`를 처리하는 클라이언트에만 반영됩니다. 가장 단순한 해결책은 호스트를 재시작하는 것입니다.
* **출력이 우회되는 구간 밖에서 `stdout`에 쓴 것이 있는지 확인하세요.** 실행 중에는 SDK가 의도치 않은 stdout 출력 중 **플러시된** 것을 stderr로 우회시킵니다(가능한 범위에서만 적용되며, 표준 스트림을 교체하는 환경에서는 그대로 실행됩니다). 하지만 그 전에 stdout으로 플러시된 출력(래퍼 스크립트의 echo, 버퍼링하지 않는 프로세스에서 임포트 시점에 호출한 `print()`)이나 버퍼에 남아 있다가 인터프리터 종료 시 나가는 `print()` 출력은 프로토콜 스트림에 섞입니다. 엉뚱한 줄이 하나만 섞여도 호스트가 연결을 끊을 수 있고, 일부 호스트는 이를 아무것도 없는 서버로 표시합니다. 로그는 대신 `logging` 모듈로 남기세요. 나머지 호스트 쪽 점검 항목은 **[실제 호스트에 연결하기](get-started/real-host.md)**에 있습니다.

"유효하지 않은" 도구 이름은 이 목록에 **없습니다**. 규칙에 맞지 않는 이름은 로그에 경고를 남기지만, 도구는 그대로 등록되고 목록에도 나타납니다.

## `MCPError: Server returned an error response` {#mcperror-server-returned-an-error-response}

서버가 JSON-RPC가 아닌 본문으로 HTTP 요청 자체를 거부했기 때문에, Python `Client`가 이 대체 메시지밖에 보여 줄 수 없는 경우입니다.

단연 가장 흔한 원인은 막 배포한 Streamable HTTP 서버입니다. `transport_security=` 없이 호출한 `streamable_http_app()`(`mcp.run("streamable-http")`도 마찬가지)은 기본적으로 **DNS 리바인딩 보호**를 적용해 `Host` 헤더가 localhost인 요청만 받습니다. 노트북에서는 알맞은 기본값이지만, 실제 호스트 이름을 쓰는 환경에는 맞지 않습니다.

```python title="server.py" hl_lines="12"
--8<-- "docs_src/troubleshooting/tutorial003.py"
```

이 서버를 배포하고 클라이언트로 접속하면 핸드셰이크에서 연결이 실패합니다.

```python
async with Client("https://mcp.example.com/mcp") as client:
    ...
```

```text
mcp.shared.exceptions.MCPError: Server returned an error response
```

서버가 실제로 보낸 내용인 `421`과 `Invalid Host header`는 호출한 쪽까지 전달되지 않습니다. 421 응답 본문에 `Content-Type: application/json`이 없어 클라이언트가 파싱할 수 없기 때문입니다. 이 내용은 **서버 로그**에 있으므로 다음으로 로그를 살펴보세요.

```text
WARNING mcp.server.transport_security: Invalid Host header: 'mcp.example.com'
```

해결책은 `transport_security=`입니다. 서버를 실제로 실행하는 호스트 이름을 허용 목록에 추가하세요.

```python title="server.py" hl_lines="14-17"
--8<-- "docs_src/troubleshooting/tutorial004.py"
```

!!! check
    바꿀 것은 이것이 전부입니다. 이제 똑같은 클라이언트가 연결에 성공해 `2026-07-28` 버전으로 협상하고
    `forecast`를 호출합니다.

각 필드의 의미, 리버스 프록시를 쓰는 경우, 그 밖에 배포할 때 달라지는 모든 사항은 **[배포와 확장](run/deploy.md)**에서 다룹니다. 바로 아래의 `421 Misdirected Request` / `Invalid Host header`는 같은 오류를 반대편에서 본 것입니다.

## `421 Misdirected Request` / `Invalid Host header` {#421-misdirected-request-invalid-host-header}

`Server returned an error response`를 Python `Client`가 **아닌** 곳에서 본 모습입니다. curl, 브라우저의 네트워크 탭, 리버스 프록시의 접근 로그, 다른 SDK가 여기에 해당합니다.

```bash
curl -i https://mcp.example.com/mcp \
  -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' \
  -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"curl","version":"1"}}}'
```

```text
HTTP/1.1 421 Misdirected Request

Invalid Host header
```

`421 Misdirected Request`는 HTTP가 이 상태 코드에 정해 둔 사유 문구이고, `Invalid Host header`는 SDK의 응답 본문이며, Python `Client`는 같은 상황을 `Server returned an error response`로 표시합니다. 셋 모두 같은 거부를 가리킵니다. 검사 대상은 서버가 바인딩한 주소가 아니라 **요청에 담긴 `Host` 헤더**이므로, 공개 호스트 이름을 전달하는 리버스 프록시도 직접 접속하는 클라이언트와 똑같이 이 검사에 걸립니다.

해결책은 `Server returned an error response` 항목에 나온 것과 같은 `transport_security=TransportSecuritySettings(allowed_hosts=[...], allowed_origins=[...])` 설정입니다. 짚어 둘 세부 사항이 두 가지 있습니다.

* `allowed_hosts` 항목은 대소문자를 제외하고 정확히 일치해야 합니다. `"mcp.example.com"` 항목은 포트가 없는 `Host` 헤더와 일치하고, `"mcp.example.com:*"` 항목은 명시된 모든 포트와 일치합니다. 둘 다 적으세요.
* 본문이 `Invalid Origin header`인 `403`은 `Origin` 헤더를 대상으로 하는 비슷한 검사의 결과입니다. 브라우저에서만 발생하며(다른 곳에서는 `Origin`을 보내지 않습니다), 허용 목록은 `allowed_origins=`입니다.

검사를 끄는 것이 올바른 설정인 경우를 포함해, 자세한 내용은 **[배포와 확장](run/deploy.md)**에서 확인하세요.

## `RuntimeError: Task group is not initialized. Make sure to use run().` {#runtimeerror-task-group-is-not-initialized-make-sure-to-use-run}

MCP 앱을 다른 ASGI 앱 안에 마운트했는데 어디에서도 **세션 매니저**를 시작하지 않은 경우입니다.

`mcp.streamable_http_app()`이 반환하는 Starlette 앱은 자체 lifespan에서 매니저를 시작하며, `uvicorn server:app`이 그 lifespan을 대신 실행해 줍니다. 하지만 Starlette은 **마운트된 하위 애플리케이션의 lifespan을 실행하지 않습니다**. 그래서 앱을 `Mount` 안에 넣는 순간 매니저가 시작되지 않고 첫 요청부터 실패합니다.

```python title="server.py" hl_lines="16"
--8<-- "docs_src/troubleshooting/tutorial005.py"
```

서버는 시작됩니다. 라우트도 제대로 찾습니다. 그런데 요청이 올 때마다 `uvicorn`이 다음을 출력합니다.

```text
ERROR:    Exception in ASGI application
Traceback (most recent call last):
  ...
RuntimeError: Task group is not initialized. Make sure to use run().
```

클라이언트는 500 응답을 받습니다. 해결책은 `mcp.session_manager.run()`에 진입하는 lifespan을 **호스트** 앱에 두는 것입니다.

```python
@asynccontextmanager
async def lifespan(app: Starlette) -> AsyncIterator[None]:
    async with mcp.session_manager.run():
        yield


app = Starlette(routes=[Mount("/", app=mcp.streamable_http_app())], lifespan=lifespan)
```

한 앱에 여러 서버를 두는 경우와 FastAPI를 포함해, 이 주제는 **[기존 앱에 추가하기](run/asgi.md)**에서 다룹니다. 같은 클래스와 관련된 오류 문구가 두 가지 더 있습니다.

* `StreamableHTTPSessionManager .run() can only be called once per instance. Create a new instance if you need to run again.` 매니저는 일회용이므로, 같은 앱의 lifespan에 두 번 진입하면 이 오류가 발생합니다.
* `mcp.session_manager`는 `streamable_http_app()`을 호출한 **뒤에만** 존재하므로, 라우트를 먼저 만들고 매니저에는 lifespan 안에서만 접근하세요.

## `SessionNotFoundError: Session not found` {#sessionnotfounderror-session-not-found}

클라이언트가 보낸 `Mcp-Session-Id`를 서버가 인식하지 못하는 경우입니다. 서버가 **재시작**되었거나(또는 다른 인스턴스로 라우팅되었거나), `session_idle_timeout`(기본값 30분) 동안 진행 중인 요청이 없어 세션이 **만료**된 것입니다. [세션 수명과 제한](run/legacy-clients.md#session-lifetime-and-limits)을 참고하세요. 세션은 해당 프로세스 하나의 메모리에만 존재합니다.

찾아야 할 서버 버그는 없습니다. HTTP 응답은 `404`이고 본문은 **실제로** JSON-RPC이므로, 위의 `421`과 달리 Python `Client`가 이 오류를 그대로 보여 줍니다.

```json
{"jsonrpc": "2.0", "id": null, "error": {"code": -32600, "message": "Session not found"}}
```

해결책은 다시 연결하는 것입니다. `async with Client(...)` 블록을 벗어나 새 블록에 진입하면 새 세션을 협상합니다. 오래 유지되는 클라이언트라면 끝난 세션 안에서 재시도하지 말고, 호출하는 곳에서 `SessionNotFoundError`(`mcp`에서 임포트)를 잡아 다시 연결하세요.

메시지는 서버가 보낸 `404` 응답의 본문에 따라 달라지므로 `SessionNotFoundError: Session terminated`가 나올 수도 있습니다.

재시작도 **없었고** 클라이언트가 그만큼 오래 유휴 상태였던 것도 아닌데 이 오류가 발생한다면, 스티키 세션 없이 워커를 둘 이상 실행하고 있는 것입니다. 워커마다 세션 테이블을 따로 두므로 엉뚱한 워커로 라우팅된 요청에서 이 오류가 납니다. 자세한 내용과 두 가지 해결책(스티키 라우팅 또는 `stateless_http=True`)은 **[배포와 확장](run/deploy.md)**과 **[레거시 클라이언트 지원](run/legacy-clients.md)**에서 확인하세요.

서버 운영자가 보게 되는 로그는 `Rejected request with unknown or expired session ID: <id>`입니다. `INFO` 레벨로 기록되므로 일반적인 `WARNING` 기준에서는 보이지 않습니다. 배포 직후에 이 로그가 몰려 나오는 것은 정상입니다. 연결되어 있던 클라이언트가 모두 다시 연결하는 중이기 때문입니다. 세션이 만료된 경우에는 이 로그에 앞서 `Session <id> idle timeout`이 역시 `INFO` 레벨로 기록됩니다.

## `MCPError: Received request before initialization was complete` {#mcperror-received-request-before-initialization-was-complete}

클라이언트가 `initialize` 핸드셰이크 전에 요청을 보낸 경우입니다.

`ClientSession`을 직접 사용한다면 `await session.initialize()`를 먼저 호출하세요. 또는 연결을 대신 준비해 주는 `Client`를 사용하세요.

서버를 **재시작**한 뒤부터 이 오류가 난다면, SSE 클라이언트가 핸드셰이크를 다시 하지 않고 스트림만 다시 열었을 가능성이 큽니다. SSE 스트림은 매번 새 세션이므로 클라이언트의 연결을 끊었다가 다시 연결하세요.

## `MCPError: Method not found` {#mcperror-method-not-found}

한쪽이 보낸 JSON-RPC 요청을 처리할 핸들러가 상대에게 없는 경우이며, 메서드 이름은 `e.error.data`에 나옵니다. 흔한 원인은 **프로토콜 버전 불일치**입니다. 한 프로토콜 리비전에만 있는 메서드를 다른 리비전을 쓰는 상대에게 보낸 것입니다. 예를 들어 `2025` 버전(2025-11-25 이하 버전)의 `resources/subscribe`가 `2026-07-28` 연결로 들어오거나, `mode="legacy"`로 고정한 클라이언트가 `2026` 전용인 `subscriptions/listen`을 보내는 경우입니다. 어느 쪽이 무엇을 지원하는지는 **[프로토콜 버전](protocol-versions.md)**에 정리되어 있고, 또 다른 원인(선택적 지원 기능에 핸들러를 등록하지 않은 경우)은 **[자동 완성](servers/completions.md)**에서 다룹니다.

최신 프로토콜에서 제거된 요청인데도 이 오류를 내지 **않는** 경우가 하나 있습니다. 도구가 `2026-07-28` 연결에서 `ctx.elicit()` 메서드를 호출하는 경우입니다. 서버가 그 요청을 **보내는** 것부터 거부하므로, 이 페이지 아래쪽에서 다루는 `Cannot send 'elicitation/create': ...` 오류가 대신 발생합니다.

## `MCPError: Client did not declare the form elicitation capability required by resolver '<name>'` {#mcperror-client-did-not-declare-the-form-elicitation-capability-required-by-resolver-name}

서버가 사용자에게 무언가를 물으려 하는데, 클라이언트가 질문을 받을 수 있다고 선언하지 않은 경우입니다.

다음 Bistro 서버는 예약하기 전에 리졸버로 사용자에게 묻습니다.

```python title="server.py" hl_lines="15-17 21"
--8<-- "docs_src/troubleshooting/tutorial007.py"
```

Weather 서버 대신 이 서버를 실행하고, `elicitation_callback`을 전달하지 않은 클라이언트에서 `book_table`을 호출해 보세요. 연결된 클라이언트가 폼 입력 요청을 선언하지 않았으므로 리졸버가 처음부터 거부하며, 무엇이 빠졌는지는 `e.error.data`에 정확히 나옵니다.

```json
{
  "code": -32021,
  "message": "Client did not declare the form elicitation capability required by resolver 'server:ask_to_confirm'",
  "data": {"requiredCapabilities": {"elicitation": {"form": {}}}}
}
```

`Client(...)`에 `elicitation_callback=` 인자를 전달하세요. 콜백 등록이 **곧** 지원 기능 선언이며, `elicitation_capabilities=`에서 URL 모드만 선언한 경우가 아니라면 폼 모드도 포함됩니다.

```python
async def main() -> None:
    async with Client("http://localhost:8000/mcp", elicitation_callback=handle_elicitation) as client:
        result = await client.call_tool("book_table", {"date": "Friday"})
```

나머지 콜백(`sampling_callback`, `list_roots_callback`)은 **[클라이언트 콜백](client/callbacks.md)**에 나와 있으며, 모두 같은 방식으로 선언 역할을 합니다.

!!! info
    `-32021`은 `MISSING_REQUIRED_CLIENT_CAPABILITY`로, 2026-07-28 사양부터 추가된 오류 코드 세 가지 중
    하나입니다. 셋 다 예외 클래스가 아닙니다. 모두 `MCPError`로 전달되므로
    `e.error.code`를 확인하면 됩니다. 상수는 `mcp.types`에서 내보냅니다. 나머지 둘은
    `-32020` `HEADER_MISMATCH`(HTTP 헤더가 함께 온 요청 본문과 맞지 않는 경우)와
    `-32022` `UNSUPPORTED_PROTOCOL_VERSION`(서버가 지원하지 않는 버전을 요청에 지정한
    경우)입니다. 사양을 준수하는 SDK 클라이언트에서는 둘 다 발생할 수 없으므로, 이 오류가 보인다면
    클라이언트와 서버 사이에서 요청을 고쳐 쓰는 요소를 살펴보세요.

## `MCPError: Elicitation not supported` {#mcperror-elicitation-not-supported}

`Client did not declare the form elicitation capability ...` 오류와 원인은 같으며, 미리 검사하지 않는 경로에서 나오는 문구입니다. 서버는 사용자 입력 요청(elicitation)에 답을 받아야 했는데, 연결된 클라이언트가 `elicitation_callback`을 등록하지 않았습니다.

레거시 연결에서는 `ctx.elicit()` 호출에서 이 오류가 발생합니다. 또한 어떤 연결에서든, 반환된 다중 왕복 질문(**[다중 왕복 요청](handlers/multi-round-trip.md)**)이 답할 콜백이 없는 클라이언트에 도달하면 발생합니다. 해결책은 똑같습니다. `Client(...)`에 `elicitation_callback=` 인자를 전달하세요. "사용자에게 묻지 못한" 상황이 도구에 `decline`으로 전달되는 일은 없습니다. 질문을 받을 수 없는 클라이언트라면 호출이 실패하므로, 이를 고려해 도구를 설계하세요.

## `MCPError: Elicitation mode 'url' not supported` {#mcperror-elicitation-mode-url-not-supported}

클라이언트가 `elicitation_capabilities=`에 선언하지 않은 모드로 서버가 사용자 입력 요청을 보낸 경우입니다. 폼 모드라면 메시지는 `MCPError: Elicitation mode 'form' not supported`입니다.

콜백이 두 모드를 모두 처리할 수 있다면 이 인자를 제거하세요. 이 인자가 무엇을 선언하는지는 **[클라이언트 콜백](client/callbacks.md#declare-only-one-elicitation-mode)**에 나와 있습니다.

## `MCPError: Cannot send 'elicitation/create': this transport context has no back-channel for server-initiated requests.` {#mcperror-cannot-send-elicitationcreate-this-transport-context-has-no-back-channel-for-server-initiated-requests}

핸들러가 요청을 처리하는 도중에 클라이언트에 요청을 보내려 했지만, 해당 연결의 호출에는 서버의 요청을 전달할 채널이 없는 경우입니다. 호출이 이런 상황에 놓이는 서버 구성은 세 가지입니다.

**`2026-07-28` 연결인 경우, 트랜스포트와 관계없이 항상 발생합니다.** 최신 프로토콜에는 서버가 시작하는 요청이 아예 없으므로, 서버는 아무것도 보내지 않고 거부합니다. 도구 안에서 `ctx.elicit()` 메서드를 호출하는 것이 전형적인 사례입니다. `Client(mcp)`는 따로 지정하지 않아도 `2026-07-28` 버전으로 협상하므로, 보통 그 도구의 첫 인메모리 **[테스트](get-started/testing.md)**에서 이 오류를 만납니다. 답할 요청이 클라이언트에 도달하지 않으므로 `elicitation_callback=` 인자를 전달해도 달라지는 것은 없습니다.

```python title="server.py" hl_lines="16"
--8<-- "docs_src/troubleshooting/tutorial006.py"
```

```python
async def test_book_table() -> None:
    async with Client(mcp) as client:
        await client.call_tool("book_table", {"date": "Friday"})
```

```text
mcp.shared.exceptions.MCPError: Cannot send 'elicitation/create': this transport context has no back-channel for server-initiated requests.
```

**`stateless_http=True` 서버의 레거시 연결인 경우입니다.** 무상태란 모든 요청이 서로 완전히 독립적이라는 뜻입니다. 세션도 없고 서버에서 클라이언트로 가는 스트림도 없으므로, `elicitation/create`(또는 `sampling/createMessage`, `roots/list`)가 있는 프로토콜 버전이라도 보낼 곳이 없습니다.

```python title="server.py" hl_lines="16 23"
--8<-- "docs_src/troubleshooting/tutorial008.py"
```

**`json_response=True` 서버의 레거시 연결인 경우입니다.** `POST`에는 JSON 본문 하나로 응답하고 본문 하나에는 응답만 담기므로, 요청 도중의 `ctx.elicit()` 호출에 필요한 요청 범위 스트림이 여기에도 없습니다. 세션과 그 `Mcp-Session-Id`, 독립 스트림은 모두 그대로 있고 요청 범위 채널만 없습니다.

메시지에는 보내지 못한 메서드의 이름이 나옵니다. 서버가 발생시키는 클래스는 `NoBackChannelError`이지만 실제로 주고받는 메시지에는 기반 클래스인 `MCPError`만 담기므로, 트레이스백의 마지막 줄에는 클래스 이름이 아니라 위 문장이 나옵니다.

`2026-07-28` 클라이언트라면 세 경우 모두 해결책이 같습니다. 호출 도중에 클라이언트로 요청을 보내지 마세요. 질문을 **리졸버**로 옮기면(또는 `InputRequiredResult`를 직접 반환하면) 질문이 **응답**의 일부가 되고, 응답은 어떤 연결에서든 전달할 수 있습니다.

```python title="server.py" hl_lines="15-17 21"
--8<-- "docs_src/troubleshooting/tutorial007.py"
```

질문도 같고 클라이언트의 `elicitation_callback`도 같습니다. 차이는 내부 동작에 있습니다. 리졸버를 사용하면 서버가 질문을 푸시하지 않고 호출의 결과로 **반환**하므로, 서버에서 클라이언트로 가는 요청이 전혀 없습니다. 이렇게 하면 서버가 세 가지 구성 중 어느 것이든 모든 `2026-07-28` 클라이언트에서 문제가 해결됩니다. **레거시** 클라이언트는 코드를 고치는 것만으로는 해결되지 않습니다. `2025-11-25` 버전에는 질문을 반환할 방법이 없어서, 레거시 연결에서는 리졸버가 여전히 요청 범위 채널로 `elicitation/create`를 보냅니다. 따라서 이 채널을 유지하는 서버, 즉 `stateless_http=True`도 `json_response=True`도 아닌 서버가 여전히 필요합니다. 리졸버는 **[사용자 입력 요청](handlers/elicitation.md)**에서, 실제로 주고받는 메시지는 **[다중 왕복 요청](handlers/multi-round-trip.md)**에서 다룹니다.

!!! check
    `ctx.elicit()` 메서드를 쓰는 도구는 잘못된 것이 아니라 **2026-07-28 이전 버전**용입니다. `mode="legacy"`
    설정(기존 `initialize` 핸드셰이크, `2025-11-25` 이하 사양)으로
    `stateless_http=True`도 `json_response=True`도 아닌 서버에 연결하면, 서버에서 클라이언트로 가는
    채널이 있으므로 정상 동작합니다.
    버전마다 무엇이 있는지는 **[프로토콜 버전](protocol-versions.md)**에서 다룹니다.

## `MCPError: Invalid or expired requestState` {#mcperror-invalid-or-expired-requeststate}

클라이언트가 되돌려 보낸 `requestState` 토큰을 서버가 검증하지 못해 해당 라운드를 거부한 경우입니다.

`requestState`는 **[다중 왕복](handlers/multi-round-trip.md)** 호출이 단계 사이에 주고받는 불투명한 재개 토큰입니다. `MCPServer`는 토큰을 내보낼 때 봉인하고 되돌아올 때마다 검증합니다. 토큰을 발급하지 않는 핸들러라도 `tools/call`, `prompts/get`, `resources/read`로 들어오는 **모든** `request_state`를 검증합니다. 따라서 이 프로세스가 봉인하지 않은 토큰은 어디로 들어오든 거부됩니다.

```python
async def main() -> None:
    async with Client("http://localhost:8000/mcp") as client:
        await client.call_tool("forecast", {"city": "London"}, request_state="round-1-from-worker-a")
```

```text
mcp.shared.exceptions.MCPError: Invalid or expired requestState
```

이 문구는 의도적으로 고정되어 있어, 실제로 주고받는 메시지에서는 어느 검사가 실패했는지 드러나지 않습니다. 사유는 **서버 로그**에 남으며, 이 로그만 읽으면 진단이 끝납니다.

```text
WARNING mcp.server.request_state: requestState rejected on tools/call: malformed
```

실제로 보게 되는 사유는 다음과 같습니다.

* **`unknown key`**가 가장 중요합니다. 기본 봉인 키는 프로세스가 시작될 때 생성됩니다. 따라서 재시도가 **다른 워커**, 로드 밸런서 뒤의 다른 인스턴스, 또는 **재시작한 뒤의** 같은 서버에 도달하면, 그 토큰은 이 프로세스가 가진 적 없는 키로 봉인된 것입니다. 공격이 아니라 기본 설정을 둘 이상의 프로세스에서 사용해 생기는 일입니다.
* **`audience`**: **서버 이름이 다른** 인스턴스가 봉인한 토큰입니다. 이름이 봉인의 기본 audience 클레임이므로, 모든 인스턴스가 키뿐 아니라 이름도 공유해야 합니다(또는 `RequestStateSecurity(audience=...)`를 명시적으로 설정해야 합니다).
* **`expired`**: 라운드가 봉인의 `ttl`보다 오래 걸렸습니다. 이 값은 600초이며 호출 단위가 아니라 라운드 단위로 적용됩니다.
* **`malformed`** / **`codec error`**: 토큰이 전송 중에 변경되었거나 애초에 봉인된 토큰이 아닙니다.
* **`request binding`**: 토큰이 다른 도구, 다른 인자 또는 다른 메서드와 함께 돌아왔습니다.

다중 프로세스 문제를 해결하려면 인자 하나(모든 인스턴스에 **같은** `keys`)와 인자가 아닌 조건 하나가 필요합니다. 바로 같은 서버 **이름**(또는 명시적으로 공유하는 `audience=`)입니다.

```python
mcp = MCPServer("Weather", request_state_security=RequestStateSecurity(keys=[key]))
```

봉인에는 `keys[0]` 값을 쓰고 검증에는 목록의 모든 키를 쓰므로, 중단 없이 키를 교체할 수 있습니다. 봉인이 보호하는 대상과 교체 순서는 **[다중 왕복 요청](handlers/multi-round-trip.md#protecting-requeststate)**에서 설명하고, 워커가 둘일 때 실패하는 전체 과정과 두 부분으로 된 해결책은 **[배포와 확장](run/deploy.md)**에서 차근차근 살펴봅니다.

!!! tip
    `keys=[...]` 인자는 약한 키를 즉시 거부하며, 유난히 친절한 메시지를 보여 줍니다.

    ```text
    ValueError: request-state keys must be at least 32 bytes of secret randomness; keys[0] is 7 bytes. Generate one with: python -c "import secrets; print(secrets.token_hex(32))"
    ```

    메시지가 안내하는 대로 하세요.

## 그래도 해결되지 않을 때 {#still-stuck}

* SDK가 낸 메시지가 이 페이지에 없다면, 그 자체로 제보할 만한 문서 버그입니다.
* [이슈 트래커](https://github.com/modelcontextprotocol/python-sdk/issues)를 검색하세요. 거기에 나오는 오류 문구는 대부분 이미 누군가 정리해 두었습니다.
* 아무것도 찾지 못했다면 전체 트레이스백과 함께 [이슈를 등록](https://github.com/modelcontextprotocol/python-sdk/issues/new?template=v2-feedback.yaml)하거나 [MCP Contributors Discord의 #python-sdk-dev](https://discord.gg/6CSzBmMkjX)에서 질문하세요.

## 요약 {#recap}

* `No module named 'mcp.server.fastmcp'` 메시지는 v1 코드를 v2에서 실행하고 있다는 뜻입니다. `MCPServer`를 사용하거나 `mcp<2`를 설치하세요.
* `ExceptionGroup: unhandled errors in a TaskGroup`은 결코 실제 오류가 아닙니다. **마지막 줄**을 읽으세요. `async with Client(...)` 블록 **안에서** `MCPError`를 잡으면 아예 그룹으로 감싸지지 않습니다.
* `call_tool`은 도구가 실패해도 예외를 발생시키지 않습니다. `Error executing tool ...` 및 `Unknown tool: ...` 메시지는 결과이므로 `result.is_error`를 확인하세요. 도구 이름 뒤에 메시지가 없으면 비정상 종료했다는 뜻이며, 트레이스백은 서버 로그에 있습니다.
* `Client must be used within an async context manager` -> `async with`를 사용하세요. `Use @tool() instead of @tool` -> 괄호를 추가하세요.
* `Attempted to exit cancel scope in a different task` -> 각 `Client`를 열었던 태스크에서 역순으로 닫으세요.
* `has an invalid x-mcp-header annotation` -> `str`, `int`, `bool` 인자에만 표시할 수 있습니다.
* 서버 로그의 `Tool already exists:` 메시지는 이름이 같은 두 도구 중 하나만 남았다는 유일한 단서입니다.
* 같은 421이 `Server returned an error response`(Python `Client`), `421 Misdirected Request` / `Invalid Host header`(그 밖의 모든 곳), `Invalid Host header: '<host>'`(서버 로그)의 세 가지 문구로 나타납니다. 해결책은 `transport_security=TransportSecuritySettings(allowed_hosts=[...])`입니다.
* `Task group is not initialized` -> 앱을 마운트했지만 호스트 앱의 lifespan이 `mcp.session_manager.run()`에 진입하지 않은 경우입니다.
* `Session not found` -> 서버가 재시작되었거나 세션이 만료되었습니다(`session_idle_timeout`). 다시 연결하세요.
* `Cannot send 'elicitation/create': ... no back-channel ...` -> `ctx.elicit()` 호출에는 서버에서 클라이언트로 가는 채널이 필요합니다. `2026-07-28` 연결에는 이 채널이 아예 없고, `stateless_http=True`는 레거시 채널을, `json_response=True`는 요청 범위 채널을 없앱니다. 리졸버를 사용하세요(레거시 클라이언트에는 채널을 유지하는 서버도 필요합니다). 비슷한 오류인 `Method not found`는 상대의 프로토콜 리비전에 없는 메서드를 요청한 경우입니다.
* `Client did not declare the form elicitation capability ...` 및 `Elicitation not supported` -> 클라이언트에 `elicitation_callback=` 인자가 빠져 있습니다.
* `Invalid or expired requestState`는 실제로 주고받는 메시지에서 사유를 밝히지 않습니다. 사유는 서버 로그에 나오며, `unknown key`라면 워커 간에 `RequestStateSecurity(keys=[...])` 설정을 공유하세요.
