---
translation:
  sections: [f3ca8ac5f90f2dfa, 0be77463695168e9, 563346d4d5804933, 52ac6a7734d6f581]
  tool: 1
---
# Lifespan {#lifespan}

실제 서버는 대부분 실행되는 내내 무언가를 유지합니다. 데이터베이스 풀, HTTP 클라이언트, 로드한 모델이 그 예입니다.

이런 객체는 호출할 때마다 새로 만들지 않고, 끝날 때는 깔끔하게 닫는 것이 좋습니다. 이럴 때 쓰는 것이 **lifespan**입니다.

## 타입이 지정된 lifespan {#a-typed-lifespan}

lifespan은 서버를 받아 **객체 하나**를 `yield`하는 `@asynccontextmanager`입니다. yield한 객체는 무엇이든 서버가 실행되는 동안 모든 핸들러에서 사용할 수 있습니다.

```python title="server.py" hl_lines="25-31 34 38 40"
--8<-- "docs_src/lifespan/tutorial001.py"
```

아래에서 위로 읽어 보세요.

* `app_lifespan`은 `yield` **전에** `Database`를 연결하고, 그 **후에** `finally`에서 연결을 끊습니다. 각각 시작 처리와 종료 처리에 해당합니다.
* yield하는 값은 `AppContext`로, 준비한 객체를 담는 평범한 데이터클래스입니다. 지금은 필드가 하나지만 나중에는 열 개로 늘릴 수도 있습니다.
* 연결에 필요한 코드는 `MCPServer("Bookshop", lifespan=app_lifespan)` 한 줄이 전부입니다.
* 도구 안에서는 `ctx.request_context.lifespan_context`가 바로 yield한 객체입니다.

lifespan은 **한 번** 실행됩니다. 서버가 시작될 때(첫 요청 전) 진입하고, 서버가 중지될 때 빠져나옵니다. 그 사이의 모든 요청은 같은 `AppContext`를 공유합니다.

!!! info
    FastAPI의 `lifespan`을 작성해 본 적이 있다면 이미 익숙한 내용입니다. 데코레이터도, `yield`도, `finally`도 똑같습니다.

### 모델에 보이는 내용 {#what-the-model-sees}

새로 보이는 것은 없습니다. `ctx`는 **Context** 매개변수이므로 SDK가 주입하며, 입력 스키마에는 전혀 나타나지 않습니다.

```json
{
  "type": "object",
  "properties": {
    "genre": {"type": "string"}
  },
  "required": ["genre"]
}
```

모델이 전달할 수 있는 인자는 `genre`뿐입니다. lifespan은 서버 내부의 일입니다.

`@mcp.resource()`와 `@mcp.prompt()` 함수도 `ctx` 매개변수를 받을 수 있습니다. `ctx`에 담긴 모든 내용은 **[Context](context.md)**에서 확인하세요.

### 실제로 적용되는 타입 {#it-really-is-typed}

`ctx: Context[AppContext]` 어노테이션을 다시 살펴보세요.

이 타입 매개변수 하나 덕분에 타입 검사기는 `ctx.request_context.lifespan_context`를 **실제로** `AppContext`로 인식합니다. `.db`는 자동 완성되고, `.dbb`는 서버를 실행하기도 전에 오류로 표시됩니다.

타입 매개변수 없이 `Context`만 쓰면 `lifespan_context`의 타입은 `dict[str, Any]`가 됩니다. lifespan이 무엇을 yield했는지 타입 검사기가 알 방법이 없기 때문입니다. 런타임에는 객체가 그대로 있지만 타입 검사기의 도움은 받을 수 없습니다.

!!! tip
    lifespan은 항상 존재합니다. 따로 전달하지 않으면 SDK의 기본 lifespan이 빈 `dict`를 yield하므로
    `ctx.request_context.lifespan_context`의 값은 `{}`이며, `None`이 되는 일은 없습니다.
    `Context`만 썼을 때 타입이 `dict[str, Any]`가 되는 것도 이 기본값 때문입니다.

## 실제 동작 확인하기 {#watch-it-happen}

"시작 처리는 첫 요청 전에 실행됩니다"라는 설명을 확인도 없이 믿을 필요는 없습니다.

서버에 생명 주기 부분만 남겨 보세요. `Database`에 `connected` 플래그를 두고 `connect()`와 `disconnect()`에서 값을 바꾼 다음, 그 값을 알려 주는 도구를 추가하세요.

```python title="server.py" hl_lines="11 14 17 25 44"
--8<-- "docs_src/lifespan/tutorial002.py"
```

`database`를 모듈 수준에 둔 이유는 단 하나, 서버 **밖에서** 살펴보기 위해서입니다.

!!! check
    세 시점의 값은 각각 다음과 같습니다.

    * 서버가 시작되기 전에는 `database.connected`가 `False`입니다. 모듈을 임포트하는 것만으로는 아무것도 연결되지 않습니다.
    * 서버 실행 중에 `database_status`를 호출하면 결과는 `"connected"`입니다.
    * 서버를 중지하면 `finally` 블록이 실행되어 `database.connected`가 다시 `False`가 됩니다.

    작업은 정확히 코드를 작성한 자리에서 실행되었습니다. 임포트 시점도, 매 요청 시점도 아닌 `yield` 앞뒤입니다.

## 요약 {#recap}

* `lifespan=` 매개변수에는 서버를 받아 객체 하나를 `yield`하는 `@asynccontextmanager`를 전달합니다.
* `yield` 앞의 코드는 시작 처리입니다. 그 뒤의 `finally`는 종료 처리입니다.
* 요청마다 실행되지 않고, 서버의 시작부터 종료까지를 감싸며 한 번만 실행됩니다.
* `yield`한 객체는 무엇이든 모든 도구, 리소스, 프롬프트에서 `ctx.request_context.lifespan_context`로 접근할 수 있습니다.
* `ctx: Context[AppContext]`로 선언하면 이렇게 접근할 때 타입이 완전하게 적용됩니다.
* `lifespan=` 매개변수를 생략하면 빈 `dict`가 되며, `None`이 되는 일은 없습니다.

호출 도중에 멈추고 사용자만 아는 정보를 물어보는 핸들러는 **[사용자 입력 요청(elicitation)](elicitation.md)**에서 다룹니다.
