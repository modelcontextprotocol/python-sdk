---
translation:
  sections: [7be05607887e6853, e7375894888d9750, c36f73fc7e3af13b, 2fec2d7e129e62fe, 809b0e0a7c27295a, b4395a04d2a5d906, 98f0434d0b39cef8, c6b2078ed1e63ba5]
  tool: 1
---
# 오류 처리 {#handling-errors}

도구가 실패하는 방식은 세 가지이며, SDK는 각각을 다르게 처리합니다.

`ToolError`를 발생시키면 메시지가 **모델**에 전달됩니다. `MCPError`를 발생시키면 **프로토콜**에 전달됩니다. 그 밖의 예외를 발생시키면 크래시입니다. 이때 모델은 호출이 실패했다는 사실만 알게 되고, 트레이스백은 로그에 남습니다.

이 페이지에서는 이 중 무엇을 고를지 다룹니다.

## 모델이 고칠 수 있는 오류 {#an-error-the-model-can-fix}

무언가를 조회하는 도구에서 조회가 실패하는 경우를 살펴보세요.

```python title="server.py" hl_lines="2 12-13"
--8<-- "docs_src/handling_errors/tutorial001.py"
```

도구는 `mcp.server.mcpserver.exceptions`의 `ToolError`로 문제가 생겼음을 모델에 알립니다.

카탈로그에 없는 제목으로 호출하고 결과를 확인해 보세요.

```python
result.is_error            # True
result.content             # [TextContent(text="Error executing tool get_author: No book titled 'Nothing' in the catalog.")]
result.structured_content  # None
```

* 요청은 **성공했습니다**. 결과가 있고, 호출한 쪽에서는 아무 예외도 발생하지 않았습니다.
* `is_error`는 `True`이고, 작성한 메시지는(앞에 도구 이름이 붙은 채로) 모델이 읽는 바로 그 위치인 `content`에 담깁니다.
* `structured_content`는 `None`입니다. 실패한 호출에는 구조화할 반환값이 없습니다.

이것이 **도구 오류**이며, 거의 언제나 이 방식이 알맞습니다.

도구를 호출하는 주체는 모델입니다. 인자도 모델이 골랐습니다. 따라서 도구 오류는 대화의 한 턴입니다. 모델은 *"No book titled 'Nothing' in the catalog."* 메시지를 읽고 제목을 잘못 추측했음을 깨달은 뒤, 더 나은 제목으로 다시 호출합니다. `raise` 하나만 작성했는데 스스로 오류를 바로잡는 에이전트가 생긴 셈입니다.

서버에서 `ToolError`는 트레이스백 없이 `INFO` 로그 한 줄로 남습니다. 예상한 오류이므로 조사할 것이 없습니다.

!!! tip
    도구에서 오류 메시지를 절대 `return`하지 마세요. 반환된 문자열은 `is_error=False`이므로,
    모델과 모든 클라이언트 UI에는 도구가 정상 동작했고 그 문자열이 답인 것처럼 보입니다.
    `raise`를 사용하세요. 이 플래그가 곧 신호입니다.

## 모델이 고칠 수 없는 오류 {#an-error-the-model-cannot-fix}

이제 `ToolError`를 `MCPError`로 바꿔 보세요.

```python title="server.py" hl_lines="1 3 14"
--8<-- "docs_src/handling_errors/tutorial002.py"
```

`MCPError`는 SDK의 **프로토콜 오류**입니다. 도구 래퍼가 잡지 **않는** 유일한 예외입니다. 이 예외는 그대로 전파되며, `tools/call` 요청 전체가 결과를 내는 대신 JSON-RPC 오류로 실패합니다.

```json
{
  "code": -32602,
  "message": "No book titled 'Nothing' in the catalog."
}
```

* **결과가 없습니다**. `content`도 `is_error`도 없으므로 모델이 읽을 내용이 없습니다.
* 대신 **호스트** 애플리케이션이 오류를 받습니다. 도구가 아예 존재하지 않을 때와 같은 방식입니다.
* `code`, `message`, `data`는 그대로 전달됩니다. `INVALID_PARAMS`는 `-32602`입니다. `mcp.types`가 이 코드와 다른 JSON-RPC 오류 코드(`INVALID_REQUEST`, `INTERNAL_ERROR` 등)를 상수로 내보내므로 매직 넘버를 직접 입력할 일이 없습니다.

!!! check
    같은 조회가 똑같이 실패하지만, 이번에는 호출이 결과를 반환하는 대신 클라이언트 쪽에서 **예외를 발생시킵니다**.

    ```text
    mcp.shared.exceptions.MCPError: No book titled 'Nothing' in the catalog.
    ```

    첫 번째 버전은 모델이 읽고 대응할 수 있는 문장을 전달했습니다. 이번 버전은 아무것도 전달하지 않습니다.
    `get_author`에는 명백히 더 나쁜 방식이며, 이것이 다음 섹션의 요점입니다.

