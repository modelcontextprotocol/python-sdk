---
translation:
  sections: [fea8d769ff9edeba, ce8e2ad42f29ef71, 0d705efb19cf99c2, 17ccf3dcf2e8574d, 2d59658a4d32e47c, 318893ad8e2e9924, 6b63ab96b34476c0]
  tool: 1
---
# 서버 실행하기 {#running-your-server}

`mcp.run()`은 서버를 시작합니다.

결정할 것은 **트랜스포트** 하나뿐입니다. 트랜스포트는 서버와 클라이언트 사이에서 바이트가 실제로 오가는 방식입니다.

## 트랜스포트 고르기 {#pick-a-transport}

| 트랜스포트 | 설명 | 사용 시점 |
|---|---|---|
| `stdio` | 호스트가 파일을 하위 프로세스로 실행하고 그 프로세스의 stdin과 stdout으로 통신합니다. | 로컬 서버에 사용합니다. 기본값입니다. |
| `streamable-http` | 포트에서 수신 대기하는 실제 HTTP 서버입니다. | 배포하는 모든 서버에 사용합니다. |
| `sse` | 예전 HTTP 트랜스포트입니다. | 사용하지 않습니다. |

!!! warning
    SSE는 2025-03-26 프로토콜 사양부터 Streamable HTTP로 대체되었습니다.
    `mcp.run(transport="sse")` 호출은 전용 옵션인 `sse_path=`, `message_path=`와 함께 여전히
    동작하지만, 아직 전환하지 않은 클라이언트를 위해 남아 있는 것입니다. 새로 만드는 코드에는 사용하지 마세요.

## `mcp.run()` {#mcprun}

```python title="server.py" hl_lines="12-13"
--8<-- "docs_src/run/tutorial001.py"
```

* `run()`은 동기 방식입니다. 서버가 실행되는 내내 블로킹합니다.
* 인자가 없으면 트랜스포트는 `stdio`입니다.
* `if __name__ == "__main__":` 아래에 두는 이유는 서버를 불러오는 쪽(`mcp dev`, `mcp run`, `mcp install`, 테스트)이 모두 이 파일을 **임포트**하기 때문입니다. 이 가드는 임포트만 했는데 서버가 실행되는 일을 막아 줍니다.

### stdio {#stdio}

설정할 것이 없습니다. 호스트가 파일을 자식 프로세스로 시작한 뒤, 그 프로세스의 stdin에 요청을 쓰고 stdout에서 응답을 읽습니다.

직접 실행해 보면 그 결과를 확인할 수 있습니다.

```console
python server.py
```

아무것도 출력되지 않고 종료되지도 않습니다. 호스트가 먼저 메시지를 보내기를 stdin에서 기다리는 중입니다.

이는 stdout이 **곧 통신 채널**이라는 뜻이기도 합니다. 실행 중에는 SDK가 통신 채널을 전용 디스크립터로 옮기고, stdout으로 **플러시된** 출력(상속받은 stdout에 하위 프로세스가 쓰는 내용, 플러시된 `print()`)은 스트림을 손상시킬 수 없는 stderr로 돌립니다. 서버가 실행되기 **전에** stdout으로 플러시된 출력(래퍼 스크립트의 echo, 임포트 시점의 버퍼링되지 않은 print)은 여전히 통신 채널로 나가며, 버퍼에 남아 있다가 종료 시점에 인터프리터가 내보내는 `print()`도 마찬가지입니다. 실제로 필요한 출력에는 `logging` 모듈이 알맞습니다. 이 모듈의 핸들러는 레코드가 생길 때마다 바로 stderr로 플러시합니다. 자세한 내용은 **[로깅](../handlers/logging.md)**에서 확인하세요.

### 직접 해 보기 {#try-it}

```console
uv run mcp dev server.py
```

Inspector는 실제 호스트와 똑같이 동작합니다. `server.py` 파일을 하위 프로세스로 실행하고 stdio로 연결합니다.

포트는 지정한 적이 없습니다. 애초에 포트가 없습니다.

## Streamable HTTP {#streamable-http}

같은 서버를 포트에서 실행하려면 `run()`에 트랜스포트와 옵션을 지정하세요.

```python title="server.py" hl_lines="13"
--8<-- "docs_src/run/tutorial002.py"
```

