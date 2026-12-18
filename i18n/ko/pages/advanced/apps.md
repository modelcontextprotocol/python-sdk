---
translation:
  sections: [0355618e5f4d5fe4, b4ac54f338092ec6, 1419418a05511012, 8ac39614c094f2d0, dab6ff945501ab2a, bd5565c3b2d4f959, 96819ce3d63a0487]
  tool: 1
---
# MCP Apps {#mcp-apps}

**MCP App**은 화면이 있는 도구입니다. 데이터를 반환하면서, 호스트가 대화형 화면으로 렌더링할
HTML 문서도 함께 가리킵니다.

구성 요소는 언제나 두 가지입니다.

1. **도구**는 다른 도구와 마찬가지로 작업을 수행하고 데이터를 반환합니다.
2. **`ui://` 리소스**에는 호스트가 그 도구의 화면으로 보여 줄 HTML이 들어 있습니다.

도구에는 리소스를 가리키는 `_meta.ui.resourceUri` 참조가 담겨 있습니다. 호스트는
`resources/read`로 리소스를 가져와 **샌드박스 iframe**에 렌더링하고, 도구의 결과를
`postMessage`로 그 iframe에 전달합니다. 서버는 `ui/*` 메시지를 보내거나 받는 일이
전혀 없습니다. 이 메시지는 호스트와 iframe 사이에서 오갑니다. 서버는 도구와
HTML 문서를 제공하고, 화면에 보여 주는 일은 호스트가 합니다.

SDK는 이 기능을 내장 `Apps` 확장(`io.modelcontextprotocol/ui`)으로 제공합니다.
[확장](extensions.md)이 처음이라면 해당 페이지를 먼저 훑어보세요. 1분이면 충분하니
읽고 돌아오세요.

## 화면이 있는 시계 {#a-clock-with-a-face}

```python title="server.py" hl_lines="36 39 47 49"
--8<-- "docs_src/apps/tutorial001.py"
```

네 단계로 이루어집니다.

* `Apps()`: 인스턴스 하나에 UI와 연결된 도구와 그 리소스를 담습니다.
* `@apps.tool(resource_uri="ui://clock/app.html")`: 일반 도구에
  `_meta.ui.resourceUri` 값을 더한 것입니다. `@mcp.tool()`이 받는 인자(name, title,
  description 등)는 모두 그대로 전달됩니다.
* `apps.add_html_resource("ui://clock/app.html", CLOCK_HTML)`: 도구와 짝을 이루는
  리소스이며 `text/html;profile=mcp-app`으로 제공됩니다. 정확히 이 MIME 타입이어야
  호스트가 "렌더링해야 할 앱"으로 인식합니다.
* `MCPServer("clock", extensions=[apps])`: 확장을 활성화합니다. 이제 서버는
  `capabilities.extensions`로 `io.modelcontextprotocol/ui`를 지원한다고 알립니다.

