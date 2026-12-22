---
translation:
  sections: [e4cc390d56573409, 3fb34eb6fbce3498, 5f8d88741a00eb87, 242375a4fc78c87c, 3076b1e16ad95950, c1115cd005b81e8f, 3d8ef8da89fa87c1, 188ad90c428ffdbf, 0207f9fc58feb7e3]
  tool: 1
---
# 도구 {#tools}

**도구**는 모델이 호출할 수 있는 함수입니다.

평범한 Python 함수에 `@mcp.tool()` 데코레이터를 붙여 선언합니다. 이것이 API의 전부입니다.

## 첫 번째 도구 {#your-first-tool}

```python title="server.py" hl_lines="6-8"
--8<-- "docs_src/tools/tutorial001.py"
```

작성한 코드를 살펴보세요. 스키마도, JSON도, 프로토콜도 없이 함수 하나뿐입니다. SDK는 이 함수에서 세 가지를 읽어 냅니다.

* 도구의 **이름**은 함수 이름인 `search_books`입니다.
* 모델이 보는 **설명**은 독스트링인 `Search the catalog by title or author.`입니다.
* 모델이 전달할 수 있는 **인자**는 타입 힌트인 `query: str`, `limit: int`에서 가져옵니다.

### 입력 스키마 {#the-input-schema}

SDK는 이 타입 힌트로 JSON Schema를 생성하고, `tools/list`를 처리할 때 클라이언트에 보냅니다.

```json
{
  "type": "object",
  "properties": {
    "query": {"type": "string"},
    "limit": {"type": "integer"}
  },
  "required": ["query", "limit"]
}
```

두 인자 모두 기본값이 없으므로 `required`에 들어 있습니다. 이 부분은 잠시 후에 고쳐 보겠습니다. `title` 키는 없습니다. Pydantic이 생성하는 제목은 클래스와 필드 이름을 되풀이할 뿐이어서 SDK가 제거하기 때문입니다. `Field(title=...)` 형태로 직접 설정한 제목은 유지됩니다.