## 발생시킬 예외 고르기 {#which-one-to-raise}

두 경로는 서로 다른 질문에 답합니다.

* **실행**이 실패했다면 **`ToolError`를 발생시키세요**. 도구가 하려던 작업이 제대로 되지 않은 경우입니다. 호출을 선택한 쪽은 모델이므로, 모델이 그 결과를 보고 복구할 기회를 얻는 것이 좋습니다. 철자가 틀린 제목, 시간이 초과된 업스트림 API, 존재하지 않는 행은 모두 도구 오류입니다.
* **요청 자체**를 거부하는 것이 좋은 상황이라면 **`MCPError`를 발생시키세요**. 도구에 필요한 지원 기능이 클라이언트에 없거나, 서버가 누구의 요청도 처리할 수 없는 상태이거나, 호출한 쪽이 필수 단계를 건너뛴 경우입니다. 어느 것도 모델이 재시도한다고 해결되지 않으므로, 모델에 메시지를 전달해도 얻을 것이 없습니다.

판단 기준은 단 하나, **더 똑똑한 모델이라면 피할 수 있었는지**입니다. 피할 수 있었다면 `ToolError`입니다. 그렇지 않다면 `MCPError`입니다.

이 기준으로 보면 `get_author`의 두 번째 버전은 잘못된 선택을 했습니다. 제목만 제대로 넣으면 해결되므로 모델에 메시지를 보여 주는 편이 옳았습니다. 이 버전은 동작 방식을 보여 주려는 예시일 뿐, 권장하는 방식이 아닙니다.

!!! info
    `MCPError`는 `from mcp import MCPError`로 가져오며, `code`, `message`와 선택 사항인
    `data` 페이로드를 받습니다. 여기에 넣은 내용은 클라이언트가 그대로 받습니다. SDK는 발생한
    `MCPError`를 정제하지 않고 있는 그대로 전달합니다.

## 그 밖의 예외 {#any-other-exception}

이제 검사 코드를 빼고 딕셔너리 조회가 그대로 실패하도록 두세요.

```python title="server.py" hl_lines="11"
--8<-- "docs_src/handling_errors/tutorial004.py"
```

`CATALOG[title]`에서 `KeyError`가 발생합니다. 대비하지 않은 예외이므로 SDK는 이를 크래시로 취급합니다.

```python
result.is_error  # True
result.content   # [TextContent(text="Error executing tool get_author")]
```

호출은 여전히 `is_error=True`를 반환하므로, 모델은 실패했음을 알고 다음으로 넘어갈 수 있습니다. 다만 예외 텍스트는 받지 못합니다. 작성한 코드에서 발생한 `KeyError`나 라이브러리 세 단계 아래의 드라이버가 쏟아 낸 SQL은 서버 내부 정보를 드러낼 수 있으므로, 절대 서버 밖으로 나가지 않습니다.

그 내용은 대신 개발자가 받습니다. 서버는 크래시를 전체 트레이스백과 함께 `ERROR` 수준으로 기록하며, 메시지는 `Tool 'get_author' raised an unexpected exception`입니다. 따라서 `WARNING` 수준의 프로덕션 로그에는 `ToolError`가 아무리 발생해도 아무것도 남지 않고, 실제로 문제가 생기는 순간 바로 기록이 남습니다.

## 존재하지 않는 리소스 {#a-resource-that-doesnt-exist}

리소스도 같은 기준으로 오류를 구분하며, 흔한 경우에 쓰는 전용 예외를 하나 제공합니다.

```python title="server.py" hl_lines="2 13"
--8<-- "docs_src/handling_errors/tutorial003.py"
```

`books://{title}`은 **템플릿**입니다. **어떤** 제목과도 일치하므로 "URI 형식이 올바른지"와 "책이 존재하는지"는 서로 다른 질문이며, 두 번째 질문에는 작성한 함수만 답할 수 있습니다.

함수가 답을 찾지 못하면 `ResourceNotFoundError`를 발생시키세요. SDK는 이 예외를 사양이 존재하지 않는 리소스에 지정한 프로토콜 오류로 변환합니다. 오류 코드는 `-32602`이고 요청한 URI가 `data`에 담기므로, 클라이언트는 **어느** 읽기가 실패했는지 알 수 있습니다.

```json
{
  "code": -32602,
  "message": "No book titled 'Nothing' in the catalog.",
  "data": {"uri": "books://Nothing"}
}
```

