---
translation:
  sections: [60a9de8a0bdaa531, 6693607ea56d8bd6, a61d660c8029e04a, 4cf6ba5efbce1d0c, b165db51249ff8ed, b8bc624a627ead9b, 2139e68e36d9e621, 7c0e57030b622139, 34ab1af2b9ab5b45]
  tool: 1
---
# 구독 {#subscriptions}

서버의 카탈로그는 고정되어 있지 않습니다. 런타임에 도구가 새로 생기고, 리소스 URI가 가리키는 내용도 바뀝니다.

클라이언트는 **구독**으로 이런 변경을 전달받습니다. 클라이언트가 `subscriptions/listen` 요청을 한 번 보내면 그 요청의 응답이 **곧** 스트림입니다. 이 스트림은 열린 채로 유지되면서 클라이언트가 요청한 변경 알림을 전달합니다.

## 도구에서 발행하기 {#publish-it-from-the-tool}

서버 쪽에서는 변경을 발행하는 한 줄만 작성하면 됩니다.

```python title="server.py" hl_lines="20 32"
--8<-- "docs_src/subscriptions/tutorial001.py"
```

* `await ctx.notify_resource_updated("board://sprint")` 호출은 열린 스트림 중 해당 URI를 구독한 모든 스트림에 전달됩니다. 다른 곳에는 전달되지 않습니다.
* `await ctx.notify_tools_changed()` 호출은 도구 목록 변경 알림을 요청한 모든 스트림에 전달됩니다. 이 알림을 받은 클라이언트는 `tools/list`를 다시 호출하고, 이제 `sprint_report`를 볼 수 있습니다.
* 같은 계열의 메서드로 `notify_prompts_changed()`와 `notify_resources_changed()`가 있습니다.
* 구독자가 없으면 하는 일도 없습니다. 유휴 상태인 서버에 발행하면 아무 일도 일어나지 않으므로 누가 수신 중인지 확인할 필요가 없습니다. 무엇이 바뀌었는지만 알리면 됩니다.

