---
translation:
  sections: [2467763d5c1fe5f1, 6846b4ff55185c2b, 2df3fddd59cb6482, d9b83c73a342726c, f8f071199d8e912d, 106db03ce4844544, c57e35de58b660e3, c2a5c28dc7042b60, 68258173e450a061, c1c5b2037b15ebcd, 67ff79c54c6663c7, 5f181fec18761bd0, 59765abbae95f912, ad754ae768a84e7e]
  tool: 1
---
# Создание расширения {#writing-an-extension}

**Расширение** добавляет то, чего нет в MCP, например новый вид запроса. На этой странице показано, как написать своё
расширение. Как включить готовое, описано на странице **[Использование расширений](extensions.md)**.

Расширение работает, только если его поддерживает и **хост** (программа, с которой общается пользователь и в которой запущен клиент).
Для большинства задач расширение не нужно:

| Задача | Решение |
| --- | --- |
| Позволить модели что-то сделать | **[Инструмент](../servers/tools.md)** |
| Дать хосту данные для чтения | **[Ресурс](../servers/resources.md)** |
| Записывать запросы в лог, ограничивать или отклонять их | Middleware **[сервера](middleware.md)** или **[клиента](../client/middleware.md)** |
| Добавить запрос или дополнительные данные, общие для многих серверов и хостов | Расширение |

