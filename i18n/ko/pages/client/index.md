---
translation:
  sections: [ebef1e7a0df854f4, b1aa415b6f2db4b9, f8038e1a3b88c92a, c997859861234b17, 0e844597859e4248, 3a97d9195ddcc92e, 1da08c483e59c141, 84702cc6e0a1fd42, 7f12d8f0741608dd, e93eb763aa5b74ef, 8dee7a31c86ffc5c, fbe03c12d8dab140]
  tool: 1
---
# 클라이언트 {#the-client}

Python 프로그램은 **`Client`**로 MCP 서버와 통신합니다.

객체도 하나, 생명 주기도 하나입니다. 객체를 만들고, `async with`에 진입하고, 메서드를 호출하면 됩니다. 모든 프로토콜 동작(도구 목록 조회, 도구 호출, 리소스 읽기, 프롬프트 렌더링)은 이 객체의 `async` 메서드이며, 타입이 지정된 결과를 반환합니다.

## 첫 번째 클라이언트 {#your-first-client}

클라이언트에는 통신할 서버가 필요합니다. 이 페이지의 모든 예제는 아래 Bookshop 서버에 연결합니다. `server.py`로 저장하고 HTTP로 실행해 두세요.

```python title="server.py"
--8<-- "docs_src/client/tutorial001.py"
```

```console
uv run mcp run server.py --transport streamable-http
```

그러면 서버가 `http://localhost:8000/mcp`에서 실행됩니다. 클라이언트는 별도의 프로그램입니다. `client.py`로 저장하고 두 번째 터미널에서 `python client.py`를 실행하세요.

```python title="client.py" hl_lines="7-11"
--8<-- "docs_src/client/tutorial001_client.py"
```

* `Client("http://localhost:8000/mcp")`는 **URL**을 받았으므로 방금 시작한 서버에 Streamable HTTP로 연결합니다.
* `async with`가 곧 **생명 주기**입니다. 진입하면 연결과 협상이 이루어지고, 빠져나오면 연결이 끊어집니다. `connect()` / `close()` 쌍은 없으며, 블록이 끝난 뒤에는 `Client`를 재사용할 수 없습니다.
* 블록 안에서는 연결 정보가 이미 일반 프로퍼티로 준비되어 있습니다.

### `Client`에 전달할 수 있는 값 {#what-you-can-pass-to-client}

`Client`는 위치 인자 하나를 받고, 그 타입에 따라 트랜스포트를 결정합니다.

* URL 문자열(`Client("http://localhost:8000/mcp")`): 배포할 때 쓰는 트랜스포트인 Streamable HTTP로 연결합니다. 서버가 토큰을 요구하면 `auth=` 인자를 추가하세요(**[OAuth](oauth.md)** 참고).
* `StdioServerParameters`: 로컬 **서브프로세스**로 실행할 명령이며, 해당 프로세스의 stdin과 stdout으로 통신합니다.
* **트랜스포트**: `async with ... as (read, write)` 형태로 쓸 수 있는 모든 객체입니다. 직접 만든 HTTP 클라이언트를 감싼 `streamable_http_client(url, http_client=...)` 호출이 그 예입니다.
* `MCPServer`(또는 저수준 `Server`) 인스턴스: 서브프로세스나 포트 없이 **프로세스 내부에서** 연결합니다. 테스트용이며, **[테스트](../get-started/testing.md)** 페이지가 이 방식을 바탕으로 합니다.

이 페이지의 나머지 내용은 네 가지 방식 모두에서 동일합니다. 헤더, 서브프로세스, HTTP 타임아웃, `Transport` 프로토콜은 **[클라이언트 트랜스포트](transports.md)** 페이지에서 따로 다룹니다.

### 연결된 클라이언트에 담긴 정보 {#whats-on-a-connected-client}

읽기 전용 프로퍼티 네 개가 블록에 진입하는 순간 채워집니다.