[기능을 끄지](#turning-it-off) 않는 한 `MCPServer`가 `subscriptions/listen`을 알아서 처리합니다. 프로토콜상 의무(첫 프레임으로 확인 응답 보내기, 스트림별 필터링, 모든 프레임에 구독 ID 붙이기)는 SDK의 몫입니다.

!!! check
    필터에 `board://sprint`를 지정한 스트림에서 `complete_task` 실행 후 실제로 주고받는 메시지는 다음과 같습니다.

    ```json
    {"method": "notifications/subscriptions/acknowledged",
     "params": {"notifications": {"resourceSubscriptions": ["board://sprint"]}, "_meta": {"io.modelcontextprotocol/subscriptionId": "listen-1"}}}

    {"method": "notifications/resources/updated",
     "params": {"uri": "board://sprint", "_meta": {"io.modelcontextprotocol/subscriptionId": "listen-1"}}}
    ```

    업데이트에 보드 자체는 담기지 **않는다는** 점에 주목하세요. 모든 프레임의 `_meta`에는 listen 요청의 JSON-RPC ID가 들어 있고, 이 ID가 곧 구독 ID입니다. ID는 클라이언트가 생성합니다. Python `Client`는 `"listen-1"` 같은 문자열을 사용하며, 다른 클라이언트는 정수를 사용할 수 있습니다.

## 요청한 것만 전달 {#only-what-was-asked-for}

필터는 계약입니다. 도구 목록 변경과 리소스 URI 하나를 요청한 스트림은 그 두 종류만 받습니다. 프롬프트 변경을 발행해도 이 스트림에는 아무것도 오지 않습니다.

`MCPServer`는 리소스 URI 문자열이 정확히 일치하는지 비교하므로, `board://sprint`를 지정한 스트림은 `board://sprint/tasks/1`의 알림을 받지 않습니다. 사양에 따르면 서버는 구독된 URI의 하위 리소스에서 일어난 변경도 알릴 수 있습니다. `MCPServer`는 그렇게 하지 않지만, 클라이언트는 이런 알림이 올 수 있다고 가정하고 만들어져 있습니다.

스트림은 다음 두 가지가 **아닙니다**.

* **재생 로그가 아닙니다.** 끊어진 스트림은 그대로 사라지고, 아무도 연결되어 있지 않을 때 발행된 이벤트는 큐에 쌓이지 않습니다. 클라이언트는 수신을 다시 시작하고 데이터를 다시 가져옵니다.
* **2025-11-25 이하 버전의 경로가 아닙니다.** `resources/subscribe`를 호출한 클라이언트는 `ctx.session.send_resource_updated(uri)` 호출로 지원합니다. `notify_*` 메서드는 `subscriptions/listen` 스트림에만 알림을 전달합니다.

## 지켜볼 수 있는 호출자 정하기 {#deciding-who-may-watch}

기본적으로 요청된 종류와 URI는 모두 수락됩니다. 즉, 어떤 호출자든 서버가 발행하는 모든 URI를 지켜볼 수 있습니다. 읽는 동작이 없으므로 읽기 핸들러도 거치지 않습니다. `files://{name}` 핸들러라면 거부했을 호출자도 `files://payroll.csv`에 스트림을 열어 파일이 바뀌었다는 사실과 그 시점을 알 수 있습니다. 내용은 절대 알 수 없고, 무엇이 존재하는지 탐색할 수도 없습니다. 알 수 없는 URI도 똑같이 수락되고 알림만 발생하지 않기 때문입니다. 범위는 좁아도 실제로 존재하는 위험이므로, 멀티테넌트 서버에서 사용자별 URI를 발행하기 전에 접근을 제어하세요.

접근 제어는 미들웨어로 합니다. 미들웨어는 SDK가 확인 응답을 보내기 전에 `subscriptions/listen` 요청을 살펴보고, 호출자가 읽을 권한이 없는 항목을 하나라도 요청하면 거부합니다.

```python title="server.py" hl_lines="19-26 29"
--8<-- "docs_src/subscriptions/tutorial006.py"
```

* `ctx.params`는 가공되지 않은 요청이므로, 미들웨어가 직접 검증해 `SubscriptionsListenRequestParams`로 만든 다음 클라이언트가 요청한 필터를 읽습니다.
* 거부하려면 `call_next(ctx)` 전에 `MCPError`를 발생시킵니다. 클라이언트는 스트림 없이 그 오류만 받고, 연결은 계속 유지됩니다. 거부 응답으로 어떤 URI가 보호되는지 드러나지 않도록, URI를 언급하지 않는 동일한 메시지를 사용하세요.
* `can_access(user, uri)` 하나로 두 경우를 모두 판단합니다. 리소스 핸들러는 `resources/read`에서, 미들웨어는 `subscriptions/listen`에서 이 함수를 호출합니다. 테이블을 데이터베이스나 RBAC 시스템으로 바꿔도 양쪽의 판단은 계속 일치합니다.
* 이 결정은 스트림이 끝날 때까지 유지됩니다. 스트림이 열려 있는 동안 호출자의 권한이 바뀔 수 있다면 [개별 알림도 검사하세요](../advanced/middleware.md#stopping-notifications-when-a-user-loses-access). 호출자의 토큰이 만료되면 연결을 종료하세요.

미들웨어가 그 밖에 무엇을 감싸는지, 왜 잠정적이라고 표시되어 있는지를 포함한 전체 계약은 **[미들웨어](../advanced/middleware.md)**에서 확인하세요.

## 클라이언트 쪽 {#the-client-end}

다음은 스트림 반대편에서 보드를 지켜보는 클라이언트입니다.

```python title="client.py" hl_lines="15"
--8<-- "docs_src/subscriptions/tutorial003.py"
```

`client.listen(...)`에 진입하면 요청을 보내고 서버의 확인 응답을 기다리므로, 블록이 시작될 때는 스트림이 이미 동작 중입니다. 타입이 지정된 각 이벤트는 데이터를 다시 가져오라는 신호일 뿐 페이로드가 아닙니다. 한 화면에 담긴 이 내용이 계약의 전부입니다. 메인 흐름과 나란히 지켜보기, 스트림 종료, 다시 수신하기 등 클라이언트 쪽의 나머지 내용은 별도의 페이지에서 다룹니다. **클라이언트** 섹션의 **[구독](../client/subscriptions.md)**을 참고하세요.

## 여러 프로세스로 확장하기 {#scaling-past-one-process}

발행한 이벤트는 핸들러에서 `SubscriptionBus`를 거쳐 열린 스트림으로 전달됩니다. 기본값은 인메모리 버스로, 프로세스 하나와 그 안의 모든 스트림을 담당합니다. 로드 밸런서 뒤에서 레플리카를 실행하기 전까지는 이 방식이 적합합니다. 레플리카를 실행하면 클라이언트의 스트림이 한 레플리카에 고정되는데, 다른 레플리카에서 발행한 이벤트도 그 스트림에 도달해야 하기 때문입니다.

기본 버스는 레플리카마다 따로 있으므로 이벤트가 도달할 수 없습니다.

```mermaid
flowchart LR
    client[Client] --> lb[Load balancer]
    lb --> stream
    lb ~~~~ gap
    lb --> tool
    subgraph B [Replica B]
        tool[tools/call] -- publishes --> busB[(bus B)]
    end
    gap[(no shared bus)]
    subgraph A [Replica A]
        stream[listen stream] -- subscribed --> busA[(bus A)]
    end
    style A fill:none
    style B fill:none
    style gap fill:none,stroke-dasharray:4 4
```

오류는 나지 않습니다. 호출은 성공하고, 스트림에는 아무것도 오지 않습니다. 따라서 로드 밸런서 뒤에서는 둘 중 하나를 선택하세요.

* **변경 알림이 필요한 경우.** 아래와 같이 모든 레플리카에 같은 버스를 제공하세요.
* **필요 없는 경우.** [변경 알림을 끄세요](#turning-it-off). 그러면 받지 못할 이벤트를 클라이언트에 약속하는 일도, 클라이언트가 그 이벤트를 기다리며 스트림을 열어 두는 일도 없습니다.

공유 버스는 직접 구현합니다. 사용하는 pub/sub 백엔드 위에 메서드 두 개를 작성하면 됩니다.

```python
from collections.abc import Callable

from redis.asyncio import Redis

from mcp.server.mcpserver import MCPServer
from mcp.server.subscriptions import ServerEvent  # SubscriptionBus is a Protocol: no base class


class RedisSubscriptionBus:
    def __init__(self, redis: Redis) -> None:
        self._redis = redis
        self._listeners: dict[object, Callable[[ServerEvent], None]] = {}

    async def publish(self, event: ServerEvent) -> None:
        await self._redis.publish("mcp-events", encode(event))  # to every replica

    def subscribe(self, listener: Callable[[ServerEvent], None]) -> Callable[[], None]:
        token = object()
        self._listeners[token] = listener

        def unsubscribe() -> None:
            self._listeners.pop(token, None)

        return unsubscribe


mcp = MCPServer("Sprint Board", subscriptions=RedisSubscriptionBus(redis))
```

`encode`는 직접 작성하며, 각 레플리카에서 실행할 읽기 태스크도 마찬가지입니다. 이 태스크는 도착한 메시지를 디코딩하고 등록된 모든 리스너를 호출합니다. 리스너는 동기 방식이고, 예외를 발생시켜서는 안 되며, 서버의 이벤트 루프에서 실행됩니다.

버스는 타입이 지정된 `ServerEvent` 값(작은 데이터 클래스 네 가지)만 전달하며, JSON-RPC는 전달하지 않습니다. 식별자 붙이기, 필터링, 스트림 생명 주기는 SDK가 담당하므로 버스 구현이 프로토콜을 깨뜨릴 수 없습니다. 버스는 프로세스 사이에서 이벤트를 옮길 수 있을 뿐입니다.

요청 바깥에서 발행하려면 버스를 직접 생성해 참조를 보관하세요. 아무것도 전달하지 않으면 `MCPServer`가 내부에서 버스를 만들며, 이 버스는 외부에 노출하지 않습니다.

```python
from mcp.server.subscriptions import InMemorySubscriptionBus, ToolsListChanged

bus = InMemorySubscriptionBus()
mcp = MCPServer("Sprint Board", subscriptions=bus)


async def tools_reloaded() -> None:
    await bus.publish(ToolsListChanged())  # from a lifespan task, a webhook, anywhere
```

## 구독 끄기 {#turning-it-off}

카탈로그가 전혀 바뀌지 않는 서버는 발행할 것이 없습니다. 서버를 만들 때 이를 명시하세요.

```python title="server.py" hl_lines="3"
--8<-- "docs_src/subscriptions/tutorial007.py"
```

* `2026-07-28` 클라이언트에 변경 알림을 지원한다고 알리지 않으며, `subscriptions/listen` 요청에는 열린 스트림 대신 *Method not found* 오류가 반환됩니다.
* `ctx.notify_*` 메서드는 여전히 동작하되 어디에도 알림을 전달하지 않으므로, 핸들러는 바꿀 필요가 없습니다.
* 이전 프로토콜 버전을 사용하는 클라이언트에는 아무 차이가 없습니다.

열린 스트림은 끝나지 않는 요청이므로, 요청 지속 시간에 따라 과금하는 호스트에서도 이 설정이 중요합니다.

## 저수준 구성 {#the-low-level-composition}

저수준 `Server`에는 미리 연결된 것이 전혀 없으며, 같은 구성 요소를 세 줄로 조립할 수 있습니다.

```python title="server.py" hl_lines="8-9 47"
--8<-- "docs_src/subscriptions/tutorial002.py"
```

* 버스를 직접 관리하므로 `await bus.publish(ResourceUpdated(uri=...))`처럼 버스에 바로 발행합니다. 버스는 핸들러가 접근할 수 있는 곳에 두세요. 여기서는 모듈 스코프에 두었고, 더 큰 앱에서는 lifespan에 두면 됩니다.
* `ListenHandler(bus)`는 `MCPServer`가 등록하는 것과 같은 핸들러이고, `on_subscriptions_listen=` 매개변수는 평범한 핸들러 슬롯입니다. 동작을 바꾸려고 이 슬롯에 직접 만든 콜러블을 넣으면 사양상의 의무도 직접 지게 됩니다. 확인 응답을 먼저 보내고, 모든 프레임에 구독 ID를 붙여야 하며, 필터에 없는 것은 전달해서는 안 됩니다.
* `ListenHandler.close()`는 열린 스트림을 모두 정상적으로 종료합니다. 각 스트림은 마지막 프레임으로 listen 요청의 결과를 받는데, 이는 사양에서 서버가 의도적으로 구독을 끝냈음을 나타내는 방식입니다. 이 메서드는 스트림이 플러시를 마치기 전에 반환되므로, 트랜스포트를 종료하기 전에 잠시 기다리세요. 이 메서드를 호출하지 않으면 스트림은 클라이언트가 연결을 끊을 때 끝납니다.

## 요약 {#recap}

* 클라이언트는 `subscriptions/listen` 요청 하나로 구독을 시작하며, 그 응답이 곧 스트림입니다. 이 요청을 처리하는 기능은 내장되어 있습니다.
* `ctx.notify_*` 메서드로 발행하면 식별자 붙이기, 필터링, 생명 주기 관리는 SDK가 처리합니다.
* 이벤트는 페이로드가 아니라 신호입니다. 양쪽 모두 데이터를 다시 가져옵니다.
* 클라이언트 쪽에서는 `async with client.listen(...)` 구문을 사용합니다. 자세한 내용은 **클라이언트** 섹션의 **[구독](../client/subscriptions.md)**에서 확인하세요.
* 저수준 `Server`에서는 같은 구성 요소인 버스, `ListenHandler(bus)`, `on_subscriptions_listen` 슬롯을 직접 조립합니다.
* 수평 확장하려면 메서드 두 개로 이루어진 `SubscriptionBus`를 구현해 `MCPServer(subscriptions=...)` 형태로 전달합니다.
* 발행할 것이 없거나 레플리카 사이에 공유 버스가 없을 때 `MCPServer(subscriptions=False)`로 설정하면, 변경 알림을 지원한다고 알리지 않고 스트림도 열어 두지 않습니다.

레플리카가 하나든 스무 개든, 이 모든 것을 처리하는 서버를 실행하는 방법은 **[배포와 확장](../run/deploy.md)**에서 확인하세요.