!!! warning
    Большинство API на этой странице — [предварительные](extension-points.md#provisional-apis) и могут измениться
    в одной из минорных версий 2.x.

## Как работает расширение {#how-an-extension-works}

Вы пишете подкласс `Extension` и **переопределяете** некоторые его методы. Когда расширение передают в
`MCPServer(extensions=[...])`, SDK вызывает эти методы, чтобы узнать, что добавить на сервер. Сами вы их никогда
не вызываете.

В базовом классе эти методы ничего не добавляют, поэтому переопределяйте только нужные:

| Переопределяемый метод | Возвращаемое значение | Момент вызова из SDK |
| --- | --- | --- |
| [`methods()`](#your-first-extension) | Новые запросы и их обработчики | При создании сервера |
| [`settings()`](#sending-settings-to-clients) | Словарь, который могут прочитать клиенты | При создании сервера |
| [`middleware_layers()`](#changing-existing-requests-and-results) | Добавляемые слои middleware | При создании сервера |
| [`tools()`, `resources()`](#adding-tools-and-fixed-resources) | Добавляемые инструменты и ресурсы | При создании сервера |
| [`extension_lifespan()`](#sharing-an-http-client-or-a-database-pool) | Асинхронный контекстный менеджер | При запуске сервера |

У клиента есть свой базовый класс, [`ClientExtension`](#writing-a-client-extension), который работает так же.

## Первое расширение {#your-first-extension}

Допустим, хост показывает ресурсы, и вы хотите добавить в него кнопку «Сохранить». В MCP есть запрос для чтения ресурса,
но нет запроса для записи. Инструмент не подходит: его могла бы вызвать и модель.

Значит, нужен новый запрос — `com.example/editing/save`. Имя запроса в MCP называется **методом**, отсюда и названия `Method`
и `methods()`.

### Написание расширения {#write-the-extension}

```python title="mcp_editing.py" hl_lines="15 19 24-25 32-35"
--8<-- "docs_src/extensions/mcp_editing.py"
```

Здесь четыре части:

1. **`SAVE` описывает запрос.** Объект `Method` хранит имя запроса, модель Pydantic для его параметров и
   модель Pydantic для результата. Этим объектом пользуются и сервер, и клиент.
2. **`identifier` — уникальное имя расширения.** Запишите принадлежащий вам домен в обратном порядке, затем добавьте косую черту и название. Имя
   каждого запроса начинайте с этого идентификатора.
3. **`handle_save` — обработчик**, то есть `async`-функция, которую сервер вызывает, когда приходит запрос. Она получает
   `ServerRequestContext` (более низкоуровневый вариант объекта `Context` у инструмента) и параметры. Функция возвращает результат или
   выбрасывает `MCPError`, чтобы ответить ошибкой.
4. **`methods()` — переопределённый метод, который передаёт обработчик серверу.** `SAVE.server_binding(self.handle_save)` возвращает
   `MethodBinding` — класс данных, в котором хранятся `SAVE` и `self.handle_save`. Сервер регистрирует каждый объект `MethodBinding`,
   полученный из `methods()`. После этого он вызывает `handle_save` всякий раз, когда приходит запрос `SAVE`.

### Добавление на сервер {#add-it-to-a-server}

```python title="server.py" hl_lines="1 7"
--8<-- "docs_src/extensions/tutorial001.py"
```

`MCPServer(...)` вызывает ваш метод `methods()` и регистрирует обработчик. Кроме того, он добавляет `identifier` в
**возможности** сервера, по которым клиенты узнают, что сервер поддерживает.

### Отправка запроса {#send-the-request}

Передайте объект `Method` и его параметры в `client.request()`. Указывать `extensions=[...]` на клиенте для этого не нужно:

```python title="client.py" hl_lines="9"
--8<-- "docs_src/extensions/tutorial001_client.py"
```

Положите все три файла в один каталог и запустите сервер:

```console
uv run mcp run server.py --transport streamable-http
```

Затем во втором терминале выполните `uv run client.py`:

```text
Saved. The previous text was: Open 9 to 5.
```

Клиент отправил запрос `com.example/editing/save`. Сервер проверил параметры по модели `SaveParams` и вызвал
`handle_save`, а метод `client.request()` вернул полученный от обработчика `SaveResult`.

!!! warning
    Этот запрос может отправить любой подключённый клиент. На реальном сервере проверяйте в обработчике
    [токен доступа вызывающей стороны](../run/authorization.md#the-callers-identity).

Это уже готовое расширение. Всё, что описано дальше, необязательно, поэтому читайте только нужные разделы.

## Отправка настроек клиентам {#sending-settings-to-clients}

**Настройки** расширения — это словарь, который сервер отправляет клиентам. Допустим, хосту нужно знать, какие ресурсы
можно редактировать. Чтобы перечислить их, переопределите `settings()` в [классе `Editing`](#write-the-extension):

```python
# Overrides Extension.settings().
def settings(self) -> dict[str, list[str]]:
    return {"uris": list(self.documents)}
```

SDK вызывает `settings()` один раз и помещает словарь в возможности сервера под вашим идентификатором. Подключённый
клиент может его прочитать:

```python
print(client.server_capabilities.extensions)
# {'com.example/editing': {'uris': ['shop://hours']}}
```

## Создание клиентского расширения {#writing-a-client-extension}

Метод `client.request()` может отправить ваш запрос и без `ClientExtension`. Клиентское расширение пишут, чтобы дать разработчикам более простой API,
сообщить серверам, что клиент поддерживает новую возможность, или изменить поведение клиента.

Создайте подкласс `ClientExtension`, задайте ему тот же `identifier`, что и у серверного класса, и определите нужные методы:

| Определяемый метод | Возвращаемое значение | Момент вызова из SDK |
| --- | --- | --- |
| [`bind(client)`](#adding-a-client-api) | Объект, который отправляет ваши запросы | При первом вызове `client.extension()` |
| [`settings()`](#checking-that-a-client-has-your-extension) | Словарь, который могут прочитать серверы | При создании клиента |
| [`middleware_layers()`](#on-the-client) | Добавляемые слои middleware | При создании клиента |
| [`notifications()`](#from-the-server-to-the-client) | Уведомления и их обработчики | При создании клиента |
| [`claims()`](#handling-a-new-type-of-tool-result) | Новые типы результатов и их обработчики | При создании клиента |

### Добавление клиентского API {#adding-a-client-api}

Разработчикам, которые пользуются расширением, удобнее написать `editor.save(uri, text)`, чем собирать запрос. Поместите `save` в
обычный класс и верните его экземпляр из `bind()`:

```python title="mcp_editing_client.py" hl_lines="18-20"
--8<-- "docs_src/extensions/mcp_editing_client.py"
```

Хост использует расширение так:

```python
async def main() -> None:
    async with Client("http://localhost:8000/mcp", extensions=[EditingClientExtension()]) as client:
        editor = client.extension(EditingClientExtension)
        await editor.save("shop://hours", "Open 9 to 8.")
```

`client.extension(EditingClientExtension)` вызывает ваш метод `bind()`, передавая ему подключённый клиент, и возвращает результат `bind()`: объект
`Editor`.

Классов два, потому что `EditingClientExtension()` создаётся, когда клиента ещё нет, а объекту `Editor` клиент нужен, чтобы
отправлять запросы.

### Проверка наличия расширения у клиента {#checking-that-a-client-has-your-extension}

Клиент отправляет серверу идентификаторы своих расширений. Эта функция возвращает `True`, если среди них есть ваш.
Вызывайте её из обработчика запроса:

```python
from mcp.types import ClientCapabilities


def supports_editing(ctx: ServerRequestContext) -> bool:
    wanted = ClientCapabilities(extensions={"com.example/editing": {}})
    return ctx.session.check_client_capability(wanted)
```

Чтобы отказывать клиентам без расширения, вызывайте вместо неё функцию `require_client_extension(ctx, "com.example/editing")`: для таких клиентов она выбрасывает
`MCPError`. Импортируйте её из `mcp.server.mcpserver`.

Словарь из клиентского метода `settings()` находится в `ctx.session.client_capabilities.extensions` под вашим идентификатором.

## Изменение существующих запросов и результатов {#changing-existing-requests-and-results}

`methods()` только добавляет новые запросы и уведомления. Чтобы изменить запрос, который уже есть в MCP, например `tools/call`,
используйте **middleware**: код, который выполняется до и после каждого запроса. Переопределите метод `middleware_layers()` так, чтобы он возвращал список
слоёв middleware, и SDK добавит их
[после собственных слоёв middleware сервера или клиента](extension-points.md#middleware-order).

Допустим, за инструменты списываются кредиты, и вы хотите, чтобы все серверы сообщали стоимость одинаково. Тогда хосты смогут показывать пользователям,
сколько те потратили.

### На сервере {#on-the-server}

Это расширение записывает стоимость в `_meta` каждого результата — поле, которое MCP отводит для дополнительных данных:

```python title="mcp_costs.py" hl_lines="16-20 29-31"
--8<-- "docs_src/extensions/mcp_costs.py"
```

* `AddCost` — это слой **[middleware](middleware.md)**. У его базового класса, `MethodMiddleware`, есть методы, которые переопределяют
  для конкретных запросов. Сервер вызывает `on_call_tool` при каждом вызове инструмента.
* `call_next(ctx, params)` запускает инструмент и возвращает его результат. `result.meta` — это поле `_meta`.
* `Costs` — само расширение. Оно возвращает экземпляр `AddCost` из `middleware_layers()`, а сервер его подключает.
  `ExtensionMiddleware` — аннотация типов для элементов этого списка.

С `extensions=[Costs({"translate": 5})]` сервер сообщает, что каждый вызов его инструмента `translate` стоит 5 кредитов.

Если нужно лишь выполнять код до и после вызовов инструментов, можно вместо этого переопределить метод
`Extension.intercept_tool_call(params, ctx, call_next)`, который не относится к предварительным API. В нём `await call_next(ctx)` запускает
инструмент и возвращает его результат.

### На клиенте {#on-the-client}

Это расширение суммирует расходы:

```python title="mcp_costs_client.py" hl_lines="12-15 17-19"
--8<-- "docs_src/extensions/mcp_costs_client.py"
```

**[Middleware клиента](../client/middleware.md)** — это функция, назвать которую можно как угодно. Клиент вызывает `add_to_total`
для каждого отправляемого сообщения. `call_next` отправляет сообщение и возвращает результат в виде словаря.

Хост хранит расширение в переменной, чтобы можно было прочитать итоговую сумму:

```python
async def main() -> None:
    costs = CostTracker()
    async with Client("http://localhost:8000/mcp", extensions=[costs]) as client:
        await client.call_tool("translate", {"title": "Dune"})
        await client.call_tool("translate", {"title": "Emma"})
    print(costs.total)  # 10
```

Добавление middleware на клиенте [отключает кэш, который клиент использует по умолчанию](../client/middleware.md#caching).

## Отправка уведомлений {#sending-notifications}

**Уведомление** — это сообщение, на которое не приходит ответ. Чтобы описать его, создайте `Method` без модели результата.

### От клиента к серверу {#from-the-client-to-the-server}

В вашем хосте у каждого результата инструмента есть кнопки «нравится» и «не нравится», и авторы серверов хотят получать эти оценки. Сервер
обрабатывает уведомление так же, как запрос, только обработчик ничего не возвращает:

```python title="mcp_feedback.py" hl_lines="15 21-22"
--8<-- "docs_src/extensions/mcp_feedback.py"
```

Хост отправляет уведомление через `client.notify()`:

```python
async def on_thumbs_down(client: Client, tool: str) -> None:
    await client.notify(RATED, Rating(tool=tool, helpful=False))
```

### От сервера к клиенту {#from-the-server-to-the-client}

Серверу нужно во время вызова инструмента предупредить пользователя, что у того заканчиваются кредиты. Чтобы получать такое уведомление,
переопределите `notifications()` в клиентском расширении:

```python title="mcp_billing.py" hl_lines="19-21"
--8<-- "docs_src/extensions/mcp_billing.py"
```

`LOW_BALANCE.client_binding(self.show_warning)` возвращает `NotificationBinding` — класс данных, в котором хранятся
имя уведомления, модель его параметров и ваш обработчик. Клиент вызывает `show_warning` всякий раз, когда приходит это
уведомление.

Сервер отправляет уведомление через `ctx.session.notify()`, в этом примере — из инструмента:

```python
from mcp.server.mcpserver import Context


@mcp.tool()
async def translate(title: str, ctx: Context) -> str:
    """Translate a book."""
    await ctx.session.notify(LOW_BALANCE, Balance(credits=3))
    return f"Translated {title}."
```

Сервер, [запущенный с `json_response=True`](../run/index.md), отбрасывает эти уведомления.

## Общий HTTP-клиент или пул соединений с базой данных {#sharing-an-http-client-or-a-database-pool}

Чтобы обработчики пользовались одним HTTP-клиентом или пулом соединений с базой данных, переопределите `extension_lifespan()`. Код до `yield`
выполняется при запуске сервера, остальной — при его остановке.

Эта версия [расширения для оценок](#from-the-client-to-the-server) отправляет каждую оценку в сервис аналитики:

```python title="mcp_analytics.py" hl_lines="16-20 23"
--8<-- "docs_src/extensions/mcp_analytics.py"
```

`ctx.extension_state(self)` возвращает значение, которое выдал ваш генератор. Не храните это значение в `self`: некоторые транспорты
запускают `extension_lifespan()` отдельно для каждого MCP-клиента.

## Добавление инструментов и фиксированных ресурсов {#adding-tools-and-fixed-resources}

У расширения нет доступа к `MCPServer`, поэтому оно не может использовать `@mcp.tool()`. Вместо этого переопределите `tools()`. Чтобы
модель могла узнать цену, прежде чем тратить кредиты, добавьте этот код в [класс `Costs`](#on-the-server):

```python
def get_price(self, tool: str) -> int:
    """Look up how many credits a tool costs."""
    return self.prices.get(tool, 0)


# Overrides Extension.tools().
def tools(self) -> list[ToolBinding]:
    return [ToolBinding(self.get_price)]
```

Объект `ToolBinding` хранит функцию. Сервер добавляет её как инструмент — так же, как это сделал бы декоратор `@mcp.tool()`.

Чтобы добавить ресурсы, переопределите `resources()` и верните список объектов `ResourceBinding`. Каждый из них хранит объект
**[ресурса](../servers/resources.md)**, например `TextResource`. Импортируйте `ToolBinding` и `ResourceBinding` из
`mcp.server.extension`.

## Выдача меняющихся ресурсов {#serving-resources-that-change}

SDK вызывает `resources()` только один раз. Если расширение создаёт ресурсы во время работы сервера, унаследуйте его от
`ResourceProvider`. Это `Extension` с ещё одним переопределяемым методом, `read_resource()`, который сервер
вызывает каждый раз, когда клиент читает ресурс.

Это расширение позволяет хосту показывать прежние версии ресурса. Оно добавляет запрос, который перечисляет URI всех версий,
а хост читает нужную версию через `client.read_resource()`:

```python title="mcp_history.py" hl_lines="19 39-45"
--8<-- "docs_src/extensions/mcp_history.py"
```

* Для чужого URI возвращайте `None`. Тогда сервер будет искать ресурс как обычно.
* Эти ресурсы не появятся в `client.list_resources()`, если не переопределить ещё и `list_resources()`.
* Прочитать их может любой клиент. Если ресурсы закрытые, проверяйте вызывающую сторону в `read_resource()`.

## Обработка нового типа результата инструмента {#handling-a-new-type-of-tool-result}

Допустим, в ответ на долгий вызов инструмента сервер присылает не результат, а идентификатор задания, как это делает официальное
[расширение Tasks](https://modelcontextprotocol.io/extensions/tasks/overview). Нужно, чтобы метод `client.call_tool()` дождался
завершения задания и вернул настоящий результат. В этом разделе речь идёт только о клиенте.

Тип результата указан в его поле `resultType`, и незнакомые типы клиент отклоняет. Чтобы
**заявить** тип, то есть указать, что его обрабатывает ваше расширение, переопределите `claims()` в клиентском расширении:

```python title="mcp_jobs.py" hl_lines="11 38-40"
--8<-- "docs_src/extensions/mcp_jobs.py"
```

* Объект `ResultClaim` хранит тип результата, его модель и функцию, которую нужно вызвать. Если результат инструмента имеет тип
  `com.example/job`, клиент разбирает его как `JobStarted` и передаёт в `wait`.
* `wait` отправляет запросы `GET_JOB`, пока задание не завершится. `ctx.session.request()` работает так же, как `client.request()`, а
  `ctx.read_timeout_seconds` — это тайм-аут, который хост передал в `client.call_tool()`.
* `client.call_tool()` возвращает результат, полученный от `wait`.

Для новых типов результатов нужна версия протокола 2026-07-28 или новее.

## Объявление зависимостей {#declaring-dependencies}

Если расширению нужна какая-то возможность MCP или другое расширение, укажите это с помощью двух атрибутов класса. Этому расширению для
редактирования навыков нужны ресурсы и расширение **[Skills](skills.md)**:

```python
class SkillEditing(Extension):
    identifier = "com.example/skill-editing"
    requires_capabilities = ["resources"]
    requires_extensions = ["io.modelcontextprotocol/skills"]
```

Если серверу не хватает зависимости, при запуске он выбрасывает `RuntimeError`. В `ClientExtension` те же
атрибуты перечисляют, что должно быть у самого клиента, например `"elicitation"`.

## Публикация расширения {#publishing-an-extension}

Расширение — это обычный пакет Python. Поместите в него серверный и клиентский классы и объявите, какие версии SDK
он поддерживает:

```toml title="pyproject.toml"
[project]
name = "mcp-editing"
version = "1.0.0"
dependencies = ["mcp>=2.4,<2.5"]
```

Разрешайте только те минорные версии, которые вы протестировали: [предварительные API](extension-points.md#provisional-apis) могут
меняться от одной к другой.

Регистрировать идентификатор нигде не нужно. Префикс `io.modelcontextprotocol/` зарезервирован для
[официальных расширений](https://modelcontextprotocol.io/extensions/overview).

## Итоги {#recap}

* Создайте подкласс `Extension` для сервера и подкласс `ClientExtension` для клиента и задайте обоим одинаковый `identifier`.
* Переопределяйте только то, что нужно. SDK вызывает переопределённые методы, чтобы узнать, что добавить.
* `Method` описывает новый запрос или уведомление. `server_binding()` связывает его с обработчиком в объекте `MethodBinding`,
  который нужно вернуть из `methods()`.
* Клиент отправляет запрос через `client.request()`, а уведомление — через `client.notify()`.
