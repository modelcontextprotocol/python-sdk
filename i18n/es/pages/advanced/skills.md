---
translation:
  sections: [2722d5d7fb74790d, d54f1177c87ab916, 91e9c95830abf522, 42d9894749a7519f, 441ff7210ee07748, 000a1780e3e47260, 9fa6b74cc452c232, be92559917b06ef6]
  tool: 1
---
# Skills {#skills}

Un **skill** es un directorio de instrucciones que le enseña a un agente a hacer una tarea concreta. El agente ve su nombre y su descripción desde el principio, y lee el resto solo cuando lo necesita.

La [extensión Skills](https://modelcontextprotocol.io/extensions/skills/overview) permite que el servidor distribuya skills junto a las herramientas que describen.

!!! warning
    La API de Skills es **provisional** y puede cambiar en una versión menor 2.x. La extensión está en
    [beta](https://modelcontextprotocol.io/extensions/overview#extension-lifecycle), así que su
    especificación todavía puede incorporar cambios incompatibles.

Instala el extra `skills`, que añade un analizador de YAML:

```bash
uv add "mcp[cli,skills]"
```

Si un **[host inicia tu servidor](../get-started/real-host.md)**, este se ejecuta fuera del entorno del proyecto, así que añade `--with pyyaml` al comando `uv run` o `mcp install`.

## Servir un skill {#serving-a-skill}

El servidor de tu librería tiene herramientas para consultar un pedido y solicitar un reembolso. El agente también necesita tu política de devoluciones y los pasos que debe seguir, que son demasiado largos para la descripción de una herramienta. Ponlos en un skill, en su propio directorio:

```text
server.py
skills/
└── refunds/
    ├── SKILL.md
    └── references/
        └── policy.md
```

`SKILL.md` sigue el formato [Agent Skills](https://agentskills.io/). Su **frontmatter** YAML tiene un campo `name`, que debe coincidir con el nombre del directorio, y un campo `description`:

```markdown title="skills/refunds/SKILL.md"
--8<-- "docs_src/skills/skills/refunds/SKILL.md"
```

Escribe tu política de devoluciones en `references/policy.md` y luego pasa el directorio `skills/` a `Skills`:

```python title="server.py" hl_lines="6"
--8<-- "docs_src/skills/tutorial001.py"
```

* Todo directorio con un `SKILL.md` es un skill, a cualquier profundidad. Para cargar skills desde más de una ruta, escribe `Skills(first, second)`.
* Cada archivo de un skill se convierte en un recurso, como `skill://refunds/references/policy.md`. Los archivos ocultos como `.env` se omiten, y un enlace simbólico lanza `ValueError` por defecto.
* Los archivos se leen una sola vez, al arrancar. Reinicia el servidor para que se aplique un cambio.

Un skill no válido impide que el servidor arranque, y el error te dice qué corregir:

```text
ValueError: refunds/SKILL.md: name must be 'refunds', to match its directory
```

## Escribir un skill en Python {#writing-a-skill-in-python}

Para construir un skill a partir de tu código o tus datos, crea un objeto `SkillDefinition` y pásalo a `Skills`. El SDK escribe el `SKILL.md`, con `instructions` como cuerpo.

Este skill le indica al agente cómo escribir tu archivo de importación de inventario. Generar el JSON Schema del archivo a partir de la clase `Book` mantiene ambos sincronizados:

```python title="server.py" hl_lines="17-26 28"
--8<-- "docs_src/skills/tutorial002.py"
```

* `files` asocia la ruta de cada archivo auxiliar con su texto o sus bytes.
* Para definir otros campos del frontmatter, pasa `frontmatter={"license": "MIT"}` a `SkillDefinition`.
* Para servir a la vez un directorio y una lista de definiciones, escribe `Skills(directory, *definitions)`.
* Si ya tienes el texto de un `SKILL.md`, pasa un diccionario en su lugar: `Skills({"refunds/SKILL.md": text})`.

## Usar skills en tu agente {#using-skills-in-your-agent}

Si estás creando el agente, tienes que decirle al modelo qué skills existen y darle una herramienta que los lea.

### Listar los skills en el prompt de sistema {#listing-skills-in-the-system-prompt}

Registra la extensión `SkillsClientExtension` y pon la descripción de cada skill en el prompt de sistema:

```python title="client.py" hl_lines="10 15-16"
--8<-- "docs_src/skills/tutorial001_client.py"
```

Inicia el servidor de **[Servir un skill](#serving-a-skill)** con `uv run mcp run server.py --transport streamable-http` y luego ejecuta `client.py`:

```text
The Bookshop MCP server has these skills. To use one, call read_skill with its URI.
- refunds (skill://refunds/SKILL.md): Handle a refund. Use when a customer wants to return a book.
```

`client.extension(SkillsClientExtension)` tiene tres métodos para encontrar los skills y sus archivos:

* `list_skills()` obtiene todas las páginas y omite los skills no válidos. Cada `Skill` es una **entrada**: el frontmatter del skill, más el tamaño y el hash SHA-256 de cada archivo. No se descarga ningún archivo.
* `get_skill(uri)` obtiene una entrada por la URI de su `SKILL.md`, aunque el servidor no la incluya en el listado.
* `read_directory(uri)` lista un directorio, como `skill://refunds/references`, en los servidores que lo admiten.

Los tres lanzan `ValueError` si la respuesta está mal formada o el servidor no admite Skills. Para comprobar si admite Skills, usa `SkillsClientExtension.identifier in (client.server_capabilities.extensions or {})`.

### Permitir que el modelo lea un skill {#letting-the-model-read-a-skill}

Escribe la herramienta `read_skill` con el método `read_file` de la extensión:

```python title="skill_reader.py" hl_lines="19"
--8<-- "docs_src/skills/tutorial002_client.py"
```

Dentro del bloque `async with` de `client.py`, crea `SkillReader(client)` y dale su método `read_skill` al modelo como herramienta. Cuando un cliente de la librería pide un reembolso, el modelo llama a `read_skill` para obtener las instrucciones y luego otra vez para obtener `references/policy.md`.

`read_file` **verifica** cada archivo antes de devolverlo. Comprueba que el archivo figura en la entrada y compara su tamaño y su hash con los de la entrada. En el caso de `SKILL.md`, compara también el frontmatter. Si falla alguna comprobación, recibes un `SkillVerificationError`.

Un skill puede cambiar en el servidor, así que `read_skill` obtiene la entrada actual cada vez que el modelo lee `SKILL.md` y coteja los demás archivos con esa entrada. Si tus usuarios aprueban los skills, vuelve a preguntarles cuando cambie `skill.resources`.

* `file.content` contiene los bytes sin procesar, para archivos como las imágenes.
* Un skill cuyo `resources` es `"dynamic"` no tiene hashes, así que `read_file` lanza `SkillVerificationError` a menos que pases `allow_dynamic=True`.
* Para comprobar bytes que ya tienes, como una copia en caché, llama a `verify_file(skill, path, content)`, de `mcp.extensions.skills.client`.
* Para archivos de más de 1 MB aproximadamente, puede que tengas que aumentar `max_sse_event_size` en el **[transporte](../client/transports.md)**.

!!! warning "Los skills son datos de entrada no confiables"
    Un hash que coincide demuestra que un archivo es el que describió el servidor, no que sea seguro. Dile
    al modelo de qué servidor proviene un skill y pregunta al usuario antes de ejecutar los scripts del skill o de aplicar
    su `allowed-tools`. Lee las
    [consideraciones de seguridad](https://modelcontextprotocol.io/extensions/skills/overview#security-considerations)
    de la extensión antes de crear un host.

## En el Server de bajo nivel {#on-the-low-level-server}

Registra la misma extensión en un **[Server de bajo nivel](low-level-server.md)** con `apply_extensions`:

```python title="server.py" hl_lines="7"
--8<-- "docs_src/skills/tutorial003.py"
```

Si el servidor tiene sus propios handlers de recursos, estos siguen sirviendo los recursos que no son archivos de skills.

## Distintos skills para distintos usuarios {#different-skills-for-different-users}

Los clientes de la librería y el personal usan el mismo servidor, pero solo el personal debería ver el skill para aplicar descuentos.

`Skills(directory)` es la forma abreviada de `Skills(SkillCatalog(directory))`. Un **catálogo** guarda en memoria un conjunto de skills y sus archivos.

Para elegir un catálogo en cada solicitud, pasa una función asíncrona como `get_catalog`. Una vez que añades **[Autorización](../run/authorization.md)** a este servidor, quienes llaman con el scope `staff` reciben skills adicionales:

```python title="server.py" hl_lines="12-14 17"
--8<-- "docs_src/skills/tutorial004.py"
```

Quien llama solo puede listar y leer los skills del catálogo que devuelves. Para no darle ningún skill, devuelve un `SkillCatalog()` vacío.

También puedes usar `get_catalog` para actualizar los skills sin reiniciar: construye un catálogo nuevo cuando cambien los archivos y devuélvelo.

## Escribir tus propios handlers {#writing-your-own-handlers}

Si los skills no caben en memoria o su contenido se genera en cada lectura, pasa handlers con `Skills(list_skills=..., get_skill=...)`. Cada uno es una función asíncrona que recibe `(ctx, params)` y devuelve un `ListSkillsResult` o un `GetSkillResult`, de `mcp.extensions.skills.types`.

* Registra los archivos como recursos por tu cuenta. Comprueba el acceso también en el handler de recursos, porque omitir un skill del listado no le impide a nadie leerlo.
* Construye cada entrada con `Skill(uri=..., frontmatter=..., resources=...)`. `resources` lista todos los archivos, o es `"dynamic"` cuando el contenido no tiene un hash estable.
* `get_skill` debe devolver una entrada para cada skill que pueda usar quien llama, incluso si `list_skills` lo omite.
* Pasa también `read_directory=` para que los clientes puedan listar directorios. Si ese handler lee del disco, construye la ruta con `mcp.shared.path_security.safe_join`.
* Define `ttl_ms` en un resultado para que los clientes puedan guardarlo en caché. Usa `cache_scope="public"` solo cuando el resultado sea igual para todos los usuarios.

## Resumen {#recap}

* `Skills(directory)` sirve un directorio de skills, en `MCPServer` o en un `Server` de bajo nivel.
* `Skills(SkillDefinition(...))` sirve un skill escrito en Python.
* `Skills(get_catalog=...)` elige los skills para cada solicitud.
* `Skills(list_skills=..., get_skill=...)` te permite responder a cada solicitud por tu cuenta.
* `client.extension(SkillsClientExtension)` lista los skills de un servidor, y su método `read_file` descarga y verifica un archivo.
