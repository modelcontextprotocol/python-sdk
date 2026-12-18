---
translation:
  sections: [9cac816674181eb0, eb2a7808a8afd6c5, 6993a30c9078a642, 10d151f2cc75317f, 5d4728457f10bbe0, 92742ba36533633d, 2d24a863ee28313e]
  tool: 1
---
# Transportes del cliente {#client-transports}

Cada `Client` habla con su servidor a través de un **transporte**: lo que realmente lleva los mensajes.

Nunca configuras uno por separado. `Client` recibe un único argumento posicional y deduce el transporte a partir de su tipo.

El lado del *servidor* de cada uno (lo que hace `mcp.run()` y lo que despliegas) está en **[Ejecutar el servidor](../run/index.md)**.

## Streamable HTTP {#streamable-http}

Pasa una cadena con una URL y obtienes **Streamable HTTP**, el transporte detrás del que despliegas y el primero al que deberías recurrir:

```python title="client.py" hl_lines="5"
--8<-- "docs_src/client_transports/tutorial002.py"
```

Ese es todo el cliente de producción. `Client` envuelve la URL en `streamable_http_client(...)` por ti, encima de un `httpx2.AsyncClient` configurado como MCP necesita: un timeout de 30 segundos para connect/write/pool y un timeout de lectura de 300 segundos, porque el servidor puede mantener abierto un flujo de respuesta.

!!! check
    Un `Client` que has construido **no** está conectado. La construcción solo elige el transporte;
    `async with` es lo que lo abre. Intenta usar la conexión antes de entrar y el SDK te lo dice:

    ```text
    RuntimeError: Client must be used within an async context manager
    ```

    No se resolvió, se obtuvo ni se lanzó nada cuando escribiste `Client("http://...")`. Esa línea es gratis.

### Trae tu propio `httpx2.AsyncClient` {#bring-your-own-httpx2asyncclient}

Para un token u OAuth, basta con `Client(url, auth=...)`: consulta **[OAuth](oauth.md)**.

En cuanto necesites tus propios encabezados, una cookie, un proxy, mTLS o un timeout distinto, construye tú mismo el `httpx2.AsyncClient` y entrégaselo a `streamable_http_client`:

```python title="client.py" hl_lines="8-13"
--8<-- "docs_src/client_transports/tutorial003.py"
```

Dos cosas que notar:

* El `httpx2.AsyncClient` es tuyo, así que **tú** entras y sales de él. El SDK nunca cierra un cliente que no creó.
* `streamable_http_client(url, http_client=...)` devuelve un transporte, y `Client(transport)` lo acepta como cualquier otra cosa.

Conserva el `timeout=`. Es el que usa el propio cliente del SDK (30 segundos, 300 para las lecturas); un `httpx2.AsyncClient` construido sin uno recibe el valor por defecto de `httpx2`, de 5 segundos, y una llamada a una herramienta que dure más que eso falla con un timeout de lectura.

