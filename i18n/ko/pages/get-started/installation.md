---
translation:
  sections: [b870c1169263e51e, 2bf89a5f4448cc6e, 2c600953821ec75c]
  tool: 1
---
# 설치 {#installation}

Python SDK는 PyPI에 [`mcp`](https://pypi.org/project/mcp/)라는 이름으로 올라와 있습니다. **Python 3.11 이상**이 필요합니다.

이 문서는 현재 안정 릴리스 계열인 **v2**를 설명합니다.

=== "uv"

    ```bash
    uv add "mcp[cli]"
    ```

=== "pip"

    ```bash
    pip install "mcp[cli]"
    ```

!!! note "v1에서 넘어오는 경우"
    v2는 호환성이 깨지는 변경이 포함된 메이저 버전이며, 해당 변경은 **[마이그레이션 가이드](../migration.md)**에서
    모두 다룹니다. 작성한 **패키지**가 `mcp`에 의존하는데 아직 마이그레이션할 준비가 되지 않았다면,
    버전을 고정하지 않고 의존성을 해석해도 1.x 계열에 머물도록 `<2` 상한(예: `mcp>=1.28,<2`)을 유지하세요.

## 설치되는 항목 {#what-gets-installed}

SDK를 사용하는 데 꼭 알아야 하는 내용은 아니지만, 각 의존성의 용도가 궁금하다면 다음을 참고하세요.

* `mcp-types`: 모든 프로토콜 타입(요청, 결과, 콘텐츠 블록)을 담은 별도 패키지로, 버전이 SDK와 함께 올라갑니다. `mcp`에 의존하는 코드는 `mcp.types` 별칭으로 이 패키지를 임포트합니다(이 문서의 모든 `from mcp.types import ...` 구문이 여기에 해당합니다). SDK 없이 `mcp-types`를 설치하는 프로젝트에서만 `mcp_types`를 직접 임포트하세요.
* [`anyio`](https://anyio.readthedocs.io/): 비동기 런타임입니다. SDK 전체가 anyio 기반으로 작성되어 `asyncio`와 `trio` 어느 쪽에서든 실행됩니다.
* [`pydantic`](https://docs.pydantic.dev/): 모든 `mcp.types` 모델의 기반이며, 스키마 생성과 검증도 전부 담당합니다.
* [`httpx2`](https://pypi.org/project/httpx2/): Streamable HTTP 및 SSE **클라이언트** 트랜스포트가 사용하는 HTTP 클라이언트로, 서버 전송 이벤트를 기본으로 지원합니다.
* [`starlette`](https://starlette.dev/), [`uvicorn`](https://uvicorn.dev/), [`sse-starlette`](https://pypi.org/project/sse-starlette/), [`python-multipart`](https://pypi.org/project/python-multipart/): HTTP **서버** 트랜스포트를 구성합니다.
* [`jsonschema`](https://pypi.org/project/jsonschema/): 도구의 구조화된 출력이 선언된 출력 스키마에 맞는지 검증합니다.
* [`pyjwt[crypto]`](https://pyjwt.readthedocs.io/): 인가에 필요한 OAuth 토큰을 처리합니다.
* [`opentelemetry-api`](https://opentelemetry-python.readthedocs.io/): 경량 API만 포함하므로, OpenTelemetry SDK와 익스포터를 직접 설치하지 않는 한 SDK의 트레이싱 미들웨어에는 비용이 들지 않습니다.
* [`typing-extensions`](https://typing-extensions.readthedocs.io/)와 [`typing-inspection`](https://pypi.org/project/typing-inspection/): Python 3.11에서 최신 타입 기능을 제공합니다.
* [`pywin32`](https://pypi.org/project/pywin32/): Windows 전용이며, `stdio` 서브프로세스 관리에 사용됩니다.

## 선택적 추가 기능 {#optional-extras}

* `mcp[cli]`는 `mcp` 명령줄 도구(`mcp dev`, `mcp run`, `mcp install`)에 필요한 [`typer`](https://typer.tiangolo.com/)와 [`python-dotenv`](https://pypi.org/project/python-dotenv/)를 추가합니다. 개발 중에는 설치해 두는 것이 좋지만, 배포된 서버에서는 필요하지 않을 수 있습니다.
* `mcp[rich]`는 서버 로그를 더 보기 좋게 만들어 주는 [`rich`](https://rich.readthedocs.io/)를 추가합니다.
* `mcp[skills]`는 **[스킬](../advanced/skills.md)**에서 `SKILL.md` 파일을 읽는 데 필요한 [`pyyaml`](https://pypi.org/project/PyYAML/)을 추가합니다.
