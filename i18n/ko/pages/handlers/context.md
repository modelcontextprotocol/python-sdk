---
translation:
  sections: [b50152f05c81e786, e84df0575231038e, 85682a1bf561243a, 53fc48838eb6837a, b24190e0842786ec, 85f93e150fc9b240]
  tool: 1
---
# Context {#the-context}

도구의 인자는 모델이 전달합니다. 그 밖의 모든 것(처리 중인 요청, 도구가 속한 서버, 클라이언트에 메시지를 보내는 수단)은 **`Context`** 객체 하나에서 얻습니다.

직접 생성하거나 설정하지 않습니다. 요청하기만 하면 됩니다.

## 요청하기 {#ask-for-it}

어떤 도구에든 `Context` 어노테이션을 붙인 매개변수를 추가하세요.

```python title="server.py" hl_lines="2 8"
--8<-- "docs_src/context/tutorial001.py"
```

* SDK가 요청마다 새 `Context`를 만들어 전달합니다.
* 매개변수 **이름은 상관없습니다**. `ctx`, `context`, `c` 중 무엇을 쓰든 SDK가 어노테이션을 보고 찾아냅니다.
* 리소스와 프롬프트에서도 같은 방식으로 선언할 수 있습니다.
* `ctx.request_id`는 함수가 지금 처리 중인 요청의 ID입니다.

!!! info
    FastAPI를 사용해 봤다면 익숙한 방식입니다. 프레임워크 고유의 타입(FastAPI에서는 `Request`,
    여기서는 `Context`)으로 매개변수를 선언하면 프레임워크가 값을 넣어 줍니다. 등록할 것도,
    설정할 것도 없습니다. 타입 어노테이션이 전부입니다.

### 모델에 보이지 않는 매개변수 {#invisible-to-the-model}

꼭 기억해 둘 부분입니다. 다음은 `tools/list`가 알려 주는 `search_books`의 입력 스키마입니다.

```json
{
  "type": "object",
  "properties": {
    "query": {"type": "string"}
  },
  "required": ["query"]
}
```

속성은 하나뿐입니다. `ctx`는 인자가 아닙니다. 스키마에 나타나지 않고, 모델에 알려지지도 않으며, 어떤 클라이언트도 값을 채울 수 없습니다. 개발자와 SDK 사이의 약속이며, 실제로 주고받는 메시지에서는 보이지 않습니다.

### 직접 해 보기 {#try-it}

MCP Inspector로 서버를 실행하세요.

```console
uv run mcp dev server.py
```

`search_books` 폼에는 `query` 필드 하나만 있습니다. `dune`을 입력해 호출하세요.

```text
[request 3] Found 3 books matching 'dune'.
```

숫자는 이 호출이 몇 번째 요청이었는지에 따라 정해집니다. 도구를 다시 호출하면 숫자가 바뀝니다. 요청마다 별도의 `Context`를 받기 때문입니다.

## 제공하는 기능 {#what-it-gives-you}

주입되는 객체는 단출합니다. `request_id` 외에 다음을 제공합니다.

* `await ctx.read_resource(uri)`: 도구 안에서 서버 **자체** 리소스를 읽습니다. 다음 섹션에서 다룹니다.
* `await ctx.report_progress(progress, total, message)`: 오래 걸리는 호출 도중에 진행 상황을 호출자에게 스트리밍합니다. 자세한 내용은 **[진행 상황](progress.md)**에서 확인하세요.
* `await ctx.elicit(message, schema)` 및 `await ctx.elicit_url(...)`: 도구를 잠시 멈추고 사용자에게 질문합니다. 이 기능이 **[사용자 입력 요청(elicitation)](elicitation.md)**입니다.
* `ctx.session`: 이 클라이언트와 나누는 대화에서 서버 쪽을 담당합니다. 클라이언트로 가는 알림은 여기서 보내며, 마지막 섹션에서 사용합니다.
* `ctx.headers`: 트랜스포트가 전달한 요청 헤더이며, stdio에서는 `None`입니다. 사용자 정의 헤더는 `(ctx.headers or {}).get("x-...")` 형태로 읽으세요. 헤더는 클라이언트가 제공하는 입력입니다. 로캘이나 기능 플래그에는 써도 괜찮지만, 신원 확인에는 절대 사용해서는 안 됩니다.
* `ctx.request_context`: 가공되지 않은 요청별 레코드입니다. 주로 쓰게 될 필드는 `lifespan_context`로, 시작 코드가 yield한 객체입니다(**[Lifespan](lifespan.md)** 참고).

로깅은 일부러 이 목록에서 뺐습니다. 서버는 여느 Python 프로그램처럼 Python의 `logging` 모듈로 로그를 남깁니다. 그 이유는 **[로깅](logging.md)** 페이지에서 짧게 설명합니다.

