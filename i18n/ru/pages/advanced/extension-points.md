---
translation:
  sections: [3915ee81a7a7cafa, 42288e2fbd9043b3, d42ec9bbba09d71b, 82cfd88f5a321655]
  tool: 1
---
# Точки расширения {#extension-points}

**Точка расширения** — это публичный API, через который отдельный пакет может добавить новое поведение клиенту или
серверу. [SEP-3371](https://github.com/modelcontextprotocol/modelcontextprotocol/pull/3371) определяет
три такие точки: регистрацию, собственные методы и middleware (промежуточный слой).

SDK реализует SEP-3371 как для роли клиента, так и для роли сервера, но с
[некоторыми отличиями](#differences-from-the-sep). Примеры — на страницах **[Использование расширений](extensions.md)** и
**[Написание расширения](writing-extensions.md)**.

| | Сервер | Клиент |
| --- | --- | --- |
| **Регистрация** | | |
| Включить расширение | `MCPServer(extensions=...)`, `apply_extensions()` | `Client(extensions=...)` |
| Объявить его возможность | `identifier`, `settings()` | `identifier`, `settings()` |
| Объявить зависимости | `requires_extensions`, `requires_capabilities` | `requires_extensions`, `requires_capabilities` |
| Получить список зарегистрированных расширений | `server.extensions`, `on_extensions_registered()` | `client.extensions`, `on_extensions_registered()` |
| Узнать возможности другой стороны | `client_capabilities` у объекта `ctx.session` | `client.server_capabilities` |
| **Собственные методы** | | |
| Обработать | `Method.server_binding()` в `methods()`, `Server.add_method()` | `Method.client_binding()` в `notifications()` |
| Отправить | `ctx.session.notify()` | `client.request()`, `client.notify()` |
| **Middleware** | | |
| Добавить из приложения | `MCPServer(middleware=...)`, `server.middleware` | `Client(middleware=...)` |
| Добавить из расширения | `middleware_layers()` | `middleware_layers()` |
| Обернуть сообщения клиента | `MethodMiddleware`, `async (ctx, call_next)` | `async (message, call_next)` |
| Обернуть уведомления сервера | `OutgoingMiddleware` | `NotificationFilter` |

## Предварительные API {#provisional-apis}

**Предварительный** API может измениться в минорной версии 2.x. Middleware относится к предварительным API. Пока SEP-3371
не получит статус Final, предварительными остаются и следующие API:

* `Method`, `client.request()`, `client.notify()`, `ctx.session.notify()` и любой другой вызов, принимающий
  `Method`.
* `apply_extensions`, `ResourceProvider`, `MCPServer.extensions`, `ctx.extension_state()`, `ctx.with_meta()`
  и `client.extension()`.
* `extension_lifespan`, `requires_extensions`, `requires_capabilities` и `on_extensions_registered` у расширения.

У некоторых из них есть стабильная альтернатива:

| Задача | Решение |
| --- | --- |
| Обработать собственный запрос | Объект `MethodBinding(name, params_type, handler)`, возвращаемый из `methods()` |
| Отправить собственный запрос | Вызов `client.session.send_request()` с подклассом `Request` |
| Обработать собственное уведомление на клиенте | Объект `NotificationBinding`, возвращаемый из `notifications()` |
| Выполнить код до и после вызова инструмента на сервере | Переопределение метода `Extension.intercept_tool_call()` |

## Порядок слоёв middleware {#middleware-order}

На обеих сторонах сначала выполняются слои middleware приложения — в том порядке, в каком они указаны в списке. За ними идут слои middleware
каждого расширения: в порядке `extensions=[...]`, а внутри расширения — в порядке его списка. Результаты, ошибки и
уведомления сервера проходят через слои в обратном порядке. Зависимости на порядок не влияют.

Когда клиент отправляет запрос:

1. Клиент проверяет свой кэш, сериализует параметры и добавляет свои записи в `_meta`, в том числе
   контекст трассировки.
2. Выполняются слои middleware приложения.
3. Выполняются слои middleware расширений.
4. Клиент добавляет идентификатор запроса, токен хода выполнения и HTTP-заголовки и отправляет запрос.
5. Результат возвращается через слои middleware, после чего клиент его проверяет.

Когда сервер получает запрос:

1. Транспорт проверяет авторизацию и разбирает сообщение JSON-RPC.
2. Выполняются встроенные в SDK слои middleware, а затем — слои приложения.
3. Сервер находит обработчик и проверяет параметры.
4. Выполняются слои middleware расширений.
5. Выполняются хуки `intercept_tool_call` или провайдеры ресурсов, а затем — обработчик.
6. Результат возвращается через слои middleware расширений. Затем сервер проверяет и
   сериализует его и возвращает через слои middleware приложения.

Чтобы выполнить свой слой middleware между двумя расширениями, создайте подкласс первого расширения и верните
`[*super().middleware_layers(), your_middleware]` из метода `middleware_layers()`.

В потоке ответа на один запрос порядок сообщений сохраняется. Отдельные запросы
и уведомления сервер обрабатывает конкурентно, поэтому их обработчики могут запускаться в любом порядке.

## Отличия от SEP {#differences-from-the-sep}

Вот отличия, которые с наибольшей вероятностью затронут ваше расширение:

* Если имя инструмента или URI ресурса уже зарегистрированы, `MCPServer` не выбрасывает исключение, а пишет предупреждение в лог и оставляет
  первую регистрацию. Задавайте своим инструментам и ресурсам префикс.
* Фильтр `NotificationFilter` работает синхронно, и у него нет `call_next`. Чтобы дождаться чего-либо через `await` при получении собственного
  уведомления, используйте `Method.client_binding()`.
* Клиентские слои middleware не видят уведомление `notifications/cancelled`, которое отправляет сам SDK. Чтобы освободить ресурсы после
  отмены запроса, поместите вызов `call_next` в блок `try`/`finally`.
* В запросах и результатах базового протокола SDK отбрасывает записи `_meta` со значением `null`. Обрабатывайте отсутствие
  записи и `null` одинаково.
