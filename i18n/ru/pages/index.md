---
translation:
  sections: [e81da19630149750, 8ecdd311dd3a1cb2, 32662ab4ec7acd30, 683a41491a442156, a07f3f5b151ab746, bf6e476b712930c0, 6de30c69c075f6ce]
  tool: 1
---
# MCP Python SDK {#mcp-python-sdk}

**Официальный Python SDK для создания MCP-серверов и клиентов.**

!!! info "Это документация для v2"
    Переходите с v1? См. **[Что нового в v2](whats-new.md)**, **[Руководство по миграции](migration.md)** или **[документацию v1](https://py.sdk.modelcontextprotocol.io/v1/)**.

## Что такое MCP? {#what-is-mcp}

[Model Context Protocol](https://modelcontextprotocol.io) позволяет создавать серверы, которые безопасно и единообразно предоставляют данные и функциональность приложениям на основе LLM. Это похоже на веб-API, только рассчитанный на взаимодействие с LLM. С этим SDK можно:

* **Создавать MCP-серверы**, которые предоставляют инструменты, ресурсы и промпты любому MCP-хосту.
* **Создавать MCP-клиенты**, подключающиеся к любому MCP-серверу.
* Использовать все стандартные транспорты: stdio, Streamable HTTP и SSE.

## Возможности {#features}

* **Схемы по аннотациям типов.** Пишите [инструменты](servers/tools.md), [ресурсы](servers/resources.md) и [промпты](servers/prompts.md) как обычные функции Python. SDK генерирует схемы и проверяет аргументы.
* **Работает с любым MCP-хостом.** [Подключите сервер](get-started/real-host.md) к Claude, Cursor, VS Code и другим. Сервер поддерживает текущую версию протокола и [более ранние версии](run/legacy-clients.md).
* **Локально или удалённо.** [Запускайте сервер](run/index.md) по stdio или Streamable HTTP либо [добавьте его в приложение на FastAPI или Starlette](run/asgi.md).
* **Клиент с OAuth.** [Подключайтесь к любому MCP-серверу](client/index.md). [OAuth-клиент](client/oauth.md) сам получает, хранит и обновляет токены доступа.
* **Готов к production.** Требуйте [авторизацию](run/authorization.md), отслеживайте запросы с помощью [OpenTelemetry](run/opentelemetry.md) и [запускайте несколько рабочих процессов](run/deploy.md).
* **Расширения.** Добавляйте интерактивные интерфейсы с помощью [MCP Apps](advanced/apps.md), предоставляйте [Skills](advanced/skills.md) или [напишите собственное расширение](advanced/writing-extensions.md).
* **Удобно тестировать.** [Вызывайте сервер из pytest](get-started/testing.md) в памяти — без подпроцессов и портов.

У SDK в среднем более 10 миллионов загрузок в день. Его используют, в частности, [Claude Agent SDK](https://github.com/anthropics/claude-agent-sdk-python), [FastMCP](https://github.com/PrefectHQ/fastmcp), [Google ADK](https://github.com/google/adk-python), [OpenAI Agents SDK](https://github.com/openai/openai-agents-python) и [Strands Agents](https://github.com/strands-agents/harness-sdk).

Если SDK окажется полезным, [поставьте ему звезду на GitHub](https://github.com/modelcontextprotocol/python-sdk).

## Требования {#requirements}

Python 3.11+.

## Установка {#installation}

=== "uv"

    ```bash
    uv add "mcp[cli]"
    ```

=== "pip"

    ```bash
    pip install "mcp[cli]"
    ```

Дополнение `[cli]` добавляет команду `mcp`; она пригодится при разработке.
О том, для чего нужна каждая зависимость, см. раздел [Установка](get-started/installation.md).

## Пример {#example}

### Создание {#create-it}

Создайте файл `server.py`:

```python title="server.py"
--8<-- "docs_src/index/tutorial001.py"
```

Это уже готовый MCP-сервер.

Он предоставляет один **инструмент**, `add`, и один шаблонный **ресурс**, `greeting://{name}`.

### Запуск {#run-it}

```console
uv run mcp dev server.py
```

Эта команда запускает сервер и открывает [MCP Inspector](https://github.com/modelcontextprotocol/inspector) — интерактивный интерфейс, в котором можно его исследовать. Откройте URL, который она выведет.

!!! note
    Inspector — приложение на Node.js, поэтому для `mcp dev` нужен `npx` в `PATH`.

### Попробуйте сами {#try-it}

В Inspector перейдите на вкладку **Tools** и вызовите `add` с параметрами `a=1`, `b=2`.

В ответ приходит `3`. ✨

Inspector построил эту форму (обязательное целочисленное поле для `a` и ещё одно для `b`) по аннотациям типов. Так же поступит Claude и любой другой MCP-хост.

Теперь перейдите на вкладку **Resources** и прочитайте `greeting://World`:

```text
Hello, World!
```

### Итоги {#recap}

Посмотрите ещё раз, чего писать **не** пришлось:

* Никакой JSON Schema. `a: int, b: int` *и есть* схема.
* Ни разбора запросов, ни сериализации, ни кода валидации.
* Вообще никакой обработки протокола.

Вы написали две функции на Python с аннотациями типов и строкой документации. Остальное делает SDK.

## Что дальше {#where-to-go-next}

* **[Начало работы](get-started/index.md)** проведёт от установки до работающего и протестированного сервера.
* Создаёте приложение, которое *использует* MCP-серверы? Начните со страницы **[Клиенты](client/index.md)**.
* Уже есть приложение на FastAPI или Starlette? На странице **[Добавление в существующее приложение](run/asgi.md)** показано, как встроить в него MCP-сервер.
* Ищете точный текст ошибки? Раздел **[Устранение неполадок](troubleshooting.md)** упорядочен по дословным сообщениям.
* Интересно, что изменилось в v2? **[Что нового в v2](whats-new.md)** — пятиминутный обзор.
* Переходите с v1? Начните с **[Руководства по миграции](migration.md)**.
* Интересно, как этот SDK связан с FastMCP? См. **[MCPServer и FastMCP](fastmcp.md)**.
* Ищете точную сигнатуру? **[Справочник API](api/mcp/index.md)** генерируется из исходного кода.
* Читаете вместе с LLM? Эта документация также публикуется в формате [llms.txt](https://llmstxt.org/):
  [llms.txt](https://py.sdk.modelcontextprotocol.io/llms.txt) — это указатель страниц, а
  [llms-full.txt](https://py.sdk.modelcontextprotocol.io/llms-full.txt) содержит все страницы в одном файле.
