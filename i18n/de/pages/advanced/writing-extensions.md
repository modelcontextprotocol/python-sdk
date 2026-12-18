---
translation:
  sections: [2467763d5c1fe5f1, 6846b4ff55185c2b, 2df3fddd59cb6482, d9b83c73a342726c, f8f071199d8e912d, 106db03ce4844544, c57e35de58b660e3, c2a5c28dc7042b60, 68258173e450a061, c1c5b2037b15ebcd, 67ff79c54c6663c7, 5f181fec18761bd0, 59765abbae95f912, ad754ae768a84e7e]
  tool: 1
---
# Eine Erweiterung schreiben {#writing-an-extension}

Eine **Erweiterung** fügt ein Feature hinzu, das MCP nicht hat, etwa eine neue Art von Request. Diese Seite zeigt, wie du
eine schreibst. Wie du eine vorhandene aktivierst, steht in **[Erweiterungen verwenden](extensions.md)**.

Eine Erweiterung funktioniert nur, wenn auch der **Host** (das Programm, mit dem die Person spricht und das den Client ausführt) sie unterstützt.
Die meisten Features brauchen keine Erweiterung:

| Ziel | Mittel der Wahl |
| --- | --- |
| Das Modell etwas tun lassen | Ein **[Tool](../servers/tools.md)** |
| Dem Host etwas zum Lesen geben | Eine **[Ressource](../servers/resources.md)** |
| Requests loggen, begrenzen oder ablehnen | Middleware im **[Server](middleware.md)** oder im **[Client](../client/middleware.md)** |
| Einen Request oder zusätzliche Daten hinzufügen, auf die sich viele Server und Hosts einigen | Eine Erweiterung |

