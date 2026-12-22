---
translation:
  sections: [d3263b27556c70c3, 015d349b2dda83ce, 6e562895b0edf3a0, 23baab78107ff2e3, 79f5223a8739e511, 51848ceb46f5050b, 9a1b13e1f60d8a8a]
  tool: 1
---
# Erweiterungen verwenden {#using-extensions}

Eine **Erweiterung** ergänzt MCP um ein optionales Feature. Das Feature funktioniert, wenn sowohl der Server als auch der Client es unterstützen.

Das SDK enthält zwei Erweiterungen, weitere kannst du als Python-Pakete installieren:

* Mit **[Skills](skills.md)** kann ein Server einem Agenten Anweisungen für eine Aufgabe geben, etwa für die Abwicklung einer Rückerstattung.
* Mit **[MCP Apps](apps.md)** kann ein Tool der Person am Host eine interaktive HTML-Oberfläche anzeigen.

Erweiterungen sind standardmäßig deaktiviert. Um eine zu aktivieren, übergib sie in `extensions=[...]`, wenn du den Server oder Client erzeugst.

Die Beispiele auf dieser Seite verwenden Skills. Dafür brauchst du das Extra `skills`:

```bash
uv add "mcp[cli,skills]"
```

## Auf einem Server {#using-an-extension}

Erzeuge die Erweiterung und übergib sie an `MCPServer`:

```python title="server.py" hl_lines="3 6"
--8<-- "docs_src/skills/tutorial001.py"
```

Jede Erweiterung hat ihre eigenen Argumente. `Skills` erwartet das Verzeichnis, in dem deine Skills liegen. Lege dort einen Skill an:

```markdown title="skills/refunds/SKILL.md"
---
name: refunds
description: Handle a refund. Use when a customer wants to return a book.
---

Call `get_order`. If the book arrived in the last 30 days, call `request_refund`.
```

Wenn du die Erweiterung aktivierst, ändern sich zwei Dinge:

* Der Server verarbeitet neue Requests. Skills fügt zum Beispiel einen Request hinzu, der die Skills des Servers auflistet.
* Der Server führt die Erweiterung in seinen **Capabilities** auf. Daran erkennen Clients, was der Server unterstützt.

Ein Client, der Skills nicht unterstützt, kann sich trotzdem verbinden und die Tools aufrufen.

## Auf einem Client {#using-a-client-extension}

Der Client verwendet eine andere Klasse als der Server. Für Skills ist das `SkillsClientExtension`:

```python title="client.py" hl_lines="4 8-10"
--8<-- "docs_src/extensions/skills_client.py"
```

* `extensions=[SkillsClientExtension()]` aktiviert die Erweiterung. Der Client teilt dem Server mit, dass er Skills unterstützt.
* `client.extension(SkillsClientExtension)` findet die Erweiterung, die du aktiviert hast, und gibt das Objekt zurück, das ihre Requests sendet: hier
  einen `SkillsClient`. Das funktioniert nur innerhalb des `async with`-Blocks.
* `skills.list_skills()` fragt den Server nach seinen Skills.

Starte den Server:

```console
uv run mcp run server.py --transport streamable-http
```

Führe dann in einem zweiten Terminal `uv run client.py` aus:

```text
refunds: Handle a refund. Use when a customer wants to return a book.
```

### Prüfen, ob ein Server eine Erweiterung unterstützt {#checking-that-a-server-supports-an-extension}

Jede Erweiterung hat eine **Kennung**, etwa `io.modelcontextprotocol/skills`. Wenn du dich mit Servern verbindest, über die du
keine Kontrolle hast, suche in den Capabilities des Servers nach der Kennung, bevor du die Erweiterung verwendest:

```python
def supports_skills(client: Client) -> bool:
    extensions = client.server_capabilities.extensions or {}
    return "io.modelcontextprotocol/skills" in extensions
```

### Erweiterungen ohne Client-Klasse {#extensions-without-a-client-class}

MCP Apps hat keine Client-Klasse, weil dein eigener Code das HTML anzeigt. Um dem Server mitzuteilen, dass dein Client
MCP Apps unterstützt, verwende `advertise()`. Die Funktion erwartet die Kennung und alle Einstellungen, die die Spezifikation der Erweiterung verlangt, und
gibt eine Erweiterung zurück, die du an `Client` übergibst:

```python
from mcp import Client
from mcp.client import advertise

apps = advertise("io.modelcontextprotocol/ui", {"mimeTypes": ["text/html;profile=mcp-app"]})
client = Client("http://localhost:8000/mcp", extensions=[apps])
```

## Auf dem Low-Level-Server {#on-the-low-level-server}

**[Der Low-Level-Server](low-level-server.md)** hat kein Argument `extensions`. Rufe `apply_extensions` einmal mit all
deinen Erweiterungen auf, bevor der Server startet:

```python title="server.py" hl_lines="7"
--8<-- "docs_src/skills/tutorial003.py"
```

Eine Erweiterung, die Tools hinzufügt, etwa MCP Apps, funktioniert nur mit `MCPServer`.

## Vor dem Aktivieren einer Erweiterung {#what-an-extension-cannot-do}

Eine Erweiterung läuft in deinem Prozess. Sie kann Requests und Ergebnisse lesen und ändern, auch nachdem deine eigene
**[Middleware](middleware.md)** sie geprüft hat. Aktiviere deshalb nur Erweiterungen, denen du vertraust.

`client.extension()` und `apply_extensions` sind [vorläufig](extension-points.md#provisional-apis), das heißt, sie
können sich in einem Minor-Release von 2.x ändern.

## Eine eigene Erweiterung schreiben {#writing-your-own}

<span id="the-identifier"></span><span id="contributing-tools"></span><span id="serving-your-own-methods"></span>
<span id="the-client-side"></span><span id="intercepting-toolscall"></span><span id="extension-verbs"></span>
<span id="writing-a-client-extension"></span>
Wie du MCP um ein eigenes Feature ergänzt, steht in **[Eine Erweiterung schreiben](writing-extensions.md)**.

## Zusammenfassung {#recap}

* Übergib Erweiterungen in `extensions=[...]` an `MCPServer` oder `Client`. Rufe für den Low-Level-`Server` die Funktion `apply_extensions` auf.
* `client.extension(...)` gibt das Objekt zurück, das die Requests einer Erweiterung sendet.
* `client.server_capabilities.extensions` zeigt dir, welche Erweiterungen ein Server unterstützt.
