# Using extensions

An **extension** adds an optional feature to MCP. The feature works when both the server and the client support it.

The SDK includes three extensions, and you can install others as Python packages:

* **[Skills](skills.md)** lets a server give an agent instructions for a task, such as handling a refund.
* **[MCP Apps](apps.md)** lets a tool show the user an interactive HTML interface.
* **[File transfer](files.md)** lets a tool take files from the client and return files to it.

Extensions are off by default. To enable one, pass it in `extensions=[...]` when you create your server or client.

The examples on this page use Skills, which needs the `skills` extra:

```bash
uv add "mcp[cli,skills]"
```

## On a server {#using-an-extension}

Create the extension and pass it to `MCPServer`:

```python title="server.py" hl_lines="3 6"
--8<-- "docs_src/skills/tutorial001.py"
```

Each extension takes its own arguments. `Skills` takes the directory that contains your skills. Create a skill there:

```markdown title="skills/refunds/SKILL.md"
---
name: refunds
description: Handle a refund. Use when a customer wants to return a book.
---

Call `get_order`. If the book arrived in the last 30 days, call `request_refund`.
```

Enabling the extension changes two things:

* The server handles new requests. For example, Skills adds a request that lists the server's skills.
* The server lists the extension in its **capabilities**, which tell clients what the server supports.

A client that doesn't support Skills can still connect and call the tools.

## On a client {#using-a-client-extension}

The client uses a different class from the server. For Skills, it is `SkillsClientExtension`:

```python title="client.py" hl_lines="4 8-10"
--8<-- "docs_src/extensions/skills_client.py"
```

* `extensions=[SkillsClientExtension()]` enables the extension. The client tells the server that it supports Skills.
* `client.extension(SkillsClientExtension)` finds the extension that you enabled, and returns the object that sends its requests: here,
  a `SkillsClient`. It works only inside the `async with` block.
* `skills.list_skills()` asks the server for its skills.

Start the server:

```console
uv run mcp run server.py --transport streamable-http
```

Then run `uv run client.py` in a second terminal:

```text
refunds: Handle a refund. Use when a customer wants to return a book.
```

### Checking that a server supports an extension

Every extension has an **identifier**, such as `io.modelcontextprotocol/skills`. If you connect to servers that you
don't control, look for the identifier in the server's capabilities before you use the extension:

```python
def supports_skills(client: Client) -> bool:
    extensions = client.server_capabilities.extensions or {}
    return "io.modelcontextprotocol/skills" in extensions
```

### Extensions without a client class

MCP Apps has no client class, because your own code displays the HTML. To tell the server that your client supports
MCP Apps, use `advertise()`. It takes the identifier and any settings that the extension's specification requires, and
returns an extension to pass to `Client`:

```python
from mcp import Client
from mcp.client import advertise

apps = advertise("io.modelcontextprotocol/ui", {"mimeTypes": ["text/html;profile=mcp-app"]})
client = Client("http://localhost:8000/mcp", extensions=[apps])
```

## On the low-level Server

**[The low-level Server](low-level-server.md)** has no `extensions` argument. Call `apply_extensions` once, with all of
your extensions, before the server starts:

```python title="server.py" hl_lines="7"
--8<-- "docs_src/skills/tutorial003.py"
```

An extension that adds tools, such as MCP Apps, works only on `MCPServer`.

## Before you enable an extension {#what-an-extension-cannot-do}

An extension runs in your process. It can read and change requests and results, even after your own
**[middleware](middleware.md)** has checked them, so enable only extensions that you trust.

`client.extension()` and `apply_extensions` are [provisional](extension-points.md#provisional-apis), which means they
may change in a 2.x minor release.

## Writing your own

<span id="the-identifier"></span><span id="contributing-tools"></span><span id="serving-your-own-methods"></span>
<span id="the-client-side"></span><span id="intercepting-toolscall"></span><span id="extension-verbs"></span>
<span id="writing-a-client-extension"></span>
To add your own feature to MCP, see **[Writing an extension](writing-extensions.md)**.

## Recap

* Pass extensions in `extensions=[...]` to `MCPServer` or `Client`. For the low-level `Server`, call `apply_extensions`.
* `client.extension(...)` returns the object that sends an extension's requests.
* `client.server_capabilities.extensions` tells you which extensions a server supports.
