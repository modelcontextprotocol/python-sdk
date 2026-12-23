---
translation:
  sections: [335ca2a0b266f003, d1ad562d3fe87bc0, 1b2d000c3460f1f3, d1cb1235bb9ee267, 833179c09d239c83, e5d6dec2d2e655e8]
  tool: 1
---
# 사용자 입력 요청(elicitation) {#elicitation}

작업을 절반쯤 진행한 도구가 답 하나가 없다고 해서 실패할 필요는 없습니다.

**사용자 입력 요청**을 사용하면 도구가 질문할 수 있습니다. 도구 호출 도중에 사용자가 질문을 받고, 그 답변이 같은 함수 호출로 돌아옵니다.

모드는 두 가지입니다.

* **폼 모드**: 값(확인 여부, 날짜, 수량)이 필요할 때 사용합니다. 필드를 정의하면 클라이언트가 폼을 렌더링합니다.
* **URL 모드**: 사용자가 다른 곳(OAuth 동의 화면, 결제 페이지)으로 이동해야 할 때 사용합니다. 사용자가 그곳에서 하는 일은 프로토콜을 전혀 거치지 않습니다.

질문하는 방법도 두 가지입니다. 먼저 고려할 방법은 **리졸버**입니다. 매개변수에 질문을 붙여 두면 SDK가 대신 질문하며, 클라이언트가 어떤 프로토콜 버전을 쓰든 모든 연결에서 동작합니다. 직접 질문하는 방법인 `await ctx.elicit(...)` 호출은 **서버**가 **클라이언트**에 보내는 요청입니다. 이 채널은 레거시 연결(사양 버전 2025-11-25 이하)을 사용하는 클라이언트에만 존재합니다. 이 페이지에서는 두 방법을 모두 다룹니다. 리졸버부터 시작하세요.

## 리졸버로 질문하기 {#ask-with-a-resolver}

정말 진행할지, 일치하는 계정 세 개 중 어느 것을 쓸지처럼 도구 전체의 실행을 좌우하는 질문은 도구 본문에서 **리졸버**로 분리할 수 있습니다. 그러면 프레임워크가 대신 질문합니다.

`Annotated[T, Resolve(fn)]` 어노테이션이 붙은 매개변수는 도구 본문보다 먼저 `fn`을 실행해 채웁니다. 리졸버는 값을 이미 알고 있으면 바로 반환하고, 그렇지 않으면 `Elicit(...)`을 반환해 프레임워크가 질문하게 합니다.

```python title="server.py" hl_lines="24-30 35-36"
--8<-- "docs_src/elicitation/tutorial004.py"
```

* `confirm_delete`는 도구의 `path` 인자를 이름으로 읽어 폴더 내용을 조회하고, **꼭 필요할 때만 사용자에게 입력을 요청합니다**. 빈 폴더라면 클라이언트와의 왕복 없이 `Confirm(ok=True)` 값으로 결정됩니다.
* `delete_folder`는 `ElicitationResult[Confirm]` 어노테이션을 사용하므로 프레임워크가 결과 전체를 주입합니다. 도구는 수락 후 삭제 확정, 수락했지만 유지(`ok=False`), 거절, 취소까지 모든 경우를 `match`로 처리합니다.
* `confirm` 매개변수는 도구의 입력 스키마에 나타나지 않습니다. `path`는 클라이언트가, `confirm`은 리졸버가 제공합니다.

도구에서 분기할 필요가 없다면 감싸지 않은 모델(`Annotated[Confirm, Resolve(confirm_delete)]`)을 어노테이션으로 사용하세요. 사용자가 수락하면 도구가 모델을 받고, 거절하거나 취소하면 호출이 오류와 함께 중단됩니다.

리졸버는 **모든** 연결에서 동작합니다. 레거시 연결을 사용하는 클라이언트에는 SDK가 질문을 직접 보냅니다. **2026-07-28** 연결에서는 SDK가 호출 결과로 질문을 **반환**하고, 클라이언트가 다음 시도에 답변을 담아 보냅니다. 리졸버는 이 차이를 전혀 알지 못합니다. 내부 동작은 **[다중 왕복 요청](multi-round-trip.md)**에서 다룹니다.

