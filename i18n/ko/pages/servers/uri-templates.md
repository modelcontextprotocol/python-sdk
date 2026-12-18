---
translation:
  sections: [4a7033e1ed8ad602, 9930d446db19aec5, 317f4256a650cab6, 4b6c4a845438abc7, f98b46bafbee4acd]
  tool: 1
---
# URI 템플릿과 경로 안전성 {#uri-templates-and-path-safety}

이 페이지는 [`@mcp.resource`](resources.md)가 받는 URI 템플릿 문법과
SDK가 추출된 값에 적용하는 경로 안전 정책을 다루는 레퍼런스입니다.
리소스가 무엇이고 언제 사용하는지 알고 싶다면
**[리소스](resources.md)**부터 읽어 보세요. 여기서는 리소스 선언에 이미 익숙하고
전체 연산자, 보안 설정, 저수준 연결 방법을 알고 싶다고 가정합니다.

템플릿 문법은 [RFC 6570](https://datatracker.ietf.org/doc/html/rfc6570)을 따릅니다.
SDK는 이 가운데 들어오는 `resources/read` URI를 매칭하는 데 알맞은 일부를
지원합니다. 여기에 더해, 제공하려는 디렉터리 바깥을 가리키게 되는 값을
거부하는 보안 계층도 갖추고 있습니다. 프로토콜 수준의
세부 사항(메시지 형식, 생명 주기, 페이지네이션)은
[MCP 리소스 사양](https://modelcontextprotocol.io/specification/latest/server/resources)을 참고하세요.

## 전체 연산자 {#the-full-operator-set}

기본 플레이스홀더인 `{user_id}`는 **[리소스](resources.md)**에서 소개한 형태입니다. 연산자 형태는 이 밖에
네 가지가 더 있습니다. 나란히 비교할 수 있도록 서버 하나에
모았습니다.

```python title="server.py" hl_lines="16-17 22-23 28-29 34-35 40-41"
--8<-- "docs_src/uri_templates/tutorial001.py"
```

강조 표시된 데코레이터는 각각 다른 방식으로 URI를 나눕니다.
이어지는 절에서 위에서부터 차례로 살펴봅니다.

### 단순 확장: `{name}` {#simple-expansion-name}

`books://{isbn}`은 가장 흔히 쓰는 기본 형태입니다. 플레이스홀더가
`isbn` 매개변수에 대응하므로, 클라이언트가 `books://978-0441172719` URI를 읽으면
`get_book("978-0441172719")` 호출로 이어집니다.

기본 형태인 `{name}`은 첫 번째 `/`에서 멈춥니다. `books://978/extra`는
매칭되지 않습니다. `978` 뒤의 슬래시에서 캡처가 끝나고 `/extra`가
남기 때문입니다.

### 타입 변환 {#type-conversion}

추출된 값은 문자열로 들어오지만, 더 구체적인 타입을 선언하면
SDK가 변환해 줍니다. `orders://{order_id}`는 매개변수가 `order_id: int`인
함수로 연결되므로, `orders://12345` URI를 읽으면
`get_order("12345")`가 아니라 `get_order(12345)`가 호출됩니다. 핸들러는
형 변환 없이 이 값으로 산술 연산(`order_id + 1`)을 합니다.

### 다중 세그먼트 경로: `{+name}` {#multi-segment-paths-name}

슬래시가 포함된 값을 캡처하려면 `{+name}`을 사용하세요.
`manuals://{+path}`는 다음과 같이 동작합니다.

* `manuals://returns.md`는 `path = "returns.md"`가 됩니다.
* `manuals://printing/setup.md`는 `path = "printing/setup.md"`가 됩니다.

파일 시스템 경로, 중첩된 객체 키, 프록시하는 URL 경로처럼 값이 계층 구조라면
언제든 `{+name}`을 사용하세요.

### 쿼리 매개변수: `{?a,b,c}` {#query-parameters-abc}

`reviews://{isbn}{?limit,sort}`는 `limit`과 `sort`를 `?` 뒤에 둡니다.
경로는 **어떤** 책인지를 식별하고, 쿼리는 **어떻게** 읽을지를 조정합니다.

쿼리 매개변수는 느슨하게 매칭됩니다. 순서는 상관없고, 여분의 매개변수는
무시되며, 생략한 매개변수에는 함수의 기본값이 적용됩니다. 따라서
`reviews://978-0441172719` URI는 `limit=10, sort="newest"`를 사용하고,
`reviews://978-0441172719?sort=top` URI는 `sort`만 덮어씁니다.

### 리스트로 받는 경로 세그먼트: `{/name*}` {#path-segments-as-a-list-name}

경로를 슬래시가 포함된 문자열 하나가 아니라 세그먼트별 리스트 항목으로
받고 싶다면 `{/name*}` 형태를 사용하세요. `shelves://browse{/path*}` 템플릿에서는
클라이언트가 `shelves://browse/fiction/sci-fi`를 읽으면
`browse_shelf(["fiction", "sci-fi"])`가 호출됩니다.

### 템플릿 레퍼런스 {#template-reference}

가장 자주 쓰는 패턴은 다음과 같습니다.

| 패턴         | 입력 예시             | 결과                    |
|--------------|-----------------------|-------------------------|
| `{name}`     | `alice`               | `"alice"`               |
| `{name}`     | `docs/intro.md`       | **매칭되지 않습니다**(`/`에서 멈춥니다). |
| `{+path}`    | `docs/intro.md`       | `"docs/intro.md"`       |
| `{.ext}`     | `.json`               | `"json"`                |
| `{/segment}` | `/v2`                 | `"v2"`                  |
| `{?key}`     | `?key=value`          | `"value"`               |
| `{?a,b}`     | `?a=1&b=2`            | `"1"`, `"2"`            |
| `{/path*}`   | `/a/b/c`              | `["a", "b", "c"]`       |

### 악센트와 공백 {#accents-and-spaces}

일부 클라이언트는 URI를 보내기 전에 퍼센트 인코딩하므로, 등록한 URI는
인코딩된 형태로도 매칭됩니다. `books://café/{isbn}`은
`books://café/978`과 `books://caf%C3%A9/978`을 모두 처리합니다.
`books://{+path}` 같은 템플릿이 먼저 매칭되지 않는 한 고정 URI도 마찬가지입니다.

URI를 비교해서 접근을 제한한다면 허용할 URI를 나열하세요.
어떤 URI를 차단해도 퍼센트 인코딩된 형태까지 차단되지는 않습니다.

### 파서가 거부하는 형태 {#what-the-parser-rejects}

몇몇 템플릿 형태는 첫 요청에서 실패하는 대신 미리 걸러집니다.
`@mcp.resource`는 데코레이터가 실행될 때 템플릿을 파싱하므로,
이런 템플릿이 실행 중인 서버에 들어가는 일은 없습니다.

`UriTemplate.parse()`는 다음 경우에 `InvalidUriTemplate`을 발생시킵니다.

* **사이에 아무것도 없는 두 변수.** `manuals://{+path}{ext}` 템플릿은
  거부됩니다. 매칭할 때 `path`가 어디서 끝나고 `ext`가 어디서 시작하는지 알 수 없기 때문입니다.
  사이에 리터럴을 넣거나(`manuals://{+path}/{ext}`), 자체 구분자가 있는
  연산자를 사용하세요. `manuals://{+path}{.ext}` 템플릿은
  `{.ext}`가 직접 `.` 문자를 넣어 주므로 허용됩니다.
* **둘 이상의 다중 세그먼트 변수.** `{+var}`,
  `{#var}`, 전개 변수(`{/var*}`, `{.var*}`, `{;var*}`)는 통틀어
  템플릿당 하나까지만 쓸 수 있습니다. 둘이 있으면 본질적으로 모호합니다. 남는 세그먼트를
  어느 쪽이 가져갈지 정할 합당한 기준이 없기 때문입니다.
* **일반적인 문법 오류**: 닫히지 않은 중괄호, 두 번 사용된 변수 이름,
  SDK가 지원하지 않는 RFC 6570 기능(`{var:3}` 접두사 수정자나
  `{?vars*}` 쿼리 전개 등)이 여기에 해당합니다.

이에 더해, 핸들러 매개변수가 템플릿 끝에 이어지는
`{?...}`/`{&...}` 구간의 쿼리 변수에 바인딩되어 있는데 Python 기본값이 없으면
`@mcp.resource`가 `ValueError`를 발생시킵니다. 이 변수는
느슨하게 매칭되므로(클라이언트가 어느 것이든 생략할 수 있습니다), 기본값 없는 매개변수를
그대로 두면 이를 생략한 첫 요청에 가서야 원인을 알기 어려운 내부 오류로
드러납니다. 위 서버의 `reviews://{isbn}{?limit,sort}`가
올바르게 작성한 예입니다. `limit`과 `sort` 모두 기본값이
있습니다.

## 보안 {#security}

템플릿 매개변수는 클라이언트가 보낸 값입니다. 검사 없이 파일 시스템이나
데이터베이스 작업에 전달하면 `../../etc/passwd` 같은 값이
제공하려던 디렉터리 바깥을 가리킬 수 있습니다.

### SDK의 기본 검사 항목 {#what-the-sdk-checks-by-default}

핸들러가 실행되기 전에 SDK는 다음 중 하나라도 해당하는 매개변수를 거부합니다.

* `..` 구성 요소로 시작 디렉터리를 벗어납니다.
* 절대 경로(`/etc/passwd`, `C:\Windows`)나
  Windows 드라이브 상대 경로(`C:foo`)처럼 보입니다. 드라이브 상대 경로와
  `x:y`처럼 네임스페이스가 붙은 식별자는 문자열만으로 구별할 수 없으므로,
  글자 하나 뒤에 콜론이 오는 값은 기본적으로 모두 거부됩니다.
  이런 값을 정상적으로 받는 매개변수라면 검사에서 제외하세요.
* 널 바이트(`\x00`)를 포함합니다.

`..` 검사는 부분 문자열을 찾는 방식이 아니라 구성 요소 단위로 이루어집니다.
`v1.0..v2.0`이나 `HEAD~3..HEAD` 같은 값은 `..` 부분이 독립된
경로 세그먼트가 아니므로 통과합니다.

이 검사는 디코딩된 값에 적용되므로, URI에서 어떻게 인코딩되었든
경로 탐색 시도를 잡아냅니다(`../etc`, `..%2Fetc`,
`%2E%2E/etc`, `..%5Cetc`, `%00` 모두 걸러집니다).

!!! check
    위 서버에서 `manuals://../etc/passwd`를 읽으면 요청이
    곧바로 거부됩니다. 템플릿 매칭은 첫 번째 실패에서 멈추므로,
    뒤에 오는 템플릿(제한이 더 느슨할 수도 있습니다)을 대신 시도하지
    않습니다. 클라이언트는 URI가 어떤 템플릿과도 매칭되지 않을 때와 똑같은
    `-32602` "Unknown resource" 오류를 받으며,
    `read_manual`은 실행되지 않습니다.

### 파일 시스템 핸들러: safe_join 사용 {#filesystem-handlers-use-safe_join}

내장 검사는 흔한 경우를 막아 주지만 샌드박스 경계까지 알 수는
없습니다. 파일 시스템에 접근할 때는 `safe_join`으로 경로를 해석하고
그 경로가 기준 디렉터리 안에 있는지 확인하세요.

```python title="server.py" hl_lines="5 15"
--8<-- "docs_src/uri_templates/tutorial002.py"
```

`safe_join`은 단순한 문자열 검사로는 놓치는 심볼릭 링크를 통한 이탈, `..` 시퀀스,
절대 경로를 이용한 우회를 잡아냅니다. 해석된 경로가
`DOCS_ROOT`를 벗어나면 `PathEscapeError`를 발생시키며, 이 오류는
클라이언트에 `ResourceError`로 전달됩니다.

### 기본값이 방해가 되는 경우 {#when-the-defaults-get-in-the-way}

검사가 정상적인 값을 막을 때도 있습니다. 카탈로그 가져오기 도구는
의도적으로 절대 경로를 받을 수 있습니다. 매개변수가
`../sibling` 같은 상대 참조이고, 핸들러가 파일 시스템을 건드리지 않고
이를 안전하게 해석하는 경우도 있습니다. 이럴 때는 해당 매개변수를 검사에서 제외하거나
서버 전체의 정책을 완화하세요.

```python title="server.py" hl_lines="9 16-19"
--8<-- "docs_src/uri_templates/tutorial003.py"
```

* 데코레이터에 `security=ResourceSecurity(exempt_params={"source"})`를 지정하면
  해당 리소스의 해당 매개변수 하나만 검사를 건너뜁니다.
  서버의 나머지 부분에는 기본 정책이 그대로 적용됩니다.
* `MCPServer` 생성자의 `resource_security=` 인자는 모든 리소스의
  기본값을 설정합니다. 여기서 `relaxed`는 `..` 검사를 완전히 끕니다.

설정할 수 있는 검사는 다음과 같습니다.

| 설정                    | 기본값  | 동작                                |
|-------------------------|---------|-------------------------------------|
| `reject_path_traversal` | `True`  | 시작 디렉터리를 벗어나는 `..` 시퀀스를 거부합니다. |
| `reject_absolute_paths` | `True`  | `/foo`, `C:\foo`, UNC 경로, 드라이브 상대 경로인 `C:foo`를 거부합니다(`x:y`도 걸러집니다). |
| `reject_null_bytes`     | `True`  | `\x00` 바이트가 포함된 값을 거부합니다. |
| `exempt_params`         | 빈 값   | 검사를 건너뛸 매개변수 이름입니다.  |

이 검사는 휴리스틱에 기반한 사전 필터입니다. 파일 시스템에 접근할 때
격리 경계 역할을 하는 것은 여전히 `safe_join`입니다.

!!! tip
    핸들러가 요청을 처리할 수 없다면(파일이 없거나 ID를 알 수 없는 경우) 위의 `read_manual`처럼
    `ResourceNotFoundError`를 발생시키세요. 클라이언트는 지정한 메시지와 URI가 담긴 `-32602` 오류를
    받습니다. 반면 예상치 못한 예외는 일반적인 `-32603` 오류가 됩니다.
    **[오류 처리](handling-errors.md#a-resource-that-doesnt-exist)**를 참고하세요.

## 저수준 Server의 리소스 {#resources-on-the-low-level-server}

저수준 `Server`를 기반으로 개발한다면(**[저수준
Server](../advanced/low-level-server.md)** 참고) `resources/list`와
`resources/read` 프로토콜 메서드의 핸들러를 직접 등록합니다. 데코레이터는 없으며,
프로토콜 타입도 직접 반환합니다.

### 정적 리소스 {#static-resources}

고정 URI는 레지스트리를 두고 정확히 일치하는 항목으로 디스패치하세요.

```python title="server.py" hl_lines="17 21 27"
--8<-- "docs_src/uri_templates/tutorial004.py"
```

목록 핸들러는 사용할 수 있는 리소스를 클라이언트에 알리고, 읽기 핸들러는
콘텐츠를 제공합니다. 먼저 레지스트리를 확인하고, 템플릿이 있다면
템플릿(아래 참고)으로 넘어간 다음, 그 밖의 경우에는 예외를 발생시키세요.

### 템플릿 {#templates}

`MCPServer`가 사용하는 템플릿 엔진은 `mcp.shared.uri_template`에 있으며
단독으로도 동작합니다. 파싱과 매칭은 똑같이 쓸 수 있고,
라우팅과 보안 정책은 직접 연결합니다.

```python title="server.py" hl_lines="13-16 22-25 29 33 45"
--8<-- "docs_src/uri_templates/tutorial005.py"
```

강조 표시된 줄에서 하는 일은 세 가지입니다.

* **파싱은 한 번, 매칭은 요청마다 합니다.** `UriTemplate.parse()`는
  템플릿을 만듭니다. `template.match(uri)`는 추출한 변수를
  `dict`로 반환하고, URI가 맞지 않으면 `None`을 반환합니다. URL 디코딩은
  `match()` 안에서 이루어지며, 디코딩된 값은 경로 안전성 검증 없이
  그대로 반환됩니다. 값은 문자열로 나오므로 직접
  변환하세요(`int(matched["id"])`, `Path(matched["path"])`).
* **안전성 검사를 직접 적용합니다.** `MCPServer`가 기본으로 실행하는 `..` 검사와
  절대 경로 검사는 `mcp.shared.path_security`에 있습니다.
  `read_manual_safely`는 `MANUALS`에 접근하기 전에 이 검사를 호출합니다.
  매개변수가 파일 시스템 경로가 아니라면(ISBN, 검색어 등) 그 값은
  검사를 건너뛰세요. 정책은 설정 객체를 거치지 않고 핸들러마다
  직접 제어합니다.
* **템플릿 목록도 같은 원본에서 만듭니다.** 클라이언트는
  `resources/templates/list`로 템플릿을 찾습니다. `str(template)`은
  원래의 템플릿 문자열을 돌려주므로, 목록과 매칭 로직이
  하나의 원본을 공유합니다.

## 요약 {#recap}

* `{name}`은 세그먼트 하나에 매칭되고, `{+name}`은 슬래시를 유지합니다. `{?a,b}`는
  쿼리 문자열에서 값을 가져오고, `{/name*}` 형태는 세그먼트를 리스트로 나눕니다.
* 두 변수 사이에 아무것도 없거나 다중 세그먼트 변수가 둘 이상이면
  파싱 시점에 거부됩니다. 끝에 오는
  `{?...}`/`{&...}` 쿼리 변수에 바인딩된 매개변수는 Python 기본값을 선언해야 합니다.
* 매개변수에 어노테이션을 붙이면(`order_id: int`) SDK가 변환합니다.
* 기본 보안 정책은 핸들러가 실행되기 전에 `..`, 절대 경로, 널
  바이트를 거부합니다. 리소스별로 바꾸려면
  `security=ResourceSecurity(...)` 인자를, 서버 전체에서 바꾸려면
  `resource_security=` 인자를 사용하세요.
* 파일 시스템에 접근할 때는 `safe_join`이 격리 경계입니다.
* 저수준 `Server`에서는 `UriTemplate.parse()`로 파싱하고,
  `.match()`로 매칭하고, `mcp.shared.path_security`를 직접 적용하세요.