`$schema` 키도 없습니다. MCP는 이 키가 없는 스키마를 **JSON Schema 2020-12**로 간주하고, Pydantic이 생성하는 스키마도 바로 이 버전입니다. 따라서 **[저수준 Server](../advanced/low-level-server.md#the-dialect-is-json-schema-2020-12)**에서 스키마를 직접 작성하기 전까지는 따로 선택할 것이 없습니다.

!!! tip
    여기서 타입 힌트는 문서가 아니라 **계약**입니다. 클라이언트가 `"limit": "ten"` 값을 보내면
    함수가 실행되기도 전에 SDK가 거부합니다.

### 모델이 돌려받는 결과 {#what-the-model-gets-back}

`{"query": "dune", "limit": 5}` 인자로 도구를 호출하면 두 부분으로 이루어진 결과가 돌아옵니다.

```python
result.content             # [TextContent(text="Found 3 books matching 'dune' (showing up to 5).")]
result.structured_content  # {'result': "Found 3 books matching 'dune' (showing up to 5)."}
```

`content`는 **모델**이 읽는 텍스트입니다. `structured_content`는 **클라이언트 애플리케이션**이 사용하는, 타입이 지정된 데이터입니다. 반환 타입을 `-> str` 형태로 선언했기 때문에 결과에 포함됩니다.

`structured_content`는 아직 신경 쓰지 않아도 됩니다. 도구에서 실제 Python 객체를 반환하면 알아서 올바르게 처리됩니다. 자세한 내용은 **[구조화된 출력](structured-output.md)** 페이지에서 확인하세요.

### 직접 해 보기 {#try-it}

MCP Inspector로 서버를 실행하세요.

```console
uv run mcp dev server.py
```

출력된 URL을 열고 **Tools** 탭으로 이동해 `search_books`를 호출하세요.

Inspector는 필수 `query` 텍스트 필드와 필수 `limit` 숫자 필드가 있는 폼을 표시합니다. 타입 힌트를 바탕으로 만든 폼입니다. 다른 모든 MCP 클라이언트도 마찬가지입니다.

## 선택적 인자 {#optional-arguments}

매개변수에 기본값을 지정하면 더 이상 필수가 아닙니다. 이게 전부입니다. 평범한 Python일 뿐입니다.

```python title="server.py" hl_lines="7"
--8<-- "docs_src/tools/tutorial002.py"
```

스키마도 따라서 바뀝니다.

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

`limit` 인자가 `required`에서 빠지고 `"default": 10` 항목이 생겼습니다. 클라이언트가 이 인자를 생략하면 Python에서와 똑같이 `10`이 적용됩니다.

## `Field`로 더 풍부한 스키마 만들기 {#richer-schemas-with-field}

타입 힌트만으로도 많은 일을 할 수 있지만, 인자에 **설명**을 붙이거나 제약을 두고 싶을 때도 있습니다.

타입을 `Annotated`로 감싸고 Pydantic `Field`를 추가하세요.

```python title="server.py" hl_lines="12-14"
--8<-- "docs_src/tools/tutorial003.py"
```

새로 등장한 것은 세 가지이며, 모두 매개변수에 붙어 있습니다.

* `Field(description=...)`: 모델이 독스트링과 함께 읽는 인자별 설명입니다.
* `Field(ge=1, le=50)`: 숫자 범위입니다. 스키마에는 `"minimum": 1, "maximum": 50` 형태로 들어갑니다.
* `Literal["fiction", "non-fiction", "poetry"]`: 열거형입니다. 모델은 이 중 하나만 고를 수 있습니다.

!!! check
    제약 조건은 장식이 아닙니다. `limit=999` 인자로 도구를 호출하면 SDK는
    **함수가 실행되기 전에** 도구 오류로 응답합니다.

    ```text
    Input should be less than or equal to 50
    ```

    이 오류는 도구 결과로 모델에 전달되고, 모델은 오류를 읽은 뒤 유효한 값으로
    다시 시도합니다. `le=50` 하나만 적었을 뿐인데 스스로 실수를 바로잡는 에이전트를 덤으로 얻은 셈입니다.

!!! info
    FastAPI나 Pydantic을 써 봤다면 모두 이미 아는 내용입니다. `Field`도,
    `Annotated`도, 검증 방식도 똑같습니다. 여기서 MCP 때문에 따로 배워야 할 것은 없습니다.

### 인자 이름 바꾸기 {#renaming-an-argument}

인자에 붙이고 싶은 이름이 `from`처럼 Python에서 허용되지 않을 때도 있습니다. 이럴 때는 매개변수에 `alias`를 지정하세요.

```python title="server.py" hl_lines="11"
--8<-- "docs_src/tools/tutorial007.py"
```

스키마에는 `from`으로 표시되고, 모델도 `from`을 보내며, 함수는 그 값을 `from_` 매개변수로 받습니다.

`**kwargs`를 그대로 넘기는 데코레이터로 함수를 감싼다면 대신 `Field(validation_alias="from")` 형태로 작성하세요. `alias`를 쓰면 데코레이터에 `from`이 전달되는데, 함수는 이 이름의 인자를 받을 수 없습니다.

## 매개변수로 쓰는 모델 {#a-model-as-a-parameter}

도구가 받는 인자가 두어 개를 넘으면 Pydantic 모델로 묶으세요.

```python title="server.py" hl_lines="8-11 15"
--8<-- "docs_src/tools/tutorial004.py"
```

`Book` 스키마는 도구의 입력 스키마 안에 `$defs` 참조로 중첩되고, 모델은 이를 JSON 객체로 채웁니다. 함수는 이미 검증을 마친 **실제 `Book` 인스턴스**를 받으며, 이 인스턴스에는 `.title`, `.author`, `.year` 속성이 있습니다.

자유롭게 조합할 수도 있습니다. 일반 매개변수와 모델 매개변수를 함께 쓰거나, 모델을 중첩하거나, 모델 리스트를 써도 됩니다. 어떻게 조합하든 모두 Pydantic으로 동작합니다.

## `async def` {#async-def}

도구가 I/O(API 호출, 파일 읽기, 데이터베이스 쿼리)를 수행한다면 `async def`로 선언하고 그 안에서 `await`를 사용하세요. SDK가 이 함수를 await합니다.

일반 `def` 도구도 동작합니다. SDK가 스레드에서 실행하므로 서버를 블로킹하는 일이 없습니다. 오래 걸리는 도구는 클라이언트가 아직 기다리고 있는지 확인할 수 있습니다. **[취소](../handlers/cancellation.md)**를 참고하세요.

그 밖에 설정할 것은 없습니다.

## 이름, 제목, 어노테이션 {#names-titles-and-annotations}

SDK가 추론하는 것은 모두 데코레이터에서 재정의할 수 있습니다.

```python title="server.py" hl_lines="7-10"
--8<-- "docs_src/tools/tutorial005.py"
```

* `title`은 사람이 읽기 쉬운 UI용 이름입니다. 클라이언트는 `search_books` 대신 *"Search the catalog"*를 표시합니다.
* `annotations`는 클라이언트에 도구의 동작을 알려 주는 **힌트**입니다.
  * `read_only_hint=True`: 이 도구는 아무것도 변경하지 않습니다.
  * `open_world_hint=False`: 열린 웹이 아니라 한정된 대상(이 카탈로그)만 다룹니다.
  * 나머지 두 가지인 `destructive_hint`와 `idempotent_hint`는 **쓰기** 작업을 하는 도구를 설명합니다. 각각
    무언가를 삭제할 수 있는지, 두 번 호출해도 한 번 호출한 것과 같은지를 나타냅니다. 사양은 두 힌트를
    읽기 전용이 아닌 도구에 한해 정의하므로 `search_books`에서는 아무 의미가 없습니다.

올바르게 동작하는 클라이언트는 이 힌트를 보고 "실행하기 전에 사용자에게 물어봐야 하는지" 등을 판단합니다. 어디까지나 힌트일 뿐 보안 장치가 아닙니다. 클라이언트가 힌트를 따를 것이라고 절대 가정하지 마세요.

!!! tip
    이름과 설명을 함수 이름과 독스트링에서 가져오고 싶지 않다면 `@mcp.tool()`에 `name=` 및 `description=` 인자를
    전달할 수도 있습니다. 대부분은 그대로 가져오면 됩니다.

## 서버 지침 {#server-instructions}

독스트링은 도구 하나를 설명합니다. 여러 도구가 **함께** 동작하는 방식을 모델에 알려 주려면 서버에 `instructions`를 지정하세요.

```python title="server.py" hl_lines="5"
--8<-- "docs_src/tools/tutorial006.py"
```

클라이언트는 연결할 때 이 문자열을 `client.instructions`로 받습니다. 그러면 **호스트**(사용자가 대화하는 애플리케이션)가 이 문자열을 모델에 전달할 수 있으며, 보통 시스템 프롬프트에 넣습니다.

`instructions`는 여러 도구에 걸친 안내에 사용하세요. 어떤 도구를 먼저 호출할지, 어떤 상황에 어느 도구를 고를지, 모든 도구에 공통으로 적용되는 제한이 무엇인지가 여기에 해당합니다. 짧게 작성하고, 독스트링의 내용을 반복하지 마세요.

!!! warning
    지침은 조언일 뿐입니다. 호스트는 지침을 뺄 수 있고, 모델은 무시할 수 있으며, 클라이언트가
    `reserve_book`을 먼저 호출하는 것을 막는 장치도 없습니다. 규칙을 강제하려면 도구 안에서 검사하세요.

## 요약 {#recap}

* 함수에 `@mcp.tool()` 데코레이터를 붙이면 도구가 됩니다. 이름은 함수에서, 설명은 독스트링에서 가져옵니다.
* 타입 힌트가 **곧** 입력 스키마입니다. 기본값을 지정하면 선택적 인자가 됩니다.
* `Annotated[..., Field(...)]` 구문은 설명과 제약 조건을, `Literal`은 열거형을 추가합니다.
* 구조화된 "본문"은 Pydantic 모델 매개변수로 받습니다.
* 잘못된 인자는 자동으로 거부되며, 모델이 읽고 바로잡을 수 있는 오류가 반환됩니다.
* I/O에는 `async def`를, 그 밖에는 일반 `def`를 사용합니다.
* 서버의 `instructions=` 인자는 여러 도구가 함께 동작하는 방식을 모델에 알려 줍니다.

`return`으로 반환한 값이 어떻게 처리되는지는 **[구조화된 출력](structured-output.md)**에서 확인하세요.