이 한 줄이 Starlette 앱을 만들어 uvicorn으로 실행합니다. 클라이언트는 `http://127.0.0.1:3001/mcp`에 연결합니다.

트랜스포트마다 고유한 키워드 인자가 있으며, 모두 `run()`에 전달합니다.

* `host` / `port`: 수신 대기할 위치입니다. 기본값은 각각 `127.0.0.1`, `8000`입니다.
* `streamable_http_path`: MCP 엔드포인트의 경로입니다. 기본값은 `/mcp`입니다.
* `json_response=True`: 각 POST에 SSE 스트림 대신 JSON 본문 하나로 응답합니다. 이 본문에는 응답만 담을 수 있습니다. 따라서 요청 도중에 클라이언트를 역으로 호출하는 도구(`ctx.elicit()`, 샘플링)는 이 구간에서 `NoBackChannelError`를 발생시키고, 진행 중인 호출에 딸린 알림(`ctx.report_progress()`의 진행 상황, 호출별 로그 메시지)은 버려집니다. 호출과 무관한 알림은 별도의 `GET` 스트림으로 계속 전달됩니다.
* `json_cancel_on_disconnect=True`: `json_response=True`와 함께 사용하면 기본 SSE 모드처럼 `2026-07-28`
  클라이언트의 연결이 끊어질 때 핸들러를 취소합니다. **[취소](../handlers/cancellation.md)**를 참고하세요.
* `stateless_http=True`: 요청마다 새 트랜스포트를 만들며 세션을 추적하지 않습니다.
* `max_request_body_size`: 허용하는 요청 본문의 최대 크기(바이트)입니다. 기본값은 4MiB이며, 이보다 큰 요청은
  파싱이나 세션 생성 전에 HTTP 413을 받습니다. 정상적인 MCP 메시지가 이 크기를
  넘을 때만 값을 늘리세요.