HTML 자체는 호스트의 `postMessage`를 수신해 결과를 보여 줍니다. 실제
앱을 만들 때는 HTML 안에서 공식 [`@modelcontextprotocol/ext-apps`](https://github.com/modelcontextprotocol/ext-apps)
브라우저 SDK를 사용하세요. 메시지 이벤트를 직접 다루는 대신 `ontoolresult`, `callServerTool`,
`getHostContext`, `onhostcontextchanged`를 쓸 수 있습니다.

## 단계적 기능 축소 {#graceful-degradation}

모든 클라이언트가 앱을 렌더링하는 것은 아닙니다. 사양은 이에 따라 무엇을 해야 하는지 분명히 밝힙니다.

> UI를 사용할 수 있더라도 도구는 의미 있는 `content` 배열을 **반드시** 반환해야 합니다.

모델은 `content`를 읽고, iframe은 사람이 봅니다. UI를 지원하는 호스트도 텍스트 결과를
모델에 전달하며, 텍스트 전용 클라이언트는 텍스트 결과**만** 받습니다. 따라서
도구 하나가 두 가지 답을 내놓는 것이 표준 패턴입니다. `get_time`을 다시 살펴보세요.

```python title="server.py" hl_lines="40-44"
--8<-- "docs_src/apps/tutorial001.py"
```

`client_supports_apps(ctx)`는 클라이언트가 `io.modelcontextprotocol/ui` 확장을
선언하고 **동시에** `mimeTypes` 설정에 `text/html;profile=mcp-app`을
명시한 경우에만 `True`입니다. 이 필드는 필수이므로, 생략한 클라이언트는
앱을 지원하는 것으로 보지 않습니다. 협상의 클라이언트 쪽 코드는 다음과 같습니다.

```python title="client.py" hl_lines="8 12"
--8<-- "docs_src/apps/tutorial001_client.py"
```

`server.py`를 HTTP로 실행한 다음, 두 번째 터미널에서 클라이언트를 실행하세요.

```console
uv run mcp run server.py --transport streamable-http
```

```console
python client.py
```

```text
2026-06-26T12:00:00Z
```

UI용 답이 돌아왔습니다. `Client` 호출에서 `extensions=[APPS_SUPPORT]`를 빼면
같은 프로그램이 이번에는 `The time is 2026-06-26T12:00:00Z.` 문장을 출력합니다.
텍스트 전용 클라이언트가 보는 내용은 이것이 전부입니다.

!!! warning
    `"[Rendered UI]"` 같은 자리 표시자만 콘텐츠로 반환해서는 절대 안 됩니다.
    대체 텍스트가 쓸모없으면 그 도구는 모든 텍스트 전용 클라이언트는 물론
    모델에도 쓸모가 없습니다. 제대로 된 문장을 작성하세요.

## iframe 제한하기 {#locking-the-iframe-down}

보안 메타데이터는 리소스 쪽에 담깁니다. iframe이 무엇을 불러올 수 있는지, 어떤
브라우저 권한이 필요한지, 어떤 프레임 형태로 표시되기를 원하는지가 여기에 들어갑니다.

```python title="server.py" hl_lines="9 19-22"
--8<-- "docs_src/apps/tutorial002.py"
```

`csp`와 `permissions`는 서버의 동작이 아니라 **호스트에 대한 요청**입니다. 호스트는
이 값으로 iframe의 Content-Security-Policy와 Permissions-Policy를 구성하며,
요청을 거부할 수도 있습니다. 허용되었다고 가정하지 말고 JS에서 기능을 사용할 수 있는지 확인하세요.

`ResourceCsp`의 각 필드는 다음과 같습니다(Python 이름, 프로토콜상 키, 호스트에서의 용도).

| Python | 프로토콜상 키(`_meta.ui.csp`) | 제어 대상 |
|---|---|---|
| `connect_domains` | `connectDomains` | `connect-src`: `fetch`/XHR이 접근할 수 있는 곳 |
| `resource_domains` | `resourceDomains` | `img-src`, `style-src` 등: 정적 에셋 |
| `frame_domains` | `frameDomains` | `frame-src`: 중첩된 iframe |
| `base_uri_domains` | `baseUriDomains` | `base-uri`: `<base>`가 가리킬 수 있는 대상 |

`ResourcePermissions`의 각 필드는 iframe에서 쓸 브라우저 권한을 하나씩 요청합니다.

| Python | 프로토콜상 키(`_meta.ui.permissions`) |
|---|---|
| `camera` | `camera` |
| `microphone` | `microphone` |
| `geolocation` | `geolocation` |
| `clipboard_write` | `clipboardWrite` |

!!! note
    CSP와 권한은 도구가 아니라 항상 **리소스**에 둡니다. 사양의 도구
    메타데이터에는 이를 넣을 자리가 없으며, 넣더라도 호스트가 무시합니다. SDK에서는 이런
    실수를 아예 할 수 없습니다. `@apps.tool()`에는 `csp` 매개변수 자체가 없기 때문입니다.

### 공개 범위 {#visibility}

도구의 `visibility=["app"]` 설정은 "모델이 아니라 iframe을 위한 도구"라는 뜻입니다.

* `"model"`: 모델이 호출할 수 있습니다.
* `"app"`: iframe이 호출할 수 있습니다(`callServerTool` 사용).
* 생략: 둘 다 호출할 수 있으며, 이것이 기본값입니다.

필터링은 **호스트**의 몫입니다. 서버는 앱 전용 도구도 다른 도구와 똑같이 `tools/list`에
나열하고, 호스트가 이를 모델에 보이지 않게 숨깁니다. 서버 쪽에서 필터링하지 마세요.

## SDK가 강제하는 규칙 {#the-rules-the-sdk-enforces}

다음은 모두 운영 중이 아니라 시작 시점에 실패합니다.

* `resource_uri`나 리소스 URI가 `ui://...` 형식이 아니면 데코레이터 적용 또는 등록 시점에
  `ValueError`가 발생합니다.
* 도구에 연결한 URI에 **등록된 리소스가 없으면**
  `MCPServer(extensions=[apps])`가 확장을 적용할 때 `ValueError`가 발생합니다. 도구가 알린
  HTML이 `resources/read`에서 404 오류를 낸다면 잘못된 설정이므로, 서버 생성이
  거부됩니다.
* `@apps.tool()`에 `meta={"ui": ...}` 인자를 전달하면 `ValueError`가 발생합니다. `_meta["ui"]`는 데코레이터가
  관리하므로 `resource_uri=`와 `visibility=`로 지정하세요. 그 밖의 `meta=` 키는
  문제없이 함께 병합됩니다.

현재 TypeScript ext-apps SDK와 FastMCP는 이 중 어느 것도 잡아내지 않습니다. 이 SDK는
호스트보다 개발자가 먼저 문제를 발견하는 편이 낫다고 봅니다.

## 인라인 HTML 외의 방법 {#beyond-inline-html}

`add_html_resource`는 HTML 문자열을 쓰는 일반적인 경우를 처리합니다. 디스크에 있는 HTML이나
생성된 콘텐츠 등 그 밖의 경우에는 리소스를 직접 만들어 전달하세요.

```python title="server.py" hl_lines="12 18"
--8<-- "docs_src/apps/tutorial003.py"
```

`add_resource`는 리소스에 MIME 타입이 명시되어 있지 않으면 `text/html;profile=mcp-app`을
채워 넣고, 다른 타입이 명시되어 있으면 거부합니다. MIME 타입이 다른 `ui://` 리소스는
어떤 호스트도 렌더링하지 않기 때문입니다.

!!! tip
    대상 호스트가 GA 이전 버전이라 지원 중단 예정(deprecated)인 평면 키
    `_meta["ui/resourceUri"]`를 아직 읽는다면
    `@apps.tool(resource_uri="ui://x", meta={"ui/resourceUri": "ui://x"})`처럼 직접 병합하세요.
    사양에 맞는 형식은 중첩된 `ui` 객체이며, 평면 키는 앞으로 사라질 예정입니다.

## 실행 예제 {#see-it-run}

`examples/stories/`의 `apps` 스토리는 이 페이지의 내용을 실행 가능한 서버와 클라이언트 한 쌍으로 옮긴 것입니다. 서버에는
UI와 연결된 시계 도구가 있습니다. 클라이언트는 Apps 지원을 협상하고, 도구의
`_meta.ui.resourceUri`를 읽어 HTML을 가져온 뒤 도구를 호출합니다.

```bash
uv run python -m stories.apps.client
```