* `client.server_info`: 서버의 신원 정보입니다. 신원 정보를 알리지 않는 2026-07-28 버전 서버라면 `None`입니다(python-sdk 서버는 기본적으로 알립니다). 여기서 `server_info.name`은 `"Bookshop"`이고, `server_info.version`은 서버가 알려 준 값 그대로입니다.
* `client.server_capabilities`: 서버가 할 수 있는 일(`tools`, `resources`, `prompts`, `completions` 등)입니다. 서버에 없는 지원 기능은 `None`입니다. MCP Events의 `events`처럼 `ServerCapabilities`에 해당 필드가 없는 지원 기능은 `client.server_capabilities.model_extra`에 들어 있습니다.
* `client.protocol_version`: 양쪽이 합의한 프로토콜 버전입니다. 여기서는 `"2026-07-28"`입니다.
* `client.instructions`: 서버의 `instructions=` 문자열이며, 설정하지 않았다면 `None`입니다(**[서버 지침](../servers/tools.md#server-instructions)** 참고).

프로토콜 버전은 따로 고른 적이 없습니다. 기본적으로 `Client`는 먼저 서버를 확인해 보고 구버전 서버라면 기존 핸드셰이크로 전환하므로, 클라이언트 하나로 어떤 프로토콜 버전의 서버와도 통신할 수 있습니다. 이 동작을 제어해야 한다면 자세한 내용은 **[프로토콜 버전](../protocol-versions.md)**에서 확인하세요.

!!! tip
    `client.session`은 내부의 `ClientSession`으로, 저수준 기능에 직접 접근하는 수단입니다.
    이 페이지에서 다루는 내용에는 필요하지 않습니다.

## 도구 목록 조회 {#listing-tools}

```python title="client.py" hl_lines="8-13"
--8<-- "docs_src/client/tutorial002.py"
```

`list_tools()`는 `ListToolsResult`를 반환하며, 도구는 `.tools`에 들어 있습니다. 각 항목은 호스트가 모델에 전달하는 완전한 도구 정의입니다. 첫 번째 도구는 다음과 같습니다.

```python
tool.name          # 'search_books'
tool.title         # 'Search the catalog'
tool.description   # 'Search the catalog by title or author.'
```

그리고 `tool.input_schema`는 서버가 함수의 타입 힌트에서 만들어 낸 JSON Schema입니다.

```json
{
  "type": "object",
  "properties": {
    "query": {"type": "string"},
    "limit": {"default": 10, "type": "integer"}
  },
  "required": ["query"]
}
```

이 스키마만 있으면 UI는 인자 입력 폼을 렌더링할 수 있고, 모델은 유효한 인자를 만들 수 있습니다.

두 번째 도구인 `lookup_book`은 `title=` 없이 등록했으므로 `tool.title`이 `None`입니다.

!!! tip
    `title`은 선택 사항이므로, 사람에게 도구를 보여 주는 UI는 `title`이 있으면 그 값을,
    없으면 `name`을 골라야 합니다. `from mcp.shared.metadata_utils import get_display_name`으로 가져오는 함수가 바로 이 일을 하며,
    도구, 리소스, 리소스 템플릿, 프롬프트에 모두 쓸 수 있습니다.

## 도구 호출 {#calling-a-tool}

`call_tool(name, arguments)` 메서드는 도구를 실행하고 `CallToolResult`를 돌려줍니다.

```python title="client.py" hl_lines="9-16"
--8<-- "docs_src/client/tutorial003.py"
```

서버의 `lookup_book`은 Pydantic `Book`을 반환합니다. 클라이언트가 받는 내용은 다음과 같습니다.

```python
result.content             # [TextContent(type='text', text='{"title":"Dune","author":"Frank Herbert","year":1965}')]
result.structured_content  # {'title': 'Dune', 'author': 'Frank Herbert', 'year': 1965}
result.is_error            # False
```

반환값은 하나지만 읽을 항목은 세 가지입니다. 항목마다 읽는 주체가 다릅니다.

### `content`: 모델이 읽는 내용 {#content-what-the-model-reads}

`content`는 **콘텐츠 블록**의 `list`이고, 콘텐츠 블록은 `TextContent`, `ImageContent`, `AudioContent`, `ResourceLink`, `EmbeddedResource`의 유니온입니다. 도구는 종류가 서로 다른 블록을 여러 개 반환할 수 있습니다.

그래서 `main`은 `block.text`에 접근하기 전에 `isinstance(block, TextContent)`로 타입을 좁힙니다. `isinstance` 바깥에는 `.text`가 없다는 점을 눈여겨보세요. `ImageContent`에는 `.text`가 아니라 `.data`가 있어서 타입 검사기가 허용하지 않습니다. 이 유니온은 도구가 보낼 수 있는 내용을 정확하게 나타내므로, 코드에도 이를 정확하게 반영하는 것이 좋습니다.

### `structured_content`: 애플리케이션이 읽는 내용 {#structured_content-what-your-application-reads}

`structured_content`는 도구의 반환값을 JSON으로 나타낸 것으로, 도구가 선언한 `output_schema`와 일치합니다. 문자열을 파싱할 필요도, 추측할 필요도 없습니다.

둘 다 있을 때는 의도적으로 같은 내용을 두 번 담습니다. `content`는 모델용이고 `structured_content`는 코드용입니다. 구조화된 데이터가 어디서 오고 어떻게 제어하는지는 **[구조화된 출력](../servers/structured-output.md)** 페이지에서 다룹니다.

`call_tool`은 `structured_content`를 `output_schema`에 맞춰 검사하고, 일치하지 않으면 `RuntimeError`를 발생시킵니다. 해당 도구를 아직 목록으로 조회하지 않았다면 `tools/list` 요청을 보내 스키마를 가져옵니다.

이 검사와 요청을 건너뛰려면 `Client(url, validate_tool_results=False)`를 사용하세요. 서버의 스키마가 최신이 아니거나 결과를 그대로 전달하기만 할 때 유용합니다.

### `is_error`: 도구의 실패 여부 {#is_error-whether-the-tool-failed}

도구에서 예외가 발생해도 클라이언트에서는 예외가 발생하지 **않습니다**. `is_error=True`인 일반 결과로 돌아옵니다.

!!! check
    `lookup_book`에 `"Solaris"`(카탈로그에 없는 제목)를 요청하면 함수에서
    `ToolError`가 발생합니다. 그래도 호출은 정상적으로 반환됩니다.

    ```python
    result.is_error            # True
    result.content             # [TextContent(type='text', text="Error executing tool lookup_book: No book titled 'Solaris' in the catalog.")]
    result.structured_content  # None
    ```

    `ToolError`의 메시지는 `content`에 담겼으므로 **모델**이 읽고 다시 시도할 수 있습니다. 이는
    의도된 동작입니다. 도구 오류는 비정상 종료가 아니라 대화의 일부입니다. (도구가 다른 예외로
    비정상 종료했다면 `content`에는 `Error executing tool lookup_book`만 담깁니다.)
    `structured_content`를 신뢰하기 전에 항상 `is_error`를 확인하세요.

!!! warning
    `is_error=True`는 직접 작성한 `raise`에만 해당하지 않습니다. 서버에 아예 없는 도구를
    요청해도(`call_tool("does_not_exist", {})`) 예외는 발생하지 않습니다. 같은 형태의 결과가 돌아오며,
    `is_error=True`이고 `content`에는 `Unknown tool: does_not_exist`가 담깁니다. `Client` 메서드는
    서버가 결과 대신 JSON-RPC **오류**로 응답할 때 `MCPError`를 발생시킵니다.
    서버가 어떤 경우에 어느 쪽으로 응답하는지는 **[오류 처리](../servers/handling-errors.md)**에서 다룹니다.

## 리소스 {#resources}

리소스 동작은 짝을 이룹니다. 목록을 조회하는 방법이 두 가지, 읽는 방법이 한 가지입니다.

```python title="client.py" hl_lines="9-18"
--8<-- "docs_src/client/tutorial004.py"
```

* `list_resources()`는 **구체적인** 리소스, 즉 URI가 고정된 리소스를 반환합니다. 여기서는 `['catalog://genres']`입니다.
* `list_resource_templates()`는 **매개변수가 있는** 리소스를 반환합니다. 여기서는 `['catalog://genres/{genre}']`입니다. 템플릿은 값을 채우기 전에는 읽을 수 없기 때문에 목록이 둘로 나뉩니다.
* `read_resource(uri)`는 일반 `str` URI를 받으며 양쪽 모두에 쓸 수 있습니다. `"catalog://genres/poetry"`를 전달하면 서버가 일치하는 템플릿을 찾습니다.

`read_resource`는 `TextResourceContents` 또는 `BlobResourceContents`의 리스트인 `contents`를 반환합니다. 다루는 방법은 도구 콘텐츠와 같습니다. `isinstance`로 타입을 좁힌 다음 `.text`(또는 `.blob`)를 읽으세요.

클라이언트는 리소스가 바뀔 때 알림을 받을 수도 있습니다. 2025-11-25 이하 버전의 연결에서는 `subscribe_resource(uri)` / `unsubscribe_resource(uri)`가 그 역할을 합니다. `MCPServer`는 이 메서드 쌍을 구현하지 않으므로, 두 동작이 더 이상 존재하지 않는 2026-07-28 버전으로 통신할 때 이 요청을 보내면 `-32601`, *Method not found* 응답이 돌아옵니다. 2026-07-28 버전에서는 `subscriptions/listen` 스트림이 이를 대신하며, 이 스트림은 `MCPServer`가 **실제로** 처리합니다(이 버전에서는 `server_capabilities.resources.subscribe`가 `True`입니다). `client.listen(...)`으로 스트림을 받는 방법은 이 섹션의 **[구독](subscriptions.md)** 페이지에서 다룹니다.

## 프롬프트 {#prompts}

```python title="client.py" hl_lines="8-13"
--8<-- "docs_src/client/tutorial005.py"
```

`list_prompts()`는 서버가 어떤 프롬프트를 제공하고 각 프롬프트에 무엇이 필요한지 알려 줍니다.

```python
prompt.name        # 'recommend'
prompt.title       # 'Recommend a book'
prompt.arguments   # [PromptArgument(name='genre', required=True)]
```

`get_prompt(name, arguments)`는 프롬프트를 렌더링합니다. 인자 딕셔너리는 `str -> str` 형태로, 프롬프트 인자는 항상 문자열입니다. 결과는 `PromptMessage`의 리스트인 `messages`이며, 각 메시지에는 `role`과 `content` 블록이 있습니다.

```python
message.role     # 'user'
message.content  # TextContent(type='text', text='Recommend one poetry book from the catalog and say why.')
```

호스트는 이 메시지를 그대로 모델에 전달합니다. 이것이 기능의 전부입니다.

## 자동 완성 {#completions}

자동 완성 핸들러가 있는 서버는 사용자가 입력하는 동안 프롬프트와 리소스 템플릿의 인자를 자동 완성할 수 있습니다.

```python title="client.py" hl_lines="9-13"
--8<-- "docs_src/client/tutorial006.py"
```

* `ref`는 **어느** 프롬프트나 템플릿을 채우고 있는지 나타내며, `PromptReference` 또는 `ResourceTemplateReference`입니다.
* `argument`는 `{"name": ..., "value": ...}` 형태로, 대상 인자와 사용자가 지금까지 입력한 내용을 담습니다.

결과는 `result.completion.values`에 들어 있습니다. `"p"`를 입력하면 서버가 `['poetry']`를 돌려줍니다. 서버 쪽 구현과, 핸들러가 이미 채워진 **다른** 인자를 활용해 제안 범위를 좁히는 방법은 **[자동 완성](../servers/completions.md)** 페이지에서 다룹니다.

## 페이지네이션 {#pagination}

모든 `list_*` 메서드는 `cursor=` 키워드를 받고, 모든 결과에는 `next_cursor`가 들어 있습니다. `next_cursor`가 `None`이면 전부 받은 것입니다.

```python title="client.py" hl_lines="7-15"
--8<-- "docs_src/client/tutorial007.py"
```

`list_all_tools`는 어떤 서버를 상대로도 올바르게 동작합니다. `MCPServer`는 모든 항목을 한 페이지로 반환하므로 `next_cursor`는 `None`이고 루프는 한 번만 실행됩니다. 그래서 대부분의 코드에서는 이 루프를 작성하지 않습니다. 실제로 페이지를 나누는 서버와 커서가 따르는 규칙은 **[페이지네이션](../advanced/pagination.md)**에서 다룹니다.

## 타임아웃 {#timeouts}

기본적으로 호출에는 **시간 제한이 없습니다**. 도구가 멈추면 `call_tool`은 계속 기다립니다.

시간 제한은 `read_timeout_seconds`로 설정하세요.

```python title="client.py" hl_lines="8 10 15"
--8<-- "docs_src/client/tutorial008.py"
```

* `Client`에 지정하면 각 요청이 응답을 기다리는 시간이 됩니다. 여기서는 `30`초입니다.
* `call_tool`에 지정하면 해당 호출에 한해 그 제한을 대체합니다. 검색에는 `120`초가 적용됩니다.
* 시간이 다 되면 호출에서 `Request 'tools/call' timed out` 같은 메시지와 함께 `RequestTimeoutError`가 발생합니다. 클라이언트는 계속 사용할 수 있습니다.

진행 상황 알림은 타임아웃을 초기화하지 않으므로, 호출 전체가 끝날 수 있을 만큼 넉넉하게 설정하세요.

타임아웃이 발생하면 클라이언트는 요청도 취소합니다. 그래도 도구는 끝까지 실행될 수 있으므로, 무언가를 변경하는 도구를 재시도할 때는 주의하세요. 서버에서 일어나는 일은 **[취소](../handlers/cancellation.md)**에서 설명합니다.

!!! info
    HTTP 클라이언트에는 자체 읽기 타임아웃이 있으며, URL을 전달한 경우 300초입니다. 이 타임아웃은
    keep-alive를 포함해 서버가 데이터를 보낼 때마다 초기화됩니다. 서버가 그보다 오래 아무것도 보내지 않을 수 있다면
    **[직접 만든 `httpx2.AsyncClient`](transports.md#bring-your-own-httpx2asyncclient)**의 `timeout=` 값도 늘리세요.

## 타임아웃, 연결, 세션 오류 {#timeout-connection-and-session-errors}

`RequestTimeoutError`는 요청에 무슨 일이 생겼는지 알려 주는 세 가지 예외 중 하나이며, 세 예외 모두 `mcp`에서 임포트합니다.

* `RequestTimeoutError`: `read_timeout_seconds`로 지정한 시간이 지났습니다. 클라이언트는 계속 사용할 수 있습니다.
* `ConnectionClosedError`: 응답이 도착하기 전에 stdio 서버가 종료되었거나 열려 있던 SSE 스트림이 끝났습니다. 다른 [네트워크 오류](#network-errors)에서도 이 예외를 받도록 설정할 수 있습니다.
* `SessionNotFoundError`: 서버에 해당 세션이 더 이상 없습니다(세션은 2025-11-25 이하 버전의 HTTP 연결에만 있습니다). 보통 서버가 재시작되었거나 세션이 만료되었기 때문입니다. `async with` 블록을 빠져나와 새 `Client`로 연결하세요.

셋 모두 `MCPError`의 서브클래스이므로 이 세 예외를 먼저 잡으세요.

`error.code`가 아니라 예외의 **클래스**를 확인하세요. 서버가 자체 오류에 같은 코드를 쓸 수 있으며, 그런 오류는 일반 `MCPError`로 전달됩니다.

!!! warning
    응답을 받지 못했더라도 도구는 실행되었을 수 있습니다. 반복해도 안전한 호출만 재시도하세요.

### 네트워크 오류 {#network-errors}

Streamable HTTP에서는 서버가 이미 응답 스트리밍을 시작한 경우가 아니라면, 연결이 끊기거나 거부될 때 **클라이언트 전체**가 닫힙니다. `httpx2` 자체의 오류가 `ExceptionGroup`에 담겨 `async with` 블록 밖으로 전파되므로, 블록 바깥에서 `except* httpx2.TransportError`로 잡으세요.

네트워크 오류가 났을 때 영향을 받은 호출만 실패하게 하려면 `keep_open_on_network_error=True`를 전달하세요.

```python title="client.py" hl_lines="10 15"
--8<-- "docs_src/client/tutorial009.py"
```

* 호출에서 `ConnectionClosedError`가 발생하며, `httpx2` 오류는 이 예외의 `__cause__`에 담깁니다.
* 클라이언트는 열린 상태로 유지됩니다. 다른 호출은 계속 진행되고 새 호출도 할 수 있습니다.
* 재시도는 전혀 하지 않습니다. 클라이언트가 [콜백](callbacks.md) 결과를 보내지 못하면 서버는 그 결과를 계속 기다리므로 [타임아웃](#timeouts)도 함께 설정하세요.
* 연결을 맺는 데 실패하면 여전히 `async with`에서 예외가 발생합니다. 이 예외는 `except* ConnectionClosedError`로 잡으세요.

[트랜스포트를 직접 만든다면](transports.md#bring-your-own-httpx2asyncclient) 이 키워드를 `streamable_http_client`에 대신 전달하세요.

## 테스트에서 사용하는 방법 {#in-tests}

이 페이지의 모든 `client.py`는 HTTP로 `server.py`에 연결했습니다. 테스트에서는 네트워크를 거치지 않고 `Client`에 서버 객체 자체를 전달합니다. `from server import mcp`로 가져온 다음 `Client(mcp)`를 쓰면 됩니다. 프로세스도 포트도 필요 없으며, 위의 모든 메서드가 똑같이 동작합니다.

이 용도로 만든 생성자 플래그가 하나 있으며, `Client(mcp, raise_exceptions=True)`처럼 사용합니다. 이 플래그는 프로세스 내부 연결에서만 효과가 있습니다. **[테스트](../get-started/testing.md)** 페이지에서 이 플래그를 설명하고 이를 중심으로 전체 패턴을 구성합니다.

## 요약 {#recap}

* `Client(x)`는 URL 문자열을 받으면 Streamable HTTP로 연결하고, `StdioServerParameters`를 받으면 서브프로세스를 실행하고, 트랜스포트를 받으면 바로 진입하며, 테스트에서는 서버 객체 자체를 받습니다.
* `async with`가 생명 주기의 전부입니다. 블록 안에서는 `server_capabilities`와 `protocol_version`이 이미 채워져 있고, 서버가 제공한다면 `server_info`와 `instructions`도 채워져 있습니다.
* `list_tools()`는 각 도구의 `name`, `title`, `description`, `input_schema`를 돌려줍니다.
* `call_tool()`은 모델용 `content`, 코드용 `structured_content`, 그리고 `is_error`를 반환합니다. 도구에서 예외가 발생하면 예외가 아니라 결과로 돌아옵니다.
* `content`는 블록 타입의 유니온입니다. 읽기 전에 `isinstance`로 타입을 좁히세요.
* 나머지 동작으로는 `list_resources` / `list_resource_templates` / `read_resource`, `list_prompts` / `get_prompt`, `complete`가 있습니다.
* 모든 `list_*` 메서드는 `cursor=` 키워드를 받습니다. `next_cursor`가 `None`이 될 때까지 반복하세요.
* `Client`나 개별 `call_tool`에 `read_timeout_seconds`를 설정하기 전까지는 호출에 시간 제한이 없습니다.
* `RequestTimeoutError`, `ConnectionClosedError`, `SessionNotFoundError`는 `MCPError`의 서브클래스이므로 `MCPError`보다 먼저 잡으세요.
* `keep_open_on_network_error=True`를 지정하면 네트워크 오류가 나도 클라이언트가 닫히지 않고 호출 하나만 실패합니다.

서버가 **클라이언트**에 무엇을 요청할 수 있고 그 요청에 어떻게 응답하는지는 **[클라이언트 콜백](callbacks.md)**에서 다룹니다.
