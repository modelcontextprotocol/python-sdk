---
translation:
  sections: [250244bd99956dd0, 17baf110c2a74b9f, f32a14a47df5f5d1, 69317aad2e630b7d, 418dff7bf30b8c2a, 181a6bc60dfc8144, 13bd03950c0a212b, 4805db0d6c48fb0b]
  tool: 1
---
# OAuth {#oauth}

Un servidor MCP protegido responde `401 Unauthorized` hasta que le envías un **token de acceso**.

Pasa `auth=` a `Client` y el SDK se encarga del token por ti. Lo que pases depende de lo que estés creando:

| Si tienes | Usa |
| --- | --- |
| Un script, una CLI o una aplicación de escritorio, con una persona que inicie sesión | [`BrowserAuth`](#signing-in-with-a-browser) |
| Un servicio con sus propias credenciales | [`ClientCredentialsAuth`](#machine-to-machine) |
| Un token obtenido en otro lugar | [`BearerAuth`](#a-token-you-already-have) |
| Una aplicación web con muchos usuarios | [`OAuthApp`](oauth-many-users.md) |

Esta página trata del lado del cliente. Para proteger tu propio servidor, consulta **[Autorización](../run/authorization.md)**.

## Iniciar sesión con un navegador {#signing-in-with-a-browser}

```python title="client.py" hl_lines="8-9"
--8<-- "docs_src/oauth/tutorial001.py"
```

`"Bookshop Agent"` es el nombre de tu aplicación, y es posible que el usuario lo vea al aprobarla.

Cuando el servidor MCP responde `401`, `BrowserAuth`:

1. Descubre el **servidor de autorización**, que emite los tokens para ese servidor MCP.
2. Registra tu aplicación en él.
3. Abre el navegador del usuario y espera su aprobación en un puerto local.
4. Obtiene los tokens y vuelve a enviar la solicitud.

A partir de ahí, actualiza el token de acceso cuando hace falta. El navegador se abre de nuevo si los tokens ya no se pueden actualizar o si una solicitud necesita más **scopes** (permisos, como `books:read`). Si el usuario ya ha iniciado sesión en ese servidor MCP cinco veces en los últimos cinco minutos, la solicitud lanza `OAuthError` en su lugar.

!!! tip
    `Client` solo acepta `auth=` con una URL. Si
    [usas tu propio cliente HTTP](transports.md#bring-your-own-httpx2asyncclient), pasa el mismo
    objeto a ese cliente en su lugar: `httpx2.AsyncClient(auth=auth)`. Las solicitudes de OAuth usan un cliente HTTP
    aparte, así que, si necesitas un proxy o una CA privada, pasa también
    `http_client_factory=lambda: httpx2.AsyncClient(...)` a `BrowserAuth`.

### Mantener la sesión iniciada {#staying-signed-in}

Por defecto, los tokens se guardan en memoria, así que el usuario inicia sesión en cada ejecución. Para conservarlos entre ejecuciones, pasa un **almacén**:

```python title="client.py" hl_lines="8-9 19"
--8<-- "docs_src/oauth/tutorial002.py"
```

* `FileOAuthStore` cifra los tokens y los guarda en un archivo dentro de ese directorio. Varios procesos pueden compartirlo.
* Cada URL de servidor MCP tiene sus propios tokens, así que basta un solo `BrowserAuth` para todos tus servidores.
* `for_server()` devuelve un objeto que gestiona los tokens de un servidor. Su método `authorize()` inicia la sesión del usuario en ese momento. Su método `delete_tokens()` elimina los tokens y pide al servidor de autorización que los revoque.

Para guardar los tokens en otro lugar, [escribe tu propio almacén](oauth-many-users.md#writing-a-store).

### La clave de cifrado {#the-encryption-key}

Genera la clave una sola vez con `secrets.token_hex(32)` y mantenla fuera del código y del directorio del almacén. En un servidor o en un contenedor, léela con `os.environ[...]`. No uses `os.environ.get()`, porque `None` desactiva el cifrado.

En una CLI o una aplicación de escritorio, genera la clave en la primera ejecución y guárdala en el llavero del sistema operativo. Este ejemplo usa el paquete [`keyring`](https://pypi.org/project/keyring/), que se instala por separado:

```python title="store.py"
import secrets

import keyring

from mcp.client.oauth import FileOAuthStore

key = keyring.get_password("bookshop", "store-key")
if key is None:
    key = secrets.token_hex(32)
    keyring.set_password("bookshop", "store-key", key)

store = FileOAuthStore("~/.bookshop", encryption_key=key)
```

`keyring` lanza un error en una máquina sin llavero, así que en ese caso usa una variable de entorno.

Si añades, cambias o pierdes la clave, los usuarios vuelven a iniciar sesión. Elimina el archivo anterior, porque el almacén no puede leer ni revocar los tokens que contiene.

Para guardar los tokens sin cifrar, pasa `encryption_key=None`. En ese caso, cualquiera que tenga una copia del archivo puede usarlos.

## Obtener un ID de cliente {#getting-a-client-id}

Un servidor de autorización reconoce tu aplicación por su **ID de cliente**. Por defecto, el SDK pide uno la primera vez que el usuario inicia sesión, mediante el registro dinámico de clientes (Dynamic Client Registration). Eso no requiere configuración, pero no todos los servidores de autorización lo permiten, así que hay otras dos formas: publicar un [Client ID Metadata Document](#a-client-id-metadata-document) o [hacer el registro a mano](#a-pre-registered-client). Para ambas necesitas conocer tu URI de redirección.

### URI de redirección {#redirect-uris}

Cuando el usuario da su aprobación, el servidor de autorización envía el navegador a tu **URI de redirección** con un código, que el SDK canjea por tokens. El SDK tiene que saber qué servidor de autorización emitió el código, para enviarlo solo a ese servidor ([RFC 9700](https://datatracker.ietf.org/doc/html/rfc9700#section-4.4.2)).

Por eso una `redirect_uri` necesita el marcador de posición **`{issuer_hash}`** en su ruta. El SDK lo sustituye por un hash del **emisor**, que es la URL que identifica al servidor de autorización. Por defecto, `BrowserAuth` usa `http://127.0.0.1/{issuer_hash}/callback` en un puerto libre.

### Un Client ID Metadata Document {#a-client-id-metadata-document}

La especificación de MCP recomienda esta forma y declara obsoleto el registro dinámico de clientes. Publicas un documento JSON sobre tu aplicación en una URL HTTPS, y esa URL es tu ID de cliente:

```json title="https://app.example.com/client.json"
{
  "client_id": "https://app.example.com/client.json",
  "client_name": "Bookshop Agent",
  "application_type": "native",
  "redirect_uris": ["http://127.0.0.1/cimd/callback"],
  "grant_types": ["authorization_code", "refresh_token"],
  "token_endpoint_auth_method": "none"
}
```

En `redirect_uris`, escribe `cimd` en lugar de `{issuer_hash}`. Todos los servidores de autorización redirigen a esa misma URI, así que cada uno tiene que identificarse añadiendo un parámetro `iss` ([RFC 9207](https://datatracker.ietf.org/doc/html/rfc9207)).

Pasa la URL del documento como `client_metadata_url`:

```python title="client.py" hl_lines="8"
--8<-- "docs_src/oauth/tutorial003.py"
```

El SDK la usa con los servidores de autorización que admiten los Client ID Metadata Documents y el parámetro `iss`, y recurre al registro dinámico con los demás.

### Un cliente registrado previamente {#a-pre-registered-client}

Algunos servidores de autorización te piden que registres tu aplicación a mano. Dales tu URI de redirección con el hash ya incluido. **`issuer_hash()`** devuelve el hash:

```python
from mcp.client.oauth import issuer_hash

value = issuer_hash("https://auth.example.com")
print(f"http://127.0.0.1:3030/{value}/callback")
```

Luego pon el ID de cliente que te dieron en un **`ServerSettings`**, que contiene tus opciones para un servidor MCP:

```python title="client.py" hl_lines="9-13"
--8<-- "docs_src/oauth/tutorial004.py"
```

* `issuer` es el servidor de autorización en el que hiciste el registro. Si el servidor MCP usa otro, obtienes un `OAuthError`.
* `redirect_uri` es la que registraste, con el hash escrito como `{issuer_hash}`. `BrowserAuth` escucha ahí en lugar de elegir un puerto libre.
* Si te dieron un secreto, añade `client_secret=` al `RegisteredClient`, y también `token_endpoint_auth_method=` si lo conoces.

### Una URI de redirección fija {#a-fixed-redirect-uri}

Si no puedes cambiar una URI que ya registraste, o si el servidor de autorización solo permite ciertas rutas, configura `redirect_uri` y **`allow_fixed_redirect_uri=True`** en el `ServerSettings` de ese servidor MCP. Esa opción también permite que el SDK use tu Client ID Metadata Document con un servidor de autorización que no admite `iss`. Actívala solo para un servidor MCP en el que confíes, porque puede que el SDK no logre distinguir qué servidor de autorización emitió un código.

## De máquina a máquina {#machine-to-machine}

En una tarea nocturna no hay nadie que inicie sesión. La tarea usa la concesión de **credenciales de cliente**, con un ID de cliente y un secreto propios:

```python title="client.py" hl_lines="10-16"
--8<-- "docs_src/oauth/tutorial005.py"
```

`issuer` es el servidor de autorización que te dio esas credenciales. El SDK obtiene de él un token de acceso, aunque el servidor MCP indique otro servidor de autorización, y reemplaza el token cuando caduca.

Si el cliente tiene una clave privada en lugar de un secreto, [pasa `assertion_provider`](oauth-migration.md#with-a-private-key).

Crea un `ClientCredentialsAuth` para cada servidor MCP e indica solo los `scopes` que necesite. El SDK no añade los scopes que pida el servidor MCP, porque no hay ningún usuario que los apruebe.

El **recurso** de un token es la URL donde es válido. El SDK solicita un token solo para la URL del servidor MCP. Si los metadatos del servidor tienen otro recurso, como su origen (`https://mcp.example.com`), obtienes un `OAuthError`. Si nadie más ejecuta un servidor en ese origen, puedes pasar el origen como `resource=`.

## Un token que ya tienes {#a-token-you-already-have}

Para una clave de API o un token de acceso personal, usa `BearerAuth`:

```python title="client.py" hl_lines="8"
--8<-- "docs_src/oauth/tutorial006.py"
```

Esta clase envía `Authorization: Bearer <token>` con cada solicitud y lanza `AuthorizationRequiredError` si el servidor lo rechaza. La URL debe usar HTTPS o una dirección de loopback, a menos que pases `allow_insecure_http=True`.

Si el token cambia con el tiempo, pasa una función asíncrona que lo devuelva. El SDK llama a la función antes de cada solicitud.

## Manejo de errores {#handling-errors}

Cuando la autorización falla, obtienes un **`OAuthError`**. Un simple `except` lo captura, dentro o fuera de `async with Client(...)`:

```python title="client.py" hl_lines="10-11"
--8<-- "docs_src/oauth/tutorial007.py"
```

`error.reason` es un nombre corto de la causa. Si el usuario rechaza la autorización, esto imprime `Could not sign in: access_denied`. La [referencia de `OAuthError`](../api/mcp/client/oauth/index.md#mcp.client.oauth.OAuthError) enumera los valores con los que puede contar tu código.

Un `OAuthError` solo hace fallar la solicitud en curso, así que un `Client` conectado sigue abierto. Cuatro subclases te indican qué hacer a continuación:

| Excepción | Qué pasó | Qué hacer |
| --- | --- | --- |
| `AuthorizationRequiredError` | No hay un token utilizable, o el token necesita más scopes. | Pide al usuario su autorización. `BrowserAuth` lo hace por ti. |
| `AuthorizationFailedError` | El usuario rechazó la autorización o el inicio de sesión no se completó. | Ofrece empezar de nuevo. |
| `OAuthUnavailableError` | Un servidor o tu almacén no está disponible temporalmente. | Vuelve a intentarlo más tarde. Los tokens guardados se conservan. |
| `PreRegistrationRequiredError` | El SDK no pudo obtener un ID de cliente. | [Registra previamente un cliente](#a-pre-registered-client) en `error.issuer`. |

Si la autorización falla después de que el servidor MCP haya aceptado la solicitud, lo que obtienes es un `ConnectionClosedError` o un `RuntimeError`. Puede que la herramienta ya se haya ejecutado, así que, si vuelves a intentarlo, podría ejecutarse dos veces. Una [llamada de varias idas y vueltas (multi-round-trip)](../handlers/multi-round-trip.md) aún puede lanzar `OAuthError` después de la primera ronda, porque cada ronda es una solicitud nueva.

Con el registro dinámico de clientes, el SDK suele reutilizar el ID de cliente cuando un usuario vuelve a iniciar sesión. Puede que registre un cliente nuevo si, por ejemplo, el servidor MCP exige un scope con el que no se registró el cliente anterior, o si el último inicio de sesión no se completó. Un servidor MCP con una versión del protocolo de 2025 puede haber vinculado tu sesión al ID de cliente anterior. En ese caso, la solicitud lanza [`SessionNotFoundError`](../troubleshooting.md#sessionnotfounderror-session-not-found) y tienes que volver a conectarte.

## Lo que elige el servidor MCP {#what-the-mcp-server-chooses}

Cuando un usuario inicia sesión, el servidor MCP elige el servidor de autorización, el recurso y los scopes del token que recibe. Puedes restringir cada uno de ellos:

* **El servidor de autorización.** Si sabes cuál debería usar el servidor MCP, configura `issuer` en su [`ServerSettings`](oauth-customising.md#settings-for-one-server).
* **El recurso**, es decir, el lugar donde el token es válido. El servidor MCP puede elegir su origen, como `https://mcp.example.com`. Si alguien más ejecuta un servidor en ese origen, configura `resource` con la URL del servidor MCP.
* **Los scopes.** El servidor MCP puede pedir otros además de los `scopes` de su `ServerSettings`. Para poner un límite, [sobrescribe `select_scopes`](oauth-customising.md#changing-a-step).

!!! warning
    El SDK depende de que el servidor de autorización restrinja cada token a su `resource`, compare las URI de redirección
    de forma exacta y envíe `iss`. De lo contrario, un servidor MCP podría recibir un token válido para otras API.

## Resumen {#recap}

* `Client(url, auth=...)` se conecta a un servidor protegido.
* `BrowserAuth` inicia la sesión de una persona. Añade un `FileOAuthStore` para mantenerla iniciada entre ejecuciones.
* Para el ID de cliente, el SDK prueba primero tu `ServerSettings`, luego tu Client ID Metadata Document y, por último, el registro dinámico de clientes.
* `ClientCredentialsAuth` es para servicios, y `BearerAuth`, para un token que gestionas tú.
* Captura `OAuthError` o una de sus subclases.

Para elegir los scopes o cambiar un paso, consulta **[Personalizar OAuth](oauth-customising.md)**. Si tu código importa desde `mcp.client.auth`, consulta **[Migrar desde OAuthClientProvider](oauth-migration.md)**.
