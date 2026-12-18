---
translation:
  sections: [ebef1e7a0df854f4, b1aa415b6f2db4b9, f8038e1a3b88c92a, c997859861234b17, 0e844597859e4248, 3a97d9195ddcc92e, 1da08c483e59c141, 84702cc6e0a1fd42, 7f12d8f0741608dd, e93eb763aa5b74ef, 8dee7a31c86ffc5c, fbe03c12d8dab140]
  tool: 1
---
# El cliente {#the-client}

Un **`Client`** es la forma en que un programa de Python se comunica con un servidor MCP.

Es un solo objeto con un solo ciclo de vida: lo construyes, entras en `async with`, llamas a sus métodos. Cada verbo del protocolo (listar las herramientas, llamar a una, leer un recurso, renderizar un prompt) es un método `async` del objeto que devuelve un resultado tipado.

## Tu primer cliente {#your-first-client}

Un cliente necesita un servidor con el que hablar. Este Bookshop es al que se conectan todos los fragmentos de esta página. Guárdalo como `server.py` y déjalo ejecutándose por HTTP:

```python title="server.py"
--8<-- "docs_src/client/tutorial001.py"
```

```console
uv run mcp run server.py --transport streamable-http
```

Con eso queda disponible en `http://localhost:8000/mcp`. El cliente es un programa aparte. Guárdalo como `client.py` y ejecuta `python client.py` en una segunda terminal:

```python title="client.py" hl_lines="7-11"
--8<-- "docs_src/client/tutorial001_client.py"
```

* `Client("http://localhost:8000/mcp")` recibe una **URL**, así que se conecta por Streamable HTTP al servidor que acabas de iniciar.
* `async with` es el **ciclo de vida**. Al entrar se conecta y negocia; al salir se desconecta. No hay un par `connect()` / `close()`, y un `Client` no se puede reutilizar una vez que termina el bloque.
* Dentro del bloque, los datos de la conexión ya están ahí como propiedades simples.

### Qué puedes pasarle a `Client` {#what-you-can-pass-to-client}

`Client` recibe un solo argumento posicional y resuelve el transporte a partir de su tipo:

* Una cadena con una URL (`Client("http://localhost:8000/mcp")`): Streamable HTTP, el transporte con el que despliegas. Si el servidor necesita un token, añade `auth=` (consulta **[OAuth](oauth.md)**).
* Un `StdioServerParameters`: el comando que se lanza como **subproceso** local, con el que se habla a través de su stdin y su stdout.
* Un **transporte**: cualquier cosa que puedas usar con `async with ... as (read, write)`, como `streamable_http_client(url, http_client=...)` envolviendo tu propio cliente HTTP.
* Una instancia de `MCPServer` (o del `Server` de bajo nivel): se conecta **en el mismo proceso**, sin subproceso y sin puerto. Ese caso es para las pruebas, y **[Pruebas](../get-started/testing.md)** se construye sobre él.

Todo lo demás en esta página es idéntico en los cuatro casos. Los encabezados, los subprocesos, los timeouts de HTTP y el protocolo `Transport` tienen su propia página: **[Transportes del cliente](transports.md)**.

### Qué hay en un cliente conectado {#whats-on-a-connected-client}

Cuatro propiedades de solo lectura, que se rellenan en cuanto entras en el bloque:

