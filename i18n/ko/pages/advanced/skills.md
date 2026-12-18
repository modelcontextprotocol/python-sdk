---
translation:
  sections: [2722d5d7fb74790d, d54f1177c87ab916, 91e9c95830abf522, 42d9894749a7519f, 441ff7210ee07748, 000a1780e3e47260, 9fa6b74cc452c232, be92559917b06ef6]
  tool: 1
---
# 스킬 {#skills}

**스킬**은 에이전트에게 한 가지 작업을 수행하는 방법을 알려 주는 지침을 담은 디렉터리입니다. 에이전트는 스킬의 이름과 설명을 먼저 보고, 나머지는 필요할 때만 읽습니다.

[Skills 확장](https://modelcontextprotocol.io/extensions/skills/overview)을 사용하면 서버에서 도구와 그 도구를 설명하는 스킬을 함께 제공할 수 있습니다.

!!! warning
    Skills API는 **잠정적**이며 2.x 마이너 릴리스에서 바뀔 수 있습니다. 이 확장은
    [베타](https://modelcontextprotocol.io/extensions/overview#extension-lifecycle) 단계이므로
    아직 사양에 호환성을 깨는 변경이 생길 수 있습니다.

YAML 파서를 추가해 주는 `skills` extra를 설치하세요.

```bash
uv add "mcp[cli,skills]"
```

**[호스트가 서버를 실행하는 경우](../get-started/real-host.md)**에는 서버가 프로젝트 환경 밖에서 실행되므로 `uv run` 또는 `mcp install` 명령에 `--with pyyaml` 옵션을 추가하세요.

## 스킬 제공하기 {#serving-a-skill}

서점 서버에는 주문을 조회하고 환불을 요청하는 도구가 있습니다. 에이전트에게는 반품 정책과 따라야 할 절차도 필요하지만, 도구 설명에 넣기에는 너무 깁니다. 이 내용을 스킬로 만들어 별도의 디렉터리에 넣으세요.

```text
server.py
skills/
└── refunds/
    ├── SKILL.md
    └── references/
        └── policy.md
```

`SKILL.md`는 [Agent Skills](https://agentskills.io/) 형식을 따릅니다. 이 파일의 YAML **프런트매터**에는 `name`과 `description`이 있으며, 이름은 디렉터리 이름과 일치해야 합니다.

```markdown title="skills/refunds/SKILL.md"
--8<-- "docs_src/skills/skills/refunds/SKILL.md"
```

`references/policy.md`에 반품 정책을 작성한 다음, `skills/` 디렉터리를 `Skills`에 전달하세요.

```python title="server.py" hl_lines="6"
--8<-- "docs_src/skills/tutorial001.py"
```

* `SKILL.md`가 있는 디렉터리는 깊이에 상관없이 모두 스킬입니다. 여러 경로에서 스킬을 불러오려면 `Skills(first, second)`처럼 작성하세요.
* 스킬 안의 모든 파일은 `skill://refunds/references/policy.md` 같은 리소스가 됩니다. `.env` 같은 숨김 파일은 제외되며, 심볼릭 링크가 있으면 기본적으로 `ValueError`가 발생합니다.
* 파일은 시작할 때 한 번만 읽습니다. 수정한 내용을 반영하려면 서버를 재시작하세요.

유효하지 않은 스킬이 있으면 서버가 시작되지 않으며, 무엇을 고쳐야 하는지 오류 메시지가 알려 줍니다.

```text
ValueError: refunds/SKILL.md: name must be 'refunds', to match its directory
```

## Python으로 스킬 작성하기 {#writing-a-skill-in-python}

코드나 데이터로 스킬을 만들려면 `SkillDefinition`을 생성해 `Skills`에 전달하세요. SDK가 `instructions`를 본문으로 삼아 `SKILL.md`를 작성합니다.

다음 스킬은 에이전트에게 재고 가져오기용 파일을 작성하는 방법을 알려 줍니다. 파일의 JSON Schema를 `Book` 클래스에서 생성하면 스키마와 클래스가 항상 일치합니다.

```python title="server.py" hl_lines="17-26 28"
--8<-- "docs_src/skills/tutorial002.py"
```

* `files`는 각 보조 파일의 경로를 그 파일의 텍스트나 바이트에 매핑합니다.
* 다른 프런트매터 필드를 설정하려면 `SkillDefinition`에 `frontmatter={"license": "MIT"}` 인자를 전달하세요.
* 디렉터리와 정의 목록을 함께 제공하려면 `Skills(directory, *definitions)`처럼 작성하세요.
* `SKILL.md`의 텍스트가 이미 있다면 `Skills({"refunds/SKILL.md": text})`처럼 딕셔너리를 대신 전달하세요.

## 에이전트에서 스킬 사용하기 {#using-skills-in-your-agent}

에이전트를 직접 만든다면 어떤 스킬이 있는지 모델에 알려 주고, 스킬을 읽는 도구도 제공해야 합니다.

### 시스템 프롬프트에 스킬 나열하기 {#listing-skills-in-the-system-prompt}

`SkillsClientExtension` 확장을 등록하고, 각 스킬의 설명을 시스템 프롬프트에 넣으세요.

```python title="client.py" hl_lines="10 15-16"
--8<-- "docs_src/skills/tutorial001_client.py"
```

**[스킬 제공하기](#serving-a-skill)**에서 만든 서버를 `uv run mcp run server.py --transport streamable-http` 명령으로 시작한 다음, `client.py`를 실행하세요.

```text
The Bookshop MCP server has these skills. To use one, call read_skill with its URI.
- refunds (skill://refunds/SKILL.md): Handle a refund. Use when a customer wants to return a book.
```

`client.extension(SkillsClientExtension)`에는 스킬과 스킬의 파일을 찾는 메서드가 세 가지 있습니다.

* `list_skills()`는 모든 페이지를 가져오되, 유효하지 않은 스킬은 제외합니다. 각 `Skill`은 하나의 **항목**으로, 스킬의 프런트매터와 각 파일의 크기 및 SHA-256 다이제스트를 담고 있습니다. 파일은 다운로드하지 않습니다.
* `get_skill(uri)`는 `SKILL.md`의 URI로 항목 하나를 가져옵니다. 서버가 목록에 넣지 않은 항목도 가져올 수 있습니다.
* `read_directory(uri)`는 서버가 지원하는 경우 `skill://refunds/references` 같은 디렉터리의 내용을 나열합니다.

세 메서드 모두 응답 형식이 잘못되었거나 서버가 Skills를 지원하지 않으면 `ValueError`를 발생시킵니다. Skills 지원 여부를 확인하려면 `SkillsClientExtension.identifier in (client.server_capabilities.extensions or {})` 표현식을 사용하세요.

### 모델이 스킬을 읽게 하기 {#letting-the-model-read-a-skill}

확장의 `read_file` 메서드로 `read_skill` 도구를 작성하세요.

```python title="skill_reader.py" hl_lines="19"
--8<-- "docs_src/skills/tutorial002_client.py"
```

`client.py`의 `async with` 블록 안에서 `SkillReader(client)` 객체를 만들고, 이 객체의 `read_skill` 메서드를 모델에 도구로 제공하세요. 구매자가 환불을 요청하면 모델은 `read_skill`을 호출해 지침을 읽은 다음, 한 번 더 호출해 `references/policy.md`를 읽습니다.

`read_file`은 각 파일을 반환하기 전에 **검증**합니다. 파일이 항목에 나열되어 있는지 확인하고, 파일의 크기와 다이제스트를 항목과 비교합니다. `SKILL.md`는 프런트매터도 비교합니다. 검사가 하나라도 실패하면 `SkillVerificationError`가 발생합니다.

스킬은 서버에서 바뀔 수 있으므로, `read_skill`은 모델이 `SKILL.md`를 읽을 때마다 최신 항목을 가져오고 나머지 파일을 그 항목과 대조합니다. 사용자가 스킬을 승인하는 방식이라면 `skill.resources`가 바뀔 때 다시 승인을 요청하세요.

* `file.content`에는 원시 바이트가 들어 있어 이미지 같은 파일에 쓸 수 있습니다.
* `resources`가 `"dynamic"`인 스킬에는 다이제스트가 없으므로, `allow_dynamic=True`를 전달하지 않으면 `read_file`이 `SkillVerificationError`를 발생시킵니다.
* 캐시된 사본처럼 이미 가지고 있는 바이트를 검사하려면 `mcp.extensions.skills.client`의 `verify_file(skill, path, content)` 함수를 호출하세요.
* 파일이 약 1MB를 넘으면 **[트랜스포트](../client/transports.md)**의 `max_sse_event_size` 값을 늘려야 할 수 있습니다.

!!! warning "스킬은 신뢰할 수 없는 입력입니다"
    다이제스트가 일치하면 서버가 명시한 바로 그 파일이라는 뜻일 뿐, 안전하다는 뜻은 아닙니다.
    스킬이 어느 서버에서 왔는지 모델에 알려 주고, 스킬의 스크립트를 실행하거나
    `allowed-tools`를 적용하기 전에 사용자에게 확인하세요. 호스트를 만들기 전에 이 확장의
    [보안 고려 사항](https://modelcontextprotocol.io/extensions/skills/overview#security-considerations)을
    읽어 보세요.

## 저수준 Server에서 사용하기 {#on-the-low-level-server}

**[저수준 Server](low-level-server.md)**에는 `apply_extensions`로 같은 확장을 등록하세요.

```python title="server.py" hl_lines="7"
--8<-- "docs_src/skills/tutorial003.py"
```

서버에 자체 리소스 핸들러가 있다면, 스킬 파일이 아닌 리소스는 계속 그 핸들러가 제공합니다.

## 사용자마다 다른 스킬 {#different-skills-for-different-users}

구매자와 직원이 같은 서버를 사용하지만, 할인을 적용하는 스킬은 직원에게만 보이게 하는 것이 좋습니다.

`Skills(directory)`는 `Skills(SkillCatalog(directory))`의 축약형입니다. **카탈로그**는 스킬 모음과 그에 속한 파일을 메모리에 보관합니다.

요청마다 카탈로그를 선택하려면 `get_catalog`에 비동기 함수를 전달하세요. 이 서버에 **[인가](../run/authorization.md)**를 추가하면 `staff` 스코프가 있는 호출자는 스킬을 추가로 받습니다.

```python title="server.py" hl_lines="12-14 17"
--8<-- "docs_src/skills/tutorial004.py"
```

호출자는 반환된 카탈로그에 있는 스킬만 나열하고 읽을 수 있습니다. 호출자에게 아무 스킬도 제공하지 않으려면 빈 `SkillCatalog()`를 반환하세요.

`get_catalog`를 사용하면 재시작 없이 스킬을 업데이트할 수도 있습니다. 파일이 바뀔 때 카탈로그를 새로 만들어 반환하세요.

## 핸들러 직접 작성하기 {#writing-your-own-handlers}

스킬이 메모리에 다 들어가지 않거나 읽을 때마다 내용이 생성된다면 `Skills(list_skills=..., get_skill=...)` 형태로 핸들러를 전달하세요. 각 핸들러는 비동기 함수이며, `(ctx, params)`를 받아 `mcp.extensions.skills.types`의 `ListSkillsResult` 또는 `GetSkillResult`를 반환합니다.

* 파일은 직접 리소스로 등록하세요. 스킬을 목록에서 빼더라도 읽는 것까지 막지는 못하므로, 리소스 핸들러에서도 접근 권한을 확인하세요.
* 각 항목은 `Skill(uri=..., frontmatter=..., resources=...)` 형태로 만드세요. `resources`에는 모든 파일을 나열하며, 내용의 다이제스트가 일정하지 않을 때는 `"dynamic"`을 지정합니다.
* `get_skill`은 `list_skills`에서 빠진 스킬까지 포함해, 호출자가 사용할 수 있는 모든 스킬의 항목을 반환해야 합니다.
* 클라이언트가 디렉터리 내용을 나열할 수 있게 하려면 `read_directory=` 인자도 전달하세요. 이 핸들러가 디스크에서 읽는다면 `mcp.shared.path_security.safe_join`으로 경로를 만드세요.
* 클라이언트가 결과를 캐시할 수 있게 하려면 결과에 `ttl_ms`를 설정하세요. `cache_scope="public"`은 결과가 모든 사용자에게 동일할 때만 사용하세요.

## 요약 {#recap}

* `Skills(directory)`는 `MCPServer`나 저수준 `Server`에서 스킬 디렉터리를 제공합니다.
* `Skills(SkillDefinition(...))` 형태는 Python으로 작성한 스킬을 제공합니다.
* `Skills(get_catalog=...)` 형태는 요청마다 스킬을 선택합니다.
* `Skills(list_skills=..., get_skill=...)` 형태를 사용하면 각 요청에 직접 응답할 수 있습니다.
* `client.extension(SkillsClientExtension)`은 서버의 스킬을 나열하며, 이 확장의 `read_file`은 파일을 다운로드하고 검증합니다.
