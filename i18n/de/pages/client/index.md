---
translation:
  sections: [ebef1e7a0df854f4, b1aa415b6f2db4b9, f8038e1a3b88c92a, c997859861234b17, 0e844597859e4248, 3a97d9195ddcc92e, 1da08c483e59c141, 84702cc6e0a1fd42, 7f12d8f0741608dd, e93eb763aa5b74ef, 8dee7a31c86ffc5c, fbe03c12d8dab140]
  tool: 1
---
# Der Client {#the-client}

Ein **`Client`** ist der Weg, auf dem ein Python-Programm mit einem MCP-Server spricht.

Er ist ein einziges Objekt mit einem einzigen Lebenszyklus: erzeugen, `async with` betreten, Methoden aufrufen. Jedes Verb des Protokolls (die Tools auflisten, eines aufrufen, eine Ressource lesen, einen Prompt rendern) ist eine `async`-Methode darauf, die ein typisiertes Ergebnis zurückgibt.

## Der erste Client {#your-first-client}

Ein Client braucht einen Server, mit dem er sprechen kann. Mit diesem Bookshop verbindet sich jedes Beispiel auf dieser Seite. Speichere ihn als `server.py` und lass ihn über HTTP laufen:

```python title="server.py"
--8<-- "docs_src/client/tutorial001.py"
```

```console
uv run mcp run server.py --transport streamable-http
```

Damit läuft er unter `http://localhost:8000/mcp`. Der Client ist ein eigenes Programm. Speichere ihn als `client.py` und führe in einem zweiten Terminal `python client.py` aus:

```python title="client.py" hl_lines="7-11"
--8<-- "docs_src/client/tutorial001_client.py"
```

* `Client("http://localhost:8000/mcp")` bekommt eine **URL** und verbindet sich deshalb über Streamable HTTP mit dem Server, den du gerade gestartet hast.
* `async with` ist der **Lebenszyklus**. Beim Betreten wird verbunden und ausgehandelt, beim Verlassen getrennt. Es gibt kein `connect()`/`close()`-Paar, und ein `Client` lässt sich nach dem Ende des Blocks nicht wiederverwenden.
* Innerhalb des Blocks liegen die Fakten zur Verbindung bereits als einfache Properties vor.

### Was sich an `Client` übergeben lässt {#what-you-can-pass-to-client}

`Client` nimmt ein positionelles Argument und leitet den Transport aus dessen Typ ab:

* Ein URL-String (`Client("http://localhost:8000/mcp")`): Streamable HTTP, der Transport, hinter dem du deinen Server bereitstellst. Wenn der Server ein Token braucht, füge `auth=` hinzu (siehe **[OAuth](oauth.md)**).
* Ein `StdioServerParameters`: der Befehl, der als lokaler **Subprozess** gestartet wird und mit dem über dessen stdin und stdout gesprochen wird.
* Ein **Transport**: alles, was sich mit `async with ... as (read, write)` verwenden lässt, etwa `streamable_http_client(url, http_client=...)` um deinen eigenen HTTP-Client herum.
* Eine Instanz von `MCPServer` (oder des Low-Level-`Server`): Verbindung **im selben Prozess**, ohne Subprozess und ohne Port. Das ist die Variante für Tests, und **[Testen](../get-started/testing.md)** baut darauf auf.

Alles Übrige auf dieser Seite ist in allen vier Fällen identisch. Header, Subprozesse, HTTP-Timeouts und das `Transport`-Protokoll haben ihre eigene Seite: **[Client-Transporte](transports.md)**.

### Was ein verbundener Client mitbringt {#whats-on-a-connected-client}

Vier schreibgeschützte Properties, die gefüllt sind, sobald du den Block betrittst:

