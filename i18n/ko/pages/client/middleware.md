---
translation:
  sections: [a44904076ac54679, b82249c9c882e37a, a7422f48bdb124b6, 0dd44fa998d6fb6d, 2b0059a0560667d5, 64a2f2f450577faa, 6c1e542cf5e91956]
  tool: 1
---
# 클라이언트 미들웨어 {#client-middleware}

**클라이언트 미들웨어**는 `Client`가 보내는 요청과 알림을 감싸는 비동기 함수입니다. 모든 호출을 로그로 남기거나 승인하거나 재시도할 때 사용하세요. 에이전트 프레임워크가 이 클라이언트로 보내는 호출에도 적용됩니다.

MCP 메시지를 대상으로 하므로 어떤 트랜스포트에서든 똑같이 동작합니다. HTTP 헤더를 설정하려면 **[클라이언트 트랜스포트](transports.md#bring-your-own-httpx2asyncclient)**를 참고하세요. 서버 쪽 내용은 **[미들웨어](../advanced/middleware.md)**를 참고하세요.

!!! warning
    미들웨어는 **잠정적인** 기능입니다. 2.x 마이너 릴리스에서 바뀔 수 있습니다.

## 모든 요청에 대화 ID 담아 보내기 {#sending-a-conversation-id-with-every-request}

각 요청이 어느 대화에서 왔는지 서버 로그에 표시하고 싶다고 가정하겠습니다. 호출할 때마다 `meta=` 인자를 전달하는 대신 미들웨어에서 ID를 추가하세요.

```python title="client.py" hl_lines="12-14 18-19"
--8<-- "docs_src/client_middleware/tutorial001.py"
```

* `message.with_meta(...)`는 해당 `_meta` 항목이 설정된 메시지 복사본을 반환합니다. 서버의 도구는 이 항목을 `ctx.request_context.meta`에서 읽습니다.
* `call_next(message)`는 메시지를 보내고 결과를 `dict`로 반환합니다. 서버가 오류로 응답하면 `call_next`가 `MCPError`를 발생시킵니다.
* 미들웨어는 호출한 태스크의 컨텍스트 변수를 볼 수 있으므로, 여러 대화가 동시에 진행되어도 각자의 ID를 보냅니다.

값을 `None`으로 지정하면 항목이 제거됩니다. SDK가 추가하는 항목도 마찬가지여서, 예를 들어 서드파티 서버에 보내고 싶지 않은 `traceparent`를 제거할 수 있습니다.

## 도구 실행 전에 사용자에게 묻기 {#asking-the-user-before-a-tool-runs}

호출할 도구를 모델이 고를 때는 사용자가 거부할 수 있게 하는 것이 좋습니다. 다음 미들웨어는 검색은 그대로 통과시키고, 그 밖의 도구는 모두 실행 여부를 묻습니다.

```python title="client.py" hl_lines="19-25 29"
--8<-- "docs_src/client_middleware/tutorial002.py"
```

```text
Run 'order_book' with {'title': 'Dune'}? [y/N]
```

* `message`에는 `method`와 `params`가 있으며, 필드 이름은 실제로 주고받는 메시지에서 쓰는 이름과 같습니다.
* 사용자가 거부하면 `ask_first`가 `call_next`를 호출하지 않으므로 서버는 요청을 아예 받지 않습니다. `call_tool`은 오류 결과를 반환하고, 모델은 이 결과로 무슨 일이 있었는지 알 수 있습니다.
* 사용자가 인자를 수정할 수 있게 하려면 `call_next`에 `dataclasses.replace(message, params=...)`를 전달하세요.
* [다중 왕복 요청](../handlers/multi-round-trip.md)은 왕복할 때마다 미들웨어를 거치므로, 사용자에게도 왕복마다 한 번씩 묻습니다.

## 네트워크 오류 후 재시도하기 {#retrying-after-a-network-error}

Streamable HTTP에서는 연결이 끊기거나 거부되어 요청이 실패할 수 있습니다. 요청을 다시 보내려면 `call_next`를 다시 호출하세요.

```python title="client.py" hl_lines="18-25 30"
--8<-- "docs_src/client_middleware/tutorial003.py"
```

* [`keep_open_on_network_error=True`](index.md#network-errors)를 전달하세요. 이 옵션이 없으면 미들웨어가 재시도하기도 전에 네트워크 오류로 클라이언트 전체가 닫힐 수 있습니다.
* 반복해도 안전한 요청만 재시도하세요. 연결이 끊기기 전에 서버가 이미 도구를 실행했을 수도 있으므로, `order_book`을 재시도하면 책이 두 권 주문될 수 있습니다.
* `subscriptions/listen`은 재시도하지 마세요. 구독자가 이벤트를 놓쳤다는 사실을 알 수 없기 때문입니다.

목록의 첫 번째 미들웨어가 가장 바깥쪽에 있어서, 요청은 가장 먼저 받고 결과는 가장 나중에 받습니다. `middleware=[ask_first, retry]`로 설정하면 재시도할 때 사용자에게 다시 묻지 않습니다. 전체 단계는 **[미들웨어 순서](../advanced/extension-points.md#middleware-order)**에 나와 있습니다.

## 캐싱 {#caching}

결과가 **[캐시](caching.md)**에서 반환되는 호출은 미들웨어를 실행하지 않습니다. 그래서 직접 추가했든 확장이 추가했든 미들웨어가 하나라도 있으면 캐시는 기본적으로 꺼집니다.

캐시를 켜려면 `cache=CacheConfig()`를 전달하세요. `retry`와 함께 쓰면 안전하지만, 동일한 호출이 서로 다른 결과를 반환하게 만드는 미들웨어와 함께 쓰면 안전하지 않습니다. 예를 들어 미들웨어가 현재 사용자 정보를 추가하면, 한 사용자가 다른 사용자의 캐시된 결과를 받을 수 있습니다.

## 서버에서 오는 알림 필터링하기 {#filtering-notifications-from-the-server}

클라이언트가 **받는** 알림을 읽으려면 **[콜백](callbacks.md)**을 사용하세요. 콜백, 구독, 캐시에 도달하기 전에 알림을 변경하거나 버리려면 `middleware` 목록에 `NotificationFilter(fn)`을 추가하세요.

`fn`은 `message`를 받는 일반 `def` 함수입니다. 메시지를 전달하려면 그 메시지나 변경한 복사본을 반환하세요. 버리려면 `None`을 반환하세요.

## 요약 {#recap}

* 클라이언트 미들웨어는 `async (message, call_next) -> result` 형태이며, `Client(middleware=[...])`로 전달합니다.
* `message.with_meta(...)`는 `_meta` 항목을 추가, 변경, 제거합니다.
* 요청이 전송되지 않게 하려면 직접 만든 결과를 반환하세요. 요청을 재시도하려면 `call_next`를 다시 호출하세요.
* 미들웨어가 있는 클라이언트는 `CacheConfig`를 전달한 경우에만 캐시를 사용합니다.
* `NotificationFilter(fn)`은 서버에서 오는 알림을 변경하거나 버립니다.