* `client.server_info`: la identidad del servidor, o `None` para un servidor de la generación 2026 que no la informa (los servidores de python-sdk lo hacen por defecto). Aquí `server_info.name` es `"Bookshop"` y `server_info.version` es lo que el servidor informe.
* `client.server_capabilities`: lo que el servidor puede hacer (`tools`, `resources`, `prompts`, `completions`, ...). Una capacidad que el servidor no tiene es `None`. Las capacidades para las que `ServerCapabilities` no tiene un campo, como `events` de MCP Events, están en `client.server_capabilities.model_extra`.
* `client.protocol_version`: la versión del protocolo que acordaron las dos partes. Aquí es `"2026-07-28"`.
* `client.instructions`: la cadena `instructions=` del servidor, o `None` si no definió una (consulta **[Instrucciones del servidor](../servers/tools.md#server-instructions)**).

Nunca elegiste una versión del protocolo. Por defecto, el `Client` sondea el servidor y recurre al handshake clásico con los más antiguos, así que un mismo cliente funciona contra servidores de cualquier generación. Cuando necesites controlar eso, **[Versiones del protocolo](../protocol-versions.md)** tiene todos los detalles.

!!! tip
    `client.session` es la `ClientSession` subyacente, la vía de escape de bajo nivel.
    No la necesitarás para nada de esta página.

## Listar herramientas {#listing-tools}

```python title="client.py" hl_lines="8-13"
--8<-- "docs_src/client/tutorial002.py"
```

`list_tools()` devuelve un `ListToolsResult`; las herramientas están en `.tools`. Cada una es la definición completa que un host le entregaría a un modelo. Esta es la primera:

```python
tool.name          # 'search_books'
tool.title         # 'Search the catalog'
tool.description   # 'Search the catalog by title or author.'
```

y `tool.input_schema` es el JSON Schema que el servidor derivó de las anotaciones de tipo de la función:

```json
{
  "type": "object",
  "properties": {
    "query": {"type": "string"},
    "limit": {"default": 10, "type": "integer"}
  },
  "required": ["query"]
}
```

Ese esquema es todo lo que una UI necesita para renderizar un formulario de argumentos, y todo lo que un modelo necesita para producir argumentos válidos.

La segunda herramienta, `lookup_book`, se registró sin `title=`, así que su `tool.title` es `None`.

!!! tip
    `title` es opcional, así que una UI que muestra herramientas a una persona tiene que elegir: el `title` si lo hay,
    el `name` si no. `from mcp.shared.metadata_utils import get_display_name` hace exactamente eso,
    para herramientas, recursos, plantillas de recursos y prompts.

## Llamar a una herramienta {#calling-a-tool}

`call_tool(name, arguments)` ejecuta la herramienta y te devuelve un `CallToolResult`.

```python title="client.py" hl_lines="9-16"
--8<-- "docs_src/client/tutorial003.py"
```

El `lookup_book` del servidor devuelve un `Book` de Pydantic. Esto es lo que ve el cliente:

```python
result.content             # [TextContent(type='text', text='{"title":"Dune","author":"Frank Herbert","year":1965}')]
result.structured_content  # {'title': 'Dune', 'author': 'Frank Herbert', 'year': 1965}
result.is_error            # False
```

Un solo valor de retorno, tres cosas que leer. Cada una tiene un consumidor distinto.

### `content`: lo que lee el modelo {#content-what-the-model-reads}

`content` es una `list` de **bloques de contenido**, y un bloque de contenido es una unión: `TextContent`, `ImageContent`, `AudioContent`, `ResourceLink` o `EmbeddedResource`. Una herramienta puede devolver varios, de distintos tipos.

Por eso `main` acota el tipo con `isinstance(block, TextContent)` antes de tocar `block.text`. Fíjate en que no hay ningún `.text` fuera del `isinstance`: el verificador de tipos no lo permite, porque `ImageContent` tiene `.data`, no `.text`. La unión es honesta sobre lo que una herramienta puede enviarte; tu código también debería serlo.

### `structured_content`: lo que lee tu aplicación {#structured_content-what-your-application-reads}

`structured_content` es el valor de retorno de la herramienta en JSON, conforme al `output_schema` que declara la herramienta. Sin analizar cadenas, sin adivinar.

Cuando ambos están presentes dicen lo mismo dos veces a propósito: `content` es para un modelo, `structured_content` es para el código. De dónde sale la mitad estructurada, y cómo controlarla, está en la página **[Salida estructurada](../servers/structured-output.md)**.

`call_tool` comprueba que `structured_content` se ajuste al `output_schema` y lanza un `RuntimeError` si no es así. Si todavía no has listado la herramienta, envía una solicitud `tools/list` para obtener el esquema.

Para omitir la comprobación y esa solicitud, usa `Client(url, validate_tool_results=False)`. Es útil cuando el esquema de un servidor está desactualizado o cuando te limitas a reenviar los resultados.

### `is_error`: si la herramienta falló {#is_error-whether-the-tool-failed}

Una herramienta que lanza una excepción **no** la lanza en tu cliente. Vuelve como un resultado normal con `is_error=True`.

!!! check
    Pídele `"Solaris"` a `lookup_book` (un título que no está en el catálogo) y la función lanza
    `ToolError`. Aun así, la llamada devuelve un resultado normal:

    ```python
    result.is_error            # True
    result.content             # [TextContent(type='text', text="Error executing tool lookup_book: No book titled 'Solaris' in the catalog.")]
    result.structured_content  # None
    ```

    El mensaje del `ToolError` acabó en `content`, donde el **modelo** puede leerlo y volver a intentarlo. Es
    deliberado: un error de herramienta es parte de la conversación, no un fallo fatal. (Si la herramienta hubiera
    fallado con alguna otra excepción, `content` diría solo `Error executing tool lookup_book`.) Mira siempre
    `is_error` antes de confiar en `structured_content`.

!!! warning
    `is_error=True` cubre más que tu propio `raise`. Pide una herramienta que el servidor ni siquiera tiene
    (`call_tool("does_not_exist", {})`) y no se lanza nada. Recibes la misma forma de vuelta,
    `is_error=True` con `Unknown tool: does_not_exist` en `content`. Un método de `Client` lanza
    `MCPError` cuando el servidor responde con un **error** JSON-RPC en lugar de un resultado, y
    **[Manejo de errores](../servers/handling-errors.md)** explica cuándo un servidor produce cada cosa.

## Recursos {#resources}

Los verbos de recursos vienen en pares: dos formas de listar, una de leer.

```python title="client.py" hl_lines="9-18"
--8<-- "docs_src/client/tutorial004.py"
```

* `list_resources()` devuelve los recursos **concretos**, los que tienen una URI fija. Aquí: `['catalog://genres']`.
* `list_resource_templates()` devuelve los **parametrizados**. Aquí: `['catalog://genres/{genre}']`. Son dos listas distintas porque una plantilla no se puede leer hasta que la rellenas.
* `read_resource(uri)` recibe una URI como `str` simple y funciona con ambos: pasa `"catalog://genres/poetry"` y el servidor la hace coincidir con la plantilla.

`read_resource` devuelve `contents`, una lista de `TextResourceContents` o `BlobResourceContents`. La misma idea que con el contenido de las herramientas: acota con `isinstance` y luego lee `.text` (o `.blob`).

A un cliente también se le puede avisar cuando cambia un recurso. En conexiones de la generación 2025 eso es `subscribe_resource(uri)` / `unsubscribe_resource(uri)`, un par de métodos que `MCPServer` no implementa, así que con el protocolo 2026-07-28 (donde esos verbos ya no existen) la solicitud responde `-32601`, *Method not found*. El reemplazo de 2026 es un stream `subscriptions/listen`, que `MCPServer` *sí* sirve (allí `server_capabilities.resources.subscribe` es `True`), y cómo consumirlo con `client.listen(...)` es la página **[Suscripciones](subscriptions.md)** de esta sección.

## Prompts {#prompts}

```python title="client.py" hl_lines="8-13"
--8<-- "docs_src/client/tutorial005.py"
```

`list_prompts()` te dice qué ofrece el servidor y qué necesita cada prompt:

```python
prompt.name        # 'recommend'
prompt.title       # 'Recommend a book'
prompt.arguments   # [PromptArgument(name='genre', required=True)]
```

`get_prompt(name, arguments)` lo renderiza. El diccionario de argumentos es `str -> str`: los argumentos de un prompt siempre son cadenas. El resultado es `messages`, una lista de `PromptMessage`, cada uno con un `role` y un bloque `content`:

```python
message.role     # 'user'
message.content  # TextContent(type='text', text='Recommend one poetry book from the catalog and say why.')
```

Un host le entrega esos mensajes directamente al modelo. Esa es toda la funcionalidad.

## Autocompletado {#completions}

Un servidor con un handler de autocompletado puede autocompletar argumentos de prompts y de plantillas de recursos mientras el usuario escribe.

```python title="client.py" hl_lines="9-13"
--8<-- "docs_src/client/tutorial006.py"
```

* `ref` dice *qué* prompt o plantilla estás rellenando: un `PromptReference` o un `ResourceTemplateReference`.
* `argument` es `{"name": ..., "value": ...}`: el argumento y lo que el usuario ha escrito hasta ahora.

La respuesta está en `result.completion.values`. Escribe `"p"` y el servidor devuelve `['poetry']`. El lado del servidor, y cómo un handler usa los *otros* argumentos ya rellenados para acotar sus sugerencias, es la página **[Autocompletado](../servers/completions.md)**.

## Paginación {#pagination}

Cada método `list_*` acepta un argumento nombrado `cursor=` y cada resultado trae un `next_cursor`. Cuando `next_cursor` es `None`, ya lo tienes todo.

```python title="client.py" hl_lines="7-15"
--8<-- "docs_src/client/tutorial007.py"
```

`list_all_tools` es correcta contra cualquier servidor. `MCPServer` devuelve todo en una sola página, así que `next_cursor` es `None` y el bucle se ejecuta una vez; por eso la mayoría del código nunca lo escribe. Los servidores que realmente paginan, y las reglas que siguen los cursores, están en **[Paginación](../advanced/pagination.md)**.

## Timeouts {#timeouts}

Por defecto, una llamada **no tiene límite de tiempo**. Si una herramienta se queda bloqueada, `call_tool` sigue esperando.

Define un límite con `read_timeout_seconds`:

```python title="client.py" hl_lines="8 10 15"
--8<-- "docs_src/client/tutorial008.py"
```

* En el `Client`, es el tiempo que cada solicitud espera su respuesta. Aquí, `30` segundos.
* En `call_tool`, reemplaza ese límite para una sola llamada. La búsqueda dispone de `120`.
* Cuando se agota el tiempo, la llamada lanza `RequestTimeoutError` con un mensaje como `Request 'tools/call' timed out`. El cliente se puede seguir usando.

Las notificaciones de progreso no reinician el timeout, así que dale margen suficiente para toda la llamada.

Al agotarse el timeout, el cliente también cancela la solicitud, pero la herramienta puede terminar de todos modos, así que ten cuidado al reintentar una que modifique algo. **[Cancelación](../handlers/cancellation.md)** explica qué ocurre en el servidor.

!!! info
    El cliente HTTP tiene su propio timeout de lectura, de 300 segundos cuando pasas una URL. Se reinicia
    cada vez que el servidor envía datos, incluidos los keep-alives. Si tu servidor puede pasar más tiempo sin enviar nada,
    aumenta también `timeout=` en **[tu propio `httpx2.AsyncClient`](transports.md#bring-your-own-httpx2asyncclient)**.

## Errores de timeout, de conexión y de sesión {#timeout-connection-and-session-errors}

`RequestTimeoutError` es una de las tres excepciones que te dicen qué pasó con la solicitud. Todas se importan de `mcp`:

* `RequestTimeoutError`: se agotó `read_timeout_seconds`. Puedes seguir usando el cliente.
* `ConnectionClosedError`: un servidor stdio se cerró, o un stream SSE abierto terminó, antes de que llegara la respuesta. Puedes optar por recibirla también con otros [errores de red](#network-errors).
* `SessionNotFoundError`: el servidor ya no tiene tu sesión (solo las conexiones HTTP de la generación 2025 tienen una), normalmente porque se reinició o porque la sesión caducó. Sal del bloque `async with` y conéctate con un `Client` nuevo.

Las tres son subclases de `MCPError`, así que captúralas primero.

Comprueba la **clase** de la excepción, no `error.code`. Un servidor puede usar los mismos códigos para sus propios errores, y esos llegan como un simple `MCPError`.

!!! warning
    La herramienta puede haberse ejecutado aunque no hayas recibido respuesta. Reintenta una llamada solo si es seguro repetirla.

### Errores de red {#network-errors}

Con Streamable HTTP, una conexión interrumpida o rechazada cierra **todo el cliente**, salvo que el servidor ya hubiera empezado a transmitir su respuesta como stream. El error propio de `httpx2` sale del bloque `async with` dentro de un `ExceptionGroup`, así que captúralo por fuera del bloque con `except* httpx2.TransportError`.

Para que un error de red haga fallar solo la llamada afectada, pasa `keep_open_on_network_error=True`:

```python title="client.py" hl_lines="10 15"
--8<-- "docs_src/client/tutorial009.py"
```

* La llamada lanza `ConnectionClosedError`, con el error de `httpx2` como su `__cause__`.
* El cliente sigue abierto. Las demás llamadas continúan y puedes hacer otras nuevas.
* No se reintenta nada. Si el cliente no logra enviar el resultado de un [callback](callbacks.md), el servidor sigue esperándolo, así que define también un [timeout](#timeouts).
* Un fallo al conectar sigue lanzando una excepción desde `async with`. Captúrala con `except* ConnectionClosedError`.

Si [construyes el transporte por tu cuenta](transports.md#bring-your-own-httpx2asyncclient), pásale el argumento nombrado a `streamable_http_client` en su lugar.

## En las pruebas {#in-tests}

Cada `client.py` de esta página llegó a `server.py` por HTTP. En una prueba te saltas la red y le pasas a `Client` el propio objeto servidor: `from server import mcp` y luego `Client(mcp)`. Sin proceso, sin puerto, y todos los métodos anteriores funcionan igual.

Hay una opción del constructor pensada para eso: `Client(mcp, raise_exceptions=True)`. Solo tiene efecto en conexiones en el mismo proceso, y **[Pruebas](../get-started/testing.md)** es la página que la explica y construye todo el patrón a su alrededor.

## Resumen {#recap}

* `Client(x)` se conecta por Streamable HTTP a una cadena con una URL, lanza un subproceso para un `StdioServerParameters`, entra directamente en un transporte y, en las pruebas, recibe el propio objeto servidor.
* `async with` es todo el ciclo de vida. Dentro, `server_capabilities` y `protocol_version` ya están rellenas; `server_info` e `instructions` también, cuando el servidor las proporciona.
* `list_tools()` te da el `name`, `title`, `description` e `input_schema` de cada herramienta.
* `call_tool()` devuelve `content` para el modelo, `structured_content` para tu código, e `is_error`. Una herramienta que lanza una excepción es un resultado, no una excepción.
* `content` es una unión de tipos de bloque; acota con `isinstance` antes de leer.
* `list_resources` / `list_resource_templates` / `read_resource`, `list_prompts` / `get_prompt` y `complete` completan los verbos.
* Cada `list_*` acepta `cursor=`; itera hasta que `next_cursor` sea `None`.
* Una llamada no tiene límite de tiempo hasta que defines `read_timeout_seconds`, en el `Client` o en un `call_tool` concreto.
* `RequestTimeoutError`, `ConnectionClosedError` y `SessionNotFoundError` son subclases de `MCPError`, así que captúralas antes que `MCPError`.
* Con `keep_open_on_network_error=True`, un error de red hace fallar una sola llamada en lugar de cerrar el cliente.

Lo que un servidor puede pedirle al *cliente*, y cómo le respondes, está en **[Callbacks del cliente](callbacks.md)**.
