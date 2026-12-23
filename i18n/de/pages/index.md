---
translation:
  sections: [e81da19630149750, 8ecdd311dd3a1cb2, 32662ab4ec7acd30, 683a41491a442156, a07f3f5b151ab746, bf6e476b712930c0, 6de30c69c075f6ce]
  tool: 1
---
# MCP Python SDK {#mcp-python-sdk}

**Das offizielle Python-SDK zum Entwickeln von MCP-Servern und -Clients.**

!!! info "Diese Dokumentation beschreibt v2"
    Du kommst von v1? Siehe **[Neu in v2](whats-new.md)**, den **[Migrationsleitfaden](migration.md)** oder die **[v1-Docs](https://py.sdk.modelcontextprotocol.io/v1/)**.

## Was ist MCP? {#what-is-mcp}

Mit dem [Model Context Protocol](https://modelcontextprotocol.io) baust du Server, die Daten und Funktionen auf sichere, standardisierte Weise für LLM-Anwendungen bereitstellen. Stell es dir wie eine Web-API vor, nur auf LLM-Interaktionen zugeschnitten. Mit diesem SDK kannst du:

* **MCP-Server bauen**, die Tools, Ressourcen und Prompts für jeden MCP-Host bereitstellen.
* **MCP-Clients bauen**, die sich mit jedem MCP-Server verbinden.
* Jeden Standard-Transport sprechen: stdio, Streamable HTTP und SSE.

## Features {#features}

* **Schemas aus Type Hints.** Schreibe [Tools](servers/tools.md), [Ressourcen](servers/resources.md) und [Prompts](servers/prompts.md) als Python-Funktionen. Das SDK erzeugt die Schemas und validiert die Argumente.
* **Funktioniert mit jedem MCP-Host.** [Verbinde deinen Server](get-started/real-host.md) mit Claude, Cursor, VS Code und anderen. Dein Server unterstützt die aktuelle Protokollversion und [frühere Versionen](run/legacy-clients.md).
* **Lokal oder remote.** [Betreibe deinen Server](run/index.md) über stdio oder Streamable HTTP, oder [binde ihn in eine FastAPI- oder Starlette-App ein](run/asgi.md).
* **Ein Client mit OAuth.** [Verbinde dich mit jedem MCP-Server](client/index.md). Der [OAuth-Client](client/oauth.md) holt, speichert und erneuert die Access Tokens für dich.
* **Produktionsreif.** Verlange [Autorisierung](run/authorization.md), verfolge Requests mit [OpenTelemetry](run/opentelemetry.md) und [betreibe mehrere Worker](run/deploy.md).
* **Erweiterungen.** Ergänze interaktive Oberflächen mit [MCP Apps](advanced/apps.md), biete [Skills](advanced/skills.md) an oder [schreibe deine eigene Erweiterung](advanced/writing-extensions.md).
* **Leicht zu testen.** [Rufe deinen Server aus pytest heraus](get-started/testing.md) im Speicher auf – ohne Subprozess und ohne Port.

Das SDK kommt im Schnitt auf mehr als 10 Millionen Downloads pro Tag. Zu den Projekten, die es einsetzen, gehören das [Claude Agent SDK](https://github.com/anthropics/claude-agent-sdk-python), [FastMCP](https://github.com/PrefectHQ/fastmcp), das [Google ADK](https://github.com/google/adk-python), das [OpenAI Agents SDK](https://github.com/openai/openai-agents-python) und [Strands Agents](https://github.com/strands-agents/harness-sdk).

Wenn dir das SDK nützlich ist, [gib ihm bitte einen Stern auf GitHub](https://github.com/modelcontextprotocol/python-sdk).

## Voraussetzungen {#requirements}

Python 3.11+.

## Installation {#installation}

=== "uv"

    ```bash
    uv add "mcp[cli]"
    ```

=== "pip"

    ```bash
    pip install "mcp[cli]"
    ```

Das Extra `[cli]` bringt den Befehl `mcp` mit; den brauchst du für die Entwicklung.
Wofür die einzelnen Abhängigkeiten da sind, steht unter [Installation](get-started/installation.md).

## Beispiel {#example}

### Erstellen {#create-it}

Lege eine Datei `server.py` an:

```python title="server.py"
--8<-- "docs_src/index/tutorial001.py"
```

Das ist ein vollständiger MCP-Server.

Er bietet ein **Tool** an, `add`, und eine **Ressource** mit Template, `greeting://{name}`.

### Starten {#run-it}

```console
uv run mcp dev server.py
```

Das startet deinen Server und öffnet den [MCP Inspector](https://github.com/modelcontextprotocol/inspector), eine interaktive Oberfläche, mit der du ihn erkunden kannst. Öffne die URL, die er ausgibt.

!!! note
    Der Inspector ist eine Node.js-App, deshalb braucht `mcp dev` `npx` auf deinem `PATH`.

### Ausprobieren {#try-it}

Gehe im Inspector zu **Tools** und rufe `add` mit `a=1`, `b=2` auf.

Du bekommst `3` zurück. ✨

Dieses Formular (ein Pflichtfeld vom Typ Integer für `a`, ein weiteres für `b`) hat der Inspector aus deinen Type Hints gebaut. Claude macht das genauso, und jeder andere MCP-Host auch.

Gehe jetzt zu **Resources** und lies `greeting://World`:

```text
Hello, World!
```

### Zusammenfassung {#recap}

Sieh dir noch einmal an, was du **nicht** geschrieben hast:

* Kein JSON Schema. `a: int, b: int` *ist* das Schema.
* Kein Parsen von Requests, keine Serialisierung, kein Validierungscode.
* Keinerlei Protokollbehandlung.

Du hast zwei Python-Funktionen mit Type Hints und einem Docstring geschrieben. Den Rest erledigt das SDK.

## Wie es weitergeht {#where-to-go-next}

* **[Einstieg](get-started/index.md)** führt dich von der Installation zu einem funktionierenden, getesteten Server.
* Du baust eine Anwendung, die MCP-Server *nutzt*? Beginne mit **[Clients](client/index.md)**.
* Du hast schon eine FastAPI- oder Starlette-App? **[In eine bestehende App einbinden](run/asgi.md)** hängt einen MCP-Server darin ein.
* Du suchst eine bestimmte Fehlermeldung? **[Fehlerbehebung](troubleshooting.md)** ist nach dem wörtlichen Text geordnet.
* Du fragst dich, was sich in v2 geändert hat? **[Neu in v2](whats-new.md)** ist die Fünf-Minuten-Tour.
* Du migrierst von v1? Beginne mit dem **[Migrationsleitfaden](migration.md)**.
* Du fragst dich, wie dieses SDK mit FastMCP zusammenhängt? Siehe **[MCPServer und FastMCP](fastmcp.md)**.
* Du suchst eine genaue Signatur? Die **[API-Referenz](api/mcp/index.md)** wird aus dem Quellcode generiert.
* Du liest mit einem LLM? Diese Dokumentation wird auch im Format [llms.txt](https://llmstxt.org/) veröffentlicht:
  [llms.txt](https://py.sdk.modelcontextprotocol.io/llms.txt) ist ein Index der Seiten, und
  [llms-full.txt](https://py.sdk.modelcontextprotocol.io/llms-full.txt) enthält alle Seiten in einer einzigen Datei.
