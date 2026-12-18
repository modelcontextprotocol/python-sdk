---
translation:
  sections: [3c4f2f06b4e978b6, c19295e0bc661208, 42a1b91c5c3a0d4a, 2eb57992049671d9, 1ba83e9af37cc1b4, 4822586344b08d9e, 1c93afef72478992, b6b448f9eddd51dc, 9fdda52dc8e0d1bd, b64b1378f6e24ba8]
  tool: 1
---
# 실제 호스트에 연결하기 {#connect-to-a-real-host}

**호스트**는 서버가 최종적으로 들어가 동작하는 애플리케이션입니다. Claude Desktop, Claude Code, IDE가 여기에 해당하며, 사용자가 대화하는 상대가 바로 호스트입니다. 호스트 안에서는 MCP **클라이언트**가 서버를 자식 프로세스로 실행하고, 그 프로세스의 stdin과 stdout으로 통신합니다.

따라서 호스트에 연결할 때 할 일은 하나뿐입니다. **서버를 시작하는 명령**을 호스트에 알려 주면 됩니다. 이 페이지에 나오는 방법(CLI 명령 두 개, JSON 파일 세 개)은 모두 같은 명령을 넣는 위치만 다를 뿐입니다.

## 모든 호스트에서 쓰는 하나의 서버 {#one-server-every-host}

```python title="server.py" hl_lines="4 34-35"
--8<-- "docs_src/real_host/tutorial001.py"
```

파일 하나에 도구 두 개와 리소스 하나가 들어 있습니다. 이 파일에서 아래의 모든 호스트에 중요한 점은 세 가지입니다.

* `mcp.run()`을 인자 없이 호출하면 **stdio** 서버가 시작됩니다. 이 서버는 블로킹 상태로 stdin에서 프로토콜 메시지를 읽고 stdout에 메시지를 씁니다. 이 페이지의 모든 호스트가 이 트랜스포트를 사용합니다. 호스트가 파일을 자식 프로세스로 시작하고 두 파이프를 소유하므로, 연결할 때는 언제나 명령만 알려 주면 됩니다. 포트를 고를 일도 없고, 포트에서 수신 대기하는 것도 없습니다.
* `run()`은 `if __name__ == "__main__":` 아래에 있습니다. `mcp run`과 `mcp install`은 이 파일을 실행하지 않고 **임포트**하므로, `run()`을 조건문으로 감싸지 않으면 어디서든 모듈을 불러오는 순간 서버가 시작됩니다.
* 서버 객체는 `mcp`라는 이름의 모듈 수준 전역 변수입니다. `mcp run`이 찾는 이름이 바로 이것입니다(`server`와 `app`도 가능합니다). 다른 이름을 쓴다면 `mcp run server.py:bookshop`처럼 이름을 명시하세요.

호스트에 필요한 Python 코드는 이것이 전부입니다. 나머지는 설정입니다.

## 실행 명령 {#the-launch-command}

아래의 모든 호스트에 같은 명령을 사용합니다.

```bash
uv run --with "mcp[cli]" mcp run /absolute/path/to/server.py
```

명령 하나로 충분한 이유는 `uv run --with`가 그 자리에서 새 환경에 SDK를 설치하기 때문입니다. 어느 디렉터리에서나 동작하고, 프로젝트도 활성화할 가상 환경도 필요하지 않습니다. 이 점은 다른 어느 곳보다 여기서 중요합니다. 호스트는 평소 쓰는 셸이 아니라 **호스트 자신의** 작업 디렉터리에서 거의 비어 있는 환경으로 서버를 실행하기 때문입니다.

`mcp install`이 Claude Desktop 설정에 대신 기록해 주는 명령(아래 참고)도 이와 같습니다. 따라서 도구가 정확한 버전을 추가로 고정한다는 점만 빼면, 직접 입력하는 명령과 도구가 생성하는 명령이 일치합니다.

!!! tip "호스트가 `uv`를 찾지 못하는 경우"
    호스트는 최소한의 `PATH`로 서버를 실행하므로 그 안에 `uv`가 없을 수 있습니다. 이름만 적은
    `uv`를 `which uv`(macOS/Linux) 또는 `where uv`(Windows)로 확인한 절대 경로로 바꾸세요.
    `mcp install`도 바로 이렇게 기록합니다.

