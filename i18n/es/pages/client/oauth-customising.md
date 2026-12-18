---
translation:
  sections: [9b3d13d43c5f9d2e, 48cac35269e1efdf, 45d6d76a0e8431c1, 8aeed5c49bd91c90, fa102601892d12ba, 115c93b2aec8c2ef, e8bb927474522468, 142a320bcea5ae57]
  tool: 1
---
# Personalizar OAuth {#customising-oauth}

[`BrowserAuth`](oauth.md) y [`OAuthApp`](oauth-many-users.md) descubren lo que necesitan a partir del servidor MCP, así que la mayoría de los servidores no requiere configuración.

Cuando necesites algo distinto, puedes cambiar la configuración de un servidor, la forma en que el usuario inicia sesión o cualquier paso del flujo.

## Configuración para un servidor {#settings-for-one-server}

Pasa **`server_settings`**, un mapeo que asocia la URL exacta de un servidor MCP con su `ServerSettings`:

```python title="client.py" hl_lines="8-9"
--8<-- "docs_src/oauth_customising/tutorial001.py"
```

* `scopes` reemplaza los scopes que sugiere el servidor MCP. Incluye el scope `offline_access` si el servidor de autorización lo necesita para emitir un token de actualización, que mantiene iniciada la sesión del usuario. Si el servidor MCP indica que una solicitud necesita más scopes, el SDK también los pide.
* `authorization_params` añade parámetros a la URL de autorización, y `None` quita uno. Por ejemplo, el SDK envía `prompt=consent` cuando solicita `offline_access`. Si solo un administrador puede dar el consentimiento, quita ese parámetro con `{"prompt": None}`.
* Los servidores que no están en el mapeo usan los valores por defecto.