여기에는 `is_error=True` 같은 중간 형태의 결과가 없다는 점에 주목하세요. 리소스 읽기는 내용을 반환하거나 실패하거나 둘 중 하나입니다. 리소스에는 프로토콜 경로만 있습니다. `ResourceError`는 "찾을 수 없음"이 아닌 실패에서 같은 역할을 하며(`-32603`, 작성한 메시지), 둘 다 `INFO` 로그 한 줄로 남습니다. `MCPError`를 제외한 그 밖의 예외는 모두 크래시입니다. 클라이언트는 URI만 명시된 `-32603` 오류를 받고, 트레이스백은 `ERROR` 수준으로 로그에 남습니다. 템플릿을 비롯한 리소스의 나머지 내용은 **[리소스](resources.md)**에서 확인하세요.

## 직접 발생시킬 일이 없는 오류 {#errors-you-never-raise}

잘못된 인자는 함수에 절대 도달하지 않습니다.

`get_author`에 문자열이 아닌 `title`을 보내면, SDK는 함수를 호출하기 **전에** 입력 스키마로 검사해 거부합니다. 이때도 모델이 읽고 바로잡을 수 있는 같은 종류의 `is_error=True` 도구 오류가 반환됩니다. **[도구](tools.md)**에서는 `Field(le=50)` 제약 조건으로 같은 거부 동작을 보여 줍니다.

덕분에 이런 종류의 `raise` 문은 아예 작성할 필요가 없습니다. 타입 힌트로 선언한 내용을 다시 검증하지 마세요.

오류에는 인자 이름과 위반한 규칙이 표시되고, 전송된 값은 빠집니다. 그렇다고 값이 완전히 가려지는 것은 아닙니다. 딕셔너리 키는 여전히 나타날 수 있고, 검증기(직접 작성한 것이든 Pydantic의 것이든)가 자체 메시지에 인용한 값도 나타날 수 있습니다.

!!! info
    이 페이지에서 **클라이언트**가 보는 모든 내용은 테스트를 작성할 때 쓰는 인메모리 `Client`에도
    똑같이 보입니다. `raise_exceptions=True`로 설정해도 실패한
    도구의 예외는 호출한 쪽으로 전달되지 않습니다. 이 플래그가 작동할 수 있는 시점에는 예외가 이미
    `is_error=True` 결과로 바뀌어 있기 때문입니다. 어설션은 결과를 대상으로 작성하세요. 크래시의 트레이스백이 필요하다면
    서버 로그에서 볼 수 있으며, pytest의 `caplog`가 이를 캡처합니다. 이 패턴은 **[테스트](../get-started/testing.md)**에서 다룹니다.

## 요약 {#recap}

* 도구에서 **`ToolError`**를 발생시키면 호출은 `content`에 메시지를 담아 `is_error=True`를 반환합니다. 모델은 이를 읽고 재시도할 수 있습니다.
* **`MCPError`**를 발생시키면 호출 자체가 JSON-RPC 오류로 실패합니다. 모델은 아무것도 보지 못하고 호스트가 오류를 처리합니다. `code`, `message`, `data`는 그대로 유지됩니다.
* 판단 기준은 **더 똑똑한 모델이라면 피할 수 있었는지**입니다. 피할 수 있었다면 `ToolError`입니다. 그렇지 않다면 `MCPError`입니다.
* **그 밖의 예외**는 모두 크래시입니다. 모델은 `Error executing tool <name>` 메시지만 담긴 `is_error=True`를 받고, 개발자는 트레이스백이 담긴 `ERROR` 레코드를 받습니다.
* 리소스 핸들러에서 발생한 `ResourceNotFoundError`는 프로토콜의 `-32602` 오류가 되며, URI는 `data`에 담깁니다.
* 잘못된 인자는 함수가 실행되기 전에 스키마 검사에서 거부되므로 직접 `raise`할 필요가 없습니다.
* 임포트할 것은 `from mcp import MCPError`, `from mcp.server.mcpserver.exceptions import ToolError, ResourceError, ResourceNotFoundError`, 그리고 `mcp.types`의 오류 코드 상수입니다.

오류 처리까지 마쳤습니다. 서버가 **노출하는** 것은 이것이 전부입니다. 모든 핸들러가 실행 중에 무엇을 읽을 수 있고 클라이언트를 상대로 무엇을 할 수 있는지는 다음 섹션인 **[핸들러 내부](../handlers/index.md)**에서 다룹니다.

가장 자주 만나게 될 SDK 오류의 정확한 문구와 각각의 의미, 한 번에 해결하는 방법은 **[문제 해결](../troubleshooting.md)**에서 확인하세요.
