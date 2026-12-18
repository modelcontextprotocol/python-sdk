---
translation:
  sections: [72f9c964769076dd, 9a2c14e10935b515, c11ec0d072ee64a2, 8aee1e78c8237fb8, 9f93bb5fd4e10d86, 35e248e8c3c85e19, 55343cb7f250dc7b]
  tool: 1
---
# 자동 완성 {#completions}

서버를 기반으로 UI를 만드는 클라이언트는 사용자가 입력하는 동안 언어 이름, 저장소 이름, 파일 경로 같은 인자 값을 자동으로 완성하려고 합니다.

서버는 **자동 완성**으로 이런 추천 값을 제공합니다.

## 자동 완성할 대상 {#something-worth-completing}

자동 완성은 **프롬프트**의 인자와 **리소스 템플릿**의 매개변수, 딱 두 가지에만 적용됩니다. 그러니 이 둘을 하나씩 갖춘 서버로 시작하세요.

```python title="server.py" hl_lines="6 12"
--8<-- "docs_src/completions/tutorial001.py"
```

아직 자동 완성과 관련된 코드는 없습니다.

* `review_code`는 `language`를 받습니다. 어떤 표기가 허용되는지 사용자가 추측하게 만들지 않는 것이 좋습니다.
* `github_repo`는 `owner`와 `repo`를 받습니다. 둘 다 자유 입력란으로 두면 쓰기 불편한 폼이 됩니다.

## 자동 완성 핸들러 {#the-completion-handler}

`@mcp.completion()` 데코레이터를 붙인 함수를 **하나** 추가하세요.

```python title="server.py" hl_lines="21-29"
--8<-- "docs_src/completions/tutorial002.py"
```

* 핸들러는 서버마다 하나입니다. 모든 자동 완성 요청이 여기로 들어오므로, 자동 완성할 대상에 따라 분기합니다.
* `async def`로 정의해야 합니다. SDK가 이 함수를 await하기 때문입니다.
* 핸들러는 인자 세 개를 받습니다.
  * `ref`: **어느** 프롬프트 또는 리소스 템플릿인지를 `PromptReference`나 `ResourceTemplateReference`로 나타냅니다. 둘은 `isinstance`로 구분합니다.
  * `argument`: `argument.name`은 자동 완성할 인자이고, `argument.value`는 사용자가 지금까지 입력한 내용입니다.
  * `context`: 이미 값이 정해진 인자입니다. 지금은 넘어가세요.
* `Completion(values=[...])` 객체를 반환하고, 추천할 값이 없으면 `None`을 반환합니다.

!!! tip
    `argument.value`는 사용자가 입력한 접두사입니다. SDK는 필터링을 대신 해 주지 **않습니다**.
    `startswith` 검사는 직접 작성해야 합니다.

### 직접 해 보기 {#try-it}

**[테스트](../get-started/testing.md)**에서 소개한 인메모리 `Client`로 실행해 보세요.
`ref=PromptReference(name="review_code")` 및 `argument={"name": "language", "value": "py"}` 인자를
전달해 `client.complete()`를 호출하세요.

```python
result.completion.values  # ['python']
```

* `ref`는 핸들러가 받는 것과 같은 참조 타입입니다.
* `argument`는 `name`과 `value`, 딱 두 개의 키만 있는 평범한 딕셔너리입니다.

빈 `value`를 보내면 전체 목록이 돌아옵니다. `lang.startswith("")` 조건은 모든 언어에서 참이기 때문입니다.

```python
result.completion.values  # ['go', 'javascript', 'python', 'rust', 'typescript']
```

핸들러가 인식하지 못하는 인자인 `code`의 자동 완성을 요청하면 핸들러는 `None`을 반환하고, SDK가 이를 빈 목록으로 바꿉니다.

```python
result.completion.values  # []
```

`None`은 "추천 값 없음"을 뜻할 뿐, 결코 오류가 아닙니다. 이때 UI는 일반 텍스트 입력란을 대신 사용합니다.

## 선언한 적 없는 지원 기능 {#a-capability-you-never-declared}

핸들러 등록이 곧 선언입니다. 클라이언트를 연결해 확인해 보세요.

```python
client.server_capabilities.completions  # CompletionsCapability()
```

