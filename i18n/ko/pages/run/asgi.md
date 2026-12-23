---
translation:
  sections: [1062ef792791488a, 4be2b831547184a9, 374b049e770385f2, b72f6947089e6de0, bc0c69a80897f11f, b172c9db7831bb31, 10394c6f16601638, cba78e052898c3f6, f06bdb541cb0b469, 6dc898ccc5a903f9]
  tool: 1
---
# 기존 앱에 추가하기 {#add-to-an-existing-app}

`mcp.run("streamable-http")` 호출은 웹 서버를 대신 시작해 줍니다. 하지만 이 방식을 원하지 않을 때도 있습니다. MCP 서버가 더 큰 웹 애플리케이션의 일부이거나, 이미 ASGI 배포 환경이 있는 경우입니다.

이런 경우를 위해 `mcp.streamable_http_app()`은 **Starlette 애플리케이션**을 반환합니다.

Starlette 앱은 ASGI 앱이므로, ASGI를 호스팅하는 환경(uvicorn, Hypercorn, 다른 Starlette, FastAPI)이라면 어디서든 MCP 서버를 호스팅할 수 있습니다.

## 앱 {#the-app}

```python title="server.py" hl_lines="12"
--8<-- "docs_src/asgi/tutorial001.py"
```

`app`은 평범한 ASGI 애플리케이션입니다. 원하는 ASGI 서버에 전달하세요.

```console
uvicorn server:app
```

MCP 엔드포인트는 `/mcp`에 있으므로 클라이언트는 `http://127.0.0.1:8000/mcp`에 연결합니다.

이 앱에는 이미 두 가지가 들어 있습니다.

* `/mcp` 라우트가 하나 있습니다. Streamable HTTP 엔드포인트입니다.
* `mcp.session_manager`를 시작하는 **lifespan**이 있습니다. 세션 매니저는 모든 활성 세션의 백그라운드 작업을 관리하는 객체입니다.

앱을 단독으로 실행하면(`uvicorn server:app`) 둘 다 신경 쓸 필요가 없습니다.

!!! tip
    `streamable_http_app()`은 `mcp.run("streamable-http", ...)` 호출과 같은 키워드 인자를 받되,
    `port`만 제외됩니다. 포트는 앱을 실행하는 쪽에서 정하기 때문입니다. `host`는 여전히 받지만 여기서는 아무것도
    바인딩하지 않습니다. 이 인자가 실제로 무엇을 제어하는지는 **[배포와 확장](deploy.md)**에서 설명합니다.
    옵션 자체는 **[서버 실행하기](index.md)**에서 다룹니다.

`mcp.sse_app()`은 이제는 대체된 SSE 트랜스포트에서 같은 역할을 합니다.

## 따로 설정하기 전까지는 localhost 전용 {#localhost-only-until-you-say-otherwise}

기본적으로 이 앱은 localhost로 오는 요청**만** 받습니다. `streamable_http_app()`은
앱이 어떤 호스트 이름으로 실행될지 알 수 없으므로, 가장 안전한 허용 목록으로 DNS 리바인딩 보호를
활성화합니다. 로컬 컴퓨터에서는 딱 맞는 설정입니다. 하지만 실제 호스트 이름으로 배포하면,
실제로 사용하는 호스트 이름의 허용 목록을 `transport_security=`에 전달하기 전까지
**모든 요청이 `421 Misdirected Request`로 거부됩니다**. 요청은 작성한 코드에
도달하지도 않습니다. 이 허용 목록을 비롯해, 동작하는 앱을 실제 호스트 이름으로 배포하는 데 필요한 모든 내용은
**[배포와 확장](deploy.md)**에서 확인하세요.

## 마운트하기 {#mounting-it}

MCP 서버가 더 큰 애플리케이션의 **일부**가 되면 앱을 `Mount` 안에 넣게 됩니다. 그리고 그 순간부터 lifespan을 직접 관리해야 합니다.

```python title="server.py" hl_lines="18-21 25-26"
--8<-- "docs_src/asgi/tutorial002.py"
```

* `Mount("/", ...)`에 기본 경로인 `/mcp`가 더해지므로 엔드포인트는 그대로 `/mcp`입니다. Starlette에서는 라우트를 순서대로 확인하고 `Mount("/")` 라우트는 **모든** 경로와 일치하므로, 직접 만든 라우트는 목록에서 그 **앞에** 둡니다. 그 뒤에 있는 라우트에는 도달할 수 없습니다.
* `lifespan` 함수는 `mcp.session_manager.run()`에 진입해 **호스트** 앱이 실행되는 내내 그 상태를 유지합니다. 다들 빠뜨리는 줄이 바로 이 줄입니다.
* `mcp.session_manager`는 `streamable_http_app()`을 호출한 **후에만** 존재합니다. 그래서 라우트는 모듈 수준에서 만들고, 매니저에는 lifespan 안에서만 접근합니다.