[`ServerSettings`](../api/mcp/client/oauth/index.md#mcp.client.oauth.ServerSettings) tiene más campos, entre ellos un [cliente registrado previamente](oauth.md#a-pre-registered-client).

Si la configuración está en una base de datos, pasa una función asíncrona en lugar de un mapeo. La función recibe un `AuthContext` con `server_url` y `user_id`, y devuelve un `ServerSettings`, o `None` para usar los valores por defecto. El SDK la llama en cada solicitud, así que asegúrate de que sea rápida.

El SDK confía en la configuración que devuelves. Si los clientes de tu producto indican la suya, consulta en la referencia de `ServerSettings` qué campos pueden completar de forma segura.

## Servidores que no anuncian PKCE {#servers-that-dont-advertise-pkce}

**PKCE** garantiza que solo la aplicación que comenzó un inicio de sesión pueda terminarlo. La especificación de MCP exige que los clientes rechacen un servidor de autorización cuyos metadatos no incluyan PKCE, así que el SDK lanza un `OAuthError` que dice que el servidor "does not advertise PKCE with S256".

Algunos servidores de autorización admiten PKCE, pero no lo indican. Para esos, activa **`assume_pkce_support`**:

```python title="client.py" hl_lines="5"
--8<-- "docs_src/oauth_customising/tutorial006.py"
```

Microsoft Entra ID necesita esta opción si su URL de emisor termina en `/v2.0`.

!!! warning
    Activa esta opción solo si la documentación del servidor de autorización dice que admite PKCE con `S256`. El SDK
    siempre envía los parámetros de PKCE, pero no puede saber cuándo un servidor los ignora.

## Tu propia interfaz de inicio de sesión {#your-own-sign-in-interface}

Una CLI que se ejecuta por SSH no tiene ningún navegador que abrir. Para usar tu propia interfaz de inicio de sesión, dale a `OAuthApp` un **`authorization_handler`**:

```python title="client.py" hl_lines="9-13 21"
--8<-- "docs_src/oauth_customising/tutorial002.py"
```

Cuando una solicitud necesita la autorización del usuario, el SDK llama a tu handler en lugar de lanzar `AuthorizationRequiredError`. Vuelve a enviar la solicitud cuando el handler termina.

* `auth` es el objeto que le pasaste a `Client`.
* `challenge` es el encabezado `WWW-Authenticate` del servidor MCP ya analizado, que indica qué necesita la solicitud, o `None`. Pásalo a `start_authorization()`.
* `finish_authorization()` recibe la URL a la que se redirigió el navegador. No hay nada escuchando en el puerto 3030, así que la página no se carga y el usuario copia la URL de la barra de direcciones.
* Con un solo usuario, `user_id` puede ser cualquier nombre fijo. Para compartir tokens con un `BrowserAuth`, usa `"local"` y el mismo almacén.

En una aplicación de escritorio, el handler puede mostrar un cuadro de diálogo y luego esperar a la función `authorize_in_browser(auth, challenge)` del SDK. Esta ejecuta todo el flujo en el propio navegador del usuario, igual que `BrowserAuth`. Algunos servidores de autorización bloquean el inicio de sesión desde un navegador integrado en una aplicación.

## Intercambiar un JWT por un token {#exchanging-a-jwt-for-a-token}

Si tu plataforma ya le da un JWT firmado a tu carga de trabajo, puedes intercambiarlo por un token de acceso con la **concesión JWT bearer** ([RFC 7523](https://datatracker.ietf.org/doc/html/rfc7523)). Nadie tiene que iniciar sesión:

```python title="client.py" hl_lines="11-13 17"
--8<-- "docs_src/oauth_customising/tutorial003.py"
```

`grant=jwt_bearer(read_jwt)` reemplaza el inicio de sesión. Cada vez que el SDK necesita un nuevo token de acceso, llama a `read_jwt` y envía el JWT a `issuer`. No hay usuario, así que `user_id` puede ser cualquier nombre fijo.

La **[aserción de identidad](identity-assertion.md)** usa la misma concesión. En ese caso, asigna tu `RegisteredClient` a `client` y haz que la función devuelva el JWT (un ID-JAG) que tu proveedor de identidad emite para `context.user_id`, `context.issuer` y `context.resource`.

## Cambiar un paso {#changing-a-step}

**`OAuthSteps`** tiene un método para cada paso del flujo. Sobrescribe los que quieras cambiar y pasa una instancia como `steps`:

```python title="client.py" hl_lines="5-8 12"
--8<-- "docs_src/oauth_customising/tutorial004.py"
```

`super().select_scopes()` devuelve los scopes que solicitaría el SDK, y `discovery` es el resultado del paso `discover`. Este método sobrescrito siempre solicita `books:read`, permite dos scopes más y deja fuera cualquier otro, como `billing:admin`. Si devuelves una lista vacía, el servidor de autorización usa sus scopes por defecto.

| Método | Qué hace |
| --- | --- |
| `discover` | Encuentra el servidor de autorización y sus endpoints. |
| `select_scopes` | Elige los scopes que se van a solicitar. |
| `get_client` | Elige o registra el cliente. |
| `start_authorization` | Construye la URL de autorización. |
| `finish_authorization` | Valida el callback e intercambia su código por tokens. |
| `refresh` | Intercambia el token de actualización por tokens nuevos. |
| `request_tokens` | Obtiene tokens con una concesión que no requiere iniciar sesión. |
| `revoke` | Revoca tokens. |

Una sola instancia se encarga de todos los usuarios y servidores MCP. `ctx.user_id` y `ctx.server_url` te indican a qué usuario y a qué servidor corresponde cada llamada.

## Llamar a los pasos por tu cuenta {#calling-the-steps-yourself}

Los pasos no almacenan nada. Si ya tienes un sistema que almacena y actualiza tokens, prescinde de `OAuthApp` y llama a los pasos directamente:

```python title="tokens.py" hl_lines="12-15 19 23"
--8<-- "docs_src/oauth_customising/tutorial005.py"
```

`PendingAuthorization` y `Tokens` son modelos de Pydantic, así que puedes guardarlos con `model_dump_json()` y cargarlos con `model_validate_json()`. El resto queda en tus manos:

* Muéstrale al usuario un enlace a `pending.url` y conserva el objeto `pending` en tu servidor. Úsalo una sola vez y únicamente para la sesión del navegador que lo inició.
* Puede que un token de actualización funcione solo una vez, así que mantén un bloqueo desde que cargas los tokens hasta que hayas guardado los nuevos.
* Pásale `tokens.access_token` a `Client` con [`BearerAuth`](oauth.md#a-token-you-already-have).

## Resumen {#recap}

* `ServerSettings` configura un servidor MCP. Pasa un mapeo o una función asíncrona como `server_settings`.
* `authorization_handler` inicia la sesión del usuario con tu propia interfaz mientras la solicitud espera.
* `grant=jwt_bearer(...)` intercambia un JWT por un token de acceso.
* Crea una subclase de `OAuthSteps` para cambiar un paso, o llama a sus métodos para gestionar los tokens por tu cuenta.
