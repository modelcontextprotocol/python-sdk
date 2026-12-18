---
translation:
  sections: [4c1dea378b2b1bf7, 01262a123ad9501d, 429db5b574a2ac08, e2d0d273fbd2d74b, 64ab0331e868f3d4, 6c8878ce2d1f6d56, 55bf58577cc512cc, d1337ebb3de71db1, c7e581242422e076]
  tool: 1
---
# 지원 중단 예정 기능 {#deprecated-features}

2026-07-28 사양부터 다섯 가지 기능이 정리 대상이 됩니다. SDK는 여전히 다섯 가지를 모두 구현하고 있으며, 이제 모두 **지원 중단 예정 경고**를 표시합니다. 이와 별개로 SDK 수준에서 지원 중단 예정(deprecated)인 항목도 몇 가지 있으며, [페이지 끝부분](#deprecated-sdk-helpers)에 나와 있습니다.

아래 표에는 지원 중단 예정인 각 기능과 사라지는 이유, 대신 사용할 방법을 정리했습니다.

## 지원 중단 예정 항목 {#what-is-deprecated}

| 지원 중단 예정 | 이유 | 대체 방법 |
|---|---|---|
| **루트**: `ctx.session.list_roots()`, `client.send_roots_list_changed()`, `Client(...)`에 전달하는 `list_roots_callback=` | [SEP-2577](https://github.com/modelcontextprotocol/modelcontextprotocol/pull/2577)에 따라 이 지원 기능이 단계적으로 사라집니다. | 경로를 일반 도구 인자나 리소스 URI로 받거나, `InputRequiredResult`에 `ListRootsRequest`를 담으세요(**[다중 왕복 요청](handlers/multi-round-trip.md)** 참고). |
| **서버가 시작하는 샘플링**: `ctx.session.create_message()`, `Client(...)`에 전달하는 `sampling_callback=` | SEP-2577에 따라 이 지원 기능이 단계적으로 사라집니다. | `InputRequiredResult`를 반환해 클라이언트가 호출을 재시도하게 하세요(**[다중 왕복 요청](handlers/multi-round-trip.md)** 참고). |
| **프로토콜 로깅**: `ctx.log()`, `ctx.debug()`, `ctx.info()`, `ctx.warning()`, `ctx.error()`, `ctx.session.send_log_message()`, `client.set_logging_level()` | SEP-2577에 따라 이 지원 기능이 단계적으로 사라집니다. 프로토콜 안에는 대체 수단이 없습니다. | 평범한 `import logging`으로 stderr에 기록하세요(**[로깅](handlers/logging.md)** 참고). |
| **`ping`**: `client.send_ping()` | 지원 중단 예정에 그치지 않고 프로토콜에서 **제거되었습니다**. 2026-07-28 사양에는 `ping` 메서드가 없습니다. | 없습니다. `mode="legacy"` 연결에서만 동작합니다. |
| **클라이언트->서버 진행 상황**: `client.send_progress_notification()` | 2026-07-28 사양부터 진행 상황은 서버->클라이언트 방향으로만 전달됩니다. | 보낼 것이 없습니다. 진행 상황은 **서버**가 `ctx.report_progress()`로 보고합니다(**[진행 상황](handlers/progress.md)** 참고). |

이 표에서 세 가지를 알 수 있습니다.

* 루트, 샘플링, 로깅은 한 묶음입니다. **SEP-2577** 제안 하나가 세 지원 기능을 한꺼번에 지원 중단 예정으로 지정합니다.
* 샘플링과 루트에는 더 근본적인 공통 문제가 있습니다. 둘 다 **서버**가 **클라이언트**에 **요청**을 보낸다는 점입니다. 2026-07-28 사양부터 이 방향의 요청은 모두 **[다중 왕복 요청](handlers/multi-round-trip.md)**으로 대체됩니다. 사라진 것은 독립적인 RPC 메서드(`sampling/createMessage`, `roots/list`, 푸시 방식의 `elicitation/create`)입니다. `CreateMessageRequest` / `ListRootsRequest` / `ElicitRequest` 페이로드 타입은 `InputRequiredResult.input_requests`에 담기는 형태로 남아 있으며, 클라이언트에서는 같은 콜백으로 전달됩니다.
* `ping`만 경우가 다릅니다. 프로토콜에서 지원 중단 예정이 된 것이 아니라 제거되었습니다. 그래도 SDK 메서드는 경고를 표시하며(메시지에는 *deprecated*가 아니라 *removed*라고 나옵니다), 2026-07-28 연결에서 호출하면 *"Method not found"* 응답이 돌아옵니다.

## 지원 중단 예정은 권고 사항 {#deprecated-is-advisory}

당장 동작을 멈추는 것은 없습니다.

위의 모든 메서드는 **2025-11-25 이하 버전**으로 협상한 세션이라면 어디서든 계속 동작합니다. 클라이언트를 `mode="legacy"`로 고정하면 2026-07-28 이전 버전과 똑같이 동작합니다. 실제로 주고받는 메시지는 달라지지 않으며 지원 기능 협상도 그대로입니다.

달라지는 점은 각 메서드가 처음 실행될 때 눈에 보이는 경고가 나온다는 것입니다.

```text
MCPDeprecationWarning: The logging capability is deprecated as of 2026-07-28 (SEP-2577).
```

`MCPDeprecationWarning`은 `DeprecationWarning`이 **아니라** `UserWarning`의 서브클래스입니다. 의도한 설계입니다. Python의 기본 필터는 `__main__`으로 직접 실행한 코드에서만 `DeprecationWarning`을 보여 줍니다. 그래서 라이브러리가 기능을 지원 중단 예정으로 지정해도 2년 동안 아무도 모르는 일이 생깁니다. 이 경고는 `-W` 플래그 없이도 어디서나 표시됩니다.

!!! warning
    실제로 메시지를 주고받는 단계에서는 "권고"로 끝나지 않습니다. 샘플링과 루트는 서버가 클라이언트에 보내는 **요청**인데,
    2026-07-28 세션에는 이런 요청을 전달할 채널이 없습니다. 2026-07-28 연결에서 도구가
    `ctx.session.create_message()`를 호출하면 경고는 그대로 발생하고, 이어서 전송이
    다음 오류와 함께 실패합니다.

    ```text
    Cannot send 'sampling/createMessage': this transport context has no back-channel
    for server-initiated requests.
    ```

    두 가지 신호가 이 순서대로 나타납니다. `MCPDeprecationWarning`은 어떤 연결에서든 메서드를
    호출하는 순간 발생합니다. 오류는 그다음 SDK가 전송을 시도할 때
    돌아옵니다. 이 두 기능은 클라이언트가 해당 콜백을 등록한 `mode="legacy"` 연결에서만
    처음부터 끝까지 동작합니다.

## 레거시 세션의 `ping` {#ping-on-a-legacy-session}

**ping**은 상대가 여전히 응답하는지 확인하려고 어느 쪽에서든 보낼 수 있는 빈 요청입니다. 2026-07-28 사양부터는 제거되었습니다([SEP-2575](https://github.com/modelcontextprotocol/modelcontextprotocol/pull/2575)). 2026-07-28 클라이언트는 요청을 보낼 때마다 서버가 살아 있음을 이미 확인하는 셈이고, 2026-07-28 서버에는 ping을 보낼 채널이 없기 때문입니다. 2025-11-25 이하 버전 세션에서는 두 SDK 메서드 모두 여전히 동작합니다. 클라이언트에서는 다음과 같이 보냅니다.

```python
async def main() -> None:
    async with Client("http://localhost:8000/mcp", mode="legacy") as client:
        await client.send_ping()  # warns; returns an EmptyResult
```

서버에서는 어느 핸들러 안에서든 다음과 같이 보냅니다.

```python
@mcp.tool()
async def check_client(ctx: Context) -> str:
    """A tool that still pings the client mid-call."""
    await ctx.session.send_ping()  # no warning; an EmptyResult while the client is connected
    return "client answered"
```

* `client.send_ping()`은 호출할 때마다 `MCPDeprecationWarning` 경고를 표시합니다. 기본(`2026-07-28`) 연결에서는 서버가 대신 `MCPError: Method not found`로 응답합니다.
* `ctx.session.send_ping()`은 경고를 표시하지 않습니다. 2026-07-28 연결에서는 서버가 시작하는 요청이 모두 그렇듯 역방향 채널이 없다는 오류가 발생합니다.
* 어느 쪽도 ping에 응답하기 위해 따로 등록하는 것은 없습니다.

## 루트 변경 알림 {#roots-change-notifications}

루트 지원 기능을 선언한 2025-11-25 이하 버전 클라이언트는 `notifications/roots/list_changed`를 보내 워크스페이스 폴더가 바뀌었다고 서버에 알릴 수 있습니다. 그러면 서버는 `roots/list`를 다시 요청합니다. 2026-07-28 사양부터 이 알림은 푸시 방식 루트 흐름의 나머지 부분과 함께 제거되었습니다. 클라이언트에서는 `list_roots_callback=` 인자(**[클라이언트 콜백](client/callbacks.md)**)를 전달하는 것이 곧 `"roots": {"listChanged": true}` 선언이며, 호출 한 번으로 그 약속을 지킬 수 있습니다.

```python
async def open_folder(client: Client, uri: str, name: str) -> None:
    """The user opened another folder: expose it through the roots callback, then tell the server."""
    workspace.append(Root(uri=FileUrl(uri), name=name))
    await client.send_roots_list_changed()
```

서버에서는 알림을 받을 핸들러를 저수준 `Server`에 전달합니다.

```python
async def roots_changed(ctx: ServerRequestContext, params: NotificationParams | None) -> None:
    """The client's roots changed: ask for the new list."""
    roots = (await ctx.session.list_roots()).roots


server = Server("Bookshop", on_roots_list_changed=roots_changed)
```

* `workspace`는 `list_roots_callback`이 반환하는 목록입니다. `client.send_roots_list_changed()`는 경고를 표시하며 `mode="legacy"` 클라이언트가 필요합니다. 2026-07-28 연결에서는 알림이 아무 표시 없이 버려집니다. 서버의 후속 `roots/list` 요청이 같은 세션으로 도착하므로 호출한 뒤에도 세션을 열어 두세요.
* `MCPServer`에는 이 알림을 받는 훅이 없습니다. 저수준 `Server`에서는 `on_roots_list_changed=` 인자로 핸들러를 등록합니다(이 역시 지원 중단 예정이며 생성 시점에 경고를 표시합니다). 알림에는 페이로드가 없으므로 핸들러는 `ctx.session.list_roots()`를 호출해 새 목록을 가져옵니다.

## 경고 끄기 {#silencing-the-warning}

새 코드에서는 끄지 마세요.

하지만 유지보수 중인 서버가 실제로 2026-07-28 이전 버전 클라이언트를 지원한다면 로그를 깔끔하게 유지할 이유가 충분합니다. 지원 중단 예정인 호출이 처음 실행되기 전에 해당 카테고리를 필터링하세요.

```python
import warnings

from mcp import MCPDeprecationWarning

warnings.filterwarnings("ignore", category=MCPDeprecationWarning)
```

이것이 API의 전부입니다. 메서드별 스위치는 없으며 필요하지도 않습니다. 카테고리를 하나로 둔 이유가 바로 한 줄로 끄고 한 줄로 다시 켜기 위해서입니다.

!!! check
    필터를 반대로 적용하면 회귀 테스트를 덤으로 얻습니다. pytest 구성의
    `filterwarnings` 설정에 `"error::mcp.MCPDeprecationWarning"`을 추가하면
    지원 중단 예정인 호출이 경고 대신 **예외를 발생시킵니다**. 아직 `ctx.info()`를 호출하는
    `old_log`라는 도구는 더 이상 테스트를 통과하지 못합니다. 호출 결과는 `Error executing tool old_log` 메시지와 함께
    `is_error=True`로 돌아오고, 캡처된 서버 로그에 원인이 나타납니다.

    ```text
    mcp.shared.exceptions.MCPDeprecationWarning: The logging capability is deprecated as of 2026-07-28 (SEP-2577).
    ```

    pytest 구성 한 줄이면, 지원 중단 예정인 호출이 코드베이스에 슬그머니 다시 들어와도
    반드시 테스트가 실패합니다.

## 지원 중단 예정 SDK 헬퍼 {#deprecated-sdk-helpers}

다음 항목은 사양 변경이 아니라, 더 나은 대체 방법이 있는 SDK 사용법일 뿐입니다. 똑같이 `MCPDeprecationWarning` 경고를 표시하며, 기존 방식은 3.0에서 제거됩니다.

| 지원 중단 예정 | 대체 방법 |
|---|---|
| `FuncMetadata.call_fn_with_arg_validation()` | `FuncMetadata.validate_arguments()`를 호출한 다음 `FuncMetadata.call_fn()`을 호출하세요. 기존 메서드는 `FuncMetadata`를 직접 다루는 코드(예를 들어 사용자 정의 `Tool` 서브클래스)에서만 호출했습니다. |
| 도구, 프롬프트, 리소스 템플릿의 `*args`나 위치 전용 매개변수, 또는 도구나 프롬프트의 `**kwargs` | SDK는 인자를 이름으로 전달하므로 각 인자를 이름이 있는 일반 매개변수로 선언하세요. `*args, **kwargs`가 데코레이터에서 비롯된 것이라면 데코레이터가 `functools.wraps`를 사용하게 하고, 도구 함수를 런타임에 생성한다면 함수의 `__signature__`를 설정하세요. 3.0에서는 등록 시점에 `InvalidSignature`가 발생합니다. |
| `validate_token_resource=` 없이 사용하는 `AuthSettings(resource_server_url=...)` | 값을 설정하세요. `True`이면 검증기가 `resource_server_url`용으로 발급되었다고 보고하지 않은 베어러 토큰을 서버가 거부하고, `False`는 검증기가 토큰의 대상(audience)을 직접 확인한다는 뜻입니다(**[인가](run/authorization.md#a-token-verifier)** 참고). 설정하지 않으면 `False`처럼 동작하며, 3.0에서는 `resource_server_url`이 설정되어 있으면 항상 `True`가 기본값이 됩니다. |
| `issuer=` 없이 사용하는 `ClientCredentialsOAuthProvider(...)` 또는 `PrivateKeyJWTOAuthProvider(...)` | 자격 증명을 발급한 인가 서버를 `issuer=` 인자로 지정하세요(**[OAuthClientProvider](client/oauth-clients.md#machine-to-machine)** 참고). 지정하지 않으면 어느 인가 서버가 자격 증명을 받을지 MCP 서버가 결정합니다. 3.0에서는 이 키워드가 필수가 됩니다. |
| `MCPServer(dependencies=...)` | 이 값은 `mcp dev`와 `mcp install`만 읽습니다. 대신 두 명령에 `--with pandas` 옵션을 전달하거나, `--with-editable .` 옵션으로 프로젝트와 의존성을 설치하세요. 서버를 공유하려면 패키지로 만드세요(**[PyPI에 게시하기](get-started/real-host.md#publish-to-pypi)** 참고). |
| MCP 서버가 스코프를 지정하지 않았을 때 OAuth 클라이언트가 인가 서버의 목록에 있는 모든 스코프를 대신 사용하는 동작 | 필요한 스코프를 이름으로 지정해 반환하는 `select_scopes=` 콜백을 전달하세요(**[OAuthClientProvider](client/oauth-clients.md#choosing-scopes)** 참고). 3.0에서는 콜백도 인가 서버의 목록을 받지 않습니다. 직접 운영하는 MCP 서버라면 대신 서버에서 `scopes_supported`와 `resource_server_url`을 설정하세요(**[인가](run/authorization.md#optional-scopes)** 참고). |

## 지원 중단 예정 OAuth provider {#deprecated-oauth-providers}

`OAuthClientProvider`를 비롯한 `mcp.client.auth`의 provider는 지원 중단 예정이며 `mcp.client.oauth`로 대체됩니다. 여전히 동작하며, 이 경우에는 지원 중단 예정 경고가 표시되지 않습니다. **[OAuthClientProvider에서 마이그레이션하기](client/oauth-migration.md)**를 참고하세요.

## 요약 {#recap}

* 2026-07-28 사양부터 **루트**, 서버가 시작하는 **샘플링**, 프로토콜 **로깅**은 지원 중단 예정이고(모두 [SEP-2577](https://github.com/modelcontextprotocol/modelcontextprotocol/pull/2577)), **진행 상황**은 서버에서 클라이언트로 가는 방향으로 제한되며, **`ping`**은 제거되었습니다.
* 대체 방법 열에 다음으로 읽을 페이지가 나와 있습니다. 샘플링과 루트는 **[다중 왕복 요청](handlers/multi-round-trip.md)**, 로깅은 **[로깅](handlers/logging.md)**, 진행 상황은 **[진행 상황](handlers/progress.md)**을 참고하세요. `ping`에는 대체 방법이 전혀 필요 없습니다.
* 지원 중단 예정은 권고 사항입니다. 실제로 주고받는 메시지는 달라지지 않고, 2026-07-28 이전 버전 세션에서는 모든 기능이 계속 동작하며, `MCPDeprecationWarning`이 눈에 보이게 표시됩니다(`UserWarning`이므로 기본적으로 켜져 있습니다).
* 샘플링과 루트에는 역방향 채널도 필요하지만 2026-07-28 세션에는 이 채널이 없습니다. 2026-07-28 연결에서는 경고를 표시한 다음 예외를 발생시킵니다.
* `warnings.filterwarnings("ignore", category=MCPDeprecationWarning)`은 카테고리 전체의 경고를 끄고, pytest의 `"error::mcp.MCPDeprecationWarning"` 설정은 경고를 테스트 실패로 바꿉니다.
* [지원 중단 예정 SDK 헬퍼](#deprecated-sdk-helpers)도 같은 규칙을 따릅니다. 지금은 경고를 표시하고, 3.0에서는 기존 방식이 제거됩니다.
* 새 코드는 이 중 어떤 기능도 기반으로 하지 않는 것이 좋습니다.

이 문서의 다른 모든 페이지는 별도의 언급이 없는 한 현재 API를 설명합니다.
