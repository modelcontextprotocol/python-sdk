---
translation:
  sections: [3915ee81a7a7cafa, 42288e2fbd9043b3, d42ec9bbba09d71b, 82cfd88f5a321655]
  tool: 1
---
# Точки розширення {#extension-points}

**Точка розширення** — це публічний API, через який окремий пакет може доповнити поведінку клієнта або
сервера. [SEP-3371](https://github.com/modelcontextprotocol/modelcontextprotocol/pull/3371) визначає
три такі точки: реєстрацію, власні методи та middleware.

SDK реалізує SEP-3371 і для ролі клієнта, і для ролі сервера, але з
[деякими відмінностями](#differences-from-the-sep). Приклади — на сторінках **[Використання розширень](extensions.md)** і
**[Написання розширення](writing-extensions.md)**.

| | Сервер | Клієнт |
| --- | --- | --- |
| **Реєстрація** | | |
| Увімкнути розширення | `MCPServer(extensions=...)`, `apply_extensions()` | `Client(extensions=...)` |
| Оголосити його можливість | `identifier`, `settings()` | `identifier`, `settings()` |
| Оголосити залежності | `requires_extensions`, `requires_capabilities` | `requires_extensions`, `requires_capabilities` |
| Отримати список зареєстрованих розширень | `server.extensions`, `on_extensions_registered()` | `client.extensions`, `on_extensions_registered()` |
| Прочитати можливості іншої сторони | `client_capabilities` в об'єкті `ctx.session` | `client.server_capabilities` |
| **Власні методи** | | |
| Обробити | `Method.server_binding()` у `methods()`, `Server.add_method()` | `Method.client_binding()` у `notifications()` |
| Надіслати | `ctx.session.notify()` | `client.request()`, `client.notify()` |
| **Middleware** | | |
| Додати із застосунку | `MCPServer(middleware=...)`, `server.middleware` | `Client(middleware=...)` |
| Додати з розширення | `middleware_layers()` | `middleware_layers()` |
| Обгорнути повідомлення клієнта | `MethodMiddleware`, `async (ctx, call_next)` | `async (message, call_next)` |
| Обгорнути сповіщення сервера | `OutgoingMiddleware` | `NotificationFilter` |

## API з попереднім статусом {#provisional-apis}

API з **попереднім статусом** може змінитися в мінорному випуску 2.x. Middleware має саме такий статус. Наведені нижче API теж
мають попередній статус, доки SEP-3371 не отримає статус Final:

* `Method`, `client.request()`, `client.notify()`, `ctx.session.notify()` та будь-який інший виклик, що приймає
  `Method`.
* `apply_extensions`, `ResourceProvider`, `MCPServer.extensions`, `ctx.extension_state()`, `ctx.with_meta()`
  і `client.extension()`.
* `extension_lifespan`, `requires_extensions`, `requires_capabilities` та `on_extensions_registered` у розширенні.

Деякі з них мають стабільну альтернативу:

| Завдання | Засіб |
| --- | --- |
| Обробити власний запит | Об'єкт `MethodBinding(name, params_type, handler)`, повернений із `methods()` |
| Надіслати власний запит | `client.session.send_request()` з підкласом `Request` |
| Обробити власне сповіщення на клієнті | Об'єкт `NotificationBinding`, повернений із `notifications()` |
| Виконати код до та після виклику інструмента на сервері | Перевизначення методу `Extension.intercept_tool_call()` |

## Порядок middleware {#middleware-order}

На обох сторонах спершу виконується middleware застосунку — у порядку списку. Далі йде middleware кожного
розширення: у порядку `extensions=[...]`, а в межах розширення — у порядку його власного списку. Результати, помилки та
сповіщення сервера проходять у зворотному порядку. Залежності на порядок не впливають.

Коли клієнт надсилає запит:

1. Клієнт перевіряє свій кеш, серіалізує параметри й додає власні записи `_meta`, зокрема
   контекст трасування.
2. Виконується middleware застосунку.
3. Виконується middleware розширень.
4. Клієнт додає ідентифікатор запиту, токен перебігу виконання та HTTP-заголовки й надсилає запит.
5. Результат повертається через middleware, після чого клієнт його перевіряє.

Коли сервер отримує запит:

1. Транспорт перевіряє авторизацію й розбирає повідомлення JSON-RPC.
2. Виконуються вбудовані в SDK шари middleware, а потім — middleware застосунку.
3. Сервер знаходить обробник і перевіряє параметри.
4. Виконується middleware розширень.
5. Виконуються хуки `intercept_tool_call` або провайдери ресурсів, а потім — обробник.
6. Результат повертається через middleware розширень. Після цього сервер перевіряє та
   серіалізує його й повертає через middleware застосунку.

Щоб власний шар middleware виконувався між двома розширеннями, створіть підклас першого розширення й поверніть
`[*super().middleware_layers(), your_middleware]` з методу `middleware_layers()`.

Повідомлення в потоці відповіді на один запит зберігають свій порядок. Окремі запити
та сповіщення сервер обробляє одночасно, тому їхні обробники можуть запускатися в будь-якому порядку.

## Відмінності від SEP {#differences-from-the-sep}

Ось відмінності, які найімовірніше вплинуть на ваше розширення:

* Якщо ім'я інструмента або URI ресурсу вже зареєстровано, `MCPServer` не викидає помилку, а записує попередження в лог і залишає
  першу реєстрацію. Додавайте префікс до своїх інструментів і ресурсів.
* `NotificationFilter` працює синхронно й не має `call_next`. Щоб дочекатися чогось через `await`, коли надходить власне
  сповіщення, використовуйте `Method.client_binding()`.
* Middleware клієнта не бачить сповіщення `notifications/cancelled`, яке надсилає SDK. Щоб прибрати після
  скасованого запиту, помістіть `call_next` у блок `try`/`finally`.
* У запитах і результатах базового протоколу SDK відкидає записи `_meta` зі значенням `null`. Обробляйте відсутній
  запис і `null` однаково.
