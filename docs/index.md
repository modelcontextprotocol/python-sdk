# MCP Python SDK

**The official Python SDK for building MCP servers and clients.**

!!! info "These docs are for v2"
    Coming from v1? See **[What's new in v2](whats-new.md)**, the **[Migration Guide](migration.md)** or the **[v1 docs](https://py.sdk.modelcontextprotocol.io/v1/)**.

## What is MCP?

The [Model Context Protocol](https://modelcontextprotocol.io) lets you build servers that expose data and functionality to LLM applications in a secure, standardized way. Think of it like a web API, but designed for LLM interactions. With this SDK you can:

* **Build MCP servers** that expose tools, resources, and prompts to any MCP host.
* **Build MCP clients** that connect to any MCP server.
* Speak every standard transport: stdio, Streamable HTTP, and SSE.

## Features

* **Schemas from type hints.** Write [tools](servers/tools.md), [resources](servers/resources.md) and [prompts](servers/prompts.md) as Python functions. The SDK generates the schemas and validates the arguments.
* **Works with any MCP host.** [Connect your server](get-started/real-host.md) to Claude, Cursor, VS Code and others. Your server supports the current protocol version and [earlier versions](run/legacy-clients.md).
* **Local or remote.** [Run your server](run/index.md) over stdio or Streamable HTTP, or [add it to a FastAPI or Starlette app](run/asgi.md).
* **A client with OAuth.** [Connect to any MCP server](client/index.md). The [OAuth client](client/oauth.md) gets, stores and refreshes access tokens for you.
* **Ready for production.** Require [authorization](run/authorization.md), trace requests with [OpenTelemetry](run/opentelemetry.md) and [run multiple workers](run/deploy.md).
* **Extensions.** Add interactive UIs with [MCP Apps](advanced/apps.md), serve [Skills](advanced/skills.md) or [write your own extension](advanced/writing-extensions.md).
* **Easy to test.** [Call your server from pytest](get-started/testing.md) in memory, with no subprocess or port.

The SDK averages more than 10 million downloads a day. Projects that use it include the [Claude Agent SDK](https://github.com/anthropics/claude-agent-sdk-python), [FastMCP](https://github.com/PrefectHQ/fastmcp), [Google ADK](https://github.com/google/adk-python), the [OpenAI Agents SDK](https://github.com/openai/openai-agents-python) and [Strands Agents](https://github.com/strands-agents/harness-sdk).

If you find the SDK useful, please [star it on GitHub](https://github.com/modelcontextprotocol/python-sdk).

## Requirements

Python 3.11+.

## Installation

=== "uv"

    ```bash
    uv add "mcp[cli]"
    ```

=== "pip"

    ```bash
    pip install "mcp[cli]"
    ```

The `[cli]` extra gives you the `mcp` command; you'll want it for development.
See [Installation](get-started/installation.md) for what each dependency is for.

## Example

### Create it

Create a file `server.py`:

```python title="server.py"
--8<-- "docs_src/index/tutorial001.py"
```

That's a complete MCP server.

It exposes one **tool**, `add`, and one templated **resource**, `greeting://{name}`.

### Run it

```console
uv run mcp dev server.py
```

This starts your server and opens the [MCP Inspector](https://github.com/modelcontextprotocol/inspector), an interactive UI for poking at it. Open the URL it prints.

!!! note
    The Inspector is a Node.js app, so `mcp dev` needs `npx` on your `PATH`.

### Try it

In the Inspector, go to **Tools** and call `add` with `a=1`, `b=2`.

You get `3` back. ✨

The Inspector built that form (a required integer field for `a`, another for `b`) from your type hints. So will Claude, and every other MCP host.

Now go to **Resources** and read `greeting://World`:

```text
Hello, World!
```

### Recap

Look again at what you did **not** write:

* No JSON Schema. `a: int, b: int` *is* the schema.
* No request parsing, no serialization, no validation code.
* No protocol handling at all.

You wrote two Python functions with type hints and a docstring. The SDK does the rest.

## Where to go next

* **[Get started](get-started/index.md)** takes you from install to a working, tested server.
* Building an application that *uses* MCP servers? Start with **[Clients](client/index.md)**.
* Already have a FastAPI or Starlette app? **[Add to an existing app](run/asgi.md)** mounts an MCP server inside it.
* Hunting an exact error message? **[Troubleshooting](troubleshooting.md)** is keyed by the verbatim text.
* Wondering what changed in v2? **[What's new in v2](whats-new.md)** is the five-minute tour.
* Migrating from v1? Start with the **[Migration Guide](migration.md)**.
* Wondering how this SDK relates to FastMCP? See **[MCPServer and FastMCP](fastmcp.md)**.
* Hunting for an exact signature? The **[API Reference](api/mcp/index.md)** is generated from the source.
* Reading with an LLM? This documentation is also published in the [llms.txt](https://llmstxt.org/) format:
  [llms.txt](https://py.sdk.modelcontextprotocol.io/llms.txt) is an index of the pages, and
  [llms-full.txt](https://py.sdk.modelcontextprotocol.io/llms-full.txt) contains every page in a single file.