!!! warning
    Die meisten APIs auf dieser Seite sind [vorläufig](extension-points.md#provisional-apis) und können sich in einem
    Minor-Release von 2.x ändern.

## Funktionsweise einer Erweiterung {#how-an-extension-works}

Du schreibst eine Unterklasse von `Extension` und **überschreibst** einige ihrer Methoden. Übergibt jemand deine Erweiterung an
`MCPServer(extensions=[...])`, ruft das SDK diese Methoden auf, um herauszufinden, was es dem Server hinzufügen soll. Du rufst sie nie
selbst auf.

Die Methoden der Basisklasse fügen nichts hinzu. Überschreibe also nur die, die du brauchst:

| Überschreiben | Rückgabewert | Aufruf durch das SDK |
| --- | --- | --- |
| [`methods()`](#your-first-extension) | Neue Requests und ihre Handler | Beim Erzeugen des Servers |
| [`settings()`](#sending-settings-to-clients) | Ein Dict, das Clients lesen können | Beim Erzeugen des Servers |
| [`middleware_layers()`](#changing-existing-requests-and-results) | Zusätzliche Middleware | Beim Erzeugen des Servers |
| [`tools()`, `resources()`](#adding-tools-and-fixed-resources) | Zusätzliche Tools und Ressourcen | Beim Erzeugen des Servers |
| [`extension_lifespan()`](#sharing-an-http-client-or-a-database-pool) | Ein asynchroner Kontextmanager | Beim Start des Servers |

Der Client hat mit [`ClientExtension`](#writing-a-client-extension) eine eigene Basisklasse, die genauso funktioniert.

## Deine erste Erweiterung {#your-first-extension}

Angenommen, dein Host zeigt Ressourcen an und soll einen Speichern-Button bekommen. MCP hat einen Request, der eine Ressource liest, aber
keinen, der eine schreibt. Ein Tool passt nicht, weil auch das Modell es aufrufen könnte.

Also fügst du einen neuen Request hinzu: `com.example/editing/save`. In MCP heißt der Name eines Requests **Methode**. Daher haben `Method`
und `methods()` ihre Namen.

### Die Erweiterung schreiben {#write-the-extension}

```python title="mcp_editing.py" hl_lines="15 19 24-25 32-35"
--8<-- "docs_src/extensions/mcp_editing.py"
```

Es gibt vier Teile:

1. **`SAVE` beschreibt den Request.** Ein `Method`-Objekt enthält den Namen des Requests, das Pydantic-Modell für seine Parameter und das
   Pydantic-Modell für sein Ergebnis. Sowohl der Server als auch der Client verwenden es.
2. **`identifier` ist der eindeutige Name der Erweiterung.** Nimm eine Domain, die dir gehört, in umgekehrter Schreibweise, dann einen Schrägstrich und einen Namen. Beginne
   den Namen jedes Requests mit dieser Kennung.
3. **`handle_save` ist der Handler**, also die `async`-Funktion, die der Server aufruft, wenn der Request eintrifft. Der Handler erhält
   einen `ServerRequestContext` (eine Low-Level-Variante des `Context` eines Tools) und die Parameter. Er gibt das Ergebnis zurück oder
   löst `MCPError` aus, um mit einem Fehler zu antworten.
4. **`methods()` ist die überschriebene Methode, die dem Server deinen Handler übergibt.** `SAVE.server_binding(self.handle_save)` liefert ein
   `MethodBinding`, eine Dataclass, die `SAVE` und `self.handle_save` enthält. Der Server registriert jedes `MethodBinding`, das
   `methods()` zurückgibt. Von da an ruft er `handle_save` immer auf, wenn ein `SAVE`-Request eintrifft.

### Die Erweiterung einem Server hinzufügen {#add-it-to-a-server}

```python title="server.py" hl_lines="1 7"
--8<-- "docs_src/extensions/tutorial001.py"
```

`MCPServer(...)` ruft deine Methode `methods()` auf und registriert den Handler. Außerdem landet dein `identifier` in den
**Capabilities** des Servers, die Clients mitteilen, was der Server unterstützt.

### Den Request senden {#send-the-request}

Übergib das `Method`-Objekt und seine Parameter an `client.request()`. Der Client braucht dafür kein `extensions=[...]`:

```python title="client.py" hl_lines="9"
--8<-- "docs_src/extensions/tutorial001_client.py"
```

Lege die drei Dateien in dasselbe Verzeichnis und starte den Server:

```console
uv run mcp run server.py --transport streamable-http
```

Führe dann in einem zweiten Terminal `uv run client.py` aus:

```text
Saved. The previous text was: Open 9 to 5.
```

Der Client hat einen `com.example/editing/save`-Request gesendet. Der Server hat die Parameter gegen `SaveParams` validiert und
`handle_save` aufgerufen, und `client.request()` hat das `SaveResult` des Handlers zurückgegeben.

!!! warning
    Jeder verbundene Client kann diesen Request senden. Prüfe auf einem echten Server im Handler
    [das Access-Token der aufrufenden Seite](../run/authorization.md#the-callers-identity).

Das ist eine vollständige Erweiterung. Der Rest dieser Seite behandelt optionale Features. Lies also nur die Abschnitte, die du brauchst.

## Einstellungen an Clients senden {#sending-settings-to-clients}

Die **Einstellungen** einer Erweiterung sind ein Dict, das der Server an Clients sendet. Angenommen, der Host muss wissen, welche Ressourcen sich
bearbeiten lassen. Um sie aufzulisten, überschreibe `settings()` in der [Klasse `Editing`](#write-the-extension):

```python
# Overrides Extension.settings().
def settings(self) -> dict[str, list[str]]:
    return {"uris": list(self.documents)}
```

Das SDK ruft `settings()` einmal auf und legt das Dict unter deiner Kennung in den Capabilities des Servers ab. Ein verbundener
Client kann es lesen:

```python
print(client.server_capabilities.extensions)
# {'com.example/editing': {'uris': ['shop://hours']}}
```

## Eine Client-Erweiterung schreiben {#writing-a-client-extension}

`client.request()` kann deinen Request auch ohne `ClientExtension` senden. Schreibe eine, um anderen beim Entwickeln eine einfachere API zu bieten, um
Servern mitzuteilen, dass der Client dein Feature unterstützt, oder um das Verhalten des Clients zu ändern.

Leite eine Klasse von `ClientExtension` ab, gib ihr denselben `identifier` wie der Klasse für den Server und definiere die Methoden, die du brauchst:

| Definieren | Rückgabewert | Aufruf durch das SDK |
| --- | --- | --- |
| [`bind(client)`](#adding-a-client-api) | Ein Objekt, das deine Requests sendet | Beim ersten `client.extension()` |
| [`settings()`](#checking-that-a-client-has-your-extension) | Ein Dict, das Server lesen können | Beim Erzeugen des Clients |
| [`middleware_layers()`](#on-the-client) | Zusätzliche Middleware | Beim Erzeugen des Clients |
| [`notifications()`](#from-the-server-to-the-client) | Benachrichtigungen und ihre Handler | Beim Erzeugen des Clients |
| [`claims()`](#handling-a-new-type-of-tool-result) | Neue Ergebnistypen und ihre Handler | Beim Erzeugen des Clients |

### Eine Client-API hinzufügen {#adding-a-client-api}

Wer deine Erweiterung einsetzt, schreibt lieber `editor.save(uri, text)`, als einen Request zusammenzubauen. Definiere `save` in einer
gewöhnlichen Klasse und gib in `bind()` eine Instanz davon zurück:

```python title="mcp_editing_client.py" hl_lines="18-20"
--8<-- "docs_src/extensions/mcp_editing_client.py"
```

Ein Host verwendet die Erweiterung so:

```python
async def main() -> None:
    async with Client("http://localhost:8000/mcp", extensions=[EditingClientExtension()]) as client:
        editor = client.extension(EditingClientExtension)
        await editor.save("shop://hours", "Open 9 to 8.")
```

`client.extension(EditingClientExtension)` ruft deine Methode `bind()` mit dem verbundenen Client auf und gibt zurück, was `bind()` geliefert hat: den
`Editor`.

Es gibt zwei Klassen, weil `EditingClientExtension()` erzeugt wird, bevor der Client existiert, und `Editor` den Client braucht, um
Requests zu senden.

### Prüfen, ob ein Client deine Erweiterung hat {#checking-that-a-client-has-your-extension}

Ein Client sendet die Kennungen seiner Erweiterungen an den Server. Diese Funktion gibt `True` zurück, wenn deine darunter ist.
Rufe sie in einem Request-Handler auf:

```python
from mcp.types import ClientCapabilities


def supports_editing(ctx: ServerRequestContext) -> bool:
    wanted = ClientCapabilities(extensions={"com.example/editing": {}})
    return ctx.session.check_client_capability(wanted)
```

Um Clients ohne die Erweiterung abzulehnen, rufe stattdessen `require_client_extension(ctx, "com.example/editing")` auf. Die Funktion löst
bei solchen Clients `MCPError` aus. Importiere sie aus `mcp.server.mcpserver`.

Das Dict aus der Methode `settings()` des Clients steht unter deiner Kennung in `ctx.session.client_capabilities.extensions`.

## Vorhandene Requests und Ergebnisse ändern {#changing-existing-requests-and-results}

`methods()` fügt nur neue Requests und Benachrichtigungen hinzu. Um einen Request zu ändern, den MCP schon hat, etwa `tools/call`,
verwende **Middleware**: Code, der vor und nach jedem Request läuft. Überschreibe `middleware_layers()` und gib eine Liste mit
Middleware zurück. Das SDK fügt sie dann
[nach der eigenen Middleware des Servers oder Clients](extension-points.md#middleware-order) ein.

Angenommen, Tools kosten Credits und jeder Server soll die Kosten auf dieselbe Weise melden, damit Hosts der jeweiligen Person zeigen können, was
sie ausgegeben hat.

### Auf dem Server {#on-the-server}

Diese Erweiterung schreibt die Kosten bei jedem Ergebnis in `_meta`, das Feld, das MCP für zusätzliche Daten vorsieht:

```python title="mcp_costs.py" hl_lines="16-20 29-31"
--8<-- "docs_src/extensions/mcp_costs.py"
```

* `AddCost` ist die **[Middleware](middleware.md)**. Die Basisklasse `MethodMiddleware` hat Methoden, die du
  für bestimmte Requests überschreibst. Der Server ruft `on_call_tool` bei jedem Tool-Aufruf auf.
* `call_next(ctx, params)` führt das Tool aus und gibt dessen Ergebnis zurück. `result.meta` ist das Feld `_meta`.
* `Costs` ist die Erweiterung. In `middleware_layers()` gibt sie ein `AddCost`-Objekt zurück, und der Server installiert es.
  `ExtensionMiddleware` ist der Type Hint für die Elemente dieser Liste.

Mit `extensions=[Costs({"translate": 5})]` meldet ein Server 5 Credits für jeden Aufruf seines Tools `translate`.

Wenn dein Code nur vor und nach Tool-Aufrufen laufen muss, kannst du stattdessen die Methode
`Extension.intercept_tool_call(params, ctx, call_next)` überschreiben, die nicht vorläufig ist. Darin führt `await call_next(ctx)` das
Tool aus und gibt dessen Ergebnis zurück.

### Auf dem Client {#on-the-client}

Diese Erweiterung summiert die Kosten:

```python title="mcp_costs_client.py" hl_lines="12-15 17-19"
--8<-- "docs_src/extensions/mcp_costs_client.py"
```

**[Client-Middleware](../client/middleware.md)** ist eine Funktion, die beliebig heißen kann. Der Client ruft `add_to_total`
für jede Nachricht auf, die er sendet. `call_next` sendet die Nachricht und gibt das Ergebnis als Dict zurück.

Der Host speichert die Erweiterung in einer Variablen, damit er die Summe auslesen kann:

```python
async def main() -> None:
    costs = CostTracker()
    async with Client("http://localhost:8000/mcp", extensions=[costs]) as client:
        await client.call_tool("translate", {"title": "Dune"})
        await client.call_tool("translate", {"title": "Emma"})
    print(costs.total)  # 10
```

Fügst du Client-Middleware hinzu, [schaltet das den Standard-Cache des Clients ab](../client/middleware.md#caching).

## Benachrichtigungen senden {#sending-notifications}

Eine **Benachrichtigung** ist eine Nachricht, auf die keine Response folgt. Um eine zu beschreiben, erzeuge ein `Method`-Objekt ohne Ergebnismodell.

### Vom Client zum Server {#from-the-client-to-the-server}

Dein Host zeigt bei jedem Tool-Ergebnis Buttons für Daumen hoch und Daumen runter, und wer einen Server entwickelt, möchte diese Bewertungen bekommen. Der Server
behandelt eine Benachrichtigung genauso wie einen Request, nur gibt der Handler nichts zurück:

```python title="mcp_feedback.py" hl_lines="15 21-22"
--8<-- "docs_src/extensions/mcp_feedback.py"
```

Der Host sendet sie mit `client.notify()`:

```python
async def on_thumbs_down(client: Client, tool: str) -> None:
    await client.notify(RATED, Rating(tool=tool, helpful=False))
```

### Vom Server zum Client {#from-the-server-to-the-client}

Ein Server will die Person am Host während eines Tool-Aufrufs warnen, dass ihre Credits knapp werden. Um diese Benachrichtigung zu empfangen,
überschreibe `notifications()` in einer Client-Erweiterung:

```python title="mcp_billing.py" hl_lines="19-21"
--8<-- "docs_src/extensions/mcp_billing.py"
```

`LOW_BALANCE.client_binding(self.show_warning)` liefert ein `NotificationBinding`, eine Dataclass, die den
Namen der Benachrichtigung, ihr Parametermodell und deinen Handler enthält. Der Client ruft `show_warning` immer auf, wenn diese Benachrichtigung
eintrifft.

Der Server sendet die Benachrichtigung mit `ctx.session.notify()`, hier aus einem Tool:

```python
from mcp.server.mcpserver import Context


@mcp.tool()
async def translate(title: str, ctx: Context) -> str:
    """Translate a book."""
    await ctx.session.notify(LOW_BALANCE, Balance(credits=3))
    return f"Translated {title}."
```

Ein Server, der [mit `json_response=True` läuft](../run/index.md), verwirft diese Benachrichtigungen.

## Einen HTTP-Client oder Datenbank-Pool gemeinsam nutzen {#sharing-an-http-client-or-a-database-pool}

Sollen deine Handler einen HTTP-Client oder Datenbank-Pool gemeinsam nutzen, überschreibe `extension_lifespan()`. Der Code vor `yield`
läuft beim Start des Servers, der Rest beim Beenden.

Diese Version der [Erweiterung für Bewertungen](#from-the-client-to-the-server) sendet jede Bewertung an einen Analysedienst:

```python title="mcp_analytics.py" hl_lines="16-20 23"
--8<-- "docs_src/extensions/mcp_analytics.py"
```

`ctx.extension_state(self)` gibt den Wert zurück, den du per yield geliefert hast. Speichere diesen Wert nicht in `self`, denn manche Transporte
führen `extension_lifespan()` für jeden MCP-Client separat aus.

## Tools und feste Ressourcen hinzufügen {#adding-tools-and-fixed-resources}

Eine Erweiterung hat keinen Zugriff auf den `MCPServer` und kann deshalb `@mcp.tool()` nicht verwenden. Überschreibe stattdessen `tools()`. Damit
das Modell einen Preis prüfen kann, bevor es Credits ausgibt, ergänze Folgendes in der [Klasse `Costs`](#on-the-server):

```python
def get_price(self, tool: str) -> int:
    """Look up how many credits a tool costs."""
    return self.prices.get(tool, 0)


# Overrides Extension.tools().
def tools(self) -> list[ToolBinding]:
    return [ToolBinding(self.get_price)]
```

Ein `ToolBinding` enthält eine Funktion. Der Server fügt diese Funktion als Tool hinzu, so wie es `@mcp.tool()` tun würde.

Um Ressourcen hinzuzufügen, überschreibe `resources()` und gib eine Liste von `ResourceBinding`-Objekten zurück. Jedes enthält eine
**[Ressource](../servers/resources.md)** als Objekt, etwa eine `TextResource`. Importiere `ToolBinding` und `ResourceBinding` aus
`mcp.server.extension`.

## Veränderliche Ressourcen ausliefern {#serving-resources-that-change}

Das SDK ruft `resources()` nur einmal auf. Wenn deine Erweiterung Ressourcen erzeugt, während der Server läuft, leite sie stattdessen von
`ResourceProvider` ab. Das ist eine `Extension` mit einer weiteren Methode zum Überschreiben: `read_resource()`. Der Server
ruft sie jedes Mal auf, wenn ein Client eine Ressource liest.

Mit dieser Erweiterung kann ein Host frühere Versionen einer Ressource anzeigen. Dazu fügt sie einen Request hinzu, der den URI jeder Version auflistet,
und der Host liest eine Version mit `client.read_resource()`:

```python title="mcp_history.py" hl_lines="19 39-45"
--8<-- "docs_src/extensions/mcp_history.py"
```

* Gib `None` zurück, wenn ein URI nicht zu deinen gehört. Der Server sucht die Ressource dann wie gewohnt.
* Diese Ressourcen erscheinen nur dann in `client.list_resources()`, wenn du auch `list_resources()` überschreibst.
* Jeder Client kann sie lesen. Wenn deine privat sind, prüfe in `read_resource()`, von wem der Aufruf kommt.

## Einen neuen Typ von Tool-Ergebnis behandeln {#handling-a-new-type-of-tool-result}

Angenommen, ein Server antwortet auf einen langsamen Tool-Aufruf mit einer Job-ID statt mit dem Ergebnis des Tools, wie es die offizielle
[Tasks-Erweiterung](https://modelcontextprotocol.io/extensions/tasks/overview) tut. `client.call_tool()` soll nun
auf den Job warten und das eigentliche Ergebnis zurückgeben. In diesem Abschnitt geht es nur um den Client.

Das Feld `resultType` eines Ergebnisses gibt dessen Typ an, und der Client lehnt Typen ab, die er nicht kennt. Um
einen Typ zu **beanspruchen**, ihn also von deiner Erweiterung behandeln zu lassen, überschreibe `claims()` in einer Client-Erweiterung:

```python title="mcp_jobs.py" hl_lines="11 38-40"
--8<-- "docs_src/extensions/mcp_jobs.py"
```

* Ein `ResultClaim` enthält einen Ergebnistyp, dessen Modell und eine aufzurufende Funktion. Hat ein Tool-Ergebnis den Typ
  `com.example/job`, parst der Client es als `JobStarted` und übergibt es an `wait`.
* `wait` sendet `GET_JOB`-Requests, bis der Job fertig ist. `ctx.session.request()` funktioniert wie `client.request()`, und
  `ctx.read_timeout_seconds` ist das Timeout, das der Host an `client.call_tool()` übergeben hat.
* `client.call_tool()` gibt das Ergebnis von `wait` zurück.

Neue Ergebnistypen setzen die Protokollversion 2026-07-28 oder neuer voraus.

## Abhängigkeiten deklarieren {#declaring-dependencies}

Wenn deine Erweiterung ein Feature von MCP oder eine andere Erweiterung braucht, gib das mit zwei Klassenattributen an. Diese Erweiterung zum
Bearbeiten von Skills braucht Ressourcen und die Erweiterung **[Skills](skills.md)**:

```python
class SkillEditing(Extension):
    identifier = "com.example/skill-editing"
    requires_capabilities = ["resources"]
    requires_extensions = ["io.modelcontextprotocol/skills"]
```

Fehlt dem Server eine Abhängigkeit, löst er beim Start `RuntimeError` aus. Bei einer `ClientExtension` listen dieselben
Attribute auf, was der Client selbst haben muss, etwa `"elicitation"`.

## Eine Erweiterung veröffentlichen {#publishing-an-extension}

Eine Erweiterung ist ein gewöhnliches Python-Paket. Lege die Server- und Client-Klassen darin ab und deklariere die SDK-Versionen, die
es unterstützt:

```toml title="pyproject.toml"
[project]
name = "mcp-editing"
version = "1.0.0"
dependencies = ["mcp>=2.4,<2.5"]
```

Erlaube nur die Minor-Versionen, die du getestet hast, denn [vorläufige APIs](extension-points.md#provisional-apis) können
sich von einer zur nächsten ändern.

Du musst deine Kennung nirgends registrieren. Das Präfix `io.modelcontextprotocol/` ist für
[offizielle Erweiterungen](https://modelcontextprotocol.io/extensions/overview) reserviert.

## Zusammenfassung {#recap}

* Leite für den Server eine Klasse von `Extension` und für den Client eine von `ClientExtension` ab und gib beiden denselben `identifier`.
* Überschreibe nur, was du brauchst. Das SDK ruft deine überschriebenen Methoden auf, um herauszufinden, was es hinzufügen soll.
* Ein `Method`-Objekt beschreibt einen neuen Request oder eine neue Benachrichtigung. `server_binding()` verknüpft es mit einem Handler zu einem `MethodBinding`,
  das du in `methods()` zurückgibst.
* Der Client sendet einen Request mit `client.request()` und eine Benachrichtigung mit `client.notify()`.
