---
translation:
  sections: [e81da19630149750, 8ecdd311dd3a1cb2, 32662ab4ec7acd30, 683a41491a442156, a07f3f5b151ab746, bf6e476b712930c0, 6de30c69c075f6ce]
  tool: 1
---
# MCP Python SDK {#mcp-python-sdk}

**MCP 서버와 클라이언트를 만들기 위한 공식 Python SDK입니다.**

!!! info "이 문서는 v2 기준입니다"
    v1에서 넘어왔다면 **[v2에서 달라진 점](whats-new.md)**, **[마이그레이션 가이드](migration.md)**, **[v1 문서](https://py.sdk.modelcontextprotocol.io/v1/)**를 참고하세요.

## MCP 소개 {#what-is-mcp}

[Model Context Protocol](https://modelcontextprotocol.io)을 사용하면 데이터와 기능을 LLM 애플리케이션에 안전하고 표준화된 방식으로 제공하는 서버를 만들 수 있습니다. 웹 API와 비슷하지만 LLM과의 상호작용에 맞게 설계된 것이라고 생각하면 됩니다. 이 SDK로 다음과 같은 일을 할 수 있습니다.

* **MCP 서버 만들기.** 어떤 MCP 호스트에든 도구, 리소스, 프롬프트를 제공합니다.
* **MCP 클라이언트 만들기.** 어떤 MCP 서버에든 연결합니다.
* 표준 트랜스포트인 stdio, Streamable HTTP, SSE를 모두 사용합니다.

## 기능 {#features}

* **타입 힌트에서 만들어지는 스키마.** [도구](servers/tools.md), [리소스](servers/resources.md), [프롬프트](servers/prompts.md)를 Python 함수로 작성하세요. SDK가 스키마를 생성하고 인자를 검증합니다.
* **어떤 MCP 호스트에서든 동작.** [서버를 연결](get-started/real-host.md)해 Claude, Cursor, VS Code 등에서 사용할 수 있습니다. 작성한 서버는 현재 프로토콜 버전과 [이전 버전](run/legacy-clients.md)을 지원합니다.
* **로컬 또는 원격.** [서버를 실행](run/index.md)할 때 stdio나 Streamable HTTP를 사용하거나, [FastAPI 또는 Starlette 앱에 추가](run/asgi.md)할 수 있습니다.
* **OAuth를 갖춘 클라이언트.** [어떤 MCP 서버에든 연결](client/index.md)할 수 있습니다. [OAuth 클라이언트](client/oauth.md)가 액세스 토큰을 받아 저장하고 갱신해 줍니다.
* **프로덕션 준비 완료.** [인가](run/authorization.md)를 요구하고, [OpenTelemetry](run/opentelemetry.md)로 요청을 추적하고, [여러 워커로 실행](run/deploy.md)할 수 있습니다.
* **확장.** [MCP Apps](advanced/apps.md)로 대화형 UI를 추가하고, [Skills](advanced/skills.md)를 제공하거나 [직접 확장을 작성](advanced/writing-extensions.md)할 수 있습니다.
* **쉬운 테스트.** 서브프로세스나 포트 없이 메모리에서 [pytest로 서버를 호출](get-started/testing.md)할 수 있습니다.

이 SDK의 일일 다운로드 수는 평균 1,000만 회를 넘습니다. [Claude Agent SDK](https://github.com/anthropics/claude-agent-sdk-python), [FastMCP](https://github.com/PrefectHQ/fastmcp), [Google ADK](https://github.com/google/adk-python), [OpenAI Agents SDK](https://github.com/openai/openai-agents-python), [Strands Agents](https://github.com/strands-agents/harness-sdk) 등의 프로젝트가 이 SDK를 사용합니다.

이 SDK가 유용하다면 [GitHub에서 스타를 눌러 주세요](https://github.com/modelcontextprotocol/python-sdk).

## 요구 사항 {#requirements}

Python 3.11 이상이 필요합니다.

## 설치 {#installation}

=== "uv"

    ```bash
    uv add "mcp[cli]"
    ```

=== "pip"

    ```bash
    pip install "mcp[cli]"
    ```

`[cli]` 추가 옵션을 함께 설치하면 개발할 때 유용한 `mcp` 명령을 쓸 수 있습니다.
각 의존성의 용도는 [설치](get-started/installation.md)에서 확인하세요.

## 예제 {#example}

### 만들기 {#create-it}

`server.py` 파일을 만드세요.

```python title="server.py"
--8<-- "docs_src/index/tutorial001.py"
```

이것으로 완전한 MCP 서버가 완성됩니다.

이 서버는 **도구** 하나(`add`)와 템플릿 **리소스** 하나(`greeting://{name}`)를 노출합니다.

### 실행하기 {#run-it}

```console
uv run mcp dev server.py
```

이 명령은 서버를 시작하고, 서버를 이리저리 시험해 볼 수 있는 대화형 UI인 [MCP Inspector](https://github.com/modelcontextprotocol/inspector)를 엽니다. 출력된 URL을 여세요.

!!! note
    Inspector는 Node.js 앱이므로 `mcp dev`를 실행하려면 `PATH`에 `npx`가 있어야 합니다.

### 직접 해 보기 {#try-it}

Inspector에서 **Tools**로 이동해 `a=1`, `b=2`로 `add`를 호출하세요.

`3`이 돌아옵니다.

방금 사용한 폼(`a`와 `b`에 각각 필수 정수 필드 하나씩)은 Inspector가 타입 힌트를 바탕으로 만든 것입니다. Claude를 비롯한 다른 모든 MCP 호스트도 같은 방식으로 동작합니다.

이제 **Resources**로 이동해 `greeting://World`를 읽어 보세요.

```text
Hello, World!
```

### 요약 {#recap}

무엇을 작성하지 **않았는지** 다시 살펴보세요.

* JSON Schema가 없습니다. `a: int, b: int` **자체가** 스키마입니다.
* 요청 파싱도, 직렬화도, 검증 코드도 없습니다.
* 프로토콜을 처리하는 코드도 전혀 없습니다.

타입 힌트와 독스트링이 있는 Python 함수 두 개를 작성했을 뿐입니다. SDK가 나머지를 처리합니다.

## 다음 단계 {#where-to-go-next}

* **[시작하기](get-started/index.md)**에서는 설치부터 동작하는 서버를 만들고 테스트하는 과정까지 안내합니다.
* MCP 서버를 **사용하는** 애플리케이션을 만든다면 **[클라이언트](client/index.md)**부터 시작하세요.
* 이미 FastAPI나 Starlette 앱이 있다면 **[기존 앱에 추가하기](run/asgi.md)**를 따라 그 안에 MCP 서버를 마운트할 수 있습니다.
* 특정 오류 메시지를 찾고 있다면 메시지 원문을 기준으로 정리한 **[문제 해결](troubleshooting.md)**을 확인하세요.
* v2에서 무엇이 바뀌었는지 궁금하다면 **[v2에서 달라진 점](whats-new.md)**에서 5분 만에 둘러볼 수 있습니다.
* v1에서 마이그레이션한다면 **[마이그레이션 가이드](migration.md)**부터 시작하세요.
* 이 SDK와 FastMCP의 관계가 궁금하다면 **[MCPServer와 FastMCP](fastmcp.md)**를 참고하세요.
* 정확한 시그니처를 찾고 있다면 소스에서 생성한 **[API 레퍼런스](api/mcp/index.md)**를 확인하세요.
* LLM으로 이 문서를 읽는다면 함께 제공되는 [llms.txt](https://llmstxt.org/) 형식을 이용할 수 있습니다.
  [llms.txt](https://py.sdk.modelcontextprotocol.io/llms.txt)는 페이지 색인이고,
  [llms-full.txt](https://py.sdk.modelcontextprotocol.io/llms-full.txt)는 모든 페이지를 파일 하나에 담고 있습니다.
