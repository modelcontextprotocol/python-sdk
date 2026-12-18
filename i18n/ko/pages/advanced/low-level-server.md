---
translation:
  sections: [2c79b6338e09b7ac, 41080e094a33725a, 1086e77ce561cd7f, a3f71823df5efc31, 9fc7109f72201cae, d50fe7faead8cf68, 7bf25983df655b66, 6330e1f4c6029683, 2f1749c8c133fa1c, a00d1266ba375411, bcc0023a23b3be3f, 0fde3bcea081ba3a]
  tool: 1
---
# 저수준 Server {#the-low-level-server}

`@mcp.tool()` 데코레이터는 하나의 계층입니다. 그 아래에는 MCP를 그대로 다루는 두 번째 서버 클래스인 `Server`가 있습니다. 프로토콜 객체를 넘기면 바꾸지 않고 그대로 전송합니다.

`MCPServer`는 이 클래스를 기반으로 만들어졌습니다. 다음과 같이 편의 계층이 방해가 될 때 저수준으로 내려갑니다.

* Python 시그니처에서 도출한 스키마가 아니라, 파일에서 읽거나 데이터베이스에서 생성한 스키마를 **정확히 그대로** 내보내야 합니다.
* `_meta`, `is_error`, `structured_content`의 모든 키까지 결과를 완전히 제어해야 합니다.
* MCP가 정의하지 않은 메서드를 처리해야 합니다.

그 밖의 경우에는 `MCPServer`를 계속 사용하세요.

## 같은 도구 직접 작성하기 {#the-same-tool-by-hand}

다음은 **[도구](../servers/tools.md)**에서 `@mcp.tool()` 데코레이터를 사용해 아홉 줄로 작성한 `search_books` 도구에서 편의 문법을 걷어낸 모습입니다.

```python title="server.py" hl_lines="22 26 32"
--8<-- "docs_src/lowlevel/tutorial001.py"
```

세 가지가 달라졌으며, 이것이 저수준 API의 전부입니다.

* **핸들러는 생성자 매개변수입니다.** `on_list_tools=` 및 `on_call_tool=` 값을 `Server(...)`에 전달합니다. 저수준에는 데코레이터가 없고, 모든 핸들러는 똑같이 `async (ctx, params) -> result` 형태입니다.
* **입력 스키마를 직접 작성합니다.** `Tool.input_schema`는 평범한 JSON Schema `dict`입니다. 바탕이 될 타입 힌트가 없으므로 타입 힌트에서 자동으로 도출되지 않습니다.
* **결과를 직접 만듭니다.** `CallToolResult(content=[TextContent(...)])` 객체를 손수 작성합니다. 자동으로 감싸거나 변환하거나 반환 어노테이션에서 추론하는 일은 없습니다.

`params`는 파싱된 요청이며, `CallToolRequestParams`는 `.name`과 `.arguments`를 제공합니다. `ctx`는 `ServerRequestContext`입니다. 여기에는 클라이언트로 메시지를 보낼 때 쓰는 `ctx.session`을 비롯해 `ctx.lifespan_context`, `ctx.request_id`, 요청과 함께 들어온 `_meta`인 `ctx.meta`가 들어 있습니다.

!!! info
    FastAPI를 사용해 봤다면 이미 익숙한 관계입니다. `MCPServer`는 데코레이터와 타입 힌트로 이루어진 계층이고, `Server`는 그 아래의 Starlette에 해당합니다. 둘은 경쟁 관계가 아닙니다. `MCPServer`는 `Server`를 생성한 뒤 바로 이런 핸들러를 등록합니다.

### 직접 해 보기 {#try-it}

`mcp dev`와 `mcp run`은 `MCPServer`만 받으므로 이 서버는 직접 실행해야 합니다. `server.py`의 마지막 줄이 서버를 일반 ASGI 앱으로 만들고, uvicorn이 그 앱을 실행합니다.

```console
uvicorn server:app --port 8000
```

Inspector나 원하는 클라이언트를 `http://localhost:8000/mcp`에 연결하세요.

```python title="client.py"
import asyncio

from mcp import Client


async def main() -> None:
    async with Client("http://localhost:8000/mcp") as client:
        result = await client.call_tool("search_books", {"query": "dune", "limit": 5})
        print(result.content)


asyncio.run(main())
```

