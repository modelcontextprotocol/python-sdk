---
translation:
  sections: [2467763d5c1fe5f1, 6846b4ff55185c2b, 2df3fddd59cb6482, d9b83c73a342726c, f8f071199d8e912d, 106db03ce4844544, c57e35de58b660e3, c2a5c28dc7042b60, 68258173e450a061, c1c5b2037b15ebcd, 67ff79c54c6663c7, 5f181fec18761bd0, 59765abbae95f912, ad754ae768a84e7e]
  tool: 1
---
# Написання розширення {#writing-an-extension}

**Розширення** додає можливість, якої в MCP немає, наприклад новий вид запиту. На цій сторінці показано, як його
написати. Як увімкнути наявне розширення, описано на сторінці **[Використання розширень](extensions.md)**.

Розширення працює, лише якщо його підтримує й **хост** (програма, з якою говорить користувач і в якій працює клієнт).
Для більшості можливостей розширення не потрібне:

| Мета | Засіб |
| --- | --- |
| Дати моделі змогу щось зробити | **[Інструмент](../servers/tools.md)** |
| Надати хосту дані для читання | **[Ресурс](../servers/resources.md)** |
| Логувати, обмежувати чи відхиляти запити | Middleware **[сервера](middleware.md)** або **[клієнта](../client/middleware.md)** |
| Додати запит або додаткові дані, узгоджені між багатьма серверами й хостами | Розширення |

