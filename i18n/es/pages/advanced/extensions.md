---
translation:
  sections: [d3263b27556c70c3, 015d349b2dda83ce, 6e562895b0edf3a0, 23baab78107ff2e3, 79f5223a8739e511, 51848ceb46f5050b, 9a1b13e1f60d8a8a]
  tool: 1
---
# Usar extensiones {#using-extensions}

Una **extensión** añade una funcionalidad opcional a MCP. Esa funcionalidad está operativa cuando tanto el servidor como el cliente la admiten.

El SDK incluye dos extensiones, y puedes instalar otras como paquetes de Python:

* **[Skills](skills.md)** permite que un servidor le dé a un agente instrucciones para una tarea, como gestionar un reembolso.
* **[MCP Apps](apps.md)** permite que una herramienta le muestre al usuario una interfaz HTML interactiva.

Las extensiones están desactivadas por defecto. Para activar una, pásala en `extensions=[...]` al crear el servidor o el cliente.

Los ejemplos de esta página usan Skills, que necesita el extra `skills`:

```bash
uv add "mcp[cli,skills]"
```

## En un servidor {#using-an-extension}

Crea la extensión y pásala a `MCPServer`:

```python title="server.py" hl_lines="3 6"
--8<-- "docs_src/skills/tutorial001.py"
```

Cada extensión recibe sus propios argumentos. `Skills` recibe el directorio que contiene tus skills. Crea un skill ahí:

```markdown title="skills/refunds/SKILL.md"
---
name: refunds
description: Handle a refund. Use when a customer wants to return a book.
---

Call `get_order`. If the book arrived in the last 30 days, call `request_refund`.
```

Al activar la extensión cambian dos cosas:

* El servidor atiende nuevas solicitudes. Por ejemplo, Skills añade una solicitud que enumera los skills del servidor.
* El servidor incluye la extensión en sus **capacidades**, que indican a los clientes qué admite.

Un cliente que no admite Skills puede conectarse y llamar a las herramientas de todos modos.

## En un cliente {#using-a-client-extension}

El cliente usa una clase distinta de la del servidor. Para Skills, es `SkillsClientExtension`:

```python title="client.py" hl_lines="4 8-10"
--8<-- "docs_src/extensions/skills_client.py"
```

* `extensions=[SkillsClientExtension()]` activa la extensión. El cliente le indica al servidor que admite Skills.
* `client.extension(SkillsClientExtension)` busca la extensión que activaste y devuelve el objeto que envía sus solicitudes: en este caso,
  un `SkillsClient`. Solo funciona dentro del bloque `async with`.
* `skills.list_skills()` le pide al servidor sus skills.

Inicia el servidor:

```console
uv run mcp run server.py --transport streamable-http
```

Luego ejecuta `uv run client.py` en una segunda terminal:

```text
refunds: Handle a refund. Use when a customer wants to return a book.
```

### Comprobar que un servidor admite una extensión {#checking-that-a-server-supports-an-extension}

Cada extensión tiene un **identificador**, como `io.modelcontextprotocol/skills`. Si te conectas a servidores que
no controlas, busca el identificador en las capacidades del servidor antes de usar la extensión:

```python
def supports_skills(client: Client) -> bool:
    extensions = client.server_capabilities.extensions or {}
    return "io.modelcontextprotocol/skills" in extensions
```

### Extensiones sin clase de cliente {#extensions-without-a-client-class}

MCP Apps no tiene clase de cliente, porque es tu propio código el que muestra el HTML. Para indicarle al servidor que tu cliente admite
MCP Apps, usa `advertise()`. Recibe el identificador y los ajustes que exija la especificación de la extensión, y
devuelve una extensión para pasarla a `Client`:

```python
from mcp import Client
from mcp.client import advertise

apps = advertise("io.modelcontextprotocol/ui", {"mimeTypes": ["text/html;profile=mcp-app"]})
client = Client("http://localhost:8000/mcp", extensions=[apps])
```

## En el Server de bajo nivel {#on-the-low-level-server}

**[El Server de bajo nivel](low-level-server.md)** no tiene el argumento `extensions`. Llama a `apply_extensions` una sola vez, con todas
tus extensiones, antes de que se inicie el servidor:

```python title="server.py" hl_lines="7"
--8<-- "docs_src/skills/tutorial003.py"
```

Una extensión que añade herramientas, como MCP Apps, solo funciona en `MCPServer`.

## Antes de activar una extensión {#what-an-extension-cannot-do}

Una extensión se ejecuta en tu proceso. Puede leer y modificar solicitudes y resultados, incluso después de que tu propio
**[middleware](middleware.md)** los haya comprobado, así que activa solo extensiones en las que confíes.

`client.extension()` y `apply_extensions` son [provisionales](extension-points.md#provisional-apis), es decir,
pueden cambiar en una versión menor 2.x.

## Escribir tu propia extensión {#writing-your-own}

<span id="the-identifier"></span><span id="contributing-tools"></span><span id="serving-your-own-methods"></span>
<span id="the-client-side"></span><span id="intercepting-toolscall"></span><span id="extension-verbs"></span>
<span id="writing-a-client-extension"></span>
Para añadir tu propia funcionalidad a MCP, consulta **[Escribir una extensión](writing-extensions.md)**.

## Resumen {#recap}

* Pasa las extensiones en `extensions=[...]` a `MCPServer` o a `Client`. Para el `Server` de bajo nivel, llama a `apply_extensions`.
* `client.extension(...)` devuelve el objeto que envía las solicitudes de una extensión.
* `client.server_capabilities.extensions` te indica qué extensiones admite un servidor.