질문은 리졸버가 할 수 있는 일 중 하나일 뿐입니다. 질문 없이 값을 계산하는 의존성, 의존성의 의존성, 모델이 제공할 수 있는 값과 없는 값 등 전반적인 메커니즘은 **[의존성](dependencies.md)** 페이지에서 다룹니다.

## 도구 안에서 질문하기 {#ask-from-inside-the-tool}

도구가 본문을 실행하다가 도중에 멈추고 질문할 수도 있습니다.

!!! warning
    `ctx.elicit()`과 `ctx.elicit_url()`은 **서버**가 **클라이언트**에 보내는 요청입니다.
    이 채널은 레거시 연결(사양 버전 **2025-11-25** 이하)을 사용하는 클라이언트에만
    존재합니다. **2026-07-28** 연결에는 서버가 시작하는 요청이 없으므로
    이 호출은 실패합니다. 리졸버는 양쪽 모두에서 동작합니다. 자세한 내용은
    **[프로토콜 버전](../protocol-versions.md)**에서 확인하세요.

`await ctx.elicit()`은 메시지와 Pydantic 모델을 받습니다.

```python title="server.py" hl_lines="9-11 20-23 25"
--8<-- "docs_src/elicitation/tutorial001.py"
```

* `ctx.elicit`은 **`Context`** 매개변수가 제공하며, 어떤 도구든 이 매개변수를 받을 수 있습니다. 이 객체는 **[Context](context.md)** 페이지에서 따로 다룹니다.
* `AlternativeDate`는 받고 싶은 답변의 **스키마**입니다.
* 이 도구는 `async def`로 정의되어 있습니다. 도중에 멈춰 사람을 기다리므로 반드시 이렇게 정의해야 합니다.
* 그 밖의 날짜라면 도구는 곧바로 결과를 반환합니다. 꼭 필요할 때만 질문합니다.
* 사용자가 수락한 날짜는 다시 `book_table`을 거칩니다. 답변도 다른 입력과 다르지 않습니다. 대체 날짜도 예약이 꽉 찼다면 무작정 확정하지 않고 다시 질문합니다.

### 클라이언트가 받는 내용 {#what-the-client-receives}

클라이언트는 메시지와 함께, 모델에서 생성된 JSON Schema를 받습니다.

```json
{
  "properties": {
    "accept_alternative": {
      "description": "Try another date?",
      "title": "Accept Alternative",
      "type": "boolean"
    },
    "date": {
      "default": "2025-12-26",
      "description": "Alternative date (YYYY-MM-DD)",
      "title": "Date",
      "type": "string"
    }
  },
  "required": ["accept_alternative"],
  "title": "AlternativeDate",
  "type": "object"
}
```

이 스키마가 곧 폼입니다. `Field(description=...)` 값은 레이블이 되고, 기본값이 있으면 입력란이 미리 채워지며 해당 필드는 선택 사항이 됩니다. **[도구](../servers/tools.md)**에서 도구 인자를 다루며 설명한, Pydantic을 JSON Schema로 변환하는 방식과 같습니다.

!!! warning
    사용자 입력 요청 스키마는 도구의 입력 스키마만큼 표현력이 높지 않습니다. 중첩 없는 원시 타입 필드만
    쓸 수 있으며, `str`, `int`, `float`, `bool`, 문자열로 이루어진 `Literal`이나 `Enum`(`enum`으로 변환됨)이 여기에 해당합니다.
    이런 `Literal`이나 `Enum`의 `list`를 쓰면 사용자가 여러 개를 고를 수 있습니다(필드당 최대 1,000개이며,
    더 긴 목록은 `ElicitResult` 검증에 실패합니다).

    모델 안에 모델을 넣으면 클라이언트에 무언가를 보내기도 전에 `ctx.elicit`이 예외를 발생시킵니다.
    도구 호출은 `Error executing tool <name>` 오류와 함께 실패하고, 이유는 서버 로그에 남습니다.

    ```text
    TypeError: Elicitation schema field 'address' rendered as {'$ref': '#/$defs/Address'}, which is not a valid PrimitiveSchemaDefinition
    ```

    질문은 작업 중인 사람의 흐름을 끊는 일입니다. 답변에 중첩 구조가 필요하다면 처음부터
    도구의 인자로 받는 것이 좋습니다.