어디에도 `completions`를 적지 않았습니다. SDK가 핸들러를 보고 지원 기능을 대신 선언한 것입니다. 모든 **선택적** 지원 기능이 이렇게 동작하며, 핸들러가 곧 선언입니다. (세 가지 프리미티브는 선택 사항이 아닙니다. `MCPServer`는 핸들러가 있든 없든 이 세 가지를 항상 선언합니다.)

!!! check
    핸들러가 없는 첫 번째 `server.py` 파일로 돌아가서 그대로 요청해 보세요. 호출이
    JSON-RPC 오류로 실패합니다.

    ```text
    Method not found
    ```

    그리고 `client.server_capabilities.completions`는 `None`입니다. 지원 기능이 있는 이유가 바로 여기에 있습니다.
    올바르게 동작하는 클라이언트는 지원 기능을 확인하고, 서버가 응답할 수 없는 요청은 아예 보내지 않습니다.

## 다른 인자에 의존하는 인자 {#dependent-arguments}

`github://repos/{owner}/{repo}`에는 매개변수가 두 개 있고, `repo`에 쓸 만한 값은 먼저 어떤 `owner`를 골랐는지에 따라 달라집니다.

이럴 때 `context`를 사용합니다. 여기에는 사용자가 **이미 값을 정한** 인자가 담겨 있습니다.

```python title="server.py" hl_lines="8-11 34-38"
--8<-- "docs_src/completions/tutorial003.py"
```

* 새 분기는 템플릿의 `repo` 매개변수를 자동 완성할 때 실행됩니다.
* `context.arguments`는 지금까지 고른 값(여기서는 `owner`)을 담은 `dict[str, str] | None`입니다.
* 아직 `owner`가 없으면 마땅히 추천할 값도 없으므로 핸들러는 `None`을 반환합니다.

클라이언트는 이렇게 정해진 값을 `context_arguments=` 인자로 보냅니다. 이번에는 `ref`가
`ResourceTemplateReference(uri="github://repos/{owner}/{repo}")`입니다. 빈 `value`로 `repo`의
자동 완성을 요청하면서 `context_arguments={"owner": "modelcontextprotocol"}` 인자를 전달하세요.

```python
result.completion.values  # ['python-sdk', 'typescript-sdk', 'inspector']
```

`context_arguments=` 인자를 빼면 같은 호출이 `[]` 값을 반환합니다. 핸들러는 소유자를 알기 전에는 어떤 저장소를 추천할지 알 수 없습니다.

## 긴 목록 {#long-lists}

응답 하나에는 값을 최대 **100개**까지 담을 수 있으므로 가장 잘 맞는 값을 앞에 두세요. 300개를 반환하면 SDK는 앞의 100개를 `total=300`, `has_more=True`와 함께 보내며, 덕분에 UI는 "외 200개"라고 표시할 수 있습니다.

쿼리에 `LIMIT`을 쓰는 등 목록을 직접 줄인다면 `Completion`에 `has_more=True`를 설정하고, 전체 개수를 알면 `total=` 값도 설정하세요.

## 요약 {#recap}

* 자동 완성은 **프롬프트 인자**와 **리소스 템플릿 매개변수**의 값을 추천합니다. 그 외에는 적용되지 않습니다.
* `@mcp.completion()`으로 하나뿐인 핸들러를 등록합니다. 시그니처는 `async def (ref, argument, context) -> Completion | None`입니다.
* `isinstance(ref, ...)` 결과와 `argument.name`으로 분기하세요. `argument.value`를 기준으로 직접 필터링하세요.
* `None`은 빈 목록이 됩니다. 결코 오류가 아닙니다.
* `context.arguments`에는 이미 정해진 값이 담기며, 클라이언트는 이 값을 `context_arguments=` 인자로 전달합니다.
* 핸들러를 등록하는 순간 `completions` 지원 기능이 나타납니다. 핸들러가 없으면 요청은 `Method not found`로 실패합니다.

추천 값은 사용자가 프롬프트나 템플릿을 아직 **채우고 있을 때** 도움이 됩니다. 도구 호출 **도중에** 사용자에게 질문하려면 **[사용자 입력 요청(elicitation)](../handlers/elicitation.md)**을 사용하세요. 도구가 텍스트 외에 반환할 수 있는 것은 모두 **[이미지, 오디오, 아이콘](media.md)**에서 다룹니다.
