---
translation:
  sections: [e81da19630149750, 8ecdd311dd3a1cb2, 32662ab4ec7acd30, 683a41491a442156, a07f3f5b151ab746, bf6e476b712930c0, 6de30c69c075f6ce]
  tool: 1
---
# MCP Python SDK {#mcp-python-sdk}

**El SDK oficial de Python para crear servidores y clientes MCP.**

!!! info "Esta documentación es para v2"
    ¿Vienes de v1? Consulta **[Novedades de v2](whats-new.md)**, la **[Guía de migración](migration.md)** o la **[documentación de v1](https://py.sdk.modelcontextprotocol.io/v1/)**.

## ¿Qué es MCP? {#what-is-mcp}

El [Model Context Protocol](https://modelcontextprotocol.io) te permite crear servidores que exponen datos y funcionalidad a las aplicaciones de LLM de forma segura y estandarizada. Piénsalo como una API web, pero diseñada para las interacciones con LLM. Con este SDK puedes:

* **Crear servidores MCP** que expongan herramientas, recursos y prompts a cualquier host MCP.
* **Crear clientes MCP** que se conecten a cualquier servidor MCP.
* Hablar todos los transportes estándar: stdio, Streamable HTTP y SSE.

## Funcionalidades {#features}

* **Esquemas a partir de anotaciones de tipo.** Escribe [herramientas](servers/tools.md), [recursos](servers/resources.md) y [prompts](servers/prompts.md) como funciones de Python. El SDK genera los esquemas y valida los argumentos.
* **Funciona con cualquier host MCP.** [Conecta tu servidor](get-started/real-host.md) a Claude, Cursor, VS Code y otros. Tu servidor admite la versión actual del protocolo y las [versiones anteriores](run/legacy-clients.md).
* **Local o remoto.** [Ejecuta tu servidor](run/index.md) sobre stdio o Streamable HTTP, o [añádelo a una app de FastAPI o Starlette](run/asgi.md).
* **Un cliente con OAuth.** [Conéctate a cualquier servidor MCP](client/index.md). El [cliente OAuth](client/oauth.md) obtiene, almacena y actualiza los tokens de acceso por ti.
* **Listo para producción.** Exige [autorización](run/authorization.md), traza las solicitudes con [OpenTelemetry](run/opentelemetry.md) y [ejecuta varios workers](run/deploy.md).
* **Extensiones.** Añade interfaces interactivas con [MCP Apps](advanced/apps.md), sirve [Skills](advanced/skills.md) o [escribe tu propia extensión](advanced/writing-extensions.md).
* **Fácil de probar.** [Llama a tu servidor desde pytest](get-started/testing.md) en memoria, sin subprocesos ni puertos.

El SDK promedia más de 10 millones de descargas al día. Entre los proyectos que lo usan están el [Claude Agent SDK](https://github.com/anthropics/claude-agent-sdk-python), [FastMCP](https://github.com/PrefectHQ/fastmcp), [Google ADK](https://github.com/google/adk-python), el [OpenAI Agents SDK](https://github.com/openai/openai-agents-python) y [Strands Agents](https://github.com/strands-agents/harness-sdk).

Si el SDK te resulta útil, [dale una estrella en GitHub](https://github.com/modelcontextprotocol/python-sdk).

## Requisitos {#requirements}

Python 3.11+.

## Instalación {#installation}

=== "uv"

    ```bash
    uv add "mcp[cli]"
    ```

=== "pip"

    ```bash
    pip install "mcp[cli]"
    ```

El extra `[cli]` te da el comando `mcp`; lo vas a necesitar para desarrollar.
Consulta [Instalación](get-started/installation.md) para saber para qué sirve cada dependencia.

## Ejemplo {#example}

### Créalo {#create-it}

Crea un archivo `server.py`:

```python title="server.py"
--8<-- "docs_src/index/tutorial001.py"
```

Ese es un servidor MCP completo.

Expone una **herramienta**, `add`, y un **recurso** con plantilla, `greeting://{name}`.

### Ejecútalo {#run-it}

```console
uv run mcp dev server.py
```

Esto inicia el servidor y abre el [MCP Inspector](https://github.com/modelcontextprotocol/inspector), una interfaz interactiva para explorarlo. Abre la URL que imprime.

!!! note
    El Inspector es una app de Node.js, así que `mcp dev` necesita `npx` en tu `PATH`.

### Pruébalo {#try-it}

En el Inspector, ve a **Tools** y llama a `add` con `a=1`, `b=2`.

Te devuelve `3`. ✨

El Inspector construyó ese formulario (un campo entero obligatorio para `a` y otro para `b`) a partir de tus anotaciones de tipo. Lo mismo hará Claude, y cualquier otro host MCP.

Ahora ve a **Resources** y lee `greeting://World`:

```text
Hello, World!
```

### Resumen {#recap}

Fíjate de nuevo en lo que **no** escribiste:

* Ningún JSON Schema. `a: int, b: int` *es* el esquema.
* Nada de analizar solicitudes, ni de serialización, ni código de validación.
* Ningún manejo del protocolo.

Escribiste dos funciones de Python con anotaciones de tipo y un docstring. El SDK hace el resto.

## Dónde seguir {#where-to-go-next}

* **[Empieza aquí](get-started/index.md)** te lleva de la instalación a un servidor funcional y probado.
* ¿Estás creando una aplicación que *usa* servidores MCP? Empieza por **[Clientes](client/index.md)**.
* ¿Ya tienes una app de FastAPI o Starlette? **[Añadir a una app existente](run/asgi.md)** monta un servidor MCP dentro de ella.
* ¿Buscas un mensaje de error exacto? **[Solución de problemas](troubleshooting.md)** está organizada por el texto literal.
* ¿Te preguntas qué cambió en v2? **[Novedades de v2](whats-new.md)** es el recorrido de cinco minutos.
* ¿Migras desde v1? Empieza por la **[Guía de migración](migration.md)**.
* ¿Te preguntas qué relación tiene este SDK con FastMCP? Consulta **[MCPServer y FastMCP](fastmcp.md)**.
* ¿Buscas una firma exacta? La **[Referencia de la API](api/mcp/index.md)** se genera a partir del código fuente.
* ¿Lees con un LLM? Esta documentación también se publica en el formato [llms.txt](https://llmstxt.org/):
  [llms.txt](https://py.sdk.modelcontextprotocol.io/llms.txt) es un índice de las páginas, y
  [llms-full.txt](https://py.sdk.modelcontextprotocol.io/llms-full.txt) contiene todas las páginas en un solo archivo.