### 세 가지 답변 {#the-three-answers}

`result.action`으로 사용자가 어떻게 했는지 알 수 있으며, 가능한 경우는 정확히 세 가지입니다.

* `"accept"`: 폼을 제출했습니다. `result.data`는 이미 검증을 마친 `AlternativeDate` 인스턴스입니다.
* `"decline"`: 거절했습니다.
* `"cancel"`: 아무것도 선택하지 않고 질문을 닫았습니다.

`result.data`는 `"accept"`일 때만 존재하므로 예제에서는 `result.action`을 먼저 확인합니다. 이 순서는 타입 검사기가 강제합니다. `result.action == "accept"` 조건을 확인한 뒤에는 `result.data`가 `AlternativeDate`이지만, 그 전에는 `.data` 자체가 없습니다.

거절은 오류가 아닙니다. 도구가 거절의 의미(여기서는 예약하지 않음)를 정하고 모델에 정상적으로 응답합니다.

!!! tip
    답변은 코드에 전달되기 전에 정의한 모델을 기준으로 검증됩니다. 클라이언트가 `bool` 자리에
    `"maybe"`를 보내도 예약이 잘못되지 않습니다. `ctx.elicit`이 `ValueError`를 발생시켜 호출이
    실패하고, `if` 문은 실행되지 않습니다.

## 사용자를 URL로 안내하기 {#send-the-user-to-a-url}

자격 증명, 카드 번호, OAuth 동의 같은 것은 모델이나 클라이언트를 거쳐서는 안 됩니다. 이런 경우에는 데이터를 요청하는 대신 사용자에게 다른 곳으로 이동해 달라고 요청합니다.

```python title="server.py" hl_lines="10-14 23"
--8<-- "docs_src/elicitation/tutorial002.py"
```

* `ctx.elicit_url()`은 메시지, 방문할 **URL**, 직접 정한 `elicitation_id`를 받습니다. 이 식별자는 서버 안에서 해당 사용자 입력 요청을 구분할 수 있는 문자열이면 무엇이든 됩니다.
* 결과에는 액션만 담깁니다. `"accept"`는 사용자가 URL을 여는 데 동의했다는 뜻이지, 그곳에서 할 일을 마쳤다는 뜻이 **아닙니다**.
* 결제는 프로토콜 밖, 즉 사용자의 브라우저와 결제 대행사 사이에서 이루어집니다. MCP를 통해 돌아오는 내용은 전혀 없습니다.

두 번째 도구를 살펴보세요. 프로토콜 밖의 절차가 끝났음을 서버가 알게 되면(웹훅이나 폴링 등을 쓰며, 여기서는 두 번째 도구로 표현했습니다) `ctx.session.send_elicit_complete(...)`가 같은 `elicitation_id`를 담아 `notifications/elicitation/complete`를 보냅니다. 클라이언트는 이 알림을 받고 "결제 대기 중..." 문구를 그만 표시해도 된다는 것을 압니다. 이 알림이 없으면 클라이언트는 추측할 수밖에 없습니다.

## 클라이언트 측 {#the-client-side}

서버는 질문합니다. 클라이언트는 `Client(...)`에 **`elicitation_callback`**을 전달해 답합니다.

```python title="client.py" hl_lines="6-7 18"
--8<-- "docs_src/elicitation/tutorial003.py"
```

* 콜백 하나로 두 모드를 모두 처리합니다. `params`는 `ElicitRequestFormParams`와 `ElicitRequestURLParams`의 유니온이며, `isinstance`로 분기합니다.
* URL이라면 사용자에게 `params.url`을 보여 주고 사용자가 선택한 액션을 반환합니다. `content`는 절대 넣지 않습니다.
* 폼이라면 실제 애플리케이션에서는 `params.requested_schema`를 렌더링하고 사용자의 입력을 `content`로 반환합니다. 이 예제는 미리 정해 둔 답변으로 항상 수락하므로 테스트에 딱 맞는 콜백입니다.
* 콜백을 전달하는 것은 **지원 기능 선언**이기도 합니다. 서버는 이 선언을 보고 클라이언트에 질문할 수 있다는 것을 압니다. 그 밖에 클라이언트가 서버에 답할 수 있는 항목은 **[클라이언트 콜백](../client/callbacks.md)**에서 다룹니다.

