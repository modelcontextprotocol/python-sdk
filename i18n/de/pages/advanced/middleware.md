---
translation:
  sections: [0cca7ca283e95b40, 59b883c1363f6d63, 812b414557fb0c35, 6859e3451a3d025a, a7bfc888bd48be8f, dec1de370098f8d0, c26345c1fea6dad5, a71241e595dae604, e2e37abf718ac775]
  tool: 1
---
# Middleware {#middleware}

Eine **Middleware** ist eine einzelne async-Funktion, die jede Nachricht umschließt, die dein Server empfängt.

Du schreibst sie als `async (ctx, call_next)` und hängst sie an `server.middleware` an.
Um eine einzelne Methode mit typisierten Params und Ergebnissen zu umschließen, [leite eine Klasse von `MethodMiddleware` ab](#showing-different-tools-to-different-users).
Für Clients siehe **[Client-Middleware](../client/middleware.md)**.

!!! warning
    Die Middleware-Liste ist im Quellcode als **provisorisch** markiert: Signatur und Semantik können
    sich in einem 2.x-Minor-Release ändern.

`MCPServer` nimmt die Liste bei der Konstruktion entgegen (`MCPServer(name, middleware=[...])`) und stellt
sie als `mcp.middleware` bereit; der Low-Level-`Server` stellt dieselbe Liste als `server.middleware`
bereit. Einige der Beispiele verwenden den Low-Level-`Server`; wenn `Server(name, on_call_tool=...)` neu
für dich ist, lies zuerst **[Der Low-Level-Server](low-level-server.md)**.

## Eine Timing-Middleware {#a-timing-middleware}

Ein Server, ein Tool, eine Middleware, die loggt, wie lange jede Nachricht gedauert hat:

```python title="server.py" hl_lines="39-45 49"
--8<-- "docs_src/middleware/tutorial001.py"
```

* `ctx` ist derselbe `ServerRequestContext`, den deine Handler erhalten. `ctx.method` ist der rohe
  Methoden-String; `ctx.params` sind die rohen Params, **vor** jeder Validierung.
* `call_next(ctx)` führt den Rest der Kette aus: Validierung, die Handler-Suche, deinen Handler.
  Gib zurück, was es zurückgegeben hat, und die Response bleibt unverändert.
* Das `try`/`finally` ist Absicht: Ein Handler, der eine Exception auslöst, wird trotzdem gemessen,
  denn der Fehlschlag erreicht deine Middleware als Exception aus `call_next`.
* `server.middleware.append(...)` registriert sie. Die Liste läuft von außen nach innen, also ist
  `middleware[0]` diejenige, die am nächsten an der Leitung sitzt.

### Ausprobieren {#try-it}

Verbinde einen Client, liste die Tools auf, rufe eines auf. Dein Log hat **drei** Zeilen:

```text
server/discover took 18.3 ms
tools/list took 0.1 ms
tools/call took 0.1 ms
```

Du hast zwei Aufrufe gemacht und drei Zeilen bekommen. Die erste ist `server/discover`: der Request,
den der Client zum Aufbau der Verbindung geschickt hat, bevor du irgendetwas angefordert hast.

Genau darum geht es. Middleware umschließt **jede** eingehende Nachricht:

* Den Verbindungsaufbau: `server/discover`, oder `initialize` und `notifications/initialized`
  in einer Legacy-Session.
* Jeden Request und jede Benachrichtigung, die den Server erreichen. Bei einer Benachrichtigung gilt
  `ctx.request_id is None`, `call_next(ctx)` gibt `None` zurück, und was immer du zurückgibst, wird
  verworfen. (Über Streamable HTTP erreicht eine Benachrichtigung in der Revision `2026-07-28` den Server
  nur, wenn sie als [`Method`](writing-extensions.md#sending-notifications) registriert ist.)
* Sogar eine Methode, für die der Server keinen Handler hat: `call_next` wirft den
  `MCPError(-32601, "Method not found")` *durch* deine Middleware hindurch auf dem Weg zum Client.

## Eine Obergrenze für gleichzeitige Aufrufe {#a-concurrency-cap}

Eine Middleware muss `call_next(ctx)` nicht aufrufen. Wirf stattdessen einen `MCPError`, und diese eine
Nachricht wird **abgelehnt**: Die Verbindung bleibt bestehen, und die nächste Nachricht geht durch.

Angenommen, jede Suche belegt eine Verbindung aus einem Pool von vier. Diese Middleware lässt vier
Tool-Aufrufe gleichzeitig laufen und lehnt den fünften ab:

```python title="server.py" hl_lines="15-16 40-55 59"
--8<-- "docs_src/middleware/tutorial002.py"
```

* Gezählt wird nur `tools/call`. Der Server beantwortet `server/discover` und `tools/list` also
  weiter, während er Tool-Aufrufe ablehnt.
* MCP definiert keinen Fehlercode für „Server ausgelastet“, also ist `SERVER_BUSY` ein eigener Code
  dieses Servers.
* Das Ablehnen sagt dem Client sofort, dass der Server überlastet ist. Wenn du Aufrufer lieber warten
  lässt, umschließe stattdessen `call_next(ctx)` mit einem `anyio.CapacityLimiter`.

Ein geworfener `MCPError` geht an die Client-Anwendung, nicht an das Modell. Soll das Modell die
Meldung lesen, gib stattdessen ein Tool-Ergebnis mit `is_error=True` zurück: Das ist **Antworten**,
weiter unten.

## Verschiedenen Personen verschiedene Tools zeigen {#showing-different-tools-to-different-users}

Angenommen, Kundschaft und Personal nutzen denselben Server, aber nur das Personal sollte `restock` sehen oder aufrufen können.

Leite von der Klasse `MethodMiddleware` ab, die für jede Methode einen **Hook** mit typisierten Params und Ergebnissen hat. Diese
beiden Hooks suchen im [Access-Token](../run/authorization.md#the-callers-identity) des Aufrufers
nach dem Scope `staff`:

```python title="server.py" hl_lines="18 25-28 36-39 42"
--8<-- "docs_src/middleware/tutorial004.py"
```

* Die Liste unterscheidet sich von Person zu Person, deshalb setzt `on_list_tools` den `cache_scope` auf `"private"`. Das verhindert, dass ein
  [gemeinsam genutzter Cache](../client/caching.md) die Liste einer Person an eine andere ausliefert.
* Ein Client kann ein Tool aufrufen, das nicht aufgelistet ist, deshalb prüft auch `on_call_tool`. Der Hook gibt ein Fehlerergebnis zurück,
  weil `ToolError` nur innerhalb eines Tools funktioniert.
* Solange du die **[Autorisierung](../run/authorization.md)** nicht eingerichtet hast, hat kein Aufrufer ein Token, also
  sehen alle nur `search_books`.

Auch Prompts und Ressourcen haben Hooks. Jeder Hook kann `params` oder das Ergebnis bearbeiten, ein eigenes Ergebnis zurückgeben
oder zum Ablehnen einen `MCPError` werfen.

| Feature | Hooks |
| --- | --- |
| Tools | `on_list_tools`, `on_call_tool` |
| Prompts | `on_list_prompts`, `on_get_prompt` |
| Ressourcen | `on_list_resources`, `on_list_resource_templates`, `on_read_resource` |
| Vervollständigungen | `on_completion` |
| Abonnements | `on_subscriptions_listen` |

!!! warning
    Um einzuschränken, welche URIs ein Aufrufer lesen oder welche Argumente er übergeben darf, prüfe sie im Handler, denn
    `MCPServer` dekodiert beides erst, nachdem die Middleware gelaufen ist. Ein Hook, der `files://payroll.csv` blockiert, lässt `files://payroll%2Ecsv` trotzdem durch.

## Die Größe von Tool-Ergebnissen begrenzen {#limiting-the-size-of-tool-results}

Eine einzige breit angelegte Suche kann genug Text liefern, um das Kontextfenster des Modells zu füllen. Um eine gemeinsame Obergrenze für alle
deine Tools festzulegen, prüfe das Ergebnis in `on_call_tool`:

```python title="server.py" hl_lines="14-20 23"
--8<-- "docs_src/middleware/tutorial005.py"
```

Eine Suche nach `Book` findet alle 10.000 Titel. Das Modell bekommt also den Fehler und kann es mit einer enger gefassten Suche versuchen.

Die `isinstance`-Prüfung steht dort, weil ein Tool-Aufruf auch ein `InputRequiredResult` oder ein
`Result` aus einer Erweiterung zurückgeben kann. `on_get_prompt` und `on_read_resource` brauchen eine ähnliche Prüfung.

!!! warning
    Wenn du ein Ergebnis bearbeitest, statt es zu ersetzen, etwa um E-Mail-Adressen zu schwärzen, ändere sowohl
    `content` als auch `structured_content`. Die Ausgabe des Tools steht in beiden.

## Benachrichtigungen stoppen, wenn eine Person den Zugriff verliert {#stopping-notifications-when-a-user-loses-access}

Ein `subscriptions/listen`-Stream kann stundenlang offen bleiben. Wenn du Berechtigungen nur
[beim Öffnen](../handlers/subscriptions.md#deciding-who-may-watch) prüfst, erfährt eine Person, die den Zugriff auf eine
Ressource verliert, weiterhin von jeder Änderung daran.

Um vor dem Senden jeder Benachrichtigung zu prüfen, füge eine `OutgoingMiddleware` hinzu:

```python title="server.py" hl_lines="17-20 23"
--8<-- "docs_src/middleware/tutorial003.py"
```

Richte die [Autorisierung](../run/authorization.md) mit einem Token-Verifier ein, der `subject` auf den Namen der Person setzt,
dann können Alice und Bob beide den Bericht abonnieren.
Entferne Bob aus `READERS`, und nur Alice wird über den nächsten Verkauf benachrichtigt.

* `check_access` erhält jede Nachricht, die der Server vor dem Ergebnis eines Requests sendet: Abonnement-Ereignisse,
  Fortschrittsmeldungen und eigene Benachrichtigungen. `message.context` ist der `ctx` dieses Requests.
* `call_next(message)` sendet die Benachrichtigung. Kehrt die Funktion ohne diesen Aufruf zurück, wird die Benachrichtigung verworfen, und
  der Stream bleibt offen.
* `get_access_token()` gibt das Token zurück, mit dem der Abonnent den Stream geöffnet hat. Die Scopes des Tokens können
  überholt sein, deshalb schlägt `can_read` die aktuellen Berechtigungen der Person nach.

## Was du in einer Middleware tun kannst {#what-you-can-do-inside-one}

Eine `(ctx, call_next)`-Funktion kann vier Dinge tun. In aufsteigender Reihenfolge danach, wie sehr du zögern solltest:

* **Beobachten.** Miss es, zähle es, logge es. Die Timing-Middleware oben.
* **Ablehnen.** Wirf einen `MCPError`, *statt* `call_next(ctx)` aufzurufen, und diese eine Nachricht
  wird mit einem JSON-RPC-Fehler beantwortet. Die Verbindung bleibt bestehen; die nächste Nachricht
  geht durch. Die Obergrenze für gleichzeitige Aufrufe oben. So beschränkt ein Server auch
  `subscriptions/listen` pro Aufrufer:
  **[Entscheiden, wer zusehen darf](../handlers/subscriptions.md#deciding-who-may-watch)** auf der
  Seite Abonnements führt es Schritt für Schritt vor.
* **Umschreiben.** `ctx` ist eine Dataclass: `await call_next(dataclasses.replace(ctx, params=...))`
  reicht dem Rest der Kette andere Params weiter, als der Client geschickt hat. Um `_meta` zu ändern, übergib
  stattdessen `ctx.with_meta({key: value})`; der Wert `None` entfernt den Eintrag. Schreibe
  `initialize` nie um: Das Ergebnis, das der Client zurückbekommt, wird aus deinen umgeschriebenen Params
  gebaut, aber der Server legt seinen Verbindungszustand anhand der ursprünglichen Params von der
  Leitung fest. Beide Seiten können den Handshake beenden und sich dabei uneinig sein, was sie
  ausgehandelt haben.
* **Antworten.** Gib ein Ergebnis zurück, ohne `call_next(ctx)` aufzurufen, und es geht als deine
  Response an den Client. `call_next` reicht dir die fertige Form für die Leitung, und die Pipeline
  bessert nie nach, was du zurückgibst – der ganze Umschlag gehört also dir: Auf einer Verbindung der
  2026er-Generation gehört dazu der `serverInfo`-Stempel in `_meta`, den das SDK an Handler-Ergebnisse
  anfügt, an deine aber nicht.

!!! check
    `initialize` gehört zu dem, was Middleware umschließt, und es ist der *einzige* Hook, den du
    dafür bekommst. Versuchst du, es mit `add_request_handler` zu übernehmen, weigert sich das SDK:

    ```text
    ValueError: 'initialize' is handled by the server runner and cannot be overridden;
    use Server.middleware to observe or wrap initialization
    ```

!!! warning
    `initialize` wird inline behandelt: Der Server liest keine weiteren eingehenden Nachrichten, bis
    deine Middleware-Kette zurückkehrt. Auf einen Server-zu-Client-Request zu warten
    (`ctx.session.send_request(...)`, eine Elicitation – Rückfrage bei der Person am Host), während
    `initialize` behandelt wird, **blockiert die Verbindung** daher **dauerhaft** (Deadlock): Die
    Response, auf die du wartest, kann nie gelesen werden. Benachrichtigungen nach dem
    Fire-and-forget-Prinzip sind in Ordnung.

## Die eine Middleware, die standardmäßig aktiv ist {#the-one-middleware-that-ships-on-by-default}

Eine Middleware steht bereits auf der Liste jedes Servers: die,
die für jede Nachricht einen OpenTelemetry-Span ausgibt. Du hängst sie nicht an, und meistens denkst
du gar nicht an sie. Sie tut nichts, bis du einen Exporter installierst, und sie hat ihre eigene Seite:
**[OpenTelemetry](../run/opentelemetry.md)**.

!!! info
    Wenn du schon ASGI-Middleware geschrieben hast, kennst du diese Form bereits. Aus Starlettes
    `(scope, receive, send)` wurde `(ctx, call_next)`, und sie läuft *nach* dem Transport, auf der
    dekodierten Nachricht statt auf dem rohen HTTP-Request. Beide lassen sich kombinieren:
    Starlette-Middleware auf `streamable_http_app()` sieht HTTP; diese hier sieht MCP.

## Zusammenfassung {#recap}

* Eine Middleware ist `async (ctx, call_next) -> result`, übergeben als `MCPServer(middleware=[...])`
  (oder an `mcp.middleware` angehängt) und beim Low-Level-`Server` an `server.middleware` angehängt.
* Sie umschließt **jede** eingehende Nachricht, die den Server erreicht (`server/discover`,
  `initialize`, Requests, Benachrichtigungen, unbekannte Methoden), und läuft von außen nach innen.
* Leite eine Klasse von `MethodMiddleware` ab, um eine einzelne Methode mit typisierten Params und Ergebnissen zu umschließen.
* An `ctx.request_id is None` unterscheidest du eine Benachrichtigung von einem Request.
* Wirf eine Exception, statt `call_next` aufzurufen, um eine einzelne Nachricht abzulehnen; die
  Verbindung überlebt.
* `OutgoingMiddleware(fn)` umschließt die Nachrichten, die ein Handler vor seinem Ergebnis sendet.
* Middleware aus Erweiterungen läuft innerhalb deiner eigenen. **[Reihenfolge der Middleware](extension-points.md#middleware-order)**
  listet jeden Schritt auf.
* Das OpenTelemetry-Tracing des SDK ist ebenfalls eine Middleware und steht schon auf der Liste. Siehe
  **[OpenTelemetry](../run/opentelemetry.md)**.
* Middleware ist provisorisch: Sie kann sich in einem 2.x-Minor-Release ändern.

Das ist alles, was einen Request umschließt. **[Autorisierung](../run/authorization.md)** entscheidet,
ob der Request überhaupt laufen darf.
