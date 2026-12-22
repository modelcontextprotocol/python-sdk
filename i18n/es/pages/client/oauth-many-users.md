---
translation:
  sections: [0eaf37e097c20322, a6f7c72e30945644, ff99fab46ad6ec90, 6fd69059c55b635a, d48f63011585c294, a49f73607ba7d060]
  tool: 1
---
# OAuth para muchos usuarios {#oauth-for-many-users}

Una aplicación web se conecta a servidores MCP en nombre de muchas personas, y cada una tiene sus propios tokens.

**`OAuthApp`** obtiene, guarda y actualiza esos tokens. Creas una sola instancia y la usas para todos los usuarios y todos los servidores MCP.

Si se trata de un script o una CLI con un solo usuario, consulta **[OAuth](oauth.md)**.

## Una aplicación web {#a-web-application}

La aplicación necesita dos rutas. En este ejemplo, `tools` llama al servidor MCP, o devuelve un enlace si el usuario tiene que dar su autorización primero. `callback` es adonde vuelve su navegador después.

El ejemplo usa Starlette, pero `OAuthApp` no depende de ningún framework web. Reemplaza `signed_in` por las sesiones de tu propia aplicación.

```python title="app.py" hl_lines="15-19 31 35-37 44"
--8<-- "docs_src/oauth_many_users/tutorial001.py"
```

