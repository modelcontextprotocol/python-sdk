---
translation:
  sections: [2467763d5c1fe5f1, 6846b4ff55185c2b, 2df3fddd59cb6482, d9b83c73a342726c, f8f071199d8e912d, 106db03ce4844544, c57e35de58b660e3, c2a5c28dc7042b60, 68258173e450a061, c1c5b2037b15ebcd, 67ff79c54c6663c7, 5f181fec18761bd0, 59765abbae95f912, ad754ae768a84e7e]
  tool: 1
---
# 확장 작성하기 {#writing-an-extension}

**확장**은 새로운 종류의 요청처럼 MCP에 없는 기능을 추가합니다. 이 페이지에서는 확장을 작성하는 방법을
설명합니다. 기존 확장을 활성화하려면 **[확장 사용하기](extensions.md)**를 참고하세요.

확장은 **호스트**(사용자가 대화하는 상대이자 클라이언트를 실행하는 프로그램)도 함께 지원해야만 동작합니다.
대부분의 기능에는 확장이 필요하지 않습니다.

| 하려는 일 | 사용할 기능 |
| --- | --- |
| 모델이 작업을 수행하게 하기 | **[도구](../servers/tools.md)** |
| 호스트가 읽을 데이터 제공하기 | **[리소스](../servers/resources.md)** |
| 요청을 로깅하거나 제한하거나 거부하기 | **[서버](middleware.md)** 또는 **[클라이언트](../client/middleware.md)** 미들웨어 |
| 여러 서버와 호스트가 합의한 요청이나 부가 데이터 추가하기 | 확장 |