!!! warning
    Більшість API на цій сторінці мають [попередній статус](extension-points.md#provisional-apis) і можуть змінитися в
    мінорному випуску 2.x.

## Як працює розширення {#how-an-extension-works}

Ви пишете підклас `Extension` і **перевизначаєте** деякі його методи. Коли хтось передає ваше розширення в
`MCPServer(extensions=[...])`, SDK викликає ці методи, щоб дізнатися, що додати до сервера. Викликати їх самостійно
ніколи не потрібно.

У базовому класі ці методи нічого не додають, тож перевизначайте лише потрібні:

| Метод для перевизначення | Що повертати | Коли його викликає SDK |
| --- | --- | --- |
| [`methods()`](#your-first-extension) | Нові запити та їхні обробники | Під час створення сервера |
| [`settings()`](#sending-settings-to-clients) | Словник, який можуть читати клієнти | Під час створення сервера |
| [`middleware_layers()`](#changing-existing-requests-and-results) | Шари middleware, які потрібно додати | Під час створення сервера |
| [`tools()`, `resources()`](#adding-tools-and-fixed-resources) | Інструменти й ресурси, які потрібно додати | Під час створення сервера |
| [`extension_lifespan()`](#sharing-an-http-client-or-a-database-pool) | Асинхронний менеджер контексту | Під час запуску сервера |

Клієнт має власний базовий клас [`ClientExtension`](#writing-a-client-extension), який працює так само.

## Ваше перше розширення {#your-first-extension}

Припустімо, ваш хост показує ресурси, і до нього потрібно додати кнопку «Зберегти». У MCP є запит для читання ресурсу, але
немає запиту для запису. Інструмент тут не підходить, бо його могла б викликати й модель.

Тому ви додаєте новий запит — `com.example/editing/save`. Ім'я запиту в MCP називають його **методом**, звідси й назви `Method`
та `methods()`.

### Створення розширення {#write-the-extension}

```python title="mcp_editing.py" hl_lines="15 19 24-25 32-35"
--8<-- "docs_src/extensions/mcp_editing.py"
```

Тут чотири частини:

1. **`SAVE` описує запит.** Об'єкт `Method` містить ім'я запиту, модель Pydantic для його параметрів і
   модель Pydantic для результату. Ним користуються і сервер, і клієнт.
2. **`identifier` — унікальне ім'я розширення.** Запишіть власний домен у зворотному порядку, далі — скісну риску й назву. Ім'я
   кожного запиту починайте з цього ідентифікатора.
3. **`handle_save` — це обробник**, тобто `async`-функція, яку сервер викликає, коли надходить запит. Він отримує
   `ServerRequestContext` (низькорівневий варіант об'єкта `Context` з інструментів) і параметри. Обробник повертає результат або
   викидає `MCPError`, щоб відповісти помилкою.
4. **`methods()` — перевизначений метод, який передає серверу ваш обробник.** `SAVE.server_binding(self.handle_save)` повертає
   `MethodBinding` — клас даних, що містить `SAVE` і `self.handle_save`. Сервер реєструє кожен об'єкт `MethodBinding`, який
   повертає `methods()`. Відтоді він викликає `handle_save` щоразу, коли надходить запит `SAVE`.

### Додавання до сервера {#add-it-to-a-server}

```python title="server.py" hl_lines="1 7"
--8<-- "docs_src/extensions/tutorial001.py"
```

`MCPServer(...)` викликає ваш метод `methods()` і реєструє обробник. Також він додає ваш `identifier` до
**можливостей** сервера, з яких клієнти дізнаються, що саме сервер підтримує.

### Надсилання запиту {#send-the-request}

Передайте об'єкт `Method` і його параметри в `client.request()`. Для цього клієнту не потрібен параметр `extensions=[...]`:

```python title="client.py" hl_lines="9"
--8<-- "docs_src/extensions/tutorial001_client.py"
```

Покладіть усі три файли в один каталог і запустіть сервер:

```console
uv run mcp run server.py --transport streamable-http
```

Потім виконайте `uv run client.py` у другому терміналі:

```text
Saved. The previous text was: Open 9 to 5.
```

Клієнт надіслав запит `com.example/editing/save`. Сервер перевірив параметри за моделлю `SaveParams` і викликав
`handle_save`, а метод `client.request()` повернув отриманий від нього `SaveResult`.

!!! warning
    Цей запит може надіслати будь-який під'єднаний клієнт. На справжньому сервері перевіряйте в обробнику
    [токен доступу відправника запиту](../run/authorization.md#the-callers-identity).

Це вже готове розширення. Далі на сторінці описано необов'язкові можливості, тож читайте лише потрібні розділи.

## Надсилання налаштувань клієнтам {#sending-settings-to-clients}

**Налаштування** розширення — це словник, який сервер надсилає клієнтам. Припустімо, хосту потрібно знати, які ресурси можна
редагувати. Щоб перелічити їх, перевизначте `settings()` у [класі `Editing`](#write-the-extension):

```python
# Overrides Extension.settings().
def settings(self) -> dict[str, list[str]]:
    return {"uris": list(self.documents)}
```

SDK викликає `settings()` один раз і записує словник у можливості сервера під вашим ідентифікатором. Під'єднаний
клієнт може його прочитати:

```python
print(client.server_capabilities.extensions)
# {'com.example/editing': {'uris': ['shop://hours']}}
```

## Написання клієнтського розширення {#writing-a-client-extension}

`client.request()` може надіслати ваш запит і без `ClientExtension`. Напишіть таке розширення, щоб дати розробникам простіший API,
повідомити серверам, що клієнт підтримує вашу можливість, або змінити поведінку клієнта.

Створіть підклас `ClientExtension`, задайте йому той самий `identifier`, що й у серверного класу, і визначте потрібні методи:

| Метод для визначення | Що повертати | Коли його викликає SDK |
| --- | --- | --- |
| [`bind(client)`](#adding-a-client-api) | Об'єкт, який надсилає ваші запити | Під час першого виклику `client.extension()` |
| [`settings()`](#checking-that-a-client-has-your-extension) | Словник, який можуть читати сервери | Під час створення клієнта |
| [`middleware_layers()`](#on-the-client) | Шари middleware, які потрібно додати | Під час створення клієнта |
| [`notifications()`](#from-the-server-to-the-client) | Сповіщення та їхні обробники | Під час створення клієнта |
| [`claims()`](#handling-a-new-type-of-tool-result) | Нові типи результатів та їхні обробники | Під час створення клієнта |

### Додавання клієнтського API {#adding-a-client-api}

Розробникам, які користуються вашим розширенням, зручніше написати `editor.save(uri, text)`, ніж складати запит. Помістіть `save` у
звичайний клас і поверніть його екземпляр із `bind()`:

```python title="mcp_editing_client.py" hl_lines="18-20"
--8<-- "docs_src/extensions/mcp_editing_client.py"
```

Хост використовує розширення так:

```python
async def main() -> None:
    async with Client("http://localhost:8000/mcp", extensions=[EditingClientExtension()]) as client:
        editor = client.extension(EditingClientExtension)
        await editor.save("shop://hours", "Open 9 to 8.")
```

`client.extension(EditingClientExtension)` викликає ваш метод `bind()` із під'єднаним клієнтом і повертає те, що повернув `bind()`: об'єкт
`Editor`.

Класів два, бо `EditingClientExtension()` створюється ще до появи клієнта, а об'єкту `Editor` клієнт потрібен, щоб
надсилати запити.

### Перевірка, чи має клієнт ваше розширення {#checking-that-a-client-has-your-extension}

Клієнт надсилає серверу ідентифікатори своїх розширень. Ця функція повертає `True`, якщо серед них є ваш.
Викликайте її з обробника запиту:

```python
from mcp.types import ClientCapabilities


def supports_editing(ctx: ServerRequestContext) -> bool:
    wanted = ClientCapabilities(extensions={"com.example/editing": {}})
    return ctx.session.check_client_capability(wanted)
```

Щоб відмовляти клієнтам без розширення, натомість викликайте функцію `require_client_extension(ctx, "com.example/editing")`: для таких клієнтів вона викидає
`MCPError`. Імпортуйте її з `mcp.server.mcpserver`.

Словник із клієнтського методу `settings()` міститься в `ctx.session.client_capabilities.extensions` під вашим ідентифікатором.

## Зміна наявних запитів і результатів {#changing-existing-requests-and-results}

`methods()` лише додає нові запити й сповіщення. Щоб змінити запит, який уже є в MCP, наприклад `tools/call`,
використовуйте **middleware**: код, що виконується до та після кожного запиту. Перевизначте `middleware_layers()` так, щоб він повертав список
шарів middleware, і SDK додасть їх
[після власних шарів middleware сервера чи клієнта](extension-points.md#middleware-order).

Припустімо, за інструменти платять кредитами, і потрібно, щоб усі сервери повідомляли вартість однаково, — тоді хости зможуть показувати користувачам,
скільки ті витратили.

### На сервері {#on-the-server}

Це розширення записує вартість у `_meta` кожного результату — поле, яке MCP передбачає для додаткових даних:

```python title="mcp_costs.py" hl_lines="16-20 29-31"
--8<-- "docs_src/extensions/mcp_costs.py"
```

* `AddCost` — це шар **[middleware](middleware.md)**. Його базовий клас `MethodMiddleware` має методи, які перевизначають
  для конкретних запитів. Сервер викликає `on_call_tool` для кожного виклику інструмента.
* `call_next(ctx, params)` запускає інструмент і повертає його результат. `result.meta` — це поле `_meta`.
* `Costs` — це розширення. Воно повертає об'єкт `AddCost` із `middleware_layers()`, а сервер його встановлює.
  `ExtensionMiddleware` — анотація типів для елементів цього списку.

З `extensions=[Costs({"translate": 5})]` сервер повідомляє вартість 5 кредитів за кожен виклик свого інструмента `translate`.

Якщо потрібно лише виконувати код до та після викликів інструментів, можна натомість перевизначити метод
`Extension.intercept_tool_call(params, ctx, call_next)`, який не має попереднього статусу. У ньому `await call_next(ctx)` запускає
інструмент і повертає його результат.

### На клієнті {#on-the-client}

Це розширення підсумовує витрати:

```python title="mcp_costs_client.py" hl_lines="12-15 17-19"
--8<-- "docs_src/extensions/mcp_costs_client.py"
```

**[Middleware клієнта](../client/middleware.md)** — це функція, яка може мати будь-яке ім'я. Клієнт викликає `add_to_total`
для кожного повідомлення, яке надсилає. `call_next` надсилає повідомлення й повертає результат як словник.

Хост зберігає розширення у змінній, щоб мати змогу прочитати загальну суму:

```python
async def main() -> None:
    costs = CostTracker()
    async with Client("http://localhost:8000/mcp", extensions=[costs]) as client:
        await client.call_tool("translate", {"title": "Dune"})
        await client.call_tool("translate", {"title": "Emma"})
    print(costs.total)  # 10
```

Додавання middleware клієнта [вимикає кеш, який клієнт використовує за замовчуванням](../client/middleware.md#caching).

## Надсилання сповіщень {#sending-notifications}

**Сповіщення** — це повідомлення, на яке не надходить відповідь. Щоб його описати, створіть `Method` без моделі результату.

### Від клієнта до сервера {#from-the-client-to-the-server}

У вашому хості біля кожного результату інструмента є кнопки «подобається» й «не подобається», і автори серверів хочуть отримувати ці оцінки. Сервер
обробляє сповіщення так само, як запит, тільки обробник нічого не повертає:

```python title="mcp_feedback.py" hl_lines="15 21-22"
--8<-- "docs_src/extensions/mcp_feedback.py"
```

Хост надсилає його методом `client.notify()`:

```python
async def on_thumbs_down(client: Client, tool: str) -> None:
    await client.notify(RATED, Rating(tool=tool, helpful=False))
```

### Від сервера до клієнта {#from-the-server-to-the-client}

Сервер хоче під час виклику інструмента попередити користувача, що в того закінчуються кредити. Щоб отримати це сповіщення,
перевизначте `notifications()` у клієнтському розширенні:

```python title="mcp_billing.py" hl_lines="19-21"
--8<-- "docs_src/extensions/mcp_billing.py"
```

`LOW_BALANCE.client_binding(self.show_warning)` повертає `NotificationBinding` — клас даних, що містить
ім'я сповіщення, модель його параметрів і ваш обробник. Клієнт викликає `show_warning` щоразу, коли надходить це
сповіщення.

Сервер надсилає сповіщення методом `ctx.session.notify()`, у цьому прикладі — з інструмента:

```python
from mcp.server.mcpserver import Context


@mcp.tool()
async def translate(title: str, ctx: Context) -> str:
    """Translate a book."""
    await ctx.session.notify(LOW_BALANCE, Balance(credits=3))
    return f"Translated {title}."
```

Сервер, [запущений із `json_response=True`](../run/index.md), відкидає ці сповіщення.

## Спільний HTTP-клієнт або пул з'єднань із базою даних {#sharing-an-http-client-or-a-database-pool}

Щоб обробники користувалися одним спільним HTTP-клієнтом або пулом з'єднань із базою даних, перевизначте `extension_lifespan()`. Код до `yield`
виконується під час запуску сервера, а решта — під час його зупинки.

Ця версія [розширення для оцінок](#from-the-client-to-the-server) надсилає кожну оцінку до сервісу аналітики:

```python title="mcp_analytics.py" hl_lines="16-20 23"
--8<-- "docs_src/extensions/mcp_analytics.py"
```

`ctx.extension_state(self)` повертає значення, яке видав ваш генератор. Не зберігайте це значення в `self`, бо деякі транспорти
запускають `extension_lifespan()` окремо для кожного MCP-клієнта.

## Додавання інструментів і фіксованих ресурсів {#adding-tools-and-fixed-resources}

Розширення не має доступу до `MCPServer`, тому не може використовувати `@mcp.tool()`. Натомість перевизначте `tools()`. Щоб
модель могла дізнатися ціну, перш ніж витрачати кредити, додайте до [класу `Costs`](#on-the-server) такий код:

```python
def get_price(self, tool: str) -> int:
    """Look up how many credits a tool costs."""
    return self.prices.get(tool, 0)


# Overrides Extension.tools().
def tools(self) -> list[ToolBinding]:
    return [ToolBinding(self.get_price)]
```

`ToolBinding` містить функцію. Сервер додає її як інструмент — так само, як це зробив би декоратор `@mcp.tool()`.

Щоб додати ресурси, перевизначте `resources()` і поверніть список об'єктів `ResourceBinding`. Кожен із них містить
об'єкт **[ресурсу](../servers/resources.md)**, наприклад `TextResource`. Імпортуйте `ToolBinding` і `ResourceBinding` із
`mcp.server.extension`.

## Надання ресурсів, що змінюються {#serving-resources-that-change}

SDK викликає `resources()` лише один раз. Якщо розширення створює ресурси під час роботи сервера, натомість напишіть підклас
`ResourceProvider`. Це `Extension` зі ще одним методом для перевизначення — `read_resource()`, який сервер
викликає щоразу, коли клієнт читає ресурс.

Це розширення дає хосту змогу показувати попередні версії ресурсу. Воно додає запит, який повертає список URI всіх версій,
а хост читає потрібну версію методом `client.read_resource()`:

```python title="mcp_history.py" hl_lines="19 39-45"
--8<-- "docs_src/extensions/mcp_history.py"
```

* Для чужого URI повертайте `None`. Тоді сервер шукає ресурс як зазвичай.
* Ці ресурси не з'являються в `client.list_resources()`, якщо не перевизначити ще й `list_resources()`.
* Прочитати їх може будь-який клієнт. Якщо ваші ресурси приватні, перевіряйте відправника запиту в `read_resource()`.

## Обробка нового типу результату інструмента {#handling-a-new-type-of-tool-result}

Припустімо, на повільний виклик інструмента сервер відповідає не результатом, а ідентифікатором завдання, як це робить офіційне
[розширення Tasks](https://modelcontextprotocol.io/extensions/tasks/overview). Потрібно, щоб метод `client.call_tool()` дочекався
завершення завдання й повернув справжній результат. У цьому розділі йдеться лише про клієнт.

Поле результату `resultType` вказує на його тип, і невідомі типи клієнт відхиляє. Щоб
**заявити** тип, тобто вказати, що його обробляє ваше розширення, перевизначте `claims()` у клієнтському розширенні:

```python title="mcp_jobs.py" hl_lines="11 38-40"
--8<-- "docs_src/extensions/mcp_jobs.py"
```

* `ResultClaim` містить тип результату, його модель і функцію, яку потрібно викликати. Коли результат інструмента має тип
  `com.example/job`, клієнт розбирає його як `JobStarted` і передає у `wait`.
* `wait` надсилає запити `GET_JOB`, доки завдання не завершиться. `ctx.session.request()` працює так само, як `client.request()`, а
  `ctx.read_timeout_seconds` — це тайм-аут, який хост передав у `client.call_tool()`.
* `client.call_tool()` повертає результат, отриманий від `wait`.

Для нових типів результатів потрібна версія протоколу 2026-07-28 або новіша.

## Оголошення залежностей {#declaring-dependencies}

Якщо розширенню потрібна певна можливість MCP або інше розширення, зазначте це у двох атрибутах класу. Цьому розширенню для
редагування навичок потрібні ресурси й розширення **[Skills](skills.md)**:

```python
class SkillEditing(Extension):
    identifier = "com.example/skill-editing"
    requires_capabilities = ["resources"]
    requires_extensions = ["io.modelcontextprotocol/skills"]
```

Якщо серверу бракує залежності, під час запуску він викидає `RuntimeError`. У `ClientExtension` ті самі
атрибути перелічують, що повинен мати сам клієнт, наприклад `"elicitation"`.

## Публікація розширення {#publishing-an-extension}

Розширення — це звичайний пакет Python. Помістіть у нього серверний і клієнтський класи та оголосіть версії SDK, які
він підтримує:

```toml title="pyproject.toml"
[project]
name = "mcp-editing"
version = "1.0.0"
dependencies = ["mcp>=2.4,<2.5"]
```

Дозволяйте лише ті мінорні версії, які ви протестували, бо [API з попереднім статусом](extension-points.md#provisional-apis) можуть
змінюватися між ними.

Ідентифікатор ніде не потрібно реєструвати. Префікс `io.modelcontextprotocol/` зарезервовано для
[офіційних розширень](https://modelcontextprotocol.io/extensions/overview).

## Підсумки {#recap}

* Створіть підклас `Extension` для сервера й підклас `ClientExtension` для клієнта та задайте обом однаковий `identifier`.
* Перевизначайте лише те, що потрібно. SDK викликає перевизначені методи, щоб дізнатися, що додати.
* `Method` описує новий запит або сповіщення. `server_binding()` поєднує його з обробником в об'єкті `MethodBinding`,
  який ви повертаєте з `methods()`.
* Клієнт надсилає запит методом `client.request()`, а сповіщення — методом `client.notify()`.
