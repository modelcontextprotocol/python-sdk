---
translation:
  sections: [0cca7ca283e95b40, 59b883c1363f6d63, 812b414557fb0c35, 6859e3451a3d025a, a7bfc888bd48be8f, dec1de370098f8d0, c26345c1fea6dad5, a71241e595dae604, e2e37abf718ac775]
  tool: 1
---
# Middleware {#middleware}

Un **middleware** es una función asíncrona que envuelve cada mensaje que recibe el servidor.

Lo escribes como `async (ctx, call_next)` y lo añades a `server.middleware`.
Para envolver un solo método con parámetros y resultados tipados, [crea una subclase de `MethodMiddleware`](#showing-different-tools-to-different-users).
Para los clientes, consulta **[Middleware del cliente](../client/middleware.md)**.

!!! warning
    La lista de middleware está marcada como **provisional** en el código fuente: su firma y su
    semántica pueden cambiar en una versión menor 2.x.

`MCPServer` recibe la lista en el constructor (`MCPServer(name, middleware=[...])`) y la expone como
`mcp.middleware`; el `Server` de bajo nivel expone la misma lista como `server.middleware`. Algunos de los
ejemplos usan el `Server` de bajo nivel; si `Server(name, on_call_tool=...)` es nuevo para ti, lee
primero **[El Server de bajo nivel](low-level-server.md)**.

## Un middleware que mide tiempos {#a-timing-middleware}

Un servidor, una herramienta y un middleware que registra cuánto tardó cada mensaje:

```python title="server.py" hl_lines="39-45 49"
--8<-- "docs_src/middleware/tutorial001.py"
```

* `ctx` es el mismo `ServerRequestContext` que reciben tus handlers. `ctx.method` es la cadena
  del método sin procesar; `ctx.params` son los parámetros sin procesar, **antes** de cualquier
  validación.
* `call_next(ctx)` ejecuta el resto de la cadena: la validación, la búsqueda del handler y tu
  handler. Devuelve lo que devolvió y la respuesta queda intacta.
* El `try`/`finally` es deliberado: un handler que lanza una excepción también se cronometra,
  porque el fallo llega a tu middleware como la excepción que sale de `call_next`.
* `server.middleware.append(...)` lo registra. La lista se ejecuta de fuera hacia dentro, así que
  `middleware[0]` es el más cercano al canal.

### Pruébalo {#try-it}

Conecta un cliente, lista las herramientas, llama a una. El log tiene **tres** líneas:

```text
server/discover took 18.3 ms
tools/list took 0.1 ms
tools/call took 0.1 ms
```

Hiciste dos llamadas y obtuviste tres líneas. La primera es `server/discover`: la solicitud que
envió el cliente para establecer la conexión, antes de que pidieras nada.

De eso se trata. El middleware envuelve **cada** mensaje entrante:

* El establecimiento de la conexión: `server/discover`, o `initialize` y `notifications/initialized`
  en una sesión heredada.
* Cada solicitud y cada notificación que llega al servidor. Para una notificación,
  `ctx.request_id is None`, `call_next(ctx)` devuelve `None` y lo que devuelvas se descarta.
  (Con Streamable HTTP en `2026-07-28`, una notificación solo llega al servidor si está registrada
  como un [`Method`](writing-extensions.md#sending-notifications).)
* Incluso un método para el que el servidor no tiene handler: `call_next` lanza el
  `MCPError(-32601, "Method not found")` *a través de* tu middleware de camino al cliente.

## Un límite de concurrencia {#a-concurrency-cap}

Un middleware no tiene por qué llamar a `call_next(ctx)`. Lanza un `MCPError` en su lugar y ese
único mensaje se **rechaza**: la conexión sigue activa y el siguiente mensaje pasa.

Supón que cada búsqueda ocupa una conexión de un pool de cuatro. Este middleware deja que se
ejecuten cuatro llamadas a herramientas a la vez y rechaza la quinta:

```python title="server.py" hl_lines="15-16 40-55 59"
--8<-- "docs_src/middleware/tutorial002.py"
```

* Solo se cuenta `tools/call`, así que el servidor sigue respondiendo a `server/discover` y
  `tools/list` mientras rechaza llamadas a herramientas.
* MCP no define ningún código de error de "servidor ocupado", así que `SERVER_BUSY` es propio de
  este servidor.
* Rechazar le indica al cliente de inmediato que el servidor está sobrecargado. Si prefieres hacer
  esperar a los llamantes, envuelve `call_next(ctx)` con un `anyio.CapacityLimiter` en su lugar.

Un `MCPError` lanzado llega a la aplicación cliente, no al modelo. Si el modelo debe leer el
mensaje, devuelve en su lugar un resultado de herramienta con `is_error=True`: eso es
**Responder**, más abajo.

## Mostrar herramientas distintas según el usuario {#showing-different-tools-to-different-users}

Supón que los compradores y el personal usan el mismo servidor, pero solo el personal debería ver `restock` o llamarla.

Crea una subclase de `MethodMiddleware`, que tiene un **hook** para cada método, con parámetros y resultados tipados. Estos
dos hooks buscan el scope `staff` en el
[token de acceso](../run/authorization.md#the-callers-identity) del llamante:

```python title="server.py" hl_lines="18 25-28 36-39 42"
--8<-- "docs_src/middleware/tutorial004.py"
```

* La lista varía de un usuario a otro, así que `on_list_tools` establece `cache_scope` en `"private"`. Eso impide que una
  [caché compartida](../client/caching.md) le entregue a un usuario la lista de otro.
* Un cliente puede llamar a una herramienta que no aparece en la lista, así que `on_call_tool` también hace la comprobación. Devuelve un resultado de error,
  porque `ToolError` solo funciona dentro de una herramienta.
* Hasta que configures la **[Autorización](../run/authorization.md)**, ningún llamante tiene token, así que todos
  ven solo `search_books`.

Los prompts y los recursos también tienen hooks. Cualquier hook puede editar `params` o el resultado, devolver su propio resultado
o lanzar `MCPError` para rechazar el mensaje.

| Funcionalidad | Hooks |
| --- | --- |
| Herramientas | `on_list_tools`, `on_call_tool` |
| Prompts | `on_list_prompts`, `on_get_prompt` |
| Recursos | `on_list_resources`, `on_list_resource_templates`, `on_read_resource` |
| Autocompletado | `on_completion` |
| Suscripciones | `on_subscriptions_listen` |

!!! warning
    Para restringir las URI que un llamante puede leer o los argumentos que puede pasar, compruébalos en el handler, porque
    `MCPServer` decodifica ambos después de que se ejecuta el middleware. Un hook que bloquea `files://payroll.csv` sigue permitiendo `files://payroll%2Ecsv`.

## Limitar el tamaño de los resultados de las herramientas {#limiting-the-size-of-tool-results}

Una sola búsqueda amplia puede devolver suficiente texto para llenar la ventana de contexto del modelo. Para fijar un único límite para todas
tus herramientas, comprueba el resultado en `on_call_tool`:

```python title="server.py" hl_lines="14-20 23"
--8<-- "docs_src/middleware/tutorial005.py"
```

Una búsqueda de `Book` coincide con los 10,000 títulos, así que el modelo recibe el error y puede probar con una consulta más específica.

La comprobación con `isinstance` está ahí porque una llamada a una herramienta también puede devolver un `InputRequiredResult`, o un
`Result` de una extensión. `on_get_prompt` y `on_read_resource` necesitan una comprobación similar.

!!! warning
    Si editas un resultado en lugar de reemplazarlo, por ejemplo para ocultar direcciones de correo electrónico, cambia tanto
    `content` como `structured_content`. La salida de la herramienta está en ambos.

## Detener las notificaciones cuando un usuario pierde el acceso {#stopping-notifications-when-a-user-loses-access}

Un flujo de `subscriptions/listen` puede permanecer abierto durante horas. Si compruebas los permisos solo
[cuando se abre](../handlers/subscriptions.md#deciding-who-may-watch), un usuario que pierde el acceso a un
recurso sigue enterándose cada vez que este cambia.

Para comprobarlos antes de que se envíe cada notificación, añade un `OutgoingMiddleware`:

```python title="server.py" hl_lines="17-20 23"
--8<-- "docs_src/middleware/tutorial003.py"
```

Configura la [autorización](../run/authorization.md) con un verificador de tokens que asigne a `subject` el nombre del usuario,
y tanto Alice como Bob podrán suscribirse al informe.
Quita a Bob de `READERS` y solo Alice recibirá la notificación de la siguiente venta.

* `check_access` recibe cada mensaje que el servidor envía antes del resultado de una solicitud: eventos de
  suscripción, actualizaciones de progreso y notificaciones personalizadas. `message.context` es el `ctx` de esa solicitud.
* `call_next(message)` envía la notificación. Si la función termina sin llamarlo, la notificación se descarta y
  el flujo sigue abierto.
* `get_access_token()` devuelve el token con el que el suscriptor abrió el flujo. Sus scopes pueden estar
  desactualizados, así que `can_read` consulta los permisos actuales del usuario.

## Qué puedes hacer dentro de uno {#what-you-can-do-inside-one}

Una función `(ctx, call_next)` puede hacer cuatro cosas. En orden creciente de cuánto deberías dudar:

* **Observar.** Cronométralo, cuéntalo, regístralo. El middleware de arriba que mide tiempos.
* **Rechazar.** Lanza un `MCPError` *en lugar de* llamar a `call_next(ctx)` y ese único mensaje se
  responde con un error JSON-RPC. La conexión sigue activa; el siguiente mensaje pasa. El límite
  de concurrencia de arriba. También es así como un servidor restringe `subscriptions/listen` por
  llamante:
  **[Decidir quién puede observar](../handlers/subscriptions.md#deciding-who-may-watch)** en la
  página de Suscripciones lo recorre paso a paso.
* **Reescribir.** `ctx` es una dataclass: `await call_next(dataclasses.replace(ctx, params=...))`
  entrega al resto de la cadena unos parámetros distintos de los que envió el cliente. Para cambiar
  `_meta`, pasa `ctx.with_meta({key: value})` en su lugar; un valor `None` elimina la entrada. Nunca
  reescribas `initialize`: el resultado que recibe el cliente se construye a partir de tus parámetros
  reescritos, pero el servidor fija el estado de la conexión a partir de los parámetros originales
  que llegaron por el canal. Los dos lados pueden terminar el handshake en desacuerdo sobre lo que
  negociaron.
* **Responder.** Devuelve un resultado sin llamar a `call_next(ctx)` y llega al cliente como tu
  respuesta. `call_next` te entrega la forma final que se transmite, y la canalización nunca
  retoca lo que devuelves, así que todo el sobre es tuyo: en una conexión de la generación 2026
  eso incluye la marca `_meta` de `serverInfo`, que el SDK añade a los resultados de los handlers
  pero no a los tuyos.

!!! check
    `initialize` es una de las cosas que el middleware envuelve, y es el *único* hook
    que tienes para ello. Intenta apropiártelo con `add_request_handler` y el SDK se niega:

    ```text
    ValueError: 'initialize' is handled by the server runner and cannot be overridden;
    use Server.middleware to observe or wrap initialization
    ```

!!! warning
    `initialize` se maneja en línea: el servidor no lee más mensajes entrantes hasta que tu cadena
    de middleware devuelve. Esperar con await una solicitud del servidor al cliente
    (`ctx.session.send_request(...)`, una elicitación (elicitation)) mientras se maneja `initialize` **bloquea
    la conexión por completo**: la respuesta que esperas nunca se podrá leer. Las notificaciones
    que se envían sin esperar respuesta no dan problemas.

## El único middleware que viene activado por defecto {#the-one-middleware-that-ships-on-by-default}

Hay un middleware que ya está en la lista de todos los servidores: el que emite un
span de OpenTelemetry por cada mensaje. No lo añades y, la mayor parte del tiempo, ni piensas en
él. No hace nada hasta que instalas un exportador, y tiene su propia página:
**[OpenTelemetry](../run/opentelemetry.md)**.

!!! info
    Si has escrito middleware ASGI, ya conoces esta forma. El `(scope, receive, send)` de
    Starlette se convirtió en `(ctx, call_next)`, y se ejecuta *después* del transporte, sobre el
    mensaje ya decodificado en lugar de la solicitud HTTP sin procesar. Los dos se combinan: el
    middleware de Starlette sobre `streamable_http_app()` ve HTTP; este ve MCP.

## Resumen {#recap}

* Un middleware es `async (ctx, call_next) -> result`, se pasa como `MCPServer(middleware=[...])` (o
  se añade a `mcp.middleware`), y se añade a `server.middleware` en el `Server` de bajo nivel.
* Envuelve **cada** mensaje entrante que llega al servidor (`server/discover`, `initialize`,
  solicitudes, notificaciones, métodos desconocidos) y se ejecuta de fuera hacia dentro.
* Crea una subclase de `MethodMiddleware` para envolver un solo método con parámetros y resultados tipados.
* `ctx.request_id is None` es la forma de distinguir una notificación de una solicitud.
* Lanza una excepción en lugar de llamar a `call_next` para rechazar un mensaje; la conexión sobrevive.
* `OutgoingMiddleware(fn)` envuelve los mensajes que un handler envía antes de su resultado.
* El middleware de las extensiones se ejecuta dentro del tuyo. **[Orden del middleware](extension-points.md#middleware-order)**
  enumera todos los pasos.
* El trazado con OpenTelemetry del propio SDK también es un middleware, ya incluido en la lista. Consulta
  **[OpenTelemetry](../run/opentelemetry.md)**.
* El middleware es provisional: puede cambiar en una versión menor 2.x.

Eso es todo lo que envuelve una solicitud. **[Autorización](../run/authorization.md)** es lo que decide si la solicitud
llega a ejecutarse siquiera.