!!! tip
    주입은 등록한 함수에만 이루어집니다. 도구가 호출하는 헬퍼 함수는 별도의 `Context`를
    받지 않으므로 `ctx`를 일반 인자로 넘겨주세요. 다른 곳에서 가져올 수 있는 암묵적인
    "현재 컨텍스트"는 없습니다.

## 서버 자체 리소스 읽기 {#read-your-own-resources}

서버의 리소스는 클라이언트 전용이 아닙니다. 도구에서도 읽을 수 있습니다.

```python title="server.py" hl_lines="16"
--8<-- "docs_src/context/tutorial002.py"
```

`ctx.read_resource`는 `resources/read`를 처리하는 바로 그 레지스트리에서 URI를 찾으므로, 도구도 클라이언트와 같은 결과를 받습니다. 결과는 콘텐츠 블록마다 `ReadResourceContents`가 하나씩 담긴 이터러블입니다. 이 URI에는 하나가 있습니다.

```python
contents.content    # 'fiction, non-fiction, poetry'
contents.mime_type  # 'text/plain'
```

* `content`는 `genres()`가 반환한 값 그대로입니다. 원본은 하나뿐입니다. 클라이언트는 리소스를 조회하고 도구는 같은 리소스를 사용하므로, 어디에서도 문자열을 복사하지 않습니다.
* `describe_catalog`의 매개변수는 `Context`뿐이므로 입력 스키마에 **속성이 전혀 없습니다**. 모델은 `{}` 값으로 이 도구를 호출합니다.

## 클라이언트에 목록 변경 알리기 {#tell-the-client-the-list-changed}

서버가 제공하는 항목은 임포트 시점에 고정되지 않습니다. 런타임에 도구를 등록한 다음 클라이언트에 알리세요.

```python title="server.py" hl_lines="15-16"
--8<-- "docs_src/context/tutorial003.py"
```

* `mcp.add_tool(recommend_book)`은 일반 함수를 도구로 등록합니다. 이름, 설명, 스키마는 `@mcp.tool()`을 쓸 때와 똑같이 만들어집니다.
* `await ctx.session.send_tool_list_changed()`는 `notifications/tools/list_changed`를 보냅니다. 이 알림을 받은 클라이언트는 `tools/list`를 다시 호출해 `recommend_book`을 확인합니다.

같은 계열의 메서드로는 `send_resource_list_changed()`, `send_prompt_list_changed()`, 그리고 특정 리소스 하나의 변경을 알리는 `send_resource_updated(uri)`가 있습니다.

2026-07-28 연결에서는 클라이언트가 직접 연 `subscriptions/listen` 스트림으로만 변경 알림을 받으므로, 위의 `send_*` 메서드로 보낸 알림은 이 스트림에 도달하지 않습니다. `Context`의 발행 메서드는 구독 중인 모든 스트림에 한 번에 알림을 전달합니다. `await ctx.notify_tools_changed()`, `await ctx.notify_prompts_changed()`, `await ctx.notify_resources_changed()`, `await ctx.notify_resource_updated(uri)`가 여기에 해당합니다. 여러 레플리카로 확장하는 방법을 포함한 자세한 내용은 **[구독](subscriptions.md)**에서 확인하세요.

!!! check
    누군가 `enable_recommendations`를 실행하기 전에는 제공하기로 한 도구가 존재하지 않습니다.
    그래도 호출하면 모델이 읽을 수 있는 오류가 결과로 돌아옵니다.

    ```text
    Unknown tool: recommend_book
    ```

    `enable_recommendations`를 실행하고 나면 똑같은 호출이 성공합니다. 도구 목록은 실제로
    동적입니다. `tools/list`는 **바로 지금** 등록된 도구를 그대로 반영합니다.

## 요약 {#recap}

* 도구, 리소스, 프롬프트의 매개변수에 `Context` 어노테이션을 붙이면 SDK가 주입합니다. 이름은 자유롭게 정할 수 있습니다.
* 모델에는 보이지 않습니다. 입력 스키마에는 언제나 실제 인자만 들어갑니다.
* `ctx.request_id`는 요청을 식별하고, `ctx.request_context.lifespan_context`는 시작 코드가 yield한 객체입니다.
* `await ctx.read_resource(uri)`를 사용하면 도구에서 서버 자체 리소스를 읽을 수 있습니다.
* `ctx.session`은 클라이언트로 메시지를 보내는 채널입니다. `send_tool_list_changed()` 및 같은 계열의 메서드는 변경된 목록을 다시 가져오라고 클라이언트에 알립니다.
* 진행 상황 보고와 사용자 입력 요청도 `Context`에서 시작합니다. 각각 별도의 페이지가 있습니다.

모델에는 보이지 않고 직접 작성한 함수가 값을 채우는 매개변수는 **[의존성](dependencies.md)**에서 다룹니다.