Starlette의 `Host` 라우트도 같은 방식으로 동작합니다. 경로 대신 호스트 이름으로 라우팅하려면 `Mount("/", ...)` 대신 `Host("mcp.example.com", ...)` 라우트를 사용하세요. lifespan 규칙은 달라지지 않으며, 트랜스포트 보안 규칙도 마찬가지입니다. `Host("mcp.example.com", ...)` 라우트는 해당 호스트 이름으로 오는 요청만 받지만, 트랜스포트 자체의 Host 허용 목록(**[배포와 확장](deploy.md)**)이 여전히 먼저 적용됩니다. 목록에 `"mcp.example.com"`이 없으면 이 라우트는 모든 요청에 `421`로 응답합니다.

!!! warning "lifespan은 호스트 앱의 책임"
    `streamable_http_app()`은 반환하는 Starlette 앱의 lifespan에 `session_manager.run()`을
    연결하지만, **마운트된 하위 애플리케이션의 lifespan은 절대 실행되지 않습니다**. 앱을 마운트하면
    이 내장 lifespan은 실행되지 않는 코드가 됩니다. 어떤 앱이든 ASGI 스택의 최상위에 있는 앱이 자체 lifespan에서
    `mcp.session_manager.run()`에 진입해야 합니다.

!!! check
    `lifespan=lifespan` 줄을 지우고 서버를 시작해 보세요. 서버는 시작됩니다. 라우팅도 됩니다.
    그런데 `/mcp`로 보낸 첫 요청이 다음 오류와 함께 실패합니다.

    ```text
    RuntimeError: Task group is not initialized. Make sure to use run().
    ```

    세션 매니저를 시작하는 방법은 매니저의 `run()`뿐입니다.

## FastAPI에 마운트하기 {#mounting-in-fastapi}

FastAPI 앱에 MCP 서버를 추가하려면 서버를 마운트하고 FastAPI의 lifespan에서 세션 매니저를 실행하세요.

```python title="server.py" hl_lines="19-22 25 33"
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from mcp.server import MCPServer

mcp = MCPServer("Notes")
notes: list[str] = []


@mcp.tool()
def add_note(text: str) -> str:
    """Save a note."""
    notes.append(text)
    return f"Saved: {text}"


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    async with mcp.session_manager.run():
        yield


app = FastAPI(lifespan=lifespan)


@app.get("/notes")
def list_notes() -> list[str]:
    return notes


app.mount("/", mcp.streamable_http_app())
```

`uvicorn server:app`으로 실행하세요. MCP 클라이언트가 `http://127.0.0.1:8000/mcp`에 연결해 `add_note`를 호출하고, `GET /notes`는 저장된 노트를 반환합니다.

* 앱에 이미 lifespan이 있다면 그 안의 `yield`를 `async with mcp.session_manager.run():`으로 감싸세요.
* `app.mount("/", ...)` 호출은 모든 경로와 일치하므로, 라우트와 라우터를 모두 추가한 **뒤에** 호출하세요.
* `/`에 마운트하면 FastAPI가 `/notes/`를 `/notes`로 리다이렉트하지 않게 되기도 합니다.

!!! warning
    마운트된 앱에는 FastAPI 의존성이 적용되지 않으므로, `FastAPI(dependencies=[...])`에 설정한 인증은
    `/mcp`를 보호하지 못합니다. 액세스 토큰을 요구하려면 **[인가](authorization.md)**를 확인하세요.

## 앱 하나에 서버 두 개 {#two-servers-one-app}

각 `MCPServer`는 자체 세션 매니저가 있는 별개의 앱입니다. 원하는 만큼 마운트하고, 하나의 호스트 lifespan에서 모든 매니저에 진입하세요.

```python title="server.py" hl_lines="27-30 35-36"
--8<-- "docs_src/asgi/tutorial003.py"
```

* `AsyncExitStack`이 두 매니저에 모두 진입합니다. 두 매니저는 함께 시작되고 역순으로 종료됩니다.
* 엔드포인트는 `/notes/mcp`와 `/tasks/mcp`입니다. 마운트 접두사에 기본 경로를 붙인 형태입니다.

## 경로 변경하기 {#changing-the-path}

끝에 붙는 `/mcp`가 바로 `streamable_http_path`입니다. `"/"` 값으로 설정하면 마운트 접두사가 그대로 전체 공개 경로가 됩니다.

```python title="server.py" hl_lines="25"
--8<-- "docs_src/asgi/tutorial004.py"
```

이제 클라이언트는 `/notes/mcp`가 아니라 `/notes/`에 연결합니다.

## 브라우저 클라이언트를 위한 CORS {#cors-for-browser-clients}

브라우저 기반 클라이언트에는 두 가지 권한이 필요합니다. MCP 요청 헤더를 **보낼** 권한과 MCP가 돌려주는 헤더를 **읽을** 권한입니다. 둘 다 호스트 앱의 CORS 설정으로 허용하며, 앞서 설명한 트랜스포트 보안 허용 목록도 이 설정과 일치해야 합니다.

