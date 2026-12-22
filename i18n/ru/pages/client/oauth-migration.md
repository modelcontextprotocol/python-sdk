---
translation:
  sections: [5594ce924bb2abd5, 3dbd3d5cbc2b9182, c22912d66c8373fc, a626adceabbeccf1, f50fa93a7896c526, b367f901200b7ce0, fc67a09466450745, ca2b3293fcca6284, 920e6f429a645f41]
  tool: 1
---
# Переход с OAuthClientProvider {#migrating-from-oauthclientprovider}

`OAuthClientProvider` и остальные провайдеры из `mcp.client.auth` объявлены устаревшими, их заменяет модуль **[`mcp.client.oauth`](oauth.md)**. Они по-прежнему работают, поэтому приложение можно переводить по частям.

| Текущий вариант | Замена |
| --- | --- |
| `OAuthClientProvider` в скрипте, CLI или настольном приложении | [`BrowserAuth`](#a-cli) |
| `OAuthClientProvider` в веб-приложении | [`OAuthApp`](#a-web-application) |
| `ClientCredentialsOAuthProvider` | [`ClientCredentialsAuth`](#a-background-job) |
| `PrivateKeyJWTOAuthProvider` | [`ClientCredentialsAuth` с `assertion_provider`](#with-a-private-key) |
| `IdentityAssertionOAuthProvider` | [`OAuthApp` с `jwt_bearer`](#identity-assertion) |

После замены `OAuthClientProvider` каждому пользователю придётся войти ещё раз, если не [скопировать его токены](#keeping-users-signed-in). В любом случае в конце удалите токены, которые сохранило ваше хранилище `TokenStorage`.

## CLI-утилита {#a-cli}

Эта CLI-утилита ищет книги в книжном магазине и сохраняет токены пользователя между запусками:

```python title="cli.py (before)"
--8<-- "docs_src/oauth_migration/tutorial001.py"
```

Замените провайдер и два его обработчика на **`BrowserAuth`**, а свой класс хранилища — на **`FileOAuthStore`**:

```python title="cli.py (after)" hl_lines="10-12"
--8<-- "docs_src/oauth_migration/tutorial002.py"
```

* `BrowserAuth` открывает браузер и ждёт перенаправления. Если вы написали локальный сервер для колбэка, удалите его.
* `FileOAuthStore` шифрует токены. В разделе [Ключ шифрования](oauth.md#the-encryption-key) показано, как создать ключ и хранить его в связке ключей пользователя.
* Если утилита работает через SSH, можно [по-прежнему просить пользователя вставить URL](oauth-customising.md#your-own-sign-in-interface).

## Веб-приложение {#a-web-application}

Этот чат-ассистент ищет книги в том же магазине для множества пользователей. Замените `Chat` классом сессии из своего приложения.

С `OAuthClientProvider` поиск ждёт, пока пользователь войдёт, поэтому колбэк должен попасть в тот же процесс:

```python title="assistant.py (before)"
--8<-- "docs_src/oauth_migration/tutorial003.py"
```

С **`OAuthApp`** поиск не ждёт, а выбрасывает исключение `AuthorizationRequiredError`. Вы отправляете ссылку, а после колбэка запускаете поиск заново:

```python title="assistant.py (after)" hl_lines="9-13 24 28-33 41-45 49-50"
--8<-- "docs_src/oauth_migration/tutorial004.py"
```

* Один объект `OAuthApp` и одно хранилище заменяют провайдер и `TokenStorage`, которые раньше создавались для каждого пользователя. Чтобы хранить токены в своей базе данных, [напишите реализацию `OAuthStore`](oauth-many-users.md#writing-a-store).
* Колбэк может обработать любой процесс, который работает с тем же хранилищем. Значение `data`, переданное в `start_authorization()`, возвращается в `result.data`.
* Значение `result.repeated` истинно, если пользователь перезагрузил страницу колбэка. Проверяйте его, чтобы инструмент не запустился дважды.
* Теперь путь в URI перенаправления должен содержать [`{issuer_hash}`](oauth.md#redirect-uris). Для каждого сервера авторизации SDK подставляет отдельное значение, поэтому сделайте его параметром пути в маршруте колбэка.
* Показывайте URL авторизации в виде ссылки, а не перенаправляйте на него, потому что этот URL выбирает MCP-сервер.

Приложение целиком, вместе с маршрутами, приведено на странице **[OAuth для множества пользователей](oauth-many-users.md)**.

## Фоновая задача {#a-background-job}

Эта задача запускается каждую ночь и сообщает, каких книг нет в наличии. У неё собственные идентификатор и секрет клиента:

```python title="job.py (before)"
--8<-- "docs_src/oauth_migration/tutorial005.py"
```

Замените провайдер классом **`ClientCredentialsAuth`**, который хранит токен в памяти:

```python title="job.py (after)" hl_lines="10-17"
--8<-- "docs_src/oauth_migration/tutorial006.py"
```

* `issuer` — это URL сервера авторизации, выдавшего идентификатор клиента. В `scopes` перечислены нужные задаче разрешения, которые старый провайдер получал от MCP-сервера.
* Если вы передавали параметр `token_endpoint_auth_method`, уберите его. SDK выбирает метод сам.
* SDK запрашивает токен для `SERVER_URL`. Если MCP-сервер ожидает токен для другого URL, возникнет исключение `OAuthError`. Прочитайте, [когда передавать `resource`](oauth.md#machine-to-machine).

### Вариант с закрытым ключом {#with-a-private-key}

`ClientCredentialsAuth` заменяет и `PrivateKeyJWTOAuthProvider`. Вместо секрета передайте уже имеющийся `assertion_provider`:

```python title="auth.py" hl_lines="11"
--8<-- "docs_src/oauth_migration/tutorial007.py"
```

`SignedJWTParameters` и `static_assertion_provider` не объявлены устаревшими.

## Утверждение идентичности {#identity-assertion}

Для **[утверждения идентичности](identity-assertion.md)** замените `IdentityAssertionOAuthProvider` объектом `OAuthApp`, который использует грант **`jwt_bearer`**:

```python title="auth.py" hl_lines="13-14 25-27"
--8<-- "docs_src/oauth_migration/tutorial008.py"
```

* `get_assertion` заменяет ваш `assertion_provider`. Аудиторию берите из `context.issuer`, а ресурс — из `context.resource`.
* Создайте `OAuthApp` один раз. Для каждого пользователя передавайте `oauth.auth(SERVER_URL, user_id=...)` в `Client` через параметр `auth`.
* Перечислите все нужные области доступа, потому что SDK не добавляет те, которые запрашивает MCP-сервер.

## Другие параметры {#other-options}

Часть параметров теперь находится в [`ServerSettings`](oauth-customising.md#settings-for-one-server). Передавайте их в `BrowserAuth` или `OAuthApp` в виде `server_settings={SERVER_URL: ServerSettings(...)}`.

| Текущий вариант | Замена |
| --- | --- |
| Идентификатор клиента, который вы зарегистрировали вручную и возвращаете из `get_client_info()` | [`ServerSettings(client=...)`](oauth.md#a-pre-registered-client) |
| `client_metadata_url` | [Тот же аргумент](oauth.md#a-client-id-metadata-document); он используется, только если сервер авторизации поддерживает `iss` |
| `redirect_uris` | `redirect_uri`, путь которого содержит [`{issuer_hash}`](oauth.md#redirect-uris) |
| `scope="read write"` | `ServerSettings(scopes=["read", "write"])` |
| Другие поля `OAuthClientMetadata`, например `logo_uri` | `registration_params={"logo_uri": ...}` |
| `select_scopes` | [`OAuthSteps.select_scopes`](oauth-customising.md#changing-a-step) |
| `generate_state` | `start_authorization(data=...)` |
| `validate_resource_url` | `ServerSettings(resource=...)` |
| Подкласс `OAuthClientProvider` | [Подкласс `OAuthSteps`](oauth-customising.md#changing-a-step) |

## Перед развёртыванием {#before-you-deploy}

* **Зарегистрируйте новый URI перенаправления.** Если вы [зарегистрировали клиент вручную](oauth.md#a-pre-registered-client) или публикуете [Client ID Metadata Document](oauth.md#a-client-id-metadata-document), добавьте туда новый URI. Если изменить URI нельзя, см. раздел [Фиксированный URI перенаправления](oauth.md#a-fixed-redirect-uri).
* **Передайте настройки прокси и TLS.** OAuth-запросы теперь идут через отдельный HTTP-клиент. Настройте его с помощью `http_client_factory=lambda: httpx2.AsyncClient(...)`.
* **Перехватывайте [`OAuthError`](oauth.md#handling-errors).** Это исключение заменяет `OAuthFlowError` и исключения `httpx2`, которые выбрасывались при OAuth-запросах.
* **Переподключайтесь после [`SessionNotFoundError`](oauth.md#handling-errors).** При динамической регистрации клиента повторный вход теперь может изменить идентификатор клиента — например, чтобы добавить область доступа. Из-за этого может завершиться открытая сессия поколения 2025.
* **Проверьте, нет ли URL со схемой `http://`.** Для них нужно указать `allow_insecure_http=True` в `ServerSettings` или `ClientCredentialsAuth`, если только это не loopback-адрес вроде `localhost`. Для сервера авторизации со схемой `http://` задайте ещё и `issuer`.
* **Попробуйте войти на каждый MCP-сервер.** SDK отказывается работать с сервером авторизации, который [не объявляет о поддержке PKCE](oauth-customising.md#servers-that-dont-advertise-pkce).

## Переход без повторного входа пользователей {#keeping-users-signed-in}

Если вы доверяете MCP-серверу и знаете, какой сервер авторизации выдал сохранённые токены, их можно скопировать в новое хранилище с помощью **`set_tokens`**. В остальных случаях — например, если пользователи добавляют собственные MCP-серверы — пусть они войдут заново.

```python title="migrate.py" hl_lines="4 29"
--8<-- "docs_src/oauth_migration/tutorial009.py"
```

* Вызовите `copy_tokens` по одному разу для каждой пары из пользователя и MCP-сервера. Чтобы получить `auth`, вызовите `.for_server(url)` у объекта `BrowserAuth` или `.auth(url, user_id=...)` у объекта `OAuthApp`.
* `ISSUER` — это сервер авторизации, выдавший токены. Задайте его сами, а не берите из `discovery`: тогда `set_tokens` выбросит `OAuthError`, если MCP-сервер теперь использует другой сервер авторизации. Токены и клиенты, сохранённые с другим издателем, в примере пропускаются.
* Пример рассчитан на динамически зарегистрированный клиент. Если клиент задан в `ServerSettings`, не передавайте `client`.
* `overwrite=False` оставляет нетронутыми токены, которые уже есть в новом хранилище.

Токен обновления может оказаться одноразовым, поэтому перестаньте использовать старый провайдер, прежде чем копировать его токены, а после копирования удалите старую копию.

## Итоги {#recap}

* Используйте `BrowserAuth` для одного пользователя, `OAuthApp` — для множества пользователей, а `ClientCredentialsAuth` — для задачи или сервиса.
* Веб-приложение не ждёт колбэка, а перехватывает `AuthorizationRequiredError`.
* URI перенаправления меняется, поэтому обновите его везде, где он зарегистрирован.
* Пользователям придётся войти ещё раз, если не скопировать их токены с помощью `set_tokens`.
