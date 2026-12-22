---
translation:
  sections: [d3263b27556c70c3, 015d349b2dda83ce, 6e562895b0edf3a0, 23baab78107ff2e3, 79f5223a8739e511, 51848ceb46f5050b, 9a1b13e1f60d8a8a]
  tool: 1
---
# Использование расширений {#using-extensions}

**Расширение** добавляет в MCP необязательную возможность. Она работает, когда её поддерживают и сервер, и клиент.

В SDK входят два расширения, а другие можно установить как пакеты Python:

* **[Skills](skills.md)** позволяет серверу давать агенту инструкции для задачи, например для оформления возврата.
* **[MCP Apps](apps.md)** позволяет инструменту показывать пользователю интерактивный HTML-интерфейс.

По умолчанию расширения выключены. Чтобы включить расширение, передайте его в `extensions=[...]` при создании сервера или клиента.

В примерах на этой странице используется расширение Skills, которому нужен набор дополнительных зависимостей `skills`:

```bash
uv add "mcp[cli,skills]"
```

## На сервере {#using-an-extension}

Создайте расширение и передайте его в `MCPServer`:

```python title="server.py" hl_lines="3 6"
--8<-- "docs_src/skills/tutorial001.py"
```

У каждого расширения свои аргументы. `Skills` принимает каталог с навыками. Создайте в нём навык:

```markdown title="skills/refunds/SKILL.md"
---
name: refunds
description: Handle a refund. Use when a customer wants to return a book.
---

Call `get_order`. If the book arrived in the last 30 days, call `request_refund`.
```

После включения расширения меняются две вещи:

* Сервер обрабатывает новые запросы. Например, Skills добавляет запрос, который возвращает список навыков сервера.
* Сервер указывает расширение в своих **возможностях** — по ним клиенты узнают, что он поддерживает.

Клиент без поддержки Skills по-прежнему может подключаться и вызывать инструменты.

## На клиенте {#using-a-client-extension}

Клиент и сервер используют разные классы. Клиентский класс для Skills — `SkillsClientExtension`:

```python title="client.py" hl_lines="4 8-10"
--8<-- "docs_src/extensions/skills_client.py"
```

* `extensions=[SkillsClientExtension()]` включает расширение. Клиент сообщает серверу, что поддерживает Skills.
* `client.extension(SkillsClientExtension)` находит включённое расширение и возвращает объект, который отправляет его запросы: здесь
  это `SkillsClient`. Метод работает только внутри блока `async with`.
* `skills.list_skills()` запрашивает у сервера его навыки.

Запустите сервер:

```console
uv run mcp run server.py --transport streamable-http
```

Затем выполните команду `uv run client.py` во втором терминале:

```text
refunds: Handle a refund. Use when a customer wants to return a book.
```

### Проверка поддержки расширения на сервере {#checking-that-a-server-supports-an-extension}

У каждого расширения есть **идентификатор**, например `io.modelcontextprotocol/skills`. Если вы подключаетесь к серверам, которыми
не управляете, перед использованием расширения проверьте, есть ли его идентификатор в возможностях сервера:

```python
def supports_skills(client: Client) -> bool:
    extensions = client.server_capabilities.extensions or {}
    return "io.modelcontextprotocol/skills" in extensions
```

### Расширения без клиентского класса {#extensions-without-a-client-class}

У MCP Apps нет клиентского класса, потому что за отображение HTML отвечает ваш собственный код. Чтобы сообщить серверу, что клиент поддерживает
MCP Apps, используйте функцию `advertise()`. Она принимает идентификатор и настройки, которых требует спецификация расширения, и
возвращает расширение, которое нужно передать в `Client`:

```python
from mcp import Client
from mcp.client import advertise

apps = advertise("io.modelcontextprotocol/ui", {"mimeTypes": ["text/html;profile=mcp-app"]})
client = Client("http://localhost:8000/mcp", extensions=[apps])
```

## В низкоуровневом классе Server {#on-the-low-level-server}

У **[низкоуровневого класса Server](low-level-server.md)** нет аргумента `extensions`. До запуска сервера один раз вызовите `apply_extensions`,
передав сразу все расширения:

```python title="server.py" hl_lines="7"
--8<-- "docs_src/skills/tutorial003.py"
```

Расширение, которое добавляет инструменты (например, MCP Apps), работает только с `MCPServer`.

## Перед включением расширения {#what-an-extension-cannot-do}

Расширение работает в вашем процессе. Оно может читать и изменять запросы и результаты даже после того, как их проверил ваш собственный слой
**[middleware](middleware.md)**, поэтому включайте только те расширения, которым доверяете.

У `client.extension()` и `apply_extensions` [предварительный статус](extension-points.md#provisional-apis), то есть они
могут измениться в минорном выпуске 2.x.

## Создание собственного расширения {#writing-your-own}

<span id="the-identifier"></span><span id="contributing-tools"></span><span id="serving-your-own-methods"></span>
<span id="the-client-side"></span><span id="intercepting-toolscall"></span><span id="extension-verbs"></span>
<span id="writing-a-client-extension"></span>
О том, как добавить в MCP собственную возможность, читайте на странице **[Создание расширения](writing-extensions.md)**.

## Итоги {#recap}

* Передавайте расширения в `MCPServer` или `Client` через `extensions=[...]`. Для низкоуровневого класса `Server` вызывайте `apply_extensions`.
* `client.extension(...)` возвращает объект, который отправляет запросы расширения.
* `client.server_capabilities.extensions` показывает, какие расширения поддерживает сервер.