Una nota sobre TLS: `httpx2` verifica los certificados contra el almacén de confianza del sistema operativo (mediante
[`truststore`](https://pypi.org/project/truststore/)), no contra una lista de CA incluida. En un entorno sin
un almacén de CA del sistema utilizable (algunos contenedores mínimos), configura las variables de entorno
estándar `SSL_CERT_FILE`/`SSL_CERT_DIR` o pasa un `verify=ssl_context` explícito a tu `httpx2.AsyncClient`
(el contexto está en
[`httpx` y `httpx-sse` sustituidos por `httpx2`](../migration.md#httpx-and-httpx-sse-replaced-by-httpx2)).

### Eventos SSE más grandes {#larger-sse-events}

Pasa `max_sse_event_size` cuando un servidor envíe un resultado de herramienta o una notificación grande en un solo evento SSE:

```python title="client.py" hl_lines="6-9"
--8<-- "docs_src/client_transports/tutorial005.py"
```

El valor por defecto es 1 MiB por evento, medido en bytes antes de analizar el evento. El límite se aplica a
las respuestas POST, al flujo GET y a los flujos reanudados. Un evento demasiado grande en una respuesta POST o
en un flujo reanudado hace fallar esa solicitud con un error de SSE. En el flujo GET en segundo plano, el cliente
registra el error y reintenta el flujo. Configura `max_sse_event_size=None` para desactivar el límite cuando confíes
en el servidor y necesites eventos más grandes. Las respuestas JSON no se ven afectadas. Si usas `ClientSessionGroup`,
configura la misma opción en `StreamableHttpParameters`.

!!! warning
    `streamable_http_client` antes aceptaba `headers=` y `timeout=` directamente. Ya no:
    sus parámetros son `url`, `http_client`, `terminate_on_close`, `max_sse_event_size` y
    [`keep_open_on_network_error`](index.md#network-errors). Usa `headers=` por costumbre y obtienes:

    ```text
    TypeError: streamable_http_client() got an unexpected keyword argument 'headers'
    ```

    Los encabezados, la autenticación, los proxies y los timeouts viven en el único `httpx2.AsyncClient` que pasas.
    `max_sse_event_size`, en cambio, se aplica a los lectores SSE del transporte MCP.

!!! info
    `httpx2` conserva la API conocida de `httpx`, así que si conoces `httpx` ya sabes cómo hacer la autenticación,
    los proxies, los event hooks, los reintentos y los límites de conexión aquí. El SDK no añade nada encima ni quita
    nada, salvo el [manejo de redirecciones](#redirects). También es donde se conecta OAuth:
    `httpx2.AsyncClient(auth=BrowserAuth(...))`. Todo ese flujo está en **[OAuth](oauth.md)**.

### Un token distinto para cada usuario {#a-different-token-for-each-user}

Cuando tu aplicación llame a un servidor en nombre de muchos usuarios, dale a cada uno su propio `Client`. Aun así, pueden compartir un mismo **pool de conexiones**, un `httpx2.AsyncHTTPTransport`:

```python title="client.py" hl_lines="9-10 17"
--8<-- "docs_src/client_transports/tutorial006.py"
```

Las solicitudes de Alice llevan su token y las de Bob, el suyo. Cada `Client` nuevo cuesta unas cuantas solicitudes adicionales, así que mantenlo abierto mientras ese usuario tenga llamadas por hacer. Para obtener y renovar esos tokens, consulta **[OAuth para muchos usuarios](oauth-many-users.md)**.

* Aquí `async with` va en el **pool**, no en cada `httpx2.AsyncClient`. Al cerrar cualquier `httpx2.AsyncClient` se cierra el pool compartido, lo que interrumpe las llamadas de todos los usuarios.
* `verify=`, `proxy=` y `limits=` van en el pool. Con `transport=`, `httpx2` ignora `HTTP_PROXY` y `HTTPS_PROXY`, así que pasa `proxy=` explícitamente si necesitas uno.
* Un servidor anterior a 2026 puede mantener abierta una conexión por cada `Client` conectado, así que el ejemplo quita el límite de 100 conexiones que el pool tiene por defecto.

!!! warning
    No cambies de token en un mismo `Client` compartido. Tiene una sola **[caché](caching.md)**, y la caché
    no tiene en cuenta los encabezados: un recurso leído para Alice se le puede entregar a Bob.

### Encabezados por solicitud {#per-request-headers}

Para un encabezado cuyo valor cambia de una llamada a otra, como un ID de correlación, guarda el valor en una `ContextVar` y añádelo desde un **hook de solicitud**:

```python title="client.py" hl_lines="9 12-14 18 24"
--8<-- "docs_src/client_transports/tutorial007.py"
```

El hook ve las variables de contexto de **la tarea que hizo la llamada**. Ambos pedidos comparten un mismo `Client`, y cada uno envía su propio `X-Correlation-ID`. Si tu framework web ya guarda un ID de solicitud en una `ContextVar`, lee esa.

!!! tip
    Si solo el servidor MCP necesita el valor, no te hace falta un encabezado. Pasa
    `meta={"com.example/order": "order-1"}` a la llamada y el handler lo encuentra en
    `ctx.request_context.meta`. Eso funciona en todos los transportes.

### Redirecciones {#redirects}

El transporte se conecta a la URL que le diste, y solo a ese origen.

* Una redirección `307`/`308` que se queda en el mismo esquema, host y puerto se sigue, y también `http://` → `https://` en el mismo host. Eso cubre la redirección habitual de barra final `/mcp` → `/mcp/`.
* Una redirección a cualquier otro sitio **no** se sigue. La llamada falla con:

    ```text
    MCPError: Redirect to https://other.example.com/mcp not followed; use that URL as the endpoint if it is the intended server
    ```

    Si esa URL es el servidor que querías, ponla en tu configuración. Si no, el servidor o un proxy delante de él está mal configurado.

Esto vale para cualquier `httpx2.AsyncClient` que pases: su ajuste `follow_redirects` no se consulta para las solicitudes MCP, en ningún sentido. Los proveedores OAuth del SDK aplican la misma regla a sus propias solicitudes.

!!! tip
    `Redirect to http://… not followed: it would downgrade this HTTPS endpoint to plain HTTP` significa que el
    servidor está detrás de un proxy que termina TLS del que no sabe nada y está emitiendo redirecciones `http://`.
    Eso se arregla en el servidor (**[Desplegar y escalar](../run/deploy.md#behind-a-tls-terminating-proxy)**),
    o usando la URL `https://…/` exacta que sugiere el mensaje.

### Finalizar la sesión {#ending-the-session}

En las versiones del protocolo anteriores a `2026-07-28`, un servidor puede mantener una sesión para tu cliente. Al salir del bloque `async with`, la sesión finaliza con una solicitud `DELETE`.

Eso ocurre incluso cuando un ámbito de cancelación como `anyio.fail_after()` interrumpe el bloque. En ese caso, el cliente espera como máximo 5 segundos a que el servidor responda.

Para omitir la solicitud y dejar la sesión abierta, pasa `terminate_on_close=False` a `streamable_http_client`.

## stdio {#stdio}

Un servidor **stdio** es un subproceso. El cliente lo lanza, escribe JSON-RPC en su stdin y lee JSON-RPC de su stdout. Así es como un host de escritorio ejecuta un servidor en tu máquina: un host *es* este código más una interfaz de usuario, y **[Conectar a un host real](../get-started/real-host.md)** es la misma relación vista desde el lado del host, como archivo de configuración.

Describe el proceso con `StdioServerParameters` y entrégaselo a `Client`:

```python title="client.py" hl_lines="3-7 11"
--8<-- "docs_src/client_transports/tutorial004.py"
```

Entrar en el bloque lanza el proceso. Salir de él cierra el subproceso: cierra stdin, espera y lo mata si se queda. Nunca lo limpias tú.

El stderr del proceso hijo va al tuyo. Para enviarlo a otro sitio, construye tú mismo el transporte con `stdio_client` (de `mcp`) y pasa eso en su lugar: `Client(stdio_client(server, errlog=log_file))`.

Si un resultado contiene bytes que no son UTF-8 válido, obtienes el carácter de reemplazo (`U+FFFD`) en su lugar. Si prefieres que esa llamada lance un `MCPError`, configura `encoding_error_handler="strict"` en `StdioServerParameters`. Si el servidor usa otra codificación, configura `encoding` para que coincida.

!!! warning
    El proceso hijo **no** hereda tu entorno. Recibe una lista de permitidos mínima (`HOME`, `LOGNAME`,
    `PATH`, `SHELL`, `TERM` y `USER` en POSIX) para que nada sensible se filtre a un proceso que quizá
    no hayas escrito tú.

    Un servidor que necesita una clave de API no la encontrará ahí. Pásala explícitamente con `env=`; esas
    variables se fusionan encima de la lista de permitidos. Eso es lo que hace `BOOKSHOP_API_KEY` arriba.

En Windows, la lista de permitidos contiene variables del sistema como `PATH`, `SYSTEMROOT` y `PROGRAMDATA`. Los nombres de las variables de Windows no distinguen mayúsculas de minúsculas, así que un `Path` en `env=` reemplaza todo el `PATH` heredado.

## En memoria {#in-memory}

En una prueba no hay nada que desplegar ni nada que lanzar. Pasa el propio objeto del servidor:

```python hl_lines="14"
--8<-- "docs_src/client_transports/tutorial001.py"
```

Sin subproceso, sin puerto, sin bytes por ningún canal. El cliente y el servidor son dos objetos en el mismo proceso, y aun así la llamada pasa por la capa real del protocolo: `search_books` se lista, se valida y se invoca exactamente igual que por HTTP. **[Pruebas](../get-started/testing.md)** construye todo el patrón en torno a ello.

La misma forma sirve además como API de integración: una aplicación que construye ella misma el servidor puede llamar a sus herramientas sin un salto de red.

## SSE {#sse}

`sse_client(url)`, de `mcp.client.sse`, es el transporte HTTP al que reemplazó Streamable HTTP. Envuélvelo igual, `Client(sse_client("http://localhost:8000/sse"))`, para hablar con un servidor que todavía lo usa, y no construyas nada nuevo sobre él.

Cada mensaje del servidor llega como un solo evento, limitado a 1 MiB por defecto. Uno más grande finaliza la sesión: el bloque `async with` termina con un `ExceptionGroup` que contiene un `httpx2.SSEError` en el que se indica el límite.

Si esperas resultados más grandes, pasa `max_sse_event_size` (en bytes) a `sse_client`. Para un servidor de confianza, `None` quita el límite.

Para cambiar el límite en un `ClientSessionGroup`, abre esa conexión por tu cuenta y añádela con [`connect_with_session`](session-groups.md#adding-and-removing-servers).

## El protocolo `Transport` {#the-transport-protocol}

Para `Client`, todo lo anterior es lo mismo.

Un **transporte** es cualquier gestor de contexto asíncrono que produce un par `(read, write)` de flujos de mensajes: formalmente, el protocolo `Transport` de `mcp.client`. `Client` resuelve su argumento por tipo: un `str` se convierte en `streamable_http_client(url)`, un `StdioServerParameters` se convierte en `stdio_client(params)`, un objeto de servidor se conecta dentro del proceso y cualquier otra cosa se entra directamente como transporte. Esa última regla es la razón por la que `stdio_client(...)`, `streamable_http_client(...)` y `sse_client(...)` encajan todos en el mismo hueco, y por la que puedes escribir el tuyo.

## Resumen {#recap}

* `Client("http://.../mcp")` (una URL) se conecta por Streamable HTTP, el transporte de producción.
* `Client(url, auth=...)` añade autenticación. Los encabezados, los proxies y los timeouts van en un `httpx2.AsyncClient` que pasas a `streamable_http_client(url, http_client=...)`. No existe el argumento nombrado `headers=`.
* Usa `streamable_http_client(url, max_sse_event_size=...)` para cambiar el límite en bytes de cada evento SSE.
* Cada usuario tiene su propio `Client`, y todos pueden compartir un pool de conexiones. Usa un hook de solicitud de `httpx2` para configurar encabezados por solicitud.
* Las redirecciones se siguen solo dentro del propio origen de la URL (un `307`/`308` de barra final), más `http`→`https` en el mismo host. Cualquier otra cosa falla con `Redirect to … not followed`; configura la URL final.
* stdio es `Client(StdioServerParameters(...))`. Envuélvelo tú mismo en `stdio_client(...)` solo para redirigir el stderr del proceso hijo.
* El subproceso recibe un entorno con lista de permitidos, no el tuyo; `env=` se añade a él.
* `Client(mcp)` (el objeto del servidor) se conecta en memoria. Úsalo en pruebas, o para integrar un servidor en la aplicación que lo construyó.
* Un transporte es cualquier cosa con la que puedas hacer `async with x as (read, write)`. `Client` entrega directamente a ese protocolo todo lo que no sea un objeto de servidor, una URL ni un `StdioServerParameters`.
* Construir un `Client` elige el transporte. `async with` lo abre.

Una vez abierto el transporte, los dos lados tienen que acordar una versión del protocolo. Normalmente nunca piensas en ello; cuando lo hagas, **[Versiones del protocolo](../protocol-versions.md)** es la página.
