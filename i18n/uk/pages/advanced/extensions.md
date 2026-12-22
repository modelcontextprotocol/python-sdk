---
translation:
  sections: [d3263b27556c70c3, 015d349b2dda83ce, 6e562895b0edf3a0, 23baab78107ff2e3, 79f5223a8739e511, 51848ceb46f5050b, 9a1b13e1f60d8a8a]
  tool: 1
---
# Використання розширень {#using-extensions}

**Розширення** додає до MCP необов'язкову функціональність. Вона працює, коли її підтримують і сервер, і клієнт.

SDK містить два розширення, а інші можна встановити як пакети Python:

* **[Skills](skills.md)** дає серверу змогу передати агентові інструкції для завдання, наприклад для повернення коштів.
* **[MCP Apps](apps.md)** дає інструменту змогу показати користувачеві інтерактивний HTML-інтерфейс.

За замовчуванням розширення вимкнено. Щоб увімкнути розширення, передайте його в `extensions=[...]`, коли створюєте сервер або клієнт.

У прикладах на цій сторінці використано розширення Skills, якому потрібен додатковий набір залежностей `skills`:

```bash
uv add "mcp[cli,skills]"
```

## На сервері {#using-an-extension}

Створіть розширення й передайте його в `MCPServer`:

```python title="server.py" hl_lines="3 6"
--8<-- "docs_src/skills/tutorial001.py"
```

Кожне розширення має власні аргументи. `Skills` приймає каталог із вашими навичками. Створіть у ньому навичку:

```markdown title="skills/refunds/SKILL.md"
---
name: refunds
description: Handle a refund. Use when a customer wants to return a book.
---

Call `get_order`. If the book arrived in the last 30 days, call `request_refund`.
```

Коли розширення ввімкнено, змінюються дві речі:

* Сервер обробляє нові запити. Наприклад, Skills додає запит, який повертає список навичок сервера.
* Сервер зазначає розширення серед своїх **можливостей** — із них клієнти дізнаються, що він підтримує.

Клієнт, який не підтримує Skills, усе одно може під'єднатися й викликати інструменти.

## На клієнті {#using-a-client-extension}

Клієнт використовує інший клас, ніж сервер. Для Skills це `SkillsClientExtension`:

```python title="client.py" hl_lines="4 8-10"
--8<-- "docs_src/extensions/skills_client.py"
```

* `extensions=[SkillsClientExtension()]` вмикає розширення. Клієнт повідомляє серверу, що підтримує Skills.
* `client.extension(SkillsClientExtension)` знаходить увімкнене розширення й повертає об'єкт, який надсилає його запити: тут
  це `SkillsClient`. Це працює лише всередині блоку `async with`.
* `skills.list_skills()` запитує в сервера його навички.

Запустіть сервер:

```console
uv run mcp run server.py --transport streamable-http
```

Потім виконайте `uv run client.py` у другому терміналі:

```text
refunds: Handle a refund. Use when a customer wants to return a book.
```

### Перевірка підтримки розширення на сервері {#checking-that-a-server-supports-an-extension}

Кожне розширення має **ідентифікатор**, наприклад `io.modelcontextprotocol/skills`. Якщо під'єднуєтеся до серверів, яких
не контролюєте, перевірте, чи є цей ідентифікатор серед можливостей сервера, перш ніж використовувати розширення:

```python
def supports_skills(client: Client) -> bool:
    extensions = client.server_capabilities.extensions or {}
    return "io.modelcontextprotocol/skills" in extensions
```

### Розширення без клієнтського класу {#extensions-without-a-client-class}

MCP Apps не має клієнтського класу, бо за показ HTML відповідає ваш власний код. Щоб повідомити серверу, що клієнт підтримує
MCP Apps, скористайтеся функцією `advertise()`. Вона приймає ідентифікатор і всі налаштування, яких вимагає специфікація розширення, та
повертає розширення, яке потрібно передати в `Client`:

```python
from mcp import Client
from mcp.client import advertise

apps = advertise("io.modelcontextprotocol/ui", {"mimeTypes": ["text/html;profile=mcp-app"]})
client = Client("http://localhost:8000/mcp", extensions=[apps])
```

## У низькорівневому класі Server {#on-the-low-level-server}

**[Низькорівневий клас Server](low-level-server.md)** не має аргументу `extensions`. Перед запуском сервера один раз викличте `apply_extensions`,
передавши всі свої розширення:

```python title="server.py" hl_lines="7"
--8<-- "docs_src/skills/tutorial003.py"
```

Розширення, яке додає інструменти, як-от MCP Apps, працює лише з `MCPServer`.

## Перед увімкненням розширення {#what-an-extension-cannot-do}

Розширення працює у вашому процесі. Воно може читати й змінювати запити та результати навіть після того, як їх перевірив ваш власний шар
**[middleware](middleware.md)**, тому вмикайте лише ті розширення, яким довіряєте.

`client.extension()` і `apply_extensions` мають [попередній статус](extension-points.md#provisional-apis), тобто
можуть змінитися в мінорному випуску 2.x.

## Створення власного розширення {#writing-your-own}

<span id="the-identifier"></span><span id="contributing-tools"></span><span id="serving-your-own-methods"></span>
<span id="the-client-side"></span><span id="intercepting-toolscall"></span><span id="extension-verbs"></span>
<span id="writing-a-client-extension"></span>
Як додати до MCP власну функціональність, читайте на сторінці **[Створення розширення](writing-extensions.md)**.

## Підсумки {#recap}

* Передавайте розширення в `MCPServer` або `Client` через `extensions=[...]`. Для низькорівневого класу `Server` викликайте `apply_extensions`.
* `client.extension(...)` повертає об'єкт, який надсилає запити розширення.
* `client.server_capabilities.extensions` показує, які розширення підтримує сервер.