* `client.server_info`: die Identität des Servers oder `None` bei einem Server der 2026er-Generation, der keine meldet (python-sdk-Server tun das standardmäßig). `server_info.name` ist hier `"Bookshop"`, `server_info.version` ist das, was der Server meldet.
* `client.server_capabilities`: was der Server kann (`tools`, `resources`, `prompts`, `completions`, ...). Eine Capability, die der Server nicht hat, ist `None`. Capabilities, für die `ServerCapabilities` kein Feld hat, etwa `events` aus MCP Events, stehen in `client.server_capabilities.model_extra`.
* `client.protocol_version`: die Protokollversion, auf die sich beide Seiten geeinigt haben. Hier ist sie `"2026-07-28"`.
* `client.instructions`: der `instructions=`-String des Servers oder `None`, wenn er keinen gesetzt hat (siehe **[Server-Anweisungen](../servers/tools.md#server-instructions)**).

Eine Protokollversion hast du nie ausgewählt. Standardmäßig sondiert der `Client` den Server und fällt bei älteren auf den klassischen Handshake zurück, sodass ein einziger Client mit Servern jeder Generation funktioniert. Wenn du das steuern musst: Alles Weitere steht in **[Protokollversionen](../protocol-versions.md)**.

!!! tip
    `client.session` ist die darunterliegende `ClientSession`, der Low-Level-Notausgang.
    Für nichts auf dieser Seite wirst du sie brauchen.

## Tools auflisten {#listing-tools}

```python title="client.py" hl_lines="8-13"
--8<-- "docs_src/client/tutorial002.py"
```

`list_tools()` gibt ein `ListToolsResult` zurück; die Tools stehen in `.tools`. Jedes davon ist die vollständige Definition, die ein Host einem Modell übergeben würde. Hier ist das erste:

```python
tool.name          # 'search_books'
tool.title         # 'Search the catalog'
tool.description   # 'Search the catalog by title or author.'
```

und `tool.input_schema` ist das JSON-Schema, das der Server aus den Type Hints der Funktion abgeleitet hat:

```json
{
  "type": "object",
  "properties": {
    "query": {"type": "string"},
    "limit": {"default": 10, "type": "integer"}
  },
  "required": ["query"]
}
```

Dieses Schema ist alles, was eine UI braucht, um ein Argumentformular zu rendern, und alles, was ein Modell braucht, um gültige Argumente zu erzeugen.

Das zweite Tool, `lookup_book`, wurde ohne `title=` registriert, sein `tool.title` ist also `None`.

!!! tip
    `title` ist optional, also muss sich eine UI, die einem Menschen Tools anzeigt, entscheiden: den `title`, wenn es einen gibt,
    sonst den `name`. `from mcp.shared.metadata_utils import get_display_name` macht genau das –
    für Tools, Ressourcen, Ressourcen-Templates und Prompts.

## Ein Tool aufrufen {#calling-a-tool}

`call_tool(name, arguments)` führt das Tool aus und gibt dir ein `CallToolResult` zurück.

```python title="client.py" hl_lines="9-16"
--8<-- "docs_src/client/tutorial003.py"
```

`lookup_book` auf dem Server gibt ein Pydantic-`Book` zurück. Das sieht der Client:

```python
result.content             # [TextContent(type='text', text='{"title":"Dune","author":"Frank Herbert","year":1965}')]
result.structured_content  # {'title': 'Dune', 'author': 'Frank Herbert', 'year': 1965}
result.is_error            # False
```

Ein Rückgabewert, drei Dinge zu lesen. Jedes hat einen anderen Abnehmer.

### `content`: was das Modell liest {#content-what-the-model-reads}

`content` ist eine `list` von **Content-Blöcken**, und ein Content-Block ist eine Union: `TextContent`, `ImageContent`, `AudioContent`, `ResourceLink` oder `EmbeddedResource`. Ein Tool kann mehrere zurückgeben, auch verschiedener Art.

Deshalb grenzt `main` mit `isinstance(block, TextContent)` ein, bevor es `block.text` anfasst. Beachte, dass es kein `.text` außerhalb des `isinstance` gibt: Der Typprüfer lässt das nicht zu, denn `ImageContent` hat `.data`, nicht `.text`. Die Union ist ehrlich darüber, was ein Tool dir schicken darf; dein Code sollte es auch sein.

### `structured_content`: was deine Anwendung liest {#structured_content-what-your-application-reads}

`structured_content` ist der Rückgabewert des Tools als JSON, passend zum deklarierten `output_schema` des Tools. Kein String-Parsing, kein Raten.

Wenn beide vorhanden sind, sagen sie absichtlich zweimal dasselbe: `content` ist für ein Modell, `structured_content` ist für Code. Woher die strukturierte Hälfte kommt und wie du sie steuerst, steht auf der Seite **[Strukturierte Ausgabe](../servers/structured-output.md)**.

`call_tool` prüft, ob `structured_content` zum `output_schema` passt, und löst andernfalls einen `RuntimeError` aus. Wenn du das Tool noch nicht aufgelistet hast, sendet die Methode einen `tools/list`-Request, um das Schema abzurufen.

Um die Prüfung und diesen Request zu überspringen, verwende `Client(url, validate_tool_results=False)`. Das ist nützlich, wenn das Schema eines Servers nicht mehr aktuell ist oder wenn du Ergebnisse nur weiterreichst.

### `is_error`: ob das Tool fehlgeschlagen ist {#is_error-whether-the-tool-failed}

Ein Tool, das eine Exception auslöst, löst in deinem Client **keine** aus. Es kommt als gewöhnliches Ergebnis mit `is_error=True` zurück.

!!! check
    Frag `lookup_book` nach `"Solaris"` (einem Titel, der nicht im Katalog steht), und die Funktion löst
    `ToolError` aus. Der Aufruf kehrt trotzdem normal zurück:

    ```python
    result.is_error            # True
    result.content             # [TextContent(type='text', text="Error executing tool lookup_book: No book titled 'Solaris' in the catalog.")]
    result.structured_content  # None
    ```

    Die Meldung des `ToolError` ist in `content` gelandet, wo das **Modell** sie lesen und es erneut versuchen kann. Das
    ist Absicht: Ein Tool-Fehler ist Teil des Gesprächs, kein Absturz. (Wäre das Tool mit einer
    anderen Exception abgestürzt, stünde in `content` nur `Error executing tool lookup_book`.) Sieh dir immer
    `is_error` an, bevor du `structured_content` vertraust.

!!! warning
    `is_error=True` deckt mehr ab als dein eigenes `raise`. Frag nach einem Tool, das der Server gar nicht hat
    (`call_tool("does_not_exist", {})`), und nichts wird ausgelöst. Du bekommst dieselbe Form zurück,
    `is_error=True` mit `Unknown tool: does_not_exist` in `content`. Eine `Client`-Methode löst
    `MCPError` aus, wenn der Server mit einem JSON-RPC-**Fehler** statt eines Ergebnisses antwortet, und
    **[Fehler behandeln](../servers/handling-errors.md)** erklärt, wann ein Server welches davon erzeugt.

## Ressourcen {#resources}

Die Ressourcen-Verben kommen paarweise: zwei Wege zum Auflisten, einer zum Lesen.

```python title="client.py" hl_lines="9-18"
--8<-- "docs_src/client/tutorial004.py"
```

* `list_resources()` gibt die **konkreten** Ressourcen zurück, die mit festem URI. Hier: `['catalog://genres']`.
* `list_resource_templates()` gibt die **parametrisierten** zurück. Hier: `['catalog://genres/{genre}']`. Es sind zwei verschiedene Listen, weil ein Template erst lesbar ist, wenn du es ausfüllst.
* `read_resource(uri)` nimmt einen URI als einfachen `str` und funktioniert mit beiden: Übergib `"catalog://genres/poetry"`, und der Server ordnet ihn dem Template zu.

`read_resource` gibt `contents` zurück, eine Liste aus `TextResourceContents` oder `BlobResourceContents`. Dieselbe Idee wie beim Tool-Content: mit `isinstance` eingrenzen, dann `.text` (oder `.blob`) lesen.

Ein Client kann sich auch mitteilen lassen, wann sich eine Ressource ändert. Auf Verbindungen der 2025er-Generation geschieht das über `subscribe_resource(uri)` / `unsubscribe_resource(uri)` – ein Methodenpaar, das `MCPServer` nicht implementiert, sodass der Request auf der 2026-07-28-Leitung (wo es diese Verben nicht mehr gibt) mit `-32601`, *Method not found*, beantwortet wird. Der Ersatz in 2026 ist ein `subscriptions/listen`-Stream, den `MCPServer` *sehr wohl* bedient – `server_capabilities.resources.subscribe` ist dort `True` –, und wie du ihn mit `client.listen(...)` konsumierst, steht auf der Seite **[Abonnements](subscriptions.md)** in diesem Abschnitt.

## Prompts {#prompts}

```python title="client.py" hl_lines="8-13"
--8<-- "docs_src/client/tutorial005.py"
```

`list_prompts()` sagt dir, was der Server anbietet und was jeder Prompt braucht:

```python
prompt.name        # 'recommend'
prompt.title       # 'Recommend a book'
prompt.arguments   # [PromptArgument(name='genre', required=True)]
```

`get_prompt(name, arguments)` rendert ihn. Das Argument-Dict ist `str -> str`: Prompt-Argumente sind immer Strings. Das Ergebnis ist `messages`, eine Liste von `PromptMessage`, jeweils mit einer `role` und einem `content`-Block:

```python
message.role     # 'user'
message.content  # TextContent(type='text', text='Recommend one poetry book from the catalog and say why.')
```

Ein Host reicht diese Nachrichten direkt an das Modell weiter. Das ist das ganze Feature.

## Vervollständigungen {#completions}

Ein Server mit einem Handler für Vervollständigungen kann Argumente von Prompts und Ressourcen-Templates automatisch vervollständigen, während die Person tippt.

```python title="client.py" hl_lines="9-13"
--8<-- "docs_src/client/tutorial006.py"
```

* `ref` sagt, *welchen* Prompt oder welches Template du ausfüllst: eine `PromptReference` oder eine `ResourceTemplateReference`.
* `argument` ist `{"name": ..., "value": ...}`: das Argument und das, was die Person bisher getippt hat.

Die Antwort steht in `result.completion.values`. Tippe `"p"`, und der Server liefert `['poetry']`. Die Serverseite, und wie ein Handler die *anderen*, bereits ausgefüllten Argumente nutzt, um seine Vorschläge einzugrenzen, steht auf der Seite **[Vervollständigungen](../servers/completions.md)**.

## Paginierung {#pagination}

Jede `list_*`-Methode nimmt ein Keyword-Argument `cursor=`, und jedes Ergebnis trägt einen `next_cursor`. Wenn `next_cursor` `None` ist, hast du alles.

```python title="client.py" hl_lines="7-15"
--8<-- "docs_src/client/tutorial007.py"
```

`list_all_tools` ist gegenüber jedem Server korrekt. `MCPServer` gibt alles auf einer Seite zurück, also ist `next_cursor` `None` und die Schleife läuft einmal – deshalb schreibt der meiste Code sie nie. Server, die wirklich paginieren, und die Regeln, denen Cursor gehorchen, stehen in **[Paginierung](../advanced/pagination.md)**.

## Timeouts {#timeouts}

Standardmäßig hat ein Aufruf **kein Zeitlimit**. Wenn ein Tool hängt, wartet `call_tool` immer weiter.

Setze ein Limit mit `read_timeout_seconds`:

```python title="client.py" hl_lines="8 10 15"
--8<-- "docs_src/client/tutorial008.py"
```

* Am `Client` legt der Wert fest, wie lange jeder Request auf seine Response wartet. Hier sind es `30` Sekunden.
* Bei `call_tool` ersetzt er dieses Limit für einen einzelnen Aufruf. Die Suche bekommt `120`.
* Läuft die Zeit ab, löst der Aufruf `RequestTimeoutError` mit einer Meldung wie `Request 'tools/call' timed out` aus. Der Client bleibt nutzbar.

Fortschrittsbenachrichtigungen setzen den Timeout nicht zurück. Wähle ihn also lang genug für den ganzen Aufruf.

Bei einem Timeout bricht der Client außerdem den Request ab, das Tool kann aber trotzdem zu Ende laufen. Sei also vorsichtig, wenn du ein Tool erneut aufrufst, das etwas verändert. **[Abbruch](../handlers/cancellation.md)** erklärt, was auf dem Server passiert.

!!! info
    Der HTTP-Client hat einen eigenen Lese-Timeout: 300 Sekunden, wenn du eine URL übergibst. Er beginnt jedes Mal von vorn,
    wenn der Server Daten sendet, auch bei Keep-alives. Wenn dein Server unter Umständen noch länger nichts sendet,
    erhöhe auch `timeout=` an **[deinem eigenen `httpx2.AsyncClient`](transports.md#bring-your-own-httpx2asyncclient)**.

## Timeout-, Verbindungs- und Session-Fehler {#timeout-connection-and-session-errors}

`RequestTimeoutError` ist eine von drei Exceptions, die du alle aus `mcp` importierst und die dir sagen, was mit dem Request passiert ist:

* `RequestTimeoutError`: `read_timeout_seconds` ist abgelaufen. Du kannst den Client weiterverwenden.
* `ConnectionClosedError`: Ein stdio-Server hat sich beendet oder ein offener SSE-Stream ist zu Ende gegangen, bevor die Response ankam. Auf Wunsch bekommst du diese Exception auch bei anderen [Netzwerkfehlern](#network-errors).
* `SessionNotFoundError`: Der Server kennt deine Session nicht mehr (nur HTTP-Verbindungen der 2025er-Generation haben eine), meist weil er neu gestartet wurde oder die Session abgelaufen ist. Verlasse den `async with`-Block und baue die Verbindung mit einem neuen `Client` auf.

Alle drei sind Unterklassen von `MCPError`, fange sie also zuerst ab.

Prüfe die **Klasse** der Exception, nicht `error.code`. Ein Server kann dieselben Codes für eigene Fehler verwenden, und die kommen als einfacher `MCPError` an.

!!! warning
    Das Tool kann auch dann gelaufen sein, wenn du keine Response bekommen hast. Versuche einen Aufruf nur dann erneut, wenn er sich gefahrlos wiederholen lässt.

### Netzwerkfehler {#network-errors}

Bei Streamable HTTP schließt eine abgerissene oder abgelehnte Verbindung den **ganzen Client**, es sei denn, der Server hatte schon begonnen, seine Response zu streamen. Der Fehler von `httpx2` selbst verlässt den `async with`-Block in einer `ExceptionGroup`. Fange ihn also außerhalb des Blocks mit `except* httpx2.TransportError` ab.

Damit bei einem Netzwerkfehler nur der betroffene Aufruf fehlschlägt, übergib `keep_open_on_network_error=True`:

```python title="client.py" hl_lines="10 15"
--8<-- "docs_src/client/tutorial009.py"
```

* Der Aufruf löst `ConnectionClosedError` aus, mit dem `httpx2`-Fehler als `__cause__`.
* Der Client bleibt offen. Andere Aufrufe laufen weiter, und du kannst neue starten.
* Nichts wird erneut versucht. Wenn der Client das Ergebnis eines [Callbacks](callbacks.md) nicht senden kann, wartet der Server weiter darauf. Setze also auch einen [Timeout](#timeouts).
* Scheitert der Verbindungsaufbau, löst `async with` weiterhin eine Exception aus. Fange sie mit `except* ConnectionClosedError` ab.

Wenn du [den Transport selbst erzeugst](transports.md#bring-your-own-httpx2asyncclient), übergib das Keyword-Argument stattdessen an `streamable_http_client`.

## In Tests {#in-tests}

Jede `client.py` auf dieser Seite hat `server.py` über HTTP erreicht. In einem Test überspringst du das Netzwerk und übergibst `Client` das Server-Objekt selbst: `from server import mcp`, dann `Client(mcp)`. Kein Prozess, kein Port, und jede Methode von oben funktioniert genauso.

Dafür gibt es ein eigenes Konstruktor-Flag: `Client(mcp, raise_exceptions=True)`. Es wirkt nur auf Verbindungen im selben Prozess, und **[Testen](../get-started/testing.md)** ist die Seite, die es erklärt und das ganze Muster darum herum aufbaut.

## Zusammenfassung {#recap}

* `Client(x)` verbindet sich über Streamable HTTP mit einem URL-String, startet für ein `StdioServerParameters` einen Subprozess, betritt einen Transport direkt und nimmt in Tests das Server-Objekt selbst.
* `async with` ist der ganze Lebenszyklus. Darin sind `server_capabilities` und `protocol_version` bereits gefüllt; `server_info` und `instructions` ebenfalls, wenn der Server sie liefert.
* `list_tools()` gibt dir für jedes Tool `name`, `title`, `description` und `input_schema`.
* `call_tool()` gibt `content` für das Modell, `structured_content` für deinen Code und `is_error` zurück. Ein Tool, das eine Exception auslöst, ist ein Ergebnis, keine Exception.
* `content` ist eine Union von Blocktypen; grenze mit `isinstance` ein, bevor du liest.
* `list_resources` / `list_resource_templates` / `read_resource`, `list_prompts` / `get_prompt` und `complete` runden die Verben ab.
* Jede `list_*`-Methode nimmt `cursor=`; iteriere, bis `next_cursor` `None` ist.
* Ein Aufruf hat kein Zeitlimit, bis du `read_timeout_seconds` setzt – am `Client` oder bei einem einzelnen `call_tool`.
* `RequestTimeoutError`, `ConnectionClosedError` und `SessionNotFoundError` sind Unterklassen von `MCPError`, fange sie also vor `MCPError` ab.
* Mit `keep_open_on_network_error=True` lässt ein Netzwerkfehler einen einzelnen Aufruf fehlschlagen, statt den Client zu schließen.

Was ein Server vom *Client* anfordern kann und wie du darauf antwortest, steht in **[Client-Callbacks](callbacks.md)**.