!!! info
    사용자 입력 요청은 **서버**가 **클라이언트**에 보내는 요청이며, 이런 요청은 기존 핸드셰이크 방식의
    세션에만 존재합니다. 그래서 이 클라이언트는 `mode="legacy"`를 전달합니다.
    **2026-07-28** 연결에서는 그 대신 도구가 호출 결과로 질문을 **반환**하는 방식으로
    묻습니다. 이 흐름은 **[다중 왕복 요청](multi-round-trip.md)**에서 다룹니다.

### 직접 해 보기 {#try-it}

`ctx.elicit`을 쓰는 폼 모드 `server.py`(`book_table`이 있는 파일)를 Streamable HTTP로 실행하세요(한 줄로 실행하는 방법은 **[서버 실행하기](../run/index.md)**에 있습니다). 그런 다음 클라이언트의 `main()`을 실행해 `book_table`에 크리스마스 당일 예약을 요청하세요.

콜백은 전달받은 질문을 출력합니다.

```text
No tables for 2 on 2025-12-25. Would you like to try another date?
```

콜백이 `{"accept_alternative": True, "date": "2025-12-27"}` 값으로 답하면, 그동안 `await ctx.elicit(...)` 안에서 기다리던 도구가 예약을 마칩니다.

```text
Booked a table for 2 on 2025-12-27.
```

이번에는 URL 모드 `server.py`로 바꾸고, 같은 `main()`이 `pay_deposit`을 호출하게 하세요. 같은 콜백이 다른 쪽 분기로 들어가 결제 링크를 출력하고, 도구는 *"Complete the payment in your browser."* 메시지를 반환합니다. 호출 도중에 양방향으로 왕복이 한 번 이루어집니다.

!!! check
    이제 `Client`에서 `elicitation_callback=` 인자를 제거하고 크리스마스 당일로 `book_table`을
    다시 호출해 보세요. 호출 전체가 프로토콜 오류로 실패합니다.

    ```text
    Elicitation not supported
    ```

    콜백을 등록하지 않은 클라이언트는 `elicitation` 지원 기능을 선언한 적이 없으므로
    질문할 상대가 없습니다. 도구가 받은 것은 `"decline"`이 아니라 예외입니다. 이 상황을 고려해 설계하세요. 모든
    사용자 입력 요청에는 질문할 수 없는 경우에 대비한 합리적인 대책이 필요합니다.

## 요약 {#recap}

* `Annotated[T, Resolve(fn)]` 어노테이션이 붙은 매개변수는 리졸버가 채우며, 리졸버는 질문해야 할 때 `Elicit(...)`을 반환합니다. 모든 연결에서 동작합니다.
* 스키마는 중첩 없는 Pydantic 모델입니다. 원시 타입 필드만 쓸 수 있고, 답변이 돌아올 때 검증됩니다.
* `result.action`은 `"accept"`, `"decline"`, `"cancel"` 중 하나이며, `result.data`는 수락했을 때만 존재합니다.
* `await ctx.elicit(message, schema=Model)` 호출은 도구 본문 안에서 질문하고, `await ctx.elicit_url(message, url, elicitation_id)` 호출은 모델을 거쳐서는 안 되는 모든 일에 사용합니다(프로토콜 밖의 절차가 끝났다는 것은 `ctx.session.send_elicit_complete(elicitation_id)`로 알립니다). 둘 다 서버가 클라이언트에 보내는 요청이므로 클라이언트가 레거시 연결을 사용해야 합니다.
* 클라이언트는 `elicitation_callback` 하나에서 매개변수 타입에 따라 분기해 답합니다. 콜백 등록이 곧 지원 기능 선언입니다.
* 2026-07-28 연결에서는 서버가 질문을 푸시하는 대신 반환하며, 질문은 **[다중 왕복 요청](multi-round-trip.md)**을 통해 같은 콜백으로 전달됩니다.

이렇게 질문을 반환할 때의 내부 동작(재시도 루프, `requestState` 보호, 직접 제어하는 방법)은 모두 **[다중 왕복 요청](multi-round-trip.md)**에서 다룹니다.