!!! note "로컬 실행을 다루는 페이지"
    여기 나오는 방법은 모두 호스트와 같은 컴퓨터에서 서버를 실행합니다. 호스트가 파일을 실행하고
    stdio로 통신하는 방식입니다. 개인용 도구나 컴퓨터 한 대에서 쓰는 도구에는 이 방식이 딱 맞습니다.
    파일이 **없는** 사람에게 서버를 제공하려면 **[PyPI에 게시](#publish-to-pypi)**하거나,
    같은 `mcp` 객체를 Streamable HTTP로 실행하고 **URL**을 알려 주세요.
    **[서버 실행하기](../run/index.md)**에서는 트랜스포트를 비교하고,
    **[배포와 확장](../run/deploy.md)**에서는 실제 호스트 이름으로 서버를 운영하는 방법을 다룹니다.

    또한 호스트는 MCP 클라이언트를 내장한 애플리케이션일 뿐이므로, 직접 작성한
    Python 코드도 호스트 역할을 할 수 있습니다. **[클라이언트 트랜스포트](../client/transports.md)**에서는
    `Client(StdioServerParameters(...))`로 같은 파일을 서브프로세스로 실행하고, **[테스트](testing.md)**에서는
    프로세스를 전혀 띄우지 않고 메모리 안에서 연결합니다.

## Claude Desktop {#claude-desktop}

SDK가 대신 설정해 줄 수 있는 유일한 호스트입니다.

```bash
uv run mcp install server.py
```

이게 전부입니다. `mcp install`은 파일을 임포트해 서버 이름을 읽고, Claude Desktop의 설정 파일을 찾아 실행 명령을 기록합니다. 이 과정에서 경로도 절대 경로로 변환하므로 직접 바꿀 필요가 없습니다.

특별히 복잡한 것은 없습니다. 기록되는 항목은 다음과 같습니다.

```json
{
  "mcpServers": {
    "Bookshop": {
      "command": "/absolute/path/to/uv",
      "args": [
        "run",
        "--frozen",
        "--with",
        "mcp[cli]==2.0.0",
        "mcp",
        "run",
        "/absolute/path/to/server.py"
      ]
    }
  }
}
```

앞 절의 실행 명령에 세 가지를 더한 것입니다. `uv`의 절대 경로를 쓰고, `uv`가 우연히 근처에 있는 잠금 파일을 고쳐 쓰지 않도록 `--frozen`을 붙이며, 현재 설치된 `mcp` 버전으로 정확히 고정합니다. 이 항목은 `claude_desktop_config.json`에 기록되며, 파일 위치는 다음과 같습니다.

* **macOS**: `~/Library/Application Support/Claude/claude_desktop_config.json`
* **Windows**: `%APPDATA%\Claude\claude_desktop_config.json`

이 파일은 직접 작성할 수도 있습니다. `mcp install`은 직접 작성할 때 흔히 하는 실수(상대 경로 사용)를 막기 위한 명령입니다.

창만 닫지 말고 Claude Desktop을 완전히 종료한 뒤 다시 여세요.

!!! warning
    Claude Desktop의 설정 **디렉터리**가 아직 없으면 `mcp install`은 `Claude app not found` 오류로
    실패합니다. Claude Desktop을 설치하고 한 번 실행하세요. 이때 디렉터리가 만들어집니다.

!!! tip
    Claude Desktop은 서버를 별도의 프로세스로 시작하므로 셸의 환경 변수가 전달되지
    않습니다. `uv run mcp install server.py -v API_KEY=abc123` 명령(또는 `-f .env`)을 사용하면 환경 변수가
    항목의 `env` 필드에 기록됩니다. `--name` 옵션으로 항목 이름을 바꿀 수 있으며, 기본값은 서버의 `name`입니다.

## Claude Code {#claude-code}

편집할 파일은 없습니다. `claude` CLI로 서버를 등록하세요. `--` 뒤에 오는 부분 전체가 실행 명령입니다.

```bash
claude mcp add bookshop -- uv run --with "mcp[cli]" mcp run /absolute/path/to/server.py
```

Claude Code 세션 안에서 `/mcp`를 실행해 `bookshop`이 연결되었고 도구가 목록에 나타나는지 확인하세요.

## Cursor {#cursor}

프로젝트 루트에 `.cursor/mcp.json` 파일을 만드세요.

```json
{
  "mcpServers": {
    "bookshop": {
      "command": "uv",
      "args": ["run", "--with", "mcp[cli]", "mcp", "run", "/absolute/path/to/server.py"]
    }
  }
}
```

Claude Desktop과 같은 `mcpServers` 키 아래에 똑같이 `command`와 `args`를 적습니다. Cursor의 MCP 설정에 서버가 나타나고 두 도구가 모두 표시됩니다.

## VS Code {#vs-code}

프로젝트 루트에 `.vscode/mcp.json` 파일을 만드세요.

```json
{
  "servers": {
    "bookshop": {
      "type": "stdio",
      "command": "uv",
      "args": ["run", "--with", "mcp[cli]", "mcp", "run", "/absolute/path/to/server.py"]
    }
  }
}
```

Cursor의 파일과 다른 점은 딱 두 가지입니다. 바깥을 감싸는 키가 `mcpServers`가 아닌 `servers`이고, 항목마다 `type`을 선언합니다. 신뢰 여부를 묻는 창에서 승인한 뒤 명령 팔레트에서 **MCP: List Servers**를 선택하면 `bookshop`이 실행 중으로 표시됩니다.

!!! note
    VS Code 1.99 이상에서 **GitHub Copilot** 확장에 로그인되어 있어야 합니다(Copilot Free로
    충분합니다). 또한 다른 모드에서는 도구를 호출하지 않으므로 Copilot Chat이 **Agent** 모드여야 합니다.

## 서버가 나타나지 않는 경우 {#it-doesnt-show-up}

호스트 설정을 수정하기 전에 실행 명령을 직접 실행해 보세요.

```bash
uv run --with "mcp[cli]" mcp run /absolute/path/to/server.py
```

아무것도 출력되지 않고 명령도 끝나지 않습니다. 이것이 정상입니다. stdio 서버는 호스트가 stdin으로 먼저 메시지를 보내기를 기다리는 중입니다(중지하려면 `Ctrl-C`를 누르세요). 트레이스백이 나오거나 곧바로 종료된다면 그것이 진짜 버그입니다. 이제 호스트를 거쳐 짐작할 필요 없이 오류를 직접 읽을 수 있습니다.

명령이 대기 상태로 머문다면 남은 원인은 거의 항상 다음 세 가지 중 하나입니다.

* **상대 경로를 사용했습니다.** 호스트는 서버를 등록할 때의 디렉터리가 아니라 **호스트 자신의** 작업 디렉터리에서 서버를 실행합니다. `/absolute/path/to/server.py`가 필요한 곳에 `server.py`를 적는 것이 가장 흔한 실패 원인입니다. 호스트가 `uv`도 찾지 못한다면 그 경로 역시 절대 경로여야 합니다.
* **호스트가 아직 이전 설정으로 실행 중입니다.** 호스트는 시작할 때 설정을 읽습니다. 특히 Claude Desktop은 창만 닫지 말고 **완전히 종료**한 뒤 다시 열어야 `claude_desktop_config.json`의 수정 내용이 반영됩니다.
* **출력을 우회시키는 구간 밖에서 무언가가 stdout에 기록되었습니다.** stdio에서는 stdout이 **곧** 프로토콜입니다. 서버 실행 중에는 의도치 않은 출력이 플러시되더라도 SDK가 stderr로 우회시킵니다. 하지만 그 전에 출력이 stdout으로 플러시되거나(래퍼 스크립트의 echo 출력, 버퍼링하지 않는 프로세스에서 임포트 시점에 호출한 `print()`), 버퍼에 남아 있던 `print()` 출력이 인터프리터 종료 시 배출되면 호스트는 손상된 메시지를 받고 연결을 끊습니다. 로그는 기본 `logging` 설정으로 남기세요. 이 설정의 stderr 핸들러는 레코드마다 플러시합니다. 사용자 정의 핸들러도 stdout을 피해야 합니다. 자세한 내용은 **[로깅](../handlers/logging.md)**에서 확인하세요.

Claude Desktop은 서버마다 로그를 남깁니다. `mcp-server-<NAME>.log`에는 서버의 stderr가, 같은 위치의 `mcp.log`에는 연결 내역이 기록됩니다. 두 파일은 macOS에서는 `~/Library/Logs/Claude`, Windows에서는 `%APPDATA%\Claude\logs` 아래에 있습니다.

이 세 가지 외의 문제는 **[문제 해결](../troubleshooting.md)** 페이지를 참고하세요.

## PyPI에 게시하기 {#publish-to-pypi}

다른 사람이 각자의 컴퓨터에서 서버를 실행할 수 있게 하려면 Python 패키지로 게시하세요.

`bookshop-mcp`를 PyPI에서 아직 쓰이지 않는 이름으로 바꿔 프로젝트를 만드세요.

```bash
uv init --package --python 3.11 bookshop-mcp
cd bookshop-mcp
uv add "mcp>=2,<3"
```

잠금 파일은 사용자에게 전달되지 않으므로 `<3` 조건을 유지하세요. 이 조건은 SDK의 새 메이저 버전 때문에 서버가 동작하지 않게 되는 일을 막아 줍니다.

`__init__.py`의 내용을 서버 코드로 바꾸고, `main`이라는 함수에서 `mcp.run()`을 호출하세요.

```python title="src/bookshop_mcp/__init__.py" hl_lines="12-13"
--8<-- "docs_src/real_host/tutorial002.py"
```

도구가 `async` 함수이더라도 `main`은 일반 `def` 함수여야 합니다.

`main`을 호출하는 명령을 uv가 이미 추가해 두었으므로 `if __name__ == "__main__":` 블록은 필요하지 않습니다.

```toml title="pyproject.toml"
[project.scripts]
bookshop-mcp = "bookshop_mcp:main"
```

!!! tip
    서버를 [MCP Registry](https://modelcontextprotocol.io/registry/package-types#pypi-packages)에도 등록할 계획이라면
    빌드하기 전에 README에 `mcp-name:` 줄을 추가하세요. 레지스트리는 이 줄로 패키지 소유권을 확인합니다.

[패키지를 빌드하고 게시하세요](https://docs.astral.sh/uv/guides/package/). 그러면 uv를 설치한 사람은 누구나 다음을 실행 명령으로 사용할 수 있습니다.

```bash
uvx <your-package>
```

`uvx`는 PyPI에서 패키지를 설치하고 패키지와 이름이 같은 명령을 실행하므로, 한쪽 이름을 바꾸면 다른 쪽도 함께 바꾸세요.

## 요약 {#recap}

* **호스트**(Claude Desktop, IDE)는 MCP 클라이언트를 실행하고, 이 클라이언트가 서버를 자식 프로세스로 띄워 stdio로 통신합니다. 연결한다는 것은 호스트에 실행 명령 하나를 알려 준다는 뜻입니다.
* 그 명령은 `uv run --with "mcp[cli]" mcp run /absolute/path/to/server.py`입니다. 가상 환경을 활성화할 필요가 없고 어느 디렉터리에서나 동작합니다.
* **Claude Desktop**은 `mcp install`이 대신 설정해 주는 유일한 호스트입니다. 같은 명령(`uv`의 절대 경로, `--frozen`, 설치된 버전과 정확히 일치하는 버전 고정 포함)을 `claude_desktop_config.json`에 기록해 주므로 직접 작성할 필요가 없습니다.
* **Claude Code**에서는 `claude mcp add bookshop -- <launch command>` 명령을 사용합니다. **Cursor**에서는 `.cursor/mcp.json`의 `mcpServers` 아래에 적습니다. **VS Code**에서는 `.vscode/mcp.json`의 `servers` 아래에 적고, 항목마다 `type`을 지정합니다.
* stdio 서버를 공유하려면 PyPI에 게시하세요. 그러면 실행 명령은 `uvx <your-package>`가 됩니다.
* 어디서나 절대 경로를 사용하고, 설정을 수정한 뒤에는 호스트를 다시 시작하고, SDK 외에는 어떤 것도 stdout에 쓰지 못하게 하세요.

이 페이지의 모든 호스트는 같은 명령으로 같은 파일에 연결했습니다. 이 파일이 무엇을 **노출**할 수 있는지는 나머지 문서에서 다룹니다. **[도구](../servers/tools.md)**와 **[리소스](../servers/resources.md)**를 살펴보고, stdio 외의 모든 트랜스포트는 **[서버 실행하기](../run/index.md)**에서 확인하세요.
