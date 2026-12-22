---
translation:
  sections: [5594ce924bb2abd5, 3dbd3d5cbc2b9182, c22912d66c8373fc, a626adceabbeccf1, f50fa93a7896c526, b367f901200b7ce0, fc67a09466450745, ca2b3293fcca6284, 920e6f429a645f41]
  tool: 1
---
# Міграція з OAuthClientProvider {#migrating-from-oauthclientprovider}

`OAuthClientProvider` та інші провайдери в `mcp.client.auth` оголошено застарілими, їх замінює **[`mcp.client.oauth`](oauth.md)**. Вони й далі працюють, тож застосунок можна переносити частинами.

| Поточний варіант | Заміна |
| --- | --- |
| `OAuthClientProvider` у скрипті, CLI або настільному застосунку | [`BrowserAuth`](#a-cli) |
| `OAuthClientProvider` у вебзастосунку | [`OAuthApp`](#a-web-application) |
| `ClientCredentialsOAuthProvider` | [`ClientCredentialsAuth`](#a-background-job) |
| `PrivateKeyJWTOAuthProvider` | [`ClientCredentialsAuth` з `assertion_provider`](#with-a-private-key) |
| `IdentityAssertionOAuthProvider` | [`OAuthApp` з `jwt_bearer`](#identity-assertion) |

Після заміни `OAuthClientProvider` кожному користувачеві доведеться ввійти ще раз, якщо не [скопіювати його токени](#keeping-users-signed-in). У будь-якому разі наприкінці видаліть токени, які зберегло ваше сховище `TokenStorage`.

## CLI-застосунок {#a-cli}

Цей CLI-застосунок шукає в книгарні та зберігає токени користувача між запусками:

```python title="cli.py (before)"
--8<-- "docs_src/oauth_migration/tutorial001.py"
```

Замініть провайдер і два його обробники на **`BrowserAuth`**, а свій клас сховища — на **`FileOAuthStore`**:

```python title="cli.py (after)" hl_lines="10-12"
--8<-- "docs_src/oauth_migration/tutorial002.py"
```

* `BrowserAuth` відкриває браузер і чекає на перенаправлення. Якщо ви написали локальний сервер для колбека, видаліть його.
* `FileOAuthStore` шифрує токени. У розділі [Ключ шифрування](oauth.md#the-encryption-key) показано, як створити ключ і зберігати його у сховищі ключів користувача.
* Якщо CLI-застосунок працює через SSH, можна [й далі просити користувача вставити URL](oauth-customising.md#your-own-sign-in-interface).

## Вебзастосунок {#a-web-application}

Цей чат-асистент шукає в книгарні для багатьох користувачів. Замініть `Chat` на клас сесії зі свого застосунку.

З `OAuthClientProvider` пошук чекає, доки користувач увійде, тому колбек має потрапити в той самий процес:

```python title="assistant.py (before)"
--8<-- "docs_src/oauth_migration/tutorial003.py"
```

З **`OAuthApp`** пошук не чекає, а викидає `AuthorizationRequiredError`. Надішліть посилання, а після колбека запустіть пошук знову:

```python title="assistant.py (after)" hl_lines="9-13 24 28-33 41-45 49-50"
--8<-- "docs_src/oauth_migration/tutorial004.py"
```

* Один `OAuthApp` і одне сховище замінюють провайдер і `TokenStorage`, які раніше були окремими для кожного користувача. Щоб зберігати токени у своїй базі даних, [напишіть `OAuthStore`](oauth-many-users.md#writing-a-store).
* Обробити колбек може будь-який процес, що працює з тим самим сховищем. Значення `data`, передане в `start_authorization()`, повертається як `result.data`.
* Значення `result.repeated` істинне, якщо користувач перезавантажив сторінку колбека. Перевіряйте його, щоб інструмент не запускався двічі.
* Шлях в URI перенаправлення тепер має містити [`{issuer_hash}`](oauth.md#redirect-uris). Для кожного сервера авторизації SDK підставляє окреме значення, тож зробіть його параметром шляху в маршруті колбека.
* Показуйте URL авторизації як посилання, а не перенаправляйте на нього, бо цей URL вибирає MCP-сервер.

Повний застосунок разом із маршрутами — на сторінці **[OAuth для багатьох користувачів](oauth-many-users.md)**.

## Фонове завдання {#a-background-job}

Це завдання щоночі звітує, яких книжок немає в наявності. Воно має власні ідентифікатор клієнта й секрет:

```python title="job.py (before)"
--8<-- "docs_src/oauth_migration/tutorial005.py"
```

Замініть провайдер на клас **`ClientCredentialsAuth`**, який тримає свій токен у пам'яті:

```python title="job.py (after)" hl_lines="10-17"
--8<-- "docs_src/oauth_migration/tutorial006.py"
```

* `issuer` — це URL сервера авторизації, який видав вам ідентифікатор клієнта. У `scopes` перелічено потрібні завданню дозволи, які старий провайдер отримував від MCP-сервера.
* Якщо ви передавали `token_endpoint_auth_method`, приберіть його. SDK вибирає метод сам.
* SDK запитує токен для `SERVER_URL`. Якщо MCP-сервер очікує токен для іншого URL, виникає `OAuthError`. Дивіться, [коли передавати `resource`](oauth.md#machine-to-machine).

### Варіант із закритим ключем {#with-a-private-key}

`ClientCredentialsAuth` замінює також `PrivateKeyJWTOAuthProvider`. Замість секрету передайте наявний `assertion_provider`:

```python title="auth.py" hl_lines="11"
--8<-- "docs_src/oauth_migration/tutorial007.py"
```

`SignedJWTParameters` і `static_assertion_provider` не оголошено застарілими.

## Твердження про ідентичність {#identity-assertion}

Для **[твердження про ідентичність](identity-assertion.md)** замініть `IdentityAssertionOAuthProvider` на `OAuthApp`, що використовує грант **`jwt_bearer`**:

```python title="auth.py" hl_lines="13-14 25-27"
--8<-- "docs_src/oauth_migration/tutorial008.py"
```

* `get_assertion` замінює ваш `assertion_provider`. Аудиторію беріть із `context.issuer`, а ресурс — із `context.resource`.
* Створіть `OAuthApp` один раз. Для кожного користувача передавайте `oauth.auth(SERVER_URL, user_id=...)` у `Client` як `auth`.
* Перелічіть усі потрібні області доступу, бо SDK не додає тих, які запитує MCP-сервер.

## Інші параметри {#other-options}

Деякі параметри тепер містяться в [`ServerSettings`](oauth-customising.md#settings-for-one-server). Передавайте їх у `BrowserAuth` або `OAuthApp` як `server_settings={SERVER_URL: ServerSettings(...)}`.

| Поточний варіант | Заміна |
| --- | --- |
| Ідентифікатор клієнта, який ви зареєстрували вручну й повертаєте з `get_client_info()` | [`ServerSettings(client=...)`](oauth.md#a-pre-registered-client) |
| `client_metadata_url` | [Той самий аргумент](oauth.md#a-client-id-metadata-document), який використовується, лише якщо сервер авторизації підтримує `iss` |
| `redirect_uris` | `redirect_uri` з [`{issuer_hash}`](oauth.md#redirect-uris) у шляху |
| `scope="read write"` | `ServerSettings(scopes=["read", "write"])` |
| Інші поля `OAuthClientMetadata`, наприклад `logo_uri` | `registration_params={"logo_uri": ...}` |
| `select_scopes` | [`OAuthSteps.select_scopes`](oauth-customising.md#changing-a-step) |
| `generate_state` | `start_authorization(data=...)` |
| `validate_resource_url` | `ServerSettings(resource=...)` |
| Підклас `OAuthClientProvider` | [Підклас `OAuthSteps`](oauth-customising.md#changing-a-step) |

## Перед розгортанням {#before-you-deploy}

* **Зареєструйте новий URI перенаправлення.** Якщо ви [зареєстрували клієнт вручну](oauth.md#a-pre-registered-client) або публікуєте [документ метаданих ідентифікатора клієнта](oauth.md#a-client-id-metadata-document), додайте новий URI туди. Якщо змінити URI неможливо, дивіться розділ [Фіксований URI перенаправлення](oauth.md#a-fixed-redirect-uri).
* **Передайте налаштування проксі й TLS.** OAuth-запити тепер надсилає окремий HTTP-клієнт. Налаштуйте його через `http_client_factory=lambda: httpx2.AsyncClient(...)`.
* **Перехоплюйте [`OAuthError`](oauth.md#handling-errors).** Цей виняток замінює `OAuthFlowError`, а також винятки `httpx2`, що виникали під час OAuth-запитів.
* **Під'єднуйтеся знову після [`SessionNotFoundError`](oauth.md#handling-errors).** За динамічної реєстрації клієнтів повторний вхід тепер може змінити ідентифікатор клієнта — наприклад, щоб додати область доступу. Через це може завершитися відкрита сесія покоління 2025.
* **Перевірте, чи немає URL з `http://`.** Якщо це не loopback-адреса на зразок `localhost`, для них потрібно вказати `allow_insecure_http=True` у `ServerSettings` або `ClientCredentialsAuth`. Для сервера авторизації з `http://` задайте також `issuer`.
* **Спробуйте ввійти на кожен MCP-сервер.** SDK відмовляється працювати із сервером авторизації, який [не оголошує підтримки PKCE](oauth-customising.md#servers-that-dont-advertise-pkce).

## Міграція без повторного входу користувачів {#keeping-users-signed-in}

Якщо ви довіряєте MCP-серверу й знаєте, який сервер авторизації видав збережені токени, їх можна скопіювати в нове сховище за допомогою **`set_tokens`**. В іншому разі (наприклад, якщо користувачі додають власні MCP-сервери) нехай користувачі ввійдуть знову.

```python title="migrate.py" hl_lines="4 29"
--8<-- "docs_src/oauth_migration/tutorial009.py"
```

* Викличте `copy_tokens` один раз для кожної пари «користувач — MCP-сервер». Щоб отримати `auth`, викличте метод `.for_server(url)` свого `BrowserAuth` або метод `.auth(url, user_id=...)` свого `OAuthApp`.
* `ISSUER` — це сервер авторизації, який видав токени. Задайте його самі, а не зчитуйте з `discovery`: тоді `set_tokens` викине `OAuthError`, якщо MCP-сервер тепер використовує інший. Приклад пропускає токени та клієнти, збережені з іншим видавцем.
* Приклад розраховано на динамічно зареєстрований клієнт. Якщо ваш клієнт задано в `ServerSettings`, не передавайте `client`.
* `overwrite=False` залишає без змін усі токени, які вже є в новому сховищі.

Токен оновлення може виявитися одноразовим, тому припиніть використовувати старий провайдер, перш ніж копіювати його токени, а потім видаліть стару копію.

## Підсумки {#recap}

* Використовуйте `BrowserAuth` для одного користувача, `OAuthApp` — для багатьох, а `ClientCredentialsAuth` — для завдання чи сервісу.
* Вебзастосунок перехоплює `AuthorizationRequiredError`, а не чекає на колбек.
* URI перенаправлення змінюється, тож оновіть його всюди, де його зареєстровано.
* Користувачам доведеться ввійти ще раз, якщо не скопіювати їхні токени за допомогою `set_tokens`.
