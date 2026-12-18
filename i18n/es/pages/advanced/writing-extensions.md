---
translation:
  sections: [2467763d5c1fe5f1, 6846b4ff55185c2b, 2df3fddd59cb6482, d9b83c73a342726c, f8f071199d8e912d, 106db03ce4844544, c57e35de58b660e3, c2a5c28dc7042b60, 68258173e450a061, c1c5b2037b15ebcd, 67ff79c54c6663c7, 5f181fec18761bd0, 59765abbae95f912, ad754ae768a84e7e]
  tool: 1
---
# Escribir una extensión {#writing-an-extension}

Una **extensión** añade una funcionalidad que MCP no tiene, como un nuevo tipo de solicitud. Esta página muestra cómo escribir
una. Para habilitar una que ya existe, consulta **[Usar extensiones](extensions.md)**.

Una extensión solo funciona si el **host** (el programa con el que habla el usuario y que ejecuta el cliente) también la admite.
La mayoría de las funcionalidades no necesitan una extensión:

| Si quieres | Usa |
| --- | --- |
| Permitir que el modelo haga algo | Una **[herramienta](../servers/tools.md)** |
| Darle al host algo que leer | Un **[recurso](../servers/resources.md)** |
| Registrar, limitar o rechazar solicitudes | Middleware de **[servidor](middleware.md)** o de **[cliente](../client/middleware.md)** |
| Añadir una solicitud, o datos adicionales, que muchos servidores y hosts hayan acordado | Una extensión |