```python title="server.py" hl_lines="27-30 33 35-49"
--8<-- "docs_src/asgi/tutorial005.py"
```

* 둘 중 다들 빠뜨리는 쪽이 `allow_headers`입니다. `Content-Type: application/json`과 `Mcp-*` 요청 헤더는 CORS 안전 목록에 없으므로, 브라우저는 MCP 요청마다 **프리플라이트** 요청을 보냅니다. 프리플라이트에서 허용되지 않은 헤더가 있으면 브라우저는 해당 요청을 아예 보내지 않습니다. (`allow_headers=["*"]` 설정도 동작합니다. 이 경우 Starlette에서는 프리플라이트가 요청한 헤더를 그대로 담아 응답합니다.)
* `expose_headers=["Mcp-Session-Id"]` 설정은 읽기 권한에 해당합니다. Streamable HTTP는 세션 ID를 이 응답 헤더로 반환하는데, 브라우저는 CORS에서 이름을 지정해 노출하지 않는 한 JavaScript가 응답 헤더를 보지 못하게 숨깁니다. 이 설정이 없으면 클라이언트는 두 번째 요청을 보낼 수 없습니다.
* `allow_origins`는 MCP가 정하는 값이 아니라 직접 정하는 값입니다. 정확하게 지정하고, 위의 `allowed_origins=`에도 똑같이 반영하세요. CORS는 브라우저가 적용하지만 서버도 `Origin`을 직접 검사하므로, 트랜스포트가 신뢰하지 않는 오리진은 프리플라이트를 문제없이 통과해도 `403` 응답을 받습니다.
* `allow_methods`에는 Streamable HTTP가 사용하는 세 가지 메서드를 나열합니다. `POST`는 메시지를 보낼 때, `GET`은 서버에서 클라이언트로 향하는 스트림을 열 때, `DELETE`는 세션을 종료할 때 사용합니다.

## 사용자 정의 라우트 {#custom-routes}

`@mcp.custom_route()`는 같은 앱에 일반 HTTP 엔드포인트를 등록합니다. 헬스 체크나 OAuth 콜백처럼 MCP와는 무관하지만 배포된 서비스마다 필요한 기능에 사용합니다.

```python title="server.py" hl_lines="15-17"
--8<-- "docs_src/asgi/tutorial006.py"
```

* 핸들러는 평범한 Starlette 코드로, `Request`를 받아 `Response`를 반환하는 `async` 함수입니다.
* `streamable_http_app()`은 모든 사용자 정의 라우트를 앱에 포함합니다. 이제 `app.routes`에는 `/mcp`와 `/health`가 들어 있습니다.
* `GET /health`는 MCP를 전혀 거치지 않고 `{"status": "ok"}` 응답을 돌려줍니다.

!!! warning
    서버의 나머지 부분에 인증이 적용되어 있어도 사용자 정의 라우트는 **절대 인증을 거치지 않습니다**. 이는
    의도된 동작입니다. 헬스 체크와 OAuth 콜백은 토큰이 생기기 전에도 접근할 수 있어야 하기 때문입니다.
    사용자 정의 라우트에는 비공개 내용을 두지 마세요.

## 요약 {#recap}

* `mcp.streamable_http_app()`은 `/mcp` 라우트 하나가 있는 Starlette 앱을 반환합니다. 어떤 ASGI 서버로든 실행할 수 있습니다.
* 기본적으로 이 앱은 localhost로 오는 요청만 받으며, 실제 호스트 이름으로 배포하면 `transport_security=`에 허용 목록을 전달하기 전까지 모든 요청을 `421`로 거부합니다. 이 내용과 프로덕션에 배포하기까지의 나머지 과정은 **[배포와 확장](deploy.md)**에서 다룹니다.
* `Mount`(또는 `Host`)를 사용하면 이 앱을 더 큰 Starlette 또는 FastAPI 앱 안에 넣을 수 있습니다.
* **마운트하면 내장 lifespan이 비활성화됩니다.** 호스트 앱의 lifespan이 `mcp.session_manager.run()`에 진입해야 합니다. 그러지 않으면 첫 요청이 실패합니다.
* 앱 하나에 서버를 여러 개 두려면 서버를 각각 마운트하고, 하나의 lifespan에서 모든 세션 매니저에 진입합니다.
* `streamable_http_path="/"` 설정은 엔드포인트를 마운트 접두사 경로 자체로 옮깁니다.
* 브라우저 클라이언트에는 CORS가 필요합니다. `Mcp-*` 요청 헤더에는 `allow_headers`를, 응답에는 `expose_headers=["Mcp-Session-Id"]` 설정을 사용합니다.
* `@mcp.custom_route()`는 인증을 거치지 않는 일반 HTTP 엔드포인트를 `/mcp`와 나란히 추가합니다.

실제 URL로 서버에 접근할 수 있게 되면 **[클라이언트](../client/index.md)**가 그 URL로 서버에 연결합니다.
