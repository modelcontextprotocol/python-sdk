---
translation:
  sections: [d3263b27556c70c3, 015d349b2dda83ce, 6e562895b0edf3a0, 23baab78107ff2e3, 79f5223a8739e511, 51848ceb46f5050b, 9a1b13e1f60d8a8a]
  tool: 1
---
# 확장 사용하기 {#using-extensions}

**확장**은 MCP에 선택적 기능을 추가합니다. 이 기능은 서버와 클라이언트가 모두 지원할 때 동작합니다.

SDK에는 확장이 두 가지 포함되어 있으며, 다른 확장은 Python 패키지로 설치할 수 있습니다.

* **[Skills](skills.md)**를 사용하면 서버가 에이전트에 환불 처리 같은 작업의 지침을 제공할 수 있습니다.
* **[MCP Apps](apps.md)**를 사용하면 도구가 사용자에게 대화형 HTML 인터페이스를 보여 줄 수 있습니다.

확장은 기본적으로 꺼져 있습니다. 활성화하려면 서버나 클라이언트를 만들 때 `extensions=[...]`에 확장을 전달하세요.

이 페이지의 예제는 Skills를 사용하며, Skills에는 `skills` extra가 필요합니다.

```bash
uv add "mcp[cli,skills]"
```

## 서버에서 사용하기 {#using-an-extension}

확장을 만들어 `MCPServer`에 전달하세요.

```python title="server.py" hl_lines="3 6"
--8<-- "docs_src/skills/tutorial001.py"
```

확장마다 받는 인자가 다릅니다. `Skills`는 스킬이 들어 있는 디렉터리를 받습니다. 이 디렉터리에 스킬을 만드세요.

```markdown title="skills/refunds/SKILL.md"
---
name: refunds
description: Handle a refund. Use when a customer wants to return a book.
---

Call `get_order`. If the book arrived in the last 30 days, call `request_refund`.
```

확장을 활성화하면 두 가지가 달라집니다.

* 서버가 새로운 요청을 처리합니다. 예를 들어 Skills는 서버의 스킬 목록을 조회하는 요청을 추가합니다.
* 서버가 **지원 기능**에 해당 확장을 명시합니다. 지원 기능은 서버가 무엇을 지원하는지 클라이언트에 알려 줍니다.

Skills를 지원하지 않는 클라이언트도 여전히 연결해서 도구를 호출할 수 있습니다.

## 클라이언트에서 사용하기 {#using-a-client-extension}

클라이언트는 서버와 다른 클래스를 사용합니다. Skills의 경우 `SkillsClientExtension`입니다.

```python title="client.py" hl_lines="4 8-10"
--8<-- "docs_src/extensions/skills_client.py"
```

* `extensions=[SkillsClientExtension()]` 인자는 확장을 활성화합니다. 클라이언트는 Skills를 지원한다고 서버에 알립니다.
* `client.extension(SkillsClientExtension)` 호출은 활성화한 확장을 찾아, 그 확장의 요청을 보내는 객체를 반환합니다. 여기서는
  `SkillsClient`입니다. 이 호출은 `async with` 블록 안에서만 동작합니다.
* `skills.list_skills()`는 서버에 스킬 목록을 요청합니다.

서버를 시작하세요.

```console
uv run mcp run server.py --transport streamable-http
```

그런 다음 두 번째 터미널에서 `uv run client.py` 명령을 실행하세요.

```text
refunds: Handle a refund. Use when a customer wants to return a book.
```

### 서버의 확장 지원 여부 확인하기 {#checking-that-a-server-supports-an-extension}

모든 확장에는 `io.modelcontextprotocol/skills` 같은 **식별자**가 있습니다. 직접 관리하지 않는 서버에
연결한다면, 확장을 사용하기 전에 서버의 지원 기능에 식별자가 있는지 확인하세요.

```python
def supports_skills(client: Client) -> bool:
    extensions = client.server_capabilities.extensions or {}
    return "io.modelcontextprotocol/skills" in extensions
```

### 클라이언트 클래스가 없는 확장 {#extensions-without-a-client-class}

HTML은 직접 작성한 코드가 표시하므로 MCP Apps에는 클라이언트 클래스가 없습니다. 클라이언트가 MCP Apps를 지원한다고
서버에 알리려면 `advertise()`를 사용하세요. 이 함수는 식별자와 함께 확장의 사양이 요구하는 설정을 받아,
`Client`에 전달할 확장을 반환합니다.

```python
from mcp import Client
from mcp.client import advertise

apps = advertise("io.modelcontextprotocol/ui", {"mimeTypes": ["text/html;profile=mcp-app"]})
client = Client("http://localhost:8000/mcp", extensions=[apps])
```

## 저수준 Server에서 사용하기 {#on-the-low-level-server}

**[저수준 Server](low-level-server.md)**에는 `extensions` 인자가 없습니다. 서버가 시작되기 전에 사용할 확장을 모두 전달해
`apply_extensions`를 한 번 호출하세요.

```python title="server.py" hl_lines="7"
--8<-- "docs_src/skills/tutorial003.py"
```

MCP Apps처럼 도구를 추가하는 확장은 `MCPServer`에서만 동작합니다.

## 확장을 활성화하기 전에 알아 둘 점 {#what-an-extension-cannot-do}

확장은 작성한 코드와 같은 프로세스에서 실행됩니다. 직접 작성한
**[미들웨어](middleware.md)**가 검사를 마친 뒤에도 요청과 결과를 읽고 변경할 수 있으므로, 신뢰하는 확장만 활성화하세요.

`client.extension()`과 `apply_extensions`는 [잠정적](extension-points.md#provisional-apis)입니다. 즉,
2.x 마이너 릴리스에서 변경될 수 있습니다.

## 직접 작성하기 {#writing-your-own}

<span id="the-identifier"></span><span id="contributing-tools"></span><span id="serving-your-own-methods"></span>
<span id="the-client-side"></span><span id="intercepting-toolscall"></span><span id="extension-verbs"></span>
<span id="writing-a-client-extension"></span>
MCP에 직접 만든 기능을 추가하려면 **[확장 작성하기](writing-extensions.md)**를 참고하세요.

## 요약 {#recap}

* 확장은 `extensions=[...]`에 담아 `MCPServer`나 `Client`에 전달하세요. 저수준 `Server`에서는 `apply_extensions`를 호출하세요.
* `client.extension(...)` 호출은 확장의 요청을 보내는 객체를 반환합니다.
* `client.server_capabilities.extensions`로 서버가 어떤 확장을 지원하는지 알 수 있습니다.