```text
[TextContent(type='text', text="Found 3 books matching 'dune' (showing up to 5).", annotations=None, meta=None)]
```

`@mcp.tool()` 버전이 만든 것과 같은 텍스트입니다. 다만 차이가 두 가지 있습니다.

* `result.structured_content`가 `None`입니다. 고수준 서버는 `-> str` 반환값을 `{"result": ...}` 형태로 감싸 주지만, 여기서는 직접 만들지 않은 것은 생기지 않습니다.
* `list_tools`는 **직접** 입력한 스키마를 글자 그대로 반환합니다. 저수준에서는 실제로 주고받는 메시지에 담긴 내용이 모두 직접 넣은 것입니다.

테스트에서는 uvicorn과 포트가 필요 없습니다. `Client(server)`는 `MCPServer`와 똑같이 저수준 `Server`도 같은 프로세스 안에서 받으며, 이 패턴은 **[테스트](../get-started/testing.md)**에서 다룹니다.

## 자동 검증 없음 {#nothing-is-checked-for-you}

`MCPServer`는 자신이 생성한 스키마로 호출을 검증해, 함수가 실행되기도 전에 잘못된 인자를 거부합니다(**[도구](../servers/tools.md)**).

`Server`는 그렇게 하지 않습니다. `input_schema`를 클라이언트에 **알리기만** 하고 `params.arguments`에 **적용하지는** 않습니다.

!!! check
    `limit` 없이 `search_books`를 호출하면 `args["limit"]`에서 `KeyError`가 발생합니다. 클라이언트에는 다음과 같이 보입니다.

    ```text
    MCPError: Internal server error
    ```

    코드가 `-32603`인 JSON-RPC 오류이며, 메시지는 일부러 일반적인 문구로 되어 있습니다. SDK는 원격 호출자에게 트레이스백을 노출하지 않기 때문입니다. 모델은 무엇을 잘못했는지 알 수 없으므로 다시 시도할 수도 없습니다. (테스트에서는 `raise_exceptions=True`를 지정하면 실제 예외가 대신 드러납니다. **[테스트](../get-started/testing.md)**를 참고하세요.)

다른 경우도 마찬가지입니다. 저수준 핸들러에서 발생한 예외는 **항상** 프로토콜 오류이며, `is_error=True`인 도구 결과가 되는 일은 없습니다. 모델이 실패 내용을 읽고 복구하게 하려면 `params.arguments`를 직접 검증하고 `CallToolResult(content=[TextContent(...)], is_error=True)` 객체를 반환하세요. 이 두 종류의 실패는 **[오류 처리](../servers/handling-errors.md)**에서 다룹니다.

## 도구 둘, 핸들러 하나 {#two-tools-one-handler}

`on_call_tool`은 서버에 있는 모든 도구의 단일 진입점입니다. `params.name`을 기준으로 라우팅합니다.

```python title="server.py" hl_lines="38-43"
--8<-- "docs_src/lowlevel/tutorial002.py"
```

* `list_tools`는 두 도구를 모두 알립니다. `call_tool`은 이름에 따라 디스패치합니다.
* `else` 분기가 중요합니다. `Server`는 목록에 올린 적 없는 이름의 `tools/call`도 그대로 핸들러에 전달합니다. 이 분기에서 예외를 발생시키면 호출은 위와 같은 `-32603` 오류가 됩니다.

## 구조화된 출력 직접 작성하기 {#structured-output-by-hand}

`Tool`에 `output_schema`를 선언하고 결과에 `structured_content`를 넣으세요. 둘 다 직접 작성합니다.

```python title="server.py" hl_lines="19-23 36"
--8<-- "docs_src/lowlevel/tutorial003.py"
```

호출하면 결과에 두 가지 표현이 모두 담깁니다.

```json
{
  "content": [{"type": "text", "text": "Found 3 books matching 'dune'."}],
  "structuredContent": {"matches": 3, "query": "dune"},
  "isError": false,
  "resultType": "complete",
  "_meta": {"io.modelcontextprotocol/serverInfo": {"name": "Bookshop", "version": "2.0.0"}}
}
```

`_meta` 블록은 서버의 신원 정보입니다. SDK는 2026-07-28 버전의 모든 결과에 이 정보를 추가하며, `version`은 생성자에서 가져옵니다(설정하지 않은 서버는 빈 문자열을 보고합니다). 신원을 드러내서는 안 되는 서버라면 미들웨어로 이 키를 제거할 수 있습니다. 미들웨어는 자신이 반환하는 결과를 온전히 제어합니다.