!!! warning
    이 페이지의 API는 대부분 [잠정적](extension-points.md#provisional-apis)이며 2.x 마이너 릴리스에서
    바뀔 수 있습니다.

## 확장의 동작 방식 {#how-an-extension-works}

`Extension`의 서브클래스를 작성하고 일부 메서드를 **오버라이드**합니다. 누군가 이 확장을
`MCPServer(extensions=[...])`에 전달하면 SDK가 해당 메서드를 호출해 서버에 무엇을 추가할지 알아냅니다. 이 메서드를 직접
호출할 일은 없습니다.

베이스 클래스의 구현은 아무것도 추가하지 않으므로 필요한 메서드만 오버라이드하세요.

| 오버라이드할 메서드 | 반환할 값 | SDK가 호출하는 시점 |
| --- | --- | --- |
| [`methods()`](#your-first-extension) | 새 요청과 핸들러 | 서버가 생성될 때 |
| [`settings()`](#sending-settings-to-clients) | 클라이언트가 읽을 수 있는 딕셔너리 | 서버가 생성될 때 |
| [`middleware_layers()`](#changing-existing-requests-and-results) | 추가할 미들웨어 | 서버가 생성될 때 |
| [`tools()`, `resources()`](#adding-tools-and-fixed-resources) | 추가할 도구와 리소스 | 서버가 생성될 때 |
| [`extension_lifespan()`](#sharing-an-http-client-or-a-database-pool) | 비동기 컨텍스트 매니저 | 서버가 시작될 때 |

클라이언트에는 별도의 베이스 클래스인 [`ClientExtension`](#writing-a-client-extension)이 있으며, 동작 방식은 같습니다.

## 첫 번째 확장 {#your-first-extension}

리소스를 표시하는 호스트에 저장 버튼을 추가한다고 가정해 보겠습니다. MCP에는 리소스를 읽는 요청은 있지만
쓰는 요청은 없습니다. 도구는 모델도 호출할 수 있으므로 이 용도에 맞지 않습니다.

그래서 `com.example/editing/save`라는 새 요청을 추가합니다. MCP에서는 요청의 이름을 **메서드**라고 부르며, `Method`와
`methods()`라는 이름도 여기서 나왔습니다.

### 확장 코드 작성하기 {#write-the-extension}

```python title="mcp_editing.py" hl_lines="15 19 24-25 32-35"
--8<-- "docs_src/extensions/mcp_editing.py"
```

코드는 네 부분으로 이루어집니다.

1. **`SAVE`는 요청을 정의합니다.** `Method`에는 요청의 이름, 매개변수용 Pydantic 모델, 결과용
   Pydantic 모델이 담깁니다. 서버와 클라이언트 모두 이 정의를 사용합니다.
2. **`identifier`는 확장의 고유한 이름입니다.** 소유한 도메인을 역순으로 쓰고, 그 뒤에 슬래시와 이름을 붙이세요.
   각 요청의 이름은 이 식별자로 시작하세요.
3. **`handle_save`는 핸들러**로, 요청이 도착하면 서버가 호출하는 `async` 함수입니다.
   `ServerRequestContext`(도구에서 쓰는 `Context`의 저수준 버전)와 매개변수를 받습니다. 결과를 반환하거나
   `MCPError`를 발생시켜 오류로 응답합니다.
4. **`methods()`는 서버에 핸들러를 전달하는 오버라이드 메서드입니다.** `SAVE.server_binding(self.handle_save)`는
   `SAVE`와 `self.handle_save`를 담은 데이터 클래스인 `MethodBinding`을 반환합니다. 서버는 `methods()`가 반환한
   `MethodBinding`을 각각 등록합니다. 그 후로는 `SAVE` 요청이 도착할 때마다 `handle_save`를 호출합니다.

### 서버에 추가하기 {#add-it-to-a-server}

```python title="server.py" hl_lines="1 7"
--8<-- "docs_src/extensions/tutorial001.py"
```

`MCPServer(...)`는 확장의 `methods()`를 호출해 핸들러를 등록합니다. 또한 서버가 무엇을 지원하는지 클라이언트에 알리는
**지원 기능**에 확장의 `identifier`를 추가합니다.

### 요청 보내기 {#send-the-request}

`Method`와 매개변수를 `client.request()`에 전달하세요. 이때 클라이언트에는 `extensions=[...]` 인자가 필요하지 않습니다.

```python title="client.py" hl_lines="9"
--8<-- "docs_src/extensions/tutorial001_client.py"
```

세 파일을 한 디렉터리에 넣고 서버를 시작하세요.

```console
uv run mcp run server.py --transport streamable-http
```

그런 다음 두 번째 터미널에서 `uv run client.py` 명령을 실행하세요.

```text
Saved. The previous text was: Open 9 to 5.
```

클라이언트가 `com.example/editing/save` 요청을 보냈습니다. 서버는 `SaveParams`로 매개변수를 검증한 뒤
`handle_save`를 호출했고, `client.request()`는 그 결과인 `SaveResult`를 반환했습니다.

!!! warning
    연결된 클라이언트는 모두 이 요청을 보낼 수 있습니다. 실제 서버라면 핸들러에서
    [호출자의 액세스 토큰](../run/authorization.md#the-callers-identity)을 확인하세요.

이것으로 확장이 완성됩니다. 이 페이지의 나머지는 선택적인 기능을 다루므로 필요한 섹션만 읽으세요.

## 클라이언트에 설정 보내기 {#sending-settings-to-clients}

확장의 **설정**은 서버가 클라이언트에 보내는 딕셔너리입니다. 어떤 리소스를 편집할 수 있는지 호스트가 알아야 한다고
가정해 보겠습니다. 해당 리소스를 나열하려면 [`Editing` 클래스](#write-the-extension)에서 `settings()`를 오버라이드하세요.

```python
# Overrides Extension.settings().
def settings(self) -> dict[str, list[str]]:
    return {"uris": list(self.documents)}
```

SDK는 `settings()`를 한 번 호출하고, 확장의 식별자를 키로 삼아 이 딕셔너리를 서버의 지원 기능에 넣습니다. 연결된
클라이언트는 이 값을 읽을 수 있습니다.

```python
print(client.server_capabilities.extensions)
# {'com.example/editing': {'uris': ['shop://hours']}}
```

## 클라이언트 확장 작성하기 {#writing-a-client-extension}

`client.request()`는 `ClientExtension` 없이도 요청을 보낼 수 있습니다. 개발자에게 더 간단한 API를 제공하거나,
클라이언트가 해당 기능을 지원한다고 서버에 알리거나, 클라이언트의 동작을 바꾸려면 클라이언트 확장을 작성하세요.

`ClientExtension`을 상속하고 서버 쪽 클래스와 같은 `identifier`를 지정한 다음, 필요한 메서드를 정의하세요.

| 정의할 메서드 | 반환할 값 | SDK가 호출하는 시점 |
| --- | --- | --- |
| [`bind(client)`](#adding-a-client-api) | 확장의 요청을 보내는 객체 | `client.extension()`을 처음 호출할 때 |
| [`settings()`](#checking-that-a-client-has-your-extension) | 서버가 읽을 수 있는 딕셔너리 | 클라이언트가 생성될 때 |
| [`middleware_layers()`](#on-the-client) | 추가할 미들웨어 | 클라이언트가 생성될 때 |
| [`notifications()`](#from-the-server-to-the-client) | 알림과 핸들러 | 클라이언트가 생성될 때 |
| [`claims()`](#handling-a-new-type-of-tool-result) | 새 결과 타입과 핸들러 | 클라이언트가 생성될 때 |

### 클라이언트 API 추가하기 {#adding-a-client-api}

확장을 사용하는 개발자는 요청을 직접 만들기보다 `editor.save(uri, text)`처럼 쓰는 편을 선호합니다. 평범한 클래스에
`save`를 넣고, `bind()`에서 그 클래스의 인스턴스를 반환하세요.

```python title="mcp_editing_client.py" hl_lines="18-20"
--8<-- "docs_src/extensions/mcp_editing_client.py"
```

호스트는 이 확장을 다음과 같이 사용합니다.

```python
async def main() -> None:
    async with Client("http://localhost:8000/mcp", extensions=[EditingClientExtension()]) as client:
        editor = client.extension(EditingClientExtension)
        await editor.save("shop://hours", "Open 9 to 8.")
```

`client.extension(EditingClientExtension)`은 연결된 클라이언트를 인자로 `bind()`를 호출하고, `bind()`가 반환한 값인
`Editor`를 그대로 반환합니다.

클래스가 두 개인 이유는 `EditingClientExtension()`이 클라이언트보다 먼저 생성되는 반면, `Editor`는 요청을 보내려면
클라이언트가 필요하기 때문입니다.

### 클라이언트에 확장이 있는지 확인하기 {#checking-that-a-client-has-your-extension}

클라이언트는 사용 중인 확장의 식별자를 서버에 보냅니다. 다음 함수는 작성한 확장의 식별자가 그중에 있으면 `True`를 반환합니다.
요청 핸들러에서 호출하세요.

```python
from mcp.types import ClientCapabilities


def supports_editing(ctx: ServerRequestContext) -> bool:
    wanted = ClientCapabilities(extensions={"com.example/editing": {}})
    return ctx.session.check_client_capability(wanted)
```

확장이 없는 클라이언트를 거부하려면 대신 `require_client_extension(ctx, "com.example/editing")` 함수를 호출하세요. 클라이언트에 확장이 없으면
`MCPError`를 발생시킵니다. 이 함수는 `mcp.server.mcpserver`에서 임포트하세요.

클라이언트의 `settings()`가 반환한 딕셔너리는 `ctx.session.client_capabilities.extensions`에서 확장의 식별자를 키로 찾을 수 있습니다.

## 기존 요청과 결과 변경하기 {#changing-existing-requests-and-results}

`methods()`는 새 요청과 알림을 추가하기만 합니다. `tools/call`처럼 MCP에 이미 있는 요청을 변경하려면
각 요청의 전후에 실행되는 코드인 **미들웨어**를 사용하세요. `middleware_layers()`를 오버라이드해 미들웨어 리스트를
반환하면 SDK가 이를
[서버나 클라이언트 자체의 미들웨어 뒤에](extension-points.md#middleware-order) 추가합니다.

도구를 쓸 때 크레딧이 든다고 가정해 보겠습니다. 호스트가 사용자에게 얼마나 썼는지 보여 줄 수 있도록 모든 서버가 같은 방식으로
비용을 보고하게 하려고 합니다.

### 서버 쪽 {#on-the-server}

이 확장은 각 결과의 `_meta`(MCP가 부가 데이터용으로 제공하는 필드)에 비용을 넣습니다.

```python title="mcp_costs.py" hl_lines="16-20 29-31"
--8<-- "docs_src/extensions/mcp_costs.py"
```

* `AddCost`는 **[미들웨어](middleware.md)**입니다. 베이스 클래스인 `MethodMiddleware`에는 요청별로 오버라이드하는
  메서드가 있습니다. 서버는 도구가 호출될 때마다 `on_call_tool`을 호출합니다.
* `call_next(ctx, params)`는 도구를 실행하고 그 결과를 반환합니다. `result.meta`가 `_meta` 필드입니다.
* `Costs`는 확장입니다. `middleware_layers()`에서 `AddCost`를 반환하면 서버가 이를 설치합니다.
  `ExtensionMiddleware`는 이 리스트에 들어가는 항목의 타입 힌트입니다.

`extensions=[Costs({"translate": 5})]` 인자를 지정하면 서버는 `translate` 도구가 호출될 때마다 5크레딧을 보고합니다.

도구 호출 전후에 코드를 실행하는 것만으로 충분하다면 대신
`Extension.intercept_tool_call(params, ctx, call_next)` 메서드를 오버라이드할 수 있습니다. 이 메서드는 잠정적 API가 아닙니다. 메서드 안에서 `await call_next(ctx)`는
도구를 실행하고 그 결과를 반환합니다.

### 클라이언트 쪽 {#on-the-client}

이 확장은 비용을 합산합니다.

```python title="mcp_costs_client.py" hl_lines="12-15 17-19"
--8<-- "docs_src/extensions/mcp_costs_client.py"
```

**[클라이언트 미들웨어](../client/middleware.md)**는 함수이며, 이름은 자유롭게 지을 수 있습니다. 클라이언트는 메시지를 보낼 때마다
`add_to_total`을 호출합니다. `call_next`는 메시지를 보내고 결과를 딕셔너리로 반환합니다.

호스트는 합계를 읽을 수 있도록 확장을 변수에 담아 둡니다.

```python
async def main() -> None:
    costs = CostTracker()
    async with Client("http://localhost:8000/mcp", extensions=[costs]) as client:
        await client.call_tool("translate", {"title": "Dune"})
        await client.call_tool("translate", {"title": "Emma"})
    print(costs.total)  # 10
```

클라이언트 미들웨어를 추가하면 [클라이언트의 기본 캐시가 꺼집니다](../client/middleware.md#caching).

## 알림 보내기 {#sending-notifications}

**알림**은 응답을 받지 않는 메시지입니다. 알림을 정의하려면 결과 모델 없이 `Method`를 만드세요.

### 클라이언트에서 서버로 보내기 {#from-the-client-to-the-server}

호스트가 도구 결과마다 추천과 비추천 버튼을 표시하고, 서버 작성자는 이 평가를 받고 싶어 하는 상황입니다. 서버는
알림을 요청과 같은 방식으로 처리하며, 핸들러가 아무것도 반환하지 않는다는 점만 다릅니다.

```python title="mcp_feedback.py" hl_lines="15 21-22"
--8<-- "docs_src/extensions/mcp_feedback.py"
```

호스트는 `client.notify()`로 알림을 보냅니다.

```python
async def on_thumbs_down(client: Client, tool: str) -> None:
    await client.notify(RATED, Rating(tool=tool, helpful=False))
```

### 서버에서 클라이언트로 보내기 {#from-the-server-to-the-client}

서버가 도구 호출 도중에 크레딧이 얼마 남지 않았다고 사용자에게 경고하려고 합니다. 이 알림을 받으려면
클라이언트 확장에서 `notifications()`를 오버라이드하세요.

```python title="mcp_billing.py" hl_lines="19-21"
--8<-- "docs_src/extensions/mcp_billing.py"
```

`LOW_BALANCE.client_binding(self.show_warning)`은 알림의 이름, 매개변수 모델, 핸들러를 담은 데이터 클래스인
`NotificationBinding`을 반환합니다. 클라이언트는 이 알림이 도착할 때마다 `show_warning`을
호출합니다.

서버는 `ctx.session.notify()`로 알림을 보냅니다. 다음은 도구에서 보내는 예입니다.

```python
from mcp.server.mcpserver import Context


@mcp.tool()
async def translate(title: str, ctx: Context) -> str:
    """Translate a book."""
    await ctx.session.notify(LOW_BALANCE, Balance(credits=3))
    return f"Translated {title}."
```

[`json_response=True`로 실행되는](../run/index.md) 서버는 이런 알림을 버립니다.

## HTTP 클라이언트나 데이터베이스 풀 공유하기 {#sharing-an-http-client-or-a-database-pool}

HTTP 클라이언트나 데이터베이스 풀 하나를 여러 핸들러에서 공유하려면 `extension_lifespan()`을 오버라이드하세요. `yield` 앞의 코드는
서버가 시작될 때 실행되고, 나머지는 서버가 종료될 때 실행됩니다.

다음은 각 평가를 분석 서비스로 전송하도록 바꾼 [평가 확장](#from-the-client-to-the-server)입니다.

```python title="mcp_analytics.py" hl_lines="16-20 23"
--8<-- "docs_src/extensions/mcp_analytics.py"
```

`ctx.extension_state(self)`는 앞서 yield한 값을 반환합니다. 일부 트랜스포트는 MCP 클라이언트마다
`extension_lifespan()`을 따로 실행하므로, 이 값을 `self`에 저장하지 마세요.

## 도구와 고정 리소스 추가하기 {#adding-tools-and-fixed-resources}

확장은 `MCPServer`에 접근할 수 없으므로 `@mcp.tool()`을 사용할 수 없습니다. 대신 `tools()`를 오버라이드하세요. 모델이
크레딧을 쓰기 전에 가격을 확인할 수 있게 하려면 [`Costs` 클래스](#on-the-server)에 다음 코드를 추가하세요.

```python
def get_price(self, tool: str) -> int:
    """Look up how many credits a tool costs."""
    return self.prices.get(tool, 0)


# Overrides Extension.tools().
def tools(self) -> list[ToolBinding]:
    return [ToolBinding(self.get_price)]
```

`ToolBinding`에는 함수가 담깁니다. 서버는 `@mcp.tool()`을 쓸 때와 마찬가지로 이 함수를 도구로 추가합니다.

리소스를 추가하려면 `resources()`를 오버라이드해 `ResourceBinding` 리스트를 반환하세요. 각 항목에는
`TextResource` 같은 **[리소스](../servers/resources.md)** 객체가 담깁니다. `ToolBinding`과 `ResourceBinding`은
`mcp.server.extension`에서 임포트하세요.

## 변경되는 리소스 제공하기 {#serving-resources-that-change}

SDK는 `resources()`를 한 번만 호출합니다. 서버 실행 중에 리소스를 만드는 확장이라면 대신
`ResourceProvider`를 상속하세요. 이 클래스는 오버라이드할 메서드로 `read_resource()`가 하나 더 있는 `Extension`입니다. 서버는
클라이언트가 리소스를 읽을 때마다 이 메서드를 호출합니다.

다음 확장을 사용하면 호스트가 리소스의 이전 버전을 보여 줄 수 있습니다. 확장은 각 버전의 URI를 나열하는 요청을 추가하고,
호스트는 `client.read_resource()`로 원하는 버전을 읽습니다.

```python title="mcp_history.py" hl_lines="19 39-45"
--8<-- "docs_src/extensions/mcp_history.py"
```

* 확장이 담당하지 않는 URI라면 `None`을 반환하세요. 그러면 서버가 평소대로 리소스를 찾습니다.
* `list_resources()`도 함께 오버라이드하지 않으면 이 리소스는 `client.list_resources()`에 나타나지 않습니다.
* 어떤 클라이언트든 이 리소스를 읽을 수 있습니다. 비공개 리소스라면 `read_resource()`에서 호출자를 확인하세요.

## 새로운 타입의 도구 결과 처리하기 {#handling-a-new-type-of-tool-result}

공식 [Tasks 확장](https://modelcontextprotocol.io/extensions/tasks/overview)처럼, 오래 걸리는 도구 호출에 서버가 도구 결과 대신
작업 ID로 응답한다고 가정해 보겠습니다. 이때 `client.call_tool()`이 작업이 끝나기를 기다렸다가
실제 결과를 반환하게 하려고 합니다. 이 섹션에서는 클라이언트만 다룹니다.

결과의 `resultType` 필드는 어떤 타입의 결과인지 나타내며, 클라이언트는 모르는 타입을 거부합니다.
특정 타입을 **맡으려면**, 즉 확장이 그 타입을 처리하게 하려면 클라이언트 확장에서 `claims()`를 오버라이드하세요.

```python title="mcp_jobs.py" hl_lines="11 38-40"
--8<-- "docs_src/extensions/mcp_jobs.py"
```

* `ResultClaim`에는 결과 타입, 해당 모델, 호출할 함수가 담깁니다. 도구 결과의 타입이
  `com.example/job`이면 클라이언트는 결과를 `JobStarted`로 파싱해 `wait`에 전달합니다.
* `wait`는 작업이 끝날 때까지 `GET_JOB` 요청을 보냅니다. `ctx.session.request()`는 `client.request()`처럼 동작하며,
  `ctx.read_timeout_seconds`는 호스트가 `client.call_tool()`에 전달한 타임아웃입니다.
* `client.call_tool()`은 `wait`의 결과를 반환합니다.

새 결과 타입을 사용하려면 프로토콜 버전이 2026-07-28 이상이어야 합니다.

## 의존성 선언하기 {#declaring-dependencies}

확장에 MCP의 기능이나 다른 확장이 필요하다면 클래스 속성 두 개로 명시하세요. 다음 스킬 편집용 확장에는
리소스와 **[Skills](skills.md)** 확장이 필요합니다.

```python
class SkillEditing(Extension):
    identifier = "com.example/skill-editing"
    requires_capabilities = ["resources"]
    requires_extensions = ["io.modelcontextprotocol/skills"]
```

빠진 의존성이 있으면 서버는 시작될 때 `RuntimeError`를 발생시킵니다. `ClientExtension`에서는 같은
속성에 `"elicitation"`처럼 클라이언트 자체가 갖춰야 하는 항목을 나열합니다.

## 확장 배포하기 {#publishing-an-extension}

확장은 평범한 Python 패키지입니다. 패키지에 서버 쪽 클래스와 클라이언트 쪽 클래스를 넣고, 지원하는 SDK 버전을
선언하세요.

```toml title="pyproject.toml"
[project]
name = "mcp-editing"
version = "1.0.0"
dependencies = ["mcp>=2.4,<2.5"]
```

[잠정적 API](extension-points.md#provisional-apis)는 마이너 버전 사이에 바뀔 수 있으므로 테스트한 마이너 버전만
허용하세요.

식별자는 어디에도 등록할 필요가 없습니다. `io.modelcontextprotocol/` 접두사는
[공식 확장](https://modelcontextprotocol.io/extensions/overview)용으로 예약되어 있습니다.

## 요약 {#recap}

* 서버에서는 `Extension`을, 클라이언트에서는 `ClientExtension`을 상속하고 양쪽에 같은 `identifier`를 지정하세요.
* 필요한 메서드만 오버라이드하세요. SDK는 오버라이드한 메서드를 호출해 무엇을 추가할지 알아냅니다.
* `Method`는 새 요청이나 알림을 정의합니다. `server_binding()`이 이를 핸들러와 묶어 `MethodBinding`을 만들며,
  이 값을 `methods()`에서 반환하면 됩니다.
* 클라이언트는 `client.request()`로 요청을 보내고, `client.notify()`로 알림을 보냅니다.