* `session_idle_timeout`: 진행 중인 작업이 없는 레거시 세션을 서버가 닫기까지
  기다리는 시간(초)입니다. 기본값은 1800입니다. `None`으로 설정하면 비활성화됩니다.
  [세션 수명과 제한](legacy-clients.md#session-lifetime-and-limits)을 참고하세요.
* `max_sessions`: 프로세스 하나가 동시에 유지하는 레거시 세션 수입니다. 기본값은 10,000입니다. `None`으로
  설정하면 제한이 없어집니다. 같은 절에서 다룹니다.
* `event_store`, `retry_interval`, `transport_security`: 재개 기능과 DNS 리바인딩 방어에 쓰입니다. localhost가 아닌 곳에 배포하기 전까지는 미뤄 두어도 됩니다. `transport_security`는 **[배포와 확장](deploy.md)**에서 다룹니다.

!!! warning
    트랜스포트 옵션은 `MCPServer(...)`가 **아니라** `run()`에 전달합니다. 생성자는 이름, 버전, 지침처럼
    서버가 **무엇인지**를 나타냅니다. `run()`은 서버를 어떻게 실행하는지를 나타냅니다. 둘을
    바꿔 쓰면 MCP가 관여하기도 전에 Python이 오류를 냅니다.

    ```text
    TypeError: MCPServer.__init__() got an unexpected keyword argument 'port'
    ```

`run()`은 간편한 방법입니다. 그 이상이 필요해지면(기존 앱 안에 서버 마운트, 한 프로세스에서 서버 두 개 실행, 브라우저 클라이언트용 CORS) ASGI 앱을 직접 만들어 원하는 ASGI 호스트에 넘기면 됩니다. 이 방법은 **[기존 앱에 추가하기](asgi.md)**에서 다룹니다.

## 서버 설정 {#server-settings}

실행에 관한 설정 중 두 가지는 트랜스포트와 관계가 없습니다. 이 설정은 생성자 인자입니다.

```python title="server.py" hl_lines="3"
--8<-- "docs_src/run/tutorial003.py"
```

* `log_level`: `MCPServer(...)`가 생성되는 순간 `logging.basicConfig()`에 전달됩니다. 이 함수는 **루트** 로거를 설정하므로 SDK의 로거뿐 아니라 직접 만든 로거의 레벨도 함께 정해집니다. 기본값은 `"INFO"`입니다. 로깅을 직접 설정하려면 `None`을 전달하세요(**[로깅](../handlers/logging.md#the-level)** 참고).
* `debug`: HTTP 트랜스포트가 만드는 Starlette 앱에 전달됩니다. 기본값은 `False`입니다.

두 값 모두 `mcp.settings`에 저장되며, 런타임에 다시 읽을 수 있습니다.

## `mcp` 명령 {#the-mcp-command}

`[cli]` extra는 지금까지 살펴본 기능을 감싼 작은 명령줄 도구를 설치합니다.

`mcp dev`는 **MCP Inspector**에서 서버를 실행합니다.

```console
uv run mcp dev server.py
uv run mcp dev server.py --with pandas --with numpy
uv run mcp dev server.py --with-editable .
```

`--with` 옵션은 이 명령이 만드는 환경에 패키지를 추가하고, `--with-editable` 옵션은 직접 만든 패키지를 그 환경에 설치합니다. Inspector는 Node.js 앱이므로 `PATH`에 `npx`가 있어야 합니다.

`mcp run`은 파일을 임포트하고 서버 객체(모듈 수준의 `mcp`, `server` 또는 `app`)를 찾아 그 객체의 `run()`을 호출합니다.

```console
uv run mcp run server.py
uv run mcp run server.py:bookshop
```

객체 이름이 `mcp`, `server`, `app`이 아닐 때는 `:` 접미사로 이름을 지정합니다.

여기서는 `if __name__ == "__main__":` 블록이 전혀 실행되지 않습니다. `mcp run`이 `run()`을 직접 호출하며, 이때 전달하는 옵션은 `--transport`뿐입니다.

`mcp install`은 서버를 **Claude Desktop**에 등록해 앱이 서버를 대신 실행하도록 합니다.

```console
uv run mcp install server.py --name "Bookshop"
uv run mcp install server.py -v API_KEY=abc123 -f .env
```

`-v KEY=VALUE` 옵션과 `-f .env` 옵션은 등록 항목에 환경 변수를 기록합니다. Claude Desktop은 서버를 별도의 프로세스에서 시작합니다. 셸의 환경은 그 프로세스에 전달되지 않습니다.

`mcp install`이 지원하는 호스트는 Claude Desktop뿐입니다. 다른 호스트(Claude Code, Cursor, VS Code)는 모두 각자의 설정 파일에 같은 실행 명령을 넣으면 되며, 호스트별 방법은 **[실제 호스트에 연결하기](../get-started/real-host.md)**에 나와 있습니다.

`mcp version`은 설치된 SDK 버전을 출력합니다.

!!! tip
    `mcp dev`와 `mcp run`은 `MCPServer`만 인식합니다. 저수준 `Server`로 만든 서버는
    직접 실행합니다. **[저수준 Server](../advanced/low-level-server.md)**를 참고하세요.

## 요약 {#recap}

* **트랜스포트**는 바이트가 서버에 도달하는 방식입니다. 로컬 하위 프로세스에는 `stdio`를, 포트에는 `streamable-http`를 사용합니다. SSE는 대체되었습니다.
* 트랜스포트는 `mcp.run()`에서 고릅니다. 인자가 없으면 `stdio`이며, 이 호출은 블로킹합니다.
* 모든 트랜스포트 옵션(`host`, `port`, `streamable_http_path` 등)은 `MCPServer(...)`가 아니라 항상 `run()`의 인자입니다.
* `run()`은 `if __name__ == "__main__":` 아래에 두세요. 서버를 불러오는 쪽은 모두 파일을 먼저 임포트합니다.
* `log_level=`과 `debug=`는 생성자 인자이며 `mcp.settings`에 저장됩니다.
* Inspector에는 `mcp dev`, 파일 실행에는 `mcp run`, Claude Desktop에는 `mcp install`, 버전 확인에는 `mcp version`을 사용합니다.
* 트랜스포트가 달라져도 서버 **자체**는 바뀌지 않습니다. 이 페이지의 세 파일은 모두 똑같은 도구를 노출합니다.

`run()`만으로 부족하다면(이미 있는 앱 안에 서버를 넣는 경우) **[기존 앱에 추가하기](asgi.md)**를 참고하세요. 실제 호스트 이름과 여러 워커를 사용하는 방법은 **[배포와 확장](deploy.md)**에서 다룹니다. 일부 클라이언트가 아직 2025-11-25 이하 버전의 사양을 사용한다면 **[레거시 클라이언트 지원](legacy-clients.md)**에 반가운 소식이 있습니다.
