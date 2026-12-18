---
translation:
  sections: [a9aba7a026c7bd85, 83e2a08b9d46a398, 9fd8a0aa384b3257, 22a0129ee78b3c63, d875373c06d8d2f9]
  tool: 1
---
# 페이지네이션 {#pagination}

대부분의 서버에는 필요 없는 기능입니다.

`MCPServer`는 모든 `list_*` 요청에 가진 항목 전부를 한 페이지에 담아 `next_cursor=None`으로 응답합니다. 도구, 리소스, 프롬프트가 수십 개 정도라면 이 방식이 알맞으며, 따로 설정할 것도 없습니다.

페이지네이션은 리소스 목록이 사실상 데이터베이스인 서버를 위한 기능입니다. 행이 수천 개에 달해 응답 하나로 직렬화하기 곤란한 경우입니다. 프로토콜은 이 문제를 **커서**로 해결합니다. 서버가 페이지와 함께 불투명한 토큰을 반환하면, 클라이언트는 그 토큰을 다시 보내 다음 페이지를 받습니다.

`@mcp.resource()`에는 이를 위한 훅이 없습니다. 페이지를 나누려면 **[저수준 Server](low-level-server.md)**에서 목록 핸들러를 직접 작성합니다.

## 페이지를 나누는 서버 {#a-server-that-pages}

```python title="server.py" hl_lines="12 15-16"
--8<-- "docs_src/pagination/tutorial001.py"
```

* 저수준 `Server`에서 핸들러는 데코레이터가 아니라 생성자 인자입니다. `on_list_resources`가 모든 `resources/list` 요청에 응답하며, 연결 작업은 이것이 전부입니다.
* 페이지를 나누는 핸들러는 모두 타입이 `params: PaginatedRequestParams | None`으로 지정되어 있고, 예제는 두 경우를 모두 받습니다. 다만 실제 연결에서는 SDK가 `None`을 전달하는 일이 없습니다(`params` 멤버가 없는 요청은 기본값이 채워진 모델로 핸들러에 전달됩니다). 따라서 중요한 신호는 `params.cursor is None`이며, **처음부터 시작하라**는 뜻입니다.
* 커서를 **무엇으로** 할지는 직접 정합니다. 여기서는 문자열로 표현한 오프셋입니다. 타임스탬프, 기본 키, base64 데이터 등 내보낼 때 만들 수 있고 돌려받았을 때 알아볼 수 있다면 무엇이든 괜찮습니다.
* "이번이 마지막 페이지"라는 사실은 `next_cursor=None`으로 알립니다. 개수도, 총계도, `has_more`도 없습니다. 신호는 `None` 하나뿐입니다.

!!! tip
    `PAGE_SIZE`를 10으로 둔 것은 예제를 읽기 쉽게 하기 위해서입니다. 실제 값은 엔드포인트마다 따로 정하세요.
    한 줄짜리 리소스 목록은 한 페이지에 500개를 담아도 괜찮지만, 용량이 큰 프롬프트 템플릿 목록은 그렇지 않습니다.
    클라이언트는 페이지 크기에 관여할 수 없으며, 이는 의도된 설계입니다.

### 직접 해 보기 {#try-it}

`mcp run`은 `MCPServer`만 받으므로 이 서버는 직접 실행합니다. `server.py`의 마지막 줄이 `Server`로 평범한 ASGI 앱을 만들고, uvicorn이 그 앱을 실행합니다.

```console
uvicorn server:app --port 8000
```

아무 클라이언트(**[클라이언트](../client/index.md)** 또는 Inspector)나 `http://localhost:8000/mcp`에 연결하고 `list_resources()`를 인자 없이 호출하세요. `book-1`부터 `book-10`까지 리소스 10개가 돌아오며, `next_cursor`는 문자열 `"10"`입니다.

`list_resources(cursor="10")` 호출로 이 값을 돌려주면 첫 번째 리소스는 `book-11`이고, 새 `next_cursor`는 `"20"`입니다.

열 번째 페이지는 `next_cursor`가 `None`으로 설정되어 돌아옵니다. 이것으로 끝입니다.

