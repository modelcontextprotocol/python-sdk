---
translation:
  sections: [5594ce924bb2abd5, 3dbd3d5cbc2b9182, c22912d66c8373fc, a626adceabbeccf1, f50fa93a7896c526, b367f901200b7ce0, fc67a09466450745, ca2b3293fcca6284, 920e6f429a645f41]
  tool: 1
---
# Migrar desde OAuthClientProvider {#migrating-from-oauthclientprovider}

`OAuthClientProvider` y los demás proveedores de `mcp.client.auth` están obsoletos, y **[`mcp.client.oauth`](oauth.md)** los reemplaza. Siguen funcionando, así que puedes migrar tu aplicación por partes.

| Si usas | Reemplázalo por |
| --- | --- |
| `OAuthClientProvider` en un script, una CLI o una aplicación de escritorio | [`BrowserAuth`](#a-cli) |
| `OAuthClientProvider` en una aplicación web | [`OAuthApp`](#a-web-application) |
| `ClientCredentialsOAuthProvider` | [`ClientCredentialsAuth`](#a-background-job) |
| `PrivateKeyJWTOAuthProvider` | [`ClientCredentialsAuth` con `assertion_provider`](#with-a-private-key) |
| `IdentityAssertionOAuthProvider` | [`OAuthApp` con `jwt_bearer`](#identity-assertion) |

Una vez que reemplazas `OAuthClientProvider`, cada usuario inicia sesión una vez más, a menos que [copies sus tokens](#keeping-users-signed-in). En ambos casos, elimina al final los tokens que guardó tu `TokenStorage`.

## Una CLI {#a-cli}

Esta CLI hace búsquedas en una librería y guarda los tokens del usuario entre ejecuciones:

```python title="cli.py (before)"
--8<-- "docs_src/oauth_migration/tutorial001.py"
```

Reemplaza el proveedor y sus dos handlers por **`BrowserAuth`**, y tu clase de almacenamiento por **`FileOAuthStore`**:

```python title="cli.py (after)" hl_lines="10-12"
--8<-- "docs_src/oauth_migration/tutorial002.py"
```

* `BrowserAuth` abre el navegador y queda a la escucha de la redirección. Si escribiste un servidor local para el callback, elimínalo.
* `FileOAuthStore` cifra los tokens. [La clave de cifrado](oauth.md#the-encryption-key) muestra cómo crear la clave y guardarla en el llavero del usuario.
* Si la CLI se ejecuta por SSH, puedes [seguir pidiéndole al usuario que pegue la URL](oauth-customising.md#your-own-sign-in-interface).

## Una aplicación web {#a-web-application}

Este asistente de chat hace búsquedas en la librería para muchos usuarios. Reemplaza `Chat` por la clase de sesión propia de tu aplicación.

Con `OAuthClientProvider`, la búsqueda espera mientras el usuario inicia sesión, así que el callback tiene que llegar al mismo proceso:

```python title="assistant.py (before)"
--8<-- "docs_src/oauth_migration/tutorial003.py"
```

Con **`OAuthApp`**, la búsqueda lanza `AuthorizationRequiredError` en lugar de esperar. Envías el enlace y vuelves a ejecutar la búsqueda después del callback:

```python title="assistant.py (after)" hl_lines="9-13 24 28-33 41-45 49-50"
--8<-- "docs_src/oauth_migration/tutorial004.py"
```

* Una sola `OAuthApp` y un solo almacén reemplazan el proveedor y el `TokenStorage` que tenías para cada usuario. Para guardar los tokens en tu base de datos, [escribe un `OAuthStore`](oauth-many-users.md#writing-a-store).
* Cualquier proceso que comparta el almacén puede atender el callback. El valor de `data` que pasas a `start_authorization()` vuelve como `result.data`.
* `result.repeated` es verdadero si el usuario recarga la página del callback. Compruébalo para que la herramienta no se ejecute dos veces.
* La URI de redirección ahora debe llevar [`{issuer_hash}`](oauth.md#redirect-uris) en su ruta. El SDK lo completa con un valor distinto para cada servidor de autorización, así que decláralo como parámetro en la ruta del callback.
* Muestra la URL de autorización como un enlace en lugar de redirigir a ella, porque esa URL la elige el servidor MCP.

**[OAuth para muchos usuarios](oauth-many-users.md)** tiene una aplicación completa, con las rutas incluidas.

## Una tarea en segundo plano {#a-background-job}

Esta tarea nocturna indica qué libros están agotados. Tiene su propio ID de cliente y su propio secreto:

```python title="job.py (before)"
--8<-- "docs_src/oauth_migration/tutorial005.py"
```

Reemplaza el proveedor por **`ClientCredentialsAuth`**, que guarda su token en memoria:

```python title="job.py (after)" hl_lines="10-17"
--8<-- "docs_src/oauth_migration/tutorial006.py"
```

* `issuer` es la URL del servidor de autorización que te dio el ID de cliente. `scopes` enumera los permisos que necesita la tarea y que el proveedor anterior tomaba del servidor MCP.
* Si pasabas `token_endpoint_auth_method`, quítalo. El SDK elige el método.
* El SDK solicita un token para `SERVER_URL`. Si el servidor MCP espera un token para otra URL, recibes un `OAuthError`. Consulta [cuándo pasar `resource`](oauth.md#machine-to-machine).

### Con una clave privada {#with-a-private-key}

`ClientCredentialsAuth` también reemplaza a `PrivateKeyJWTOAuthProvider`. Pasa el `assertion_provider` que ya tienes en lugar de un secreto:

```python title="auth.py" hl_lines="11"
--8<-- "docs_src/oauth_migration/tutorial007.py"
```

`SignedJWTParameters` y `static_assertion_provider` no están obsoletos.

## Aserción de identidad {#identity-assertion}

Para la **[Aserción de identidad](identity-assertion.md)**, reemplaza `IdentityAssertionOAuthProvider` por una `OAuthApp` que use la concesión **`jwt_bearer`**:

```python title="auth.py" hl_lines="13-14 25-27"
--8<-- "docs_src/oauth_migration/tutorial008.py"
```

* `get_assertion` reemplaza a tu `assertion_provider`. Lee la audiencia de `context.issuer` y el recurso de `context.resource`.
* Crea la `OAuthApp` una sola vez. Para cada usuario, pasa `oauth.auth(SERVER_URL, user_id=...)` a `Client` como `auth`.
* Enumera todos los scopes que necesites, porque el SDK no añade los que pide el servidor MCP.

## Otras opciones {#other-options}

Algunas opciones ahora están en [`ServerSettings`](oauth-customising.md#settings-for-one-server). Pásalas a `BrowserAuth` u `OAuthApp` como `server_settings={SERVER_URL: ServerSettings(...)}`.

| Si usas | Reemplázalo por |
| --- | --- |
| Un ID de cliente que registraste a mano y que devuelves desde `get_client_info()` | [`ServerSettings(client=...)`](oauth.md#a-pre-registered-client) |
| `client_metadata_url` | [El mismo argumento](oauth.md#a-client-id-metadata-document), que solo se usa si el servidor de autorización admite `iss` |
| `redirect_uris` | `redirect_uri`, con [`{issuer_hash}`](oauth.md#redirect-uris) en su ruta |
| `scope="read write"` | `ServerSettings(scopes=["read", "write"])` |
| Otros campos de `OAuthClientMetadata`, como `logo_uri` | `registration_params={"logo_uri": ...}` |
| `select_scopes` | [`OAuthSteps.select_scopes`](oauth-customising.md#changing-a-step) |
| `generate_state` | `start_authorization(data=...)` |
| `validate_resource_url` | `ServerSettings(resource=...)` |
| Una subclase de `OAuthClientProvider` | [Una subclase de `OAuthSteps`](oauth-customising.md#changing-a-step) |

## Antes de desplegar {#before-you-deploy}

* **Registra la nueva URI de redirección.** Si [registraste el cliente a mano](oauth.md#a-pre-registered-client) o publicas un [documento de metadatos de ID de cliente](oauth.md#a-client-id-metadata-document), añade ahí la nueva URI. Si no puedes cambiar la URI, consulta [Una URI de redirección fija](oauth.md#a-fixed-redirect-uri).
* **Pasa tu configuración de proxy y TLS.** Las solicitudes OAuth ahora usan un cliente HTTP aparte. Configúralo con `http_client_factory=lambda: httpx2.AsyncClient(...)`.
* **Captura [`OAuthError`](oauth.md#handling-errors).** Reemplaza a `OAuthFlowError` y a las excepciones de `httpx2` que lanzaban las solicitudes OAuth.
* **Vuelve a conectarte tras un [`SessionNotFoundError`](oauth.md#handling-errors).** Con el registro dinámico de clientes, ahora el ID de cliente puede cambiar al volver a iniciar sesión, por ejemplo, para añadir un scope. Eso puede poner fin a una sesión abierta de la generación 2025.
* **Comprueba si hay URL con `http://`.** Salvo en una dirección de loopback como `localhost`, necesitan `allow_insecure_http=True` en `ServerSettings` o `ClientCredentialsAuth`. Para un servidor de autorización con `http://`, define también `issuer`.
* **Prueba el inicio de sesión en cada servidor MCP.** El SDK rechaza un servidor de autorización que [no anuncie PKCE](oauth-customising.md#servers-that-dont-advertise-pkce).

## Mantener iniciada la sesión de los usuarios {#keeping-users-signed-in}

Si confías en el servidor MCP y sabes qué servidor de autorización emitió los tokens que tienes guardados, puedes copiarlos al nuevo almacén con **`set_tokens`**. De lo contrario (por ejemplo, si los usuarios añaden sus propios servidores MCP), deja que vuelvan a iniciar sesión.

```python title="migrate.py" hl_lines="4 29"
--8<-- "docs_src/oauth_migration/tutorial009.py"
```

* Llama a `copy_tokens` una vez por cada usuario y servidor MCP. Para obtener `auth`, llama a `.for_server(url)` en tu `BrowserAuth` o a `.auth(url, user_id=...)` en tu `OAuthApp`.
* `ISSUER` es el servidor de autorización que emitió los tokens. Defínelo tú en lugar de leerlo de `discovery`, para que `set_tokens` lance `OAuthError` si el servidor MCP ahora usa uno distinto. El ejemplo omite los tokens y los clientes que se guardaron con otro emisor.
* El ejemplo es para un cliente registrado dinámicamente. Si tu cliente está en `ServerSettings`, omite `client`.
* `overwrite=False` conserva los tokens que ya estén en el nuevo almacén.

Es posible que un token de actualización funcione una sola vez, así que deja de usar el proveedor anterior antes de copiar sus tokens y, después, elimina la copia antigua.

## Resumen {#recap}

* Usa `BrowserAuth` para un solo usuario, `OAuthApp` para muchos usuarios y `ClientCredentialsAuth` para una tarea o un servicio.
* Una aplicación web captura `AuthorizationRequiredError` en lugar de esperar el callback.
* La URI de redirección cambia, así que actualízala en todos los lugares donde la hayas registrado.
* Los usuarios inician sesión una vez más, a menos que copies sus tokens con `set_tokens`.
