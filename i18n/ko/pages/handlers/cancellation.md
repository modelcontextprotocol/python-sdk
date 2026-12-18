---
translation:
  sections: [07968345fdc0b84e, 4ea8416db9efa0dc, 336a7b4c5d0a4578, c6d338e9b9509bef, 19f961d60f3f6840]
  tool: 1
---
# 취소 {#cancellation}

클라이언트는 호출을 포기할 수 있습니다. 사용자가 중지를 누르거나 제한 시간이 지난 경우입니다.

이때 SDK는 **핸들러를 취소합니다**. 핸들러가 대기 중인 `await`에서 예외가 발생해 함수를 빠져나오며, 무엇을 반환하든 전송되지 않습니다. 대부분의 핸들러는 따로 대응할 필요가 없습니다.

대응이 필요한 핸들러는 두 종류입니다. 정리할 것이 있는 핸들러와 일반 `def`로 작성한 핸들러입니다.

## `async def` 도구에서 정리하기 {#clean-up-in-an-async-def-tool}

정리 코드는 `finally`에 넣으세요.

```python title="server.py" hl_lines="23 26-28"
--8<-- "docs_src/cancellation/tutorial001.py"
```

* 도구가 값을 반환하든, 예외를 발생시키든, 취소되든 `finally`는 항상 실행됩니다.
* `await`를 써야 하는 정리 코드에는 `shield=True` 설정이 필요합니다. 취소된 핸들러에서는 이후의 모든 `await`에서도 예외가 발생하므로, 이렇게 보호하지 않으면 `release_hold`는 첫 줄에서 멈춥니다.
* 보호된 블록은 무엇으로도 취소할 수 없으므로 제한 시간을 두세요. 여기서는 `5`초입니다.

!!! tip
    `except`가 아니라 `finally`를 사용하세요. 정리가 끝난 뒤에도 취소는 계속 상위로 전파되어야 하는데,
    `finally`를 쓰면 그대로 전파됩니다.

## 일반 `def` 도구에서 일찍 멈추기 {#stop-early-in-a-plain-def-tool}

일반 `def` 도구는 스레드에서 실행되며, 스레드는 외부에서 중단할 방법이 없습니다. 도구가 취소 여부를 직접 확인해야 합니다.

```python title="server.py" hl_lines="22 25-26"
--8<-- "docs_src/cancellation/tutorial002.py"
```

* `anyio.from_thread.check_cancelled()` 함수는 호출이 유효한 동안에는 아무 일도 하지 않고, 호출이 취소된 뒤에는 예외를 발생시킵니다. 작업 단위 사이마다 이 함수를 호출하세요.
* 여기서도 정리 코드는 `finally`에 넣습니다. 스레드에서는 비동기로 대기하는 코드가 없으므로 보호할 필요가 없습니다.
* 취소 여부를 확인하지 않는 `def` 도구는 끝까지 실행되고, 결과는 버려집니다.

## 적용 범위 {#where-it-applies}

프롬프트 함수와 리소스 함수도 도구와 똑같이 취소됩니다.

취소는 stdio와 Streamable HTTP에서 동일하게 동작합니다. 이 SDK의 `Client`에서 호출을 포기한다는 것은 `call_tool`을 기다리는 태스크를 취소하거나, 해당 호출의 `read_timeout_seconds`가 만료되도록 둔다는 뜻입니다.

!!! warning
    핸들러에 취소가 전달되지 않게 하는 Streamable HTTP 옵션이 두 가지 있습니다. `2026-07-28` 연결의
    `json_response=True` 옵션과 레거시 연결의 `stateless_http=True` 옵션입니다. 이 경우 클라이언트가
    무엇을 하든 핸들러는 끝까지 실행됩니다.

JSON 응답을 유지하면서 취소도 되게 하려면 `json_cancel_on_disconnect=True` 옵션을 추가하세요.

```python
mcp.run(transport="streamable-http", json_response=True, json_cancel_on_disconnect=True)
```

## 요약 {#recap}

* 클라이언트가 호출을 포기하면 SDK는 도구, 프롬프트, 리소스 구분 없이 핸들러를 취소합니다.
* `async def`: `finally`에서 정리하고, 비동기로 대기하는 정리 코드는 `anyio.move_on_after(seconds, shield=True)` 안에 넣으세요.
* 일반 `def`: 작업 단위 사이마다 `anyio.from_thread.check_cancelled()` 함수를 호출하세요. 그러지 않으면 도구가 끝까지 실행됩니다. 정리는 `finally`만으로 충분합니다.
* `json_response=True`(최신 연결) 옵션과 `stateless_http=True`(레거시 연결) 옵션은 취소를 끕니다. 최신 연결에서는 `json_cancel_on_disconnect=True` 옵션으로 다시 켤 수 있습니다.

진행 상황과 취소는 실행 중인 도구와 **호출자** 사이에서 오갑니다. 도구가 **서버 운영자**를 위해 남기는 로그는 별도의 채널이며, **[로깅](logging.md)**에서 다룹니다.