!!! warning
    La mayoría de las API de esta página son [provisionales](extension-points.md#provisional-apis) y pueden cambiar en una
    versión menor 2.x.

## Cómo funciona una extensión {#how-an-extension-works}

Escribes una subclase de `Extension` y **sobrescribes** algunos de sus métodos. Cuando alguien pasa tu extensión a
`MCPServer(extensions=[...])`, el SDK llama a esos métodos para saber qué añadir al servidor. Tú nunca los llamas
directamente.

Las versiones de la clase base no añaden nada, así que sobrescribe solo los métodos que necesites:

| Sobrescribe | Qué devuelves | Cuándo lo llama el SDK |
| --- | --- | --- |
| [`methods()`](#your-first-extension) | Solicitudes nuevas y sus handlers | Al crear el servidor |
| [`settings()`](#sending-settings-to-clients) | Un diccionario que los clientes pueden leer | Al crear el servidor |
| [`middleware_layers()`](#changing-existing-requests-and-results) | El middleware que se va a añadir | Al crear el servidor |
| [`tools()`, `resources()`](#adding-tools-and-fixed-resources) | Las herramientas y los recursos que se van a añadir | Al crear el servidor |
| [`extension_lifespan()`](#sharing-an-http-client-or-a-database-pool) | Un gestor de contexto asíncrono | Al iniciar el servidor |

El cliente tiene su propia clase base, [`ClientExtension`](#writing-a-client-extension), que funciona igual.

## Tu primera extensión {#your-first-extension}

Supón que tu host muestra recursos y quieres ponerle un botón Guardar. MCP tiene una solicitud para leer un recurso, pero
ninguna para escribirlo. Una herramienta no sirve, porque el modelo también podría llamarla.

Así que añades una solicitud nueva, `com.example/editing/save`. En MCP, el nombre de una solicitud es su **método**, y de ahí vienen los nombres de `Method`
y `methods()`.

### Escribir la extensión {#write-the-extension}

```python title="mcp_editing.py" hl_lines="15 19 24-25 32-35"
--8<-- "docs_src/extensions/mcp_editing.py"
```

Tiene cuatro partes:

1. **`SAVE` describe la solicitud.** Un `Method` contiene el nombre de la solicitud, el modelo de Pydantic de sus parámetros y el
   modelo de Pydantic de su resultado. Lo usan tanto el servidor como el cliente.
2. **`identifier` es el nombre único de la extensión.** Usa un dominio tuyo, invertido, seguido de una barra y un nombre. Empieza
   el nombre de cada solicitud con el identificador.
3. **`handle_save` es el handler**, la función `async` a la que llama el servidor cuando llega la solicitud. Recibe
   un `ServerRequestContext` (una versión de más bajo nivel del `Context` de una herramienta) y los parámetros. Devuelve el resultado o
   lanza `MCPError` para responder con un error.
4. **`methods()` es el método sobrescrito que le da tu handler al servidor.** `SAVE.server_binding(self.handle_save)` devuelve un
   `MethodBinding`, una dataclass que contiene `SAVE` y `self.handle_save`. El servidor registra cada `MethodBinding` que
   devuelve `methods()`. A partir de entonces, llama a `handle_save` cada vez que llega una solicitud `SAVE`.

### Añadirla a un servidor {#add-it-to-a-server}

```python title="server.py" hl_lines="1 7"
--8<-- "docs_src/extensions/tutorial001.py"
```

`MCPServer(...)` llama a tu `methods()` y registra el handler. También añade tu `identifier` a las
**capacidades** del servidor, que les indican a los clientes qué admite.

### Enviar la solicitud {#send-the-request}

Pasa el `Method` y sus parámetros a `client.request()`. El cliente no necesita `extensions=[...]` para esto:

```python title="client.py" hl_lines="9"
--8<-- "docs_src/extensions/tutorial001_client.py"
```

Pon los tres archivos en un mismo directorio e inicia el servidor:

```console
uv run mcp run server.py --transport streamable-http
```

Luego ejecuta `uv run client.py` en una segunda terminal:

```text
Saved. The previous text was: Open 9 to 5.
```

El cliente envió una solicitud `com.example/editing/save`. El servidor validó los parámetros con `SaveParams` y llamó a
`handle_save`, y `client.request()` devolvió su `SaveResult`.

!!! warning
    Cualquier cliente conectado puede enviar esta solicitud. En un servidor real, comprueba
    [el token de acceso de quien llama](../run/authorization.md#the-callers-identity) en el handler.

Con eso ya tienes una extensión completa. El resto de esta página trata funcionalidades opcionales, así que lee solo las secciones que necesites.

## Enviar ajustes a los clientes {#sending-settings-to-clients}

Los **ajustes** de una extensión son un diccionario que el servidor envía a los clientes. Supón que el host necesita saber qué recursos son
editables. Para enumerarlos, sobrescribe `settings()` en la [clase `Editing`](#write-the-extension):

```python
# Overrides Extension.settings().
def settings(self) -> dict[str, list[str]]:
    return {"uris": list(self.documents)}
```

El SDK llama a `settings()` una vez y pone el diccionario en las capacidades del servidor, bajo tu identificador. Un cliente
conectado puede leerlo:

```python
print(client.server_capabilities.extensions)
# {'com.example/editing': {'uris': ['shop://hours']}}
```

## Escribir una extensión de cliente {#writing-a-client-extension}

`client.request()` puede enviar tu solicitud sin una `ClientExtension`. Escribe una para ofrecer a los desarrolladores una API más sencilla, para
indicar a los servidores que el cliente admite tu funcionalidad o para cambiar lo que hace el cliente.

Crea una subclase de `ClientExtension`, dale el mismo `identifier` que a la clase del servidor y define los métodos que necesites:

| Define | Qué devuelves | Cuándo lo llama el SDK |
| --- | --- | --- |
| [`bind(client)`](#adding-a-client-api) | Un objeto que envía tus solicitudes | En la primera llamada a `client.extension()` |
| [`settings()`](#checking-that-a-client-has-your-extension) | Un diccionario que los servidores pueden leer | Al crear el cliente |
| [`middleware_layers()`](#on-the-client) | El middleware que se va a añadir | Al crear el cliente |
| [`notifications()`](#from-the-server-to-the-client) | Notificaciones y sus handlers | Al crear el cliente |
| [`claims()`](#handling-a-new-type-of-tool-result) | Nuevos tipos de resultado y sus handlers | Al crear el cliente |

### Añadir una API de cliente {#adding-a-client-api}

Los desarrolladores que usen tu extensión preferirán escribir `editor.save(uri, text)` en lugar de construir una solicitud. Pon `save` en una
clase normal y devuelve una instancia de ella desde `bind()`:

```python title="mcp_editing_client.py" hl_lines="18-20"
--8<-- "docs_src/extensions/mcp_editing_client.py"
```

Un host usa la extensión así:

```python
async def main() -> None:
    async with Client("http://localhost:8000/mcp", extensions=[EditingClientExtension()]) as client:
        editor = client.extension(EditingClientExtension)
        await editor.save("shop://hours", "Open 9 to 8.")
```

`client.extension(EditingClientExtension)` llama a tu `bind()` con el cliente conectado y devuelve lo que devolvió `bind()`: el
`Editor`.

Hay dos clases porque `EditingClientExtension()` se crea antes de que exista el cliente, y `Editor` necesita el cliente para
enviar solicitudes.

### Comprobar que un cliente tiene tu extensión {#checking-that-a-client-has-your-extension}

Un cliente envía al servidor los identificadores de sus extensiones. Esta función devuelve `True` si el tuyo está entre ellos.
Llámala desde el handler de una solicitud:

```python
from mcp.types import ClientCapabilities


def supports_editing(ctx: ServerRequestContext) -> bool:
    wanted = ClientCapabilities(extensions={"com.example/editing": {}})
    return ctx.session.check_client_capability(wanted)
```

Para rechazar a los clientes que no tienen la extensión, llama en su lugar a la función `require_client_extension(ctx, "com.example/editing")`, que lanza
`MCPError` para esos clientes. Impórtala desde `mcp.server.mcpserver`.

El diccionario del método `settings()` del cliente está en `ctx.session.client_capabilities.extensions`, bajo tu identificador.

## Modificar solicitudes y resultados existentes {#changing-existing-requests-and-results}

`methods()` solo añade solicitudes y notificaciones nuevas. Para modificar una solicitud que MCP ya tiene, como `tools/call`,
usa **middleware**: código que se ejecuta antes y después de cada solicitud. Sobrescribe `middleware_layers()` para que devuelva una lista de
middleware, y el SDK la añade
[después del middleware propio del servidor o del cliente](extension-points.md#middleware-order).

Supón que las herramientas cuestan créditos y quieres que todos los servidores indiquen el costo de la misma forma, para que los hosts puedan mostrar a los usuarios cuánto
han gastado.

### En el servidor {#on-the-server}

Esta extensión pone el costo en el `_meta` de cada resultado, el campo que MCP ofrece para datos adicionales:

```python title="mcp_costs.py" hl_lines="16-20 29-31"
--8<-- "docs_src/extensions/mcp_costs.py"
```

* `AddCost` es el **[middleware](middleware.md)**. Su clase base, `MethodMiddleware`, tiene métodos que sobrescribes
  para solicitudes concretas. El servidor llama a `on_call_tool` en cada llamada a una herramienta.
* `call_next(ctx, params)` ejecuta la herramienta y devuelve su resultado. `result.meta` es el campo `_meta`.
* `Costs` es la extensión. Devuelve un `AddCost` desde `middleware_layers()`, y el servidor lo instala.
  `ExtensionMiddleware` es la anotación de tipo de los elementos de esa lista.

Con `extensions=[Costs({"translate": 5})]`, un servidor indica 5 créditos por cada llamada a su herramienta `translate`.

Si solo necesitas ejecutar código antes y después de las llamadas a herramientas, puedes sobrescribir en su lugar
`Extension.intercept_tool_call(params, ctx, call_next)`, que no es provisional. Dentro de ese método, `await call_next(ctx)` ejecuta la
herramienta y devuelve su resultado.

### En el cliente {#on-the-client}

Esta extensión suma los costos:

```python title="mcp_costs_client.py" hl_lines="12-15 17-19"
--8<-- "docs_src/extensions/mcp_costs_client.py"
```

El **[middleware de cliente](../client/middleware.md)** es una función, que puede tener cualquier nombre. El cliente llama a `add_to_total`
por cada mensaje que envía. `call_next` envía el mensaje y devuelve el resultado como un diccionario.

El host guarda la extensión en una variable para poder leer el total:

```python
async def main() -> None:
    costs = CostTracker()
    async with Client("http://localhost:8000/mcp", extensions=[costs]) as client:
        await client.call_tool("translate", {"title": "Dune"})
        await client.call_tool("translate", {"title": "Emma"})
    print(costs.total)  # 10
```

Añadir middleware de cliente [desactiva la caché por defecto del cliente](../client/middleware.md#caching).

## Enviar notificaciones {#sending-notifications}

Una **notificación** es un mensaje que no recibe respuesta. Para describir una, crea un `Method` sin modelo de resultado.

### Del cliente al servidor {#from-the-client-to-the-server}

Tu host tiene botones de pulgar arriba y pulgar abajo en cada resultado de herramienta, y los autores de servidores quieren esas valoraciones. El servidor
maneja una notificación igual que una solicitud, salvo que el handler no devuelve nada:

```python title="mcp_feedback.py" hl_lines="15 21-22"
--8<-- "docs_src/extensions/mcp_feedback.py"
```

El host la envía con `client.notify()`:

```python
async def on_thumbs_down(client: Client, tool: str) -> None:
    await client.notify(RATED, Rating(tool=tool, helpful=False))
```

### Del servidor al cliente {#from-the-server-to-the-client}

Durante una llamada a una herramienta, un servidor quiere advertir al usuario que se le están acabando los créditos. Para recibir esa notificación,
sobrescribe `notifications()` en una extensión de cliente:

```python title="mcp_billing.py" hl_lines="19-21"
--8<-- "docs_src/extensions/mcp_billing.py"
```

`LOW_BALANCE.client_binding(self.show_warning)` devuelve un `NotificationBinding`, una dataclass que contiene el
nombre de la notificación, el modelo de sus parámetros y tu handler. El cliente llama a `show_warning` cada vez que llega esa
notificación.

El servidor envía la notificación con `ctx.session.notify()`, en este caso desde una herramienta:

```python
from mcp.server.mcpserver import Context


@mcp.tool()
async def translate(title: str, ctx: Context) -> str:
    """Translate a book."""
    await ctx.session.notify(LOW_BALANCE, Balance(credits=3))
    return f"Translated {title}."
```

Un servidor que [se ejecuta con `json_response=True`](../run/index.md) descarta estas notificaciones.

## Compartir un cliente HTTP o un pool de base de datos {#sharing-an-http-client-or-a-database-pool}

Para compartir un mismo cliente HTTP o pool de base de datos entre tus handlers, sobrescribe `extension_lifespan()`. El código anterior a `yield`
se ejecuta cuando el servidor se inicia, y el resto, cuando se detiene.

Esta versión de la [extensión de valoraciones](#from-the-client-to-the-server) envía cada valoración a un servicio de analítica:

```python title="mcp_analytics.py" hl_lines="16-20 23"
--8<-- "docs_src/extensions/mcp_analytics.py"
```

`ctx.extension_state(self)` devuelve el valor que entregaste con yield. No guardes ese valor en `self`, porque algunos transportes
ejecutan `extension_lifespan()` por separado para cada cliente MCP.

## Añadir herramientas y recursos fijos {#adding-tools-and-fixed-resources}

Una extensión no tiene acceso al `MCPServer`, así que no puede usar `@mcp.tool()`. En su lugar, sobrescribe `tools()`. Para que
el modelo pueda consultar un precio antes de gastar créditos, añade esto a la [clase `Costs`](#on-the-server):

```python
def get_price(self, tool: str) -> int:
    """Look up how many credits a tool costs."""
    return self.prices.get(tool, 0)


# Overrides Extension.tools().
def tools(self) -> list[ToolBinding]:
    return [ToolBinding(self.get_price)]
```

Un `ToolBinding` contiene una función. El servidor añade esa función como herramienta, igual que lo haría `@mcp.tool()`.

Para añadir recursos, sobrescribe `resources()` y devuelve una lista de `ResourceBinding`. Cada uno contiene un objeto de
**[recurso](../servers/resources.md)**, como un `TextResource`. Importa `ToolBinding` y `ResourceBinding` desde
`mcp.server.extension`.

## Servir recursos que cambian {#serving-resources-that-change}

El SDK llama a `resources()` una sola vez. Si tu extensión crea recursos mientras el servidor se ejecuta, usa en su lugar una subclase de
`ResourceProvider`. Es una `Extension` con un método más que sobrescribir, `read_resource()`, al que el servidor
llama cada vez que un cliente lee un recurso.

Esta extensión permite que un host muestre versiones anteriores de un recurso. Añade una solicitud que enumera las URI de las distintas versiones,
y el host lee una versión con `client.read_resource()`:

```python title="mcp_history.py" hl_lines="19 39-45"
--8<-- "docs_src/extensions/mcp_history.py"
```

* Devuelve `None` si la URI no es tuya. El servidor busca entonces el recurso de la forma habitual.
* Estos recursos no aparecen en `client.list_resources()` a menos que también sobrescribas `list_resources()`.
* Cualquier cliente puede leerlos. Si los tuyos son privados, comprueba en `read_resource()` quién llama.

## Manejar un nuevo tipo de resultado de herramienta {#handling-a-new-type-of-tool-result}

Supón que un servidor responde a una llamada lenta a una herramienta con un ID de trabajo en lugar del resultado de la herramienta, como hace la
[extensión Tasks](https://modelcontextprotocol.io/extensions/tasks/overview) oficial. Quieres que `client.call_tool()` espere
a que termine el trabajo y devuelva el resultado real. Esta sección trata solo del cliente.

El campo `resultType` de un resultado indica de qué tipo es, y el cliente rechaza los tipos que no conoce. Para
**reclamar** un tipo, es decir, para que lo maneje tu extensión, sobrescribe `claims()` en una extensión de cliente:

```python title="mcp_jobs.py" hl_lines="11 38-40"
--8<-- "docs_src/extensions/mcp_jobs.py"
```

* Un `ResultClaim` contiene un tipo de resultado, su modelo y una función a la que llamar. Cuando un resultado de herramienta es del tipo
  `com.example/job`, el cliente lo analiza como un `JobStarted` y se lo pasa a `wait`.
* `wait` envía solicitudes `GET_JOB` hasta que el trabajo termina. `ctx.session.request()` funciona como `client.request()`, y
  `ctx.read_timeout_seconds` es el timeout que el host pasó a `client.call_tool()`.
* `client.call_tool()` devuelve el resultado de `wait`.

Los nuevos tipos de resultado necesitan la versión 2026-07-28 del protocolo o una posterior.

## Declarar dependencias {#declaring-dependencies}

Si tu extensión necesita una funcionalidad de MCP u otra extensión, indícalo con dos atributos de clase. Esta extensión para
editar skills necesita recursos y la extensión **[Skills](skills.md)**:

```python
class SkillEditing(Extension):
    identifier = "com.example/skill-editing"
    requires_capabilities = ["resources"]
    requires_extensions = ["io.modelcontextprotocol/skills"]
```

Si al servidor le falta una dependencia, lanza `RuntimeError` al iniciarse. En una `ClientExtension`, los mismos
atributos enumeran lo que debe tener el propio cliente, como `"elicitation"`.

## Publicar una extensión {#publishing-an-extension}

Una extensión es un paquete normal de Python. Incluye en él las clases de servidor y de cliente, y declara las versiones del SDK que
admite:

```toml title="pyproject.toml"
[project]
name = "mcp-editing"
version = "1.0.0"
dependencies = ["mcp>=2.4,<2.5"]
```

Permite solo las versiones menores que hayas probado, porque las [API provisionales](extension-points.md#provisional-apis) pueden
cambiar de una a otra.

No necesitas registrar tu identificador en ningún lugar. El prefijo `io.modelcontextprotocol/` está reservado para las
[extensiones oficiales](https://modelcontextprotocol.io/extensions/overview).

## Resumen {#recap}

* Crea una subclase de `Extension` para el servidor y una de `ClientExtension` para el cliente, y dales a ambas el mismo `identifier`.
* Sobrescribe solo lo que necesites. El SDK llama a los métodos que sobrescribes para saber qué añadir.
* Un `Method` describe una solicitud o notificación nueva. `server_binding()` lo asocia con un handler en un `MethodBinding`,
  que devuelves desde `methods()`.
* El cliente envía una solicitud con `client.request()` y una notificación con `client.notify()`.
