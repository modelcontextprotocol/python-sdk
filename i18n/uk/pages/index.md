---
translation:
  sections: [e81da19630149750, 8ecdd311dd3a1cb2, 32662ab4ec7acd30, 683a41491a442156, a07f3f5b151ab746, bf6e476b712930c0, 6de30c69c075f6ce]
  tool: 1
---
# MCP Python SDK {#mcp-python-sdk}

**Офіційний Python SDK для створення MCP-серверів і клієнтів.**

!!! info "Ця документація — для v2"
    Переходите з v1? Дивіться **[Що нового у v2](whats-new.md)**, **[Посібник з міграції](migration.md)** або **[документацію v1](https://py.sdk.modelcontextprotocol.io/v1/)**.

## Що таке MCP? {#what-is-mcp}

[Model Context Protocol](https://modelcontextprotocol.io) дозволяє створювати сервери, які надають дані та функціональність LLM-застосункам у безпечний і стандартизований спосіб. Уявіть це як веб-API, але розрахований на взаємодію з LLM. За допомогою цього SDK можна:

* **Створювати MCP-сервери**, які надають інструменти, ресурси та промпти будь-якому MCP-хосту.
* **Створювати MCP-клієнти**, що під'єднуються до будь-якого MCP-сервера.
* Працювати з усіма стандартними транспортами: stdio, Streamable HTTP і SSE.

## Можливості {#features}

* **Схеми з анотацій типів.** Пишіть [інструменти](servers/tools.md), [ресурси](servers/resources.md) і [промпти](servers/prompts.md) як звичайні функції Python. SDK генерує схеми та перевіряє аргументи.
* **Працює з будь-яким MCP-хостом.** [Під'єднайте свій сервер](get-started/real-host.md) до Claude, Cursor, VS Code та інших. Ваш сервер підтримує поточну версію протоколу та [попередні версії](run/legacy-clients.md).
* **Локально або віддалено.** [Запускайте сервер](run/index.md) через stdio чи Streamable HTTP або [додайте його до застосунку на FastAPI чи Starlette](run/asgi.md).
* **Клієнт з OAuth.** [Під'єднуйтеся до будь-якого MCP-сервера](client/index.md). [OAuth-клієнт](client/oauth.md) сам отримує, зберігає й оновлює токени доступу.
* **Готовий до продакшену.** Вимагайте [авторизації](run/authorization.md), трасуйте запити за допомогою [OpenTelemetry](run/opentelemetry.md) і [запускайте кілька робочих процесів](run/deploy.md).
* **Розширення.** Додавайте інтерактивні інтерфейси за допомогою [MCP Apps](advanced/apps.md), надавайте [Skills](advanced/skills.md) або [напишіть власне розширення](advanced/writing-extensions.md).
* **Легко тестувати.** [Викликайте свій сервер із pytest](get-started/testing.md) у пам'яті — без підпроцесів і портів.

SDK має в середньому понад 10 мільйонів завантажень на день. Серед проєктів, що його використовують, — [Claude Agent SDK](https://github.com/anthropics/claude-agent-sdk-python), [FastMCP](https://github.com/PrefectHQ/fastmcp), [Google ADK](https://github.com/google/adk-python), [OpenAI Agents SDK](https://github.com/openai/openai-agents-python) і [Strands Agents](https://github.com/strands-agents/harness-sdk).

Якщо SDK виявився корисним, [поставте йому зірку на GitHub](https://github.com/modelcontextprotocol/python-sdk).

## Вимоги {#requirements}

Python 3.11+.

## Встановлення {#installation}

=== "uv"

    ```bash
    uv add "mcp[cli]"
    ```

=== "pip"

    ```bash
    pip install "mcp[cli]"
    ```

Додатковий набір `[cli]` дає команду `mcp` — вона знадобиться для розробки.
Для чого потрібна кожна залежність, описано на сторінці [Встановлення](get-started/installation.md).

## Приклад {#example}

### Створення {#create-it}

Створіть файл `server.py`:

```python title="server.py"
--8<-- "docs_src/index/tutorial001.py"
```

Це вже готовий MCP-сервер.

Він надає один **інструмент**, `add`, і один шаблонний **ресурс**, `greeting://{name}`.

### Запуск {#run-it}

```console
uv run mcp dev server.py
```

Ця команда запускає сервер і відкриває [MCP Inspector](https://github.com/modelcontextprotocol/inspector) — інтерактивний інтерфейс, щоб його дослідити. Відкрийте URL, який вона надрукує.

!!! note
    Inspector — це застосунок на Node.js, тому `mcp dev` потребує `npx` у вашому `PATH`.

### Спробуйте самі {#try-it}

В Inspector перейдіть на вкладку **Tools** і викличте `add` з `a=1`, `b=2`.

У відповідь приходить `3`. ✨

Цю форму (обов'язкове цілочислове поле для `a` та ще одне для `b`) Inspector побудував з ваших анотацій типів. Так само зробить Claude і будь-який інший MCP-хост.

Тепер перейдіть на вкладку **Resources** і прочитайте `greeting://World`:

```text
Hello, World!
```

### Підсумки {#recap}

Погляньте ще раз на те, чого ви **не** писали:

* Жодної JSON Schema. `a: int, b: int` — це *і є* схема.
* Жодного розбору запитів, серіалізації чи коду валідації.
* Жодної обробки протоколу взагалі.

Ви написали дві функції Python з анотаціями типів і рядком документації. Решту робить SDK.

## Що далі {#where-to-go-next}

* **[Початок роботи](get-started/index.md)** проведе від встановлення до робочого, протестованого сервера.
* Створюєте застосунок, що *використовує* MCP-сервери? Почніть із розділу **[Клієнти](client/index.md)**.
* Уже маєте застосунок на FastAPI чи Starlette? Сторінка **[Додавання до наявного застосунку](run/asgi.md)** показує, як змонтувати в нього MCP-сервер.
* Шукаєте точне повідомлення про помилку? **[Усунення неполадок](troubleshooting.md)** упорядковано за дослівним текстом.
* Цікаво, що змінилося у v2? **[Що нового у v2](whats-new.md)** — п'ятихвилинний огляд.
* Переходите з v1? Почніть із **[Посібника з міграції](migration.md)**.
* Цікаво, як цей SDK пов'язаний із FastMCP? Дивіться **[MCPServer і FastMCP](fastmcp.md)**.
* Шукаєте точну сигнатуру? **[Довідник API](api/mcp/index.md)** згенеровано з вихідного коду.
* Читаєте разом з LLM? Цю документацію також опубліковано у форматі [llms.txt](https://llmstxt.org/):
  [llms.txt](https://py.sdk.modelcontextprotocol.io/llms.txt) — це покажчик сторінок, а
  [llms-full.txt](https://py.sdk.modelcontextprotocol.io/llms-full.txt) містить усі сторінки в одному файлі.