1. `oauth.auth()` devuelve un **`UserAuth`**, que envía el token de acceso de un usuario a un servidor MCP. Dale a cada usuario su propio `Client`.
2. Si el usuario no tiene tokens utilizables, o necesita más scopes, la solicitud lanza `AuthorizationRequiredError`.
3. `error.start_authorization()` devuelve un objeto con la `url` donde el usuario aprueba tu aplicación. La URL funciona una sola vez y expira a los 30 minutos. Muéstrala como un enlace o haz que el frontend la abra. **No respondas con una redirección a ella.** El servidor MCP elige la URL, así que tu ruta sería una [redirección abierta](https://datatracker.ietf.org/doc/html/rfc9700#section-4.11.1).
4. El servidor de autorización envía el navegador a tu `redirect_uri`, con [`{issuer_hash}`](oauth.md#redirect-uris) ya sustituido por su valor. Allí, `finish_authorization()` obtiene los tokens y los guarda.

`data` es un diccionario opcional con tus propios valores JSON, que recuperas en `result.data`. El ejemplo lo usa para recordar a qué página volver.

No hace falta que ninguna solicitud ni tarea siga ejecutándose mientras el usuario inicia sesión. La autorización pendiente está en el **almacén**, así que cualquier proceso que lo comparta puede atender el callback. Dale a cada proceso la misma [clave de cifrado](oauth.md#the-encryption-key).

!!! warning
    Toma `user_id` y `session_id` de tu propia sesión, nunca de la URL. El SDK los usa
    para comprobar que el navegador que termina la autorización es el que la inició.

`OAuthApp` acepta los mismos `client_metadata_url` y `server_settings` que `BrowserAuth`. Consulta [Obtener un ID de cliente](oauth.md#getting-a-client-id) y, para las demás excepciones, [Manejo de errores](oauth.md#handling-errors).

## Conectar y desconectar {#connecting-and-disconnecting}

Una página de configuración suele tener un botón para cada servidor MCP. El `UserAuth` que devuelve `oauth.auth()` tiene métodos para mostrar el estado, conectar y desconectar:

```python title="settings.py" hl_lines="7 12 17"
--8<-- "docs_src/oauth_many_users/tutorial002.py"
```

* `status()` solo lee el almacén, así que no puede saber que un token se revocó hasta que falla una actualización. `"expired"` significa que los tokens no se pueden actualizar y que el usuario tiene que volver a dar su autorización.
* `start_authorization()` inicia el flujo sin esperar a que falle una solicitud. Devuelve su URL a la página en lugar de redirigir. El navegador vuelve a la misma ruta de callback.
* `delete_tokens()` elimina los tokens y pide al servidor de autorización que los revoque.

Cuando una solicitud necesita más scopes, el servidor MCP los enumera en un **desafío**, que el SDK no guarda. Para solicitar esos scopes más tarde desde un botón Reconectar, guarda en tu servidor el `challenge` (un modelo de Pydantic) del `AuthorizationRequiredError` y llama a `auth.start_authorization(challenge, session_id=...)`.

Si un usuario tiene varias cuentas en un mismo servidor MCP, dale una etiqueta a cada una: `oauth.auth(url, user_id=user_id, account="work")`. Cada cuenta tiene sus propios tokens.

## Escribir un almacén {#writing-a-store}

`FileOAuthStore` sirve para procesos en una sola máquina. Si tienes varias máquinas, guarda los tokens en tu base de datos.

Un **`OAuthStore`** es un almacén clave-valor de cadenas. Escribe una clase con estos dos métodos asíncronos y pasa una instancia como `store=`:

* `get(key)` devuelve el valor más reciente, o `None` si no existe o ha expirado. No lo leas de una caché ni de una réplica.
* `compare_and_set(key, expected, value, ttl)` escribe `value` solo si lo que devolvería `get` es `expected`, y devuelve si lo escribió o no. Si `value` es `None`, se elimina la clave. `ttl` es el número de segundos que faltan para que expire, o `None` si no expira nunca.

Este ejemplo guarda los valores en una tabla SQL, bajo `str(key)`. Tú proporcionas `fetch_value`, una función que ejecuta una sentencia con tu biblioteca de base de datos, hace commit y devuelve el único valor del resultado, o `None`:

```python title="store.py" hl_lines="27 30"
--8<-- "docs_src/oauth_many_users/tutorial003.py"
```

La comparación y la escritura deben ser una operación **atómica**, para que solo un proceso a la vez actualice los tokens de un usuario. El ejemplo escribe solo si la fila no ha cambiado desde que la leyó.

Los valores contienen tokens y el SDK los pasa al almacén sin cifrar, por eso el ejemplo los cifra. Crea la clave de cifrado una sola vez con `Fernet.generate_key()` y dale la misma a cada proceso. Cifrar dos veces el mismo valor da resultados distintos, así que compara `expected` con el valor descifrado.

Elimina las filas expiradas de vez en cuando.

## Servidores en los que no confías {#servers-you-dont-trust}

Si los usuarios pueden agregar sus propios servidores MCP, esos servidores deciden qué URL solicita tu aplicación. Envía esas solicitudes a través de un **proxy de salida** que bloquee las direcciones privadas:

```python title="app.py" hl_lines="16 22"
--8<-- "docs_src/oauth_many_users/tutorial004.py"
```

Configura el proxy en ambos clientes HTTP: `OAuthApp` usa uno para las solicitudes OAuth y el transporte usa el otro para las solicitudes MCP.

Un proxy no limita qué tokens puede pedir un servidor. Para eso, consulta [Qué elige el servidor MCP](oauth.md#what-the-mcp-server-chooses).

## Resumen {#recap}

* Crea una sola instancia de `OAuthApp` y llama a `oauth.auth(url, user_id=...)` para cada usuario y servidor MCP.
* Captura `AuthorizationRequiredError` y muéstrale al usuario un enlace a la URL de `start_authorization()`.
* Llama a `finish_authorization()` en tu URI de redirección, con el usuario y la sesión de tu propio sistema de inicio de sesión.
* `status()` te dice si un usuario está conectado, y `delete_tokens()` lo desconecta.
* Un almacén necesita dos métodos: `get` y un `compare_and_set` atómico.
* Si los usuarios agregan sus propios servidores, usa un proxy de salida.

Para la configuración que varía según el servidor o el cliente de tu servicio, consulta **[Personalizar OAuth](oauth-customising.md)**.