## 클라이언트 루프 {#the-client-loop}

`Client`의 모든 `list_*` 메서드(`list_tools`, `list_resources`, `list_resource_templates`, `list_prompts`)는 `cursor=` 키워드를 받습니다. 페이지로 나뉜 목록을 끝까지 가져오는 데는 `while True` 하나면 충분합니다.

```python title="client.py" hl_lines="9-15"
--8<-- "docs_src/pagination/tutorial002.py"
```

* `cursor`는 `None`으로 시작하므로 첫 요청에는 커서가 없습니다.
* `next_cursor`를 확인하기 **전에** 결과를 목록에 추가하세요. 마지막 페이지에도 리소스가 있습니다.
* `next_cursor is None`이 종료 조건입니다. 그 밖의 값은 손대지 않고 그대로 `cursor=`에 다시 전달합니다.

uvicorn이 `server.py`를 실행 중인 상태에서 두 번째 터미널을 열어 `python client.py`를 실행하세요. `100 resources`가 출력됩니다. 루프가 전체 페이지 수를 모르는 채로 10개씩 담긴 페이지 10개를 이어 붙인 결과입니다.

**[클라이언트](../client/index.md)**에서 모든 `list_*` 메서드에 쓰도록 소개한 것과 같은 루프이며, 페이지를 나누지 않는 서버에 사용해도 추가 비용이 없습니다. 첫 응답에서 `next_cursor`가 `None`이므로 루프는 한 번만 실행됩니다.

## 세 가지 규칙 {#the-three-rules}

**커서는 불투명합니다.** 클라이언트는 커서를 절대 파싱하거나 만들거나 추측해서는 안 됩니다. 커서로 쓸 수 있는 것은 이전 페이지의 `next_cursor`를 그대로 가져온 값뿐입니다.

**페이지 크기는 서버가 정합니다.** 프로토콜에는 `limit=` 옵션이 없습니다. 다른 페이지 크기가 필요하다면 서버를 수정합니다.

**페이지네이션을 무시하는 클라이언트도 동작합니다.** `list_resources()`를 한 번 호출해 처음 10개를 받고, `next_cursor`를 버렸다는 사실도 알아채지 못합니다. 문제는 생기지 않으며, 보이는 항목이 적을 뿐입니다.

!!! check
    커서는 말 그대로 불투명합니다. 커서를 임의로 만들면(`list_resources(cursor="page-2")`)
    프로토콜이 해 줄 수 있는 일이 없습니다. 이 서버는 `int("page-2")` 변환을 시도하다가 핸들러에서 예외가 발생하고,
    클라이언트에는 다음 오류가 돌아옵니다.

    ```text
    MCPError(-32603, 'Internal server error', None)
    ```

    서버에서 받지 않은 커서를 쓰는 것은 버그이지, 기능 추가를 요청할 일이 아닙니다.

## 요약 {#recap}

* `MCPServer`는 모든 항목을 한 페이지로 반환합니다. 페이지네이션은 선택 사항이며, 저수준 `Server`에서 적용합니다.
* `on_list_resources`는 `PaginatedRequestParams | None`을 받습니다(`on_list_tools`, `on_list_prompts`, `on_list_resource_templates`도 같습니다). 첫 페이지에서는 `params.cursor`가 `None`입니다.
* 페이지와 함께 `next_cursor`를 반환합니다. 나중에 알아볼 수 있는 문자열이면 무엇이든 괜찮고, 남은 항목이 없으면 `None`입니다.
* 클라이언트 루프는 `cursor=` 인자를 전달하고 결과를 누적하는 과정을 `next_cursor is None`이 될 때까지 반복합니다.
* 커서는 불투명하고, 페이지 크기는 서버가 정하며, 페이지네이션을 쓰지 않는 클라이언트도 첫 페이지는 받습니다.

직접 작성하는 `Server` API의 나머지 내용(`on_call_tool`, `input_schema` 딕셔너리, `_meta`)은 **[저수준 Server](low-level-server.md)**에서 확인하세요.