서버는 두 필드를 비교하지 않습니다. 하지만 이 SDK의 `Client`는 비교합니다. 선언한 `output_schema`를 만족하지 않는 `structured_content`를 반환하면 `call_tool`이 `RuntimeError`를 발생시킵니다. 오류 메시지는 `Invalid structured content returned by tool search_books`로 시작하고 `jsonschema` 검증 실패 내용이 이어집니다. 스키마를 약속하기는 쉽지만, 지키는 것은 작성자의 몫입니다. 반환 타입과 스키마의 단계별 전체 내용은 **[구조화된 출력](../servers/structured-output.md)**에서 확인하세요.

## 다이얼렉트는 JSON Schema 2020-12 {#the-dialect-is-json-schema-2020-12}

`input_schema`와 `output_schema`는 JSON Schema이며, 다이얼렉트는 [MCP 사양](https://modelcontextprotocol.io/specification/latest/basic#json-schema-usage)에 정해져 있습니다. `$schema` 키가 없는 스키마는 **JSON Schema 2020-12**입니다. `MCPServer`가 생성하는 스키마는 이 기본값에 의존합니다(Pydantic은 2020-12 형식으로 작성하고 키는 생략합니다). 직접 작성한 딕셔너리에도 같은 기준이 적용되므로 2020-12의 어휘를 모두 사용할 수 있습니다.

```python title="server.py" hl_lines="8 14-15"
--8<-- "docs_src/lowlevel/tutorial007.py"
```

* `input_schema`의 최상위는 `"type": "object"`여야 합니다. 그와 함께 쓴 `oneOf`, `additionalProperties`, `anyOf`, `if`/`then`/`else`, `prefixItems`, 로컬 `$ref`를 사용하는 `$defs`, 그 밖의 2020-12 키워드는 작성한 그대로 클라이언트에 전달됩니다.
* `$schema` 키는 필요 없습니다. 이전 드래프트를 사용하려는 경우에만 추가하세요. 이 SDK의 `Client`는 도구의 `output_schema`로 `structured_content`를 검증할 때 `$schema`를 보고 검증기를 고르며, 이 키가 없으면 2020-12 버전을 사용합니다.

## `_meta`: 모델이 아닌 애플리케이션을 위한 데이터 {#\_meta-for-the-application-not-the-model}

`content`는 답변에서 모델이 읽는 부분입니다. `structured_content`는 같은 답변을 타입이 있는 데이터로 표현한 것입니다. `_meta`는 세 번째 채널입니다. 답변에는 전혀 속하지 않으면서 결과와 함께 **클라이언트 애플리케이션**에 전달되는 데이터입니다.

레코드 ID나 트레이스 ID처럼 UI에는 필요하지만 프롬프트에는 필요 없는 정보에 사용하세요.

```python title="server.py" hl_lines="37"
--8<-- "docs_src/lowlevel/tutorial004.py"
```

* 만들 때는 프로토콜상 이름 그대로 `_meta=` 인자를 사용합니다. 클라이언트에서는 `result.meta`로 읽습니다.
* 키에 네임스페이스를 붙이세요(`bookshop/record_ids`). `io.modelcontextprotocol/*` 키는 프로토콜이 예약해 둔 것입니다.

!!! warning
    `_meta`는 서버와 클라이언트 애플리케이션 사이의 관례일 뿐, 모델에 무엇이 전달되는지를 보장하지
    않습니다. 무엇을 렌더링할지는 호스트가 결정합니다. 도구 결과의 어느 부분에도 비밀 정보를 절대 넣지 마세요.

## 핸들러에 따라 정해지는 지원 기능 {#capabilities-follow-your-handlers}

`Server`는 핸들러를 전달받은 메서드 계열만 정확히 알립니다. 위의 `Bookshop`은 `on_list_tools`와 `on_call_tool`만 전달하므로, 연결하는 클라이언트에는 다음과 같이 보입니다.

```json
{"tools": {"listChanged": false}}
```

뒷받침할 핸들러가 없으므로 `resources`도 `prompts`도 없습니다. `on_list_prompts`를 전달하면 `prompts`가 나타나고, `on_completion`을 전달하면 `completions`가 나타납니다.

`MCPServer`는 매니저가 항상 존재하므로, 등록 여부와 관계없이 언제나 도구, 리소스, 프롬프트를 지원한다고 알립니다. 저수준에서는 생성자 호출이 **곧** 선언입니다.

## lifespan 제네릭 {#the-lifespan-generic}

`Server`는 lifespan이 내보내는 값의 타입을 받는 제네릭 클래스입니다. 어노테이션을 한 번 달아 두면 그 객체가 나타나는 모든 곳에 타입이 적용됩니다.

```python title="server.py" hl_lines="24-26 44-45 50"
--8<-- "docs_src/lowlevel/tutorial005.py"
```

* lifespan은 `Callable[[Server[Catalog]], AbstractAsyncContextManager[Catalog]]` 타입입니다. `async` 제너레이터에 `@asynccontextmanager`를 붙이면 정확히 이 타입이 됩니다.
* `yield`한 값은 무엇이든 `ctx.lifespan_context`가 됩니다. 핸들러에 `ServerRequestContext[Catalog]` 어노테이션이 달려 있으므로 `.search(...)` 호출에서 자동 완성과 타입 검사가 동작합니다.
* 서버가 시작할 때 한 번 진입하고, 멈출 때 한 번 빠져나옵니다. 시작과 정리 과정, 같은 개념의 `MCPServer` 버전은 **[lifespan](../handlers/lifespan.md)**에서 다룹니다.

`lifespan=` 인자가 없으면 `ctx.lifespan_context`는 빈 `dict`입니다.

## 사용자 정의 메서드 {#a-method-of-your-own}

MCP가 정의한 메서드는 생성자로 등록합니다. 나머지는 모두 `add_request_handler`로 등록합니다.

```python title="server.py" hl_lines="35-36 39-40 43-44 48"
--8<-- "docs_src/lowlevel/tutorial006.py"
```

* 첫 번째 인자는 메서드 문자열입니다. 알림용으로는 짝을 이루는 `add_notification_handler`가 있습니다. 여기에 등록한 핸들러는 stdio와 2025-11-25 이하 버전의 HTTP 연결에서 실행됩니다. `2026-07-28` Streamable HTTP 경로에서는 클라이언트의 알림 POST에 `202`로 수신 확인만 하고 디스패치하지 않습니다. 이 리비전은 HTTP에서 클라이언트가 서버로 보내는 알림을 정의하지 않기 때문입니다.
* `params_type`은 핸들러가 실행되기 **전에** 들어온 `params`를 검증하는 데 쓰는 모델입니다. 따라서 도구와 달리 사용자 정의 메서드는 검증을 **거칩니다**. `_meta` 필드가 다른 메서드와 똑같이 파싱되도록 `RequestParams`를 상속하세요.
* 핸들러는 `BaseModel`, `dict` 또는 `None`을 반환합니다. SDK가 이 값을 JSON-RPC 결과로 직렬화합니다.

관리 스크립트처럼 직접 작성한 `Client`에서 이 메서드를 호출하려면 `Method`로 메서드를 기술하세요.

```python
from mcp import Client, Method

REINDEX = Method("bookshop/reindex", ReindexParams, ReindexResult)


async def reindex_all(client: Client) -> ReindexResult:
    return await client.request(REINDEX, ReindexParams(full=True))
```

`server.add_method(REINDEX, reindex)` 호출로 핸들러를 등록하면 서버가 결과도 검증합니다. 결과 타입이 없는 `Method`는 알림이며, 이 방식으로 추가한 핸들러는 `2026-07-28` Streamable HTTP에서도 실행됩니다.

사용자 정의 메서드는 그 존재를 이미 아는 상대를 위한 것입니다. 함께 배포하는 클라이언트나 JSON-RPC로 통신하는 다른 자체 서비스가 여기에 해당합니다.

맡을 수 없는 메서드가 하나 있습니다.

```text
ValueError: 'initialize' is handled by the server runner and cannot be overridden;
use Server.middleware to observe or wrap initialization
```

핸드셰이크는 러너가 담당합니다. `server/discover`, `ping`을 비롯한 나머지 내장 메서드는 모두 교체할 수 있습니다.

!!! tip
    이 오류에 언급된 `Server.middleware`는 `initialize`를 포함해 들어오는 **모든** 메시지를 감쌉니다. 새 메서드에 응답하는 것이 아니라 트래픽을 관찰하거나 수정하는 것이 목적이라면 **[미들웨어](middleware.md)**부터 살펴보세요.

## 그 밖의 핸들러 {#the-other-handlers}

아래 항목은 모두 지금까지 익힌 용어로 이해할 수 있는 개념입니다. 개념마다 별도의 페이지가 있습니다.

* `on_call_tool`, `on_get_prompt`, `on_read_resource`는 일반 결과 대신 `InputRequiredResult`를 반환해 호출을 잠시 멈추고 클라이언트에 입력을 요청할 수 있습니다. **[다중 왕복 요청](../handlers/multi-round-trip.md)**을 참고하세요. 저수준답게 자동으로 설치되는 것은 없습니다. `MCPServer`는 기본적으로 `requestState`를 봉인하지만, 여기서는 `server.middleware.append(RequestStateBoundary(RequestStateSecurity(keys=[...]), default_audience=server.name))` 호출로 봉인을 켜기 전까지 설정한 `request_state`가 작성한 그대로 전송됩니다. 이 한 줄(두 이름 모두 `mcp.server.request_state`에서 임포트합니다)이면 `MCPServer`와 똑같은 봉인과 검증이 적용됩니다(**[`requestState` 보호하기](../handlers/multi-round-trip.md#protecting-requeststate)**).
* `on_list_resources`, `on_read_resource`, `on_list_prompts`, `on_get_prompt`, `on_completion`은 다른 프리미티브용 핸들러이며, 똑같이 `(ctx, params) -> result` 형태입니다.
* `on_subscriptions_listen`은 2026-07-28의 `subscriptions/listen` 스트림을 처리합니다. `SubscriptionBus`를 기반으로 만든 `ListenHandler`를 전달하고, 다른 핸들러에서 버스로 이벤트를 발행하세요. 전체 구성은 **[구독](../handlers/subscriptions.md)**에서 확인하세요.
* `get_tool_input_schema`를 사용하면 호출 경로에서 `on_list_tools`를 거치지 않습니다. **[헤더 매개변수](header-parameters.md#schemas-by-name)**를 참고하세요.
* `apply_extensions(server, [...])` 함수는 확장을 등록합니다. **[확장 사용하기](extensions.md#on-the-low-level-server)**를 참고하세요.
* `server.streamable_http_app()` 메서드는 `MCPServer`의 해당 메서드와 같은 Starlette 앱을 반환합니다. **[서버 실행하기](../run/index.md)**에서 여느 ASGI 앱을 배포하는 방식 그대로 배포하세요. 저수준에는 `server.run(transport=...)` 형태가 없습니다. `server.run(read_stream, write_stream, server.create_initialization_options())` 호출이 한 쌍의 스트림으로 연결 하나를 구동하며, 이 한 줄이 전부입니다.

## 요약 {#recap}

* 저수준 `Server`는 핸들러를 `on_*` **생성자 매개변수**로 받습니다. 모든 핸들러는 `async (ctx, params) -> result` 형태입니다.
* `input_schema` 딕셔너리를 직접 작성하고 `CallToolResult`도 직접 만듭니다. 자동으로 도출하거나 감싸거나 검증해 주는 것은 없습니다.
* 핸들러에서 발생한 예외는 `-32603` 프로토콜 오류가 됩니다. 모델이 읽을 수 있는 도구 오류는 `is_error=True`를 지정해 **직접** 반환하는 `CallToolResult`입니다.
* 결과의 `_meta`는 모델이 아니라 클라이언트 애플리케이션에 보내는 것입니다.
* `Server[T]`는 lifespan이 내보내는 값의 타입을 받는 제네릭이며, `ctx.lifespan_context`의 타입은 `T`입니다.
* `add_request_handler(method, params_type, handler)`는 어떤 메서드든 처리합니다. `initialize`는 예약되어 있습니다.
* `Server`가 알리는 지원 기능은 등록한 핸들러에 따라 정해집니다.

클라이언트가 두 서버를 똑같이 다룬 것은 둘이 **실제로** 같은 프로토콜이기 때문이며, 바로 이 점이 핵심입니다. 한 단계 더 아래 계층은 클래스가 아니라 **[미들웨어](middleware.md)**입니다.
