---
translation:
  sections: [a44904076ac54679, b82249c9c882e37a, a7422f48bdb124b6, 0dd44fa998d6fb6d, 2b0059a0560667d5, 64a2f2f450577faa, 6c1e542cf5e91956]
  tool: 1
---
# Client-Middleware {#client-middleware}

Eine **Client-Middleware** ist eine asynchrone Funktion, die sich um die Requests und Benachrichtigungen legt, die dein `Client` sendet. Damit kannst du jeden Aufruf loggen, freigeben oder wiederholen – auch die Aufrufe, die ein Agent-Framework über deinen Client ausführt.

Die Middleware arbeitet mit MCP-Nachrichten und ist daher bei jedem Transport gleich. Wie du HTTP-Header setzt, steht in **[Client-Transporte](transports.md#bring-your-own-httpx2asyncclient)**. Um Server geht es in **[Middleware](../advanced/middleware.md)**.

!!! warning
    Middleware ist **vorläufig** und kann sich in einem 2.x-Minor-Release ändern.

## Mit jedem Request eine Konversations-ID senden {#sending-a-conversation-id-with-every-request}

Angenommen, die Logs deines Servers sollen zeigen, aus welcher Konversation der jeweilige Request stammt. Statt bei jedem Aufruf `meta=` zu übergeben, füge die ID in einer Middleware hinzu:

```python title="client.py" hl_lines="12-14 18-19"
--8<-- "docs_src/client_middleware/tutorial001.py"
```

* `message.with_meta(...)` gibt eine Kopie der Nachricht zurück, in der diese `_meta`-Einträge gesetzt sind. Ein Tool auf dem Server liest sie aus `ctx.request_context.meta`.
* `call_next(message)` sendet die Nachricht und gibt das Ergebnis als `dict` zurück. Antwortet der Server mit einem Fehler, löst `call_next` einen `MCPError` aus.
* Middleware sieht die Kontextvariablen des Tasks, von dem der Aufruf stammt. Gleichzeitig laufende Konversationen senden also jeweils ihre eigene ID.

Der Wert `None` entfernt einen Eintrag. Das funktioniert auch bei Einträgen, die das SDK hinzufügt, etwa bei einem `traceparent`, den du nicht an einen fremden Server senden willst.

## Die Person am Host fragen, bevor ein Tool läuft {#asking-the-user-before-a-tool-runs}

Wenn ein Modell entscheidet, welche Tools es aufruft, sollte die Person am Host Nein sagen können. Diese Middleware lässt Suchen durch und fragt bei jedem anderen Tool nach:

```python title="client.py" hl_lines="19-25 29"
--8<-- "docs_src/client_middleware/tutorial002.py"
```

```text
Run 'order_book' with {'title': 'Dune'}? [y/N]
```

* `message` enthält `method` und `params`, mit denselben Feldnamen wie auf der Leitung.
* Lehnt die Person ab, ruft `ask_first` die Funktion `call_next` nicht auf, sodass der Request den Server nie erreicht. `call_tool` gibt das Fehlerergebnis zurück, aus dem das Modell erfährt, was passiert ist.
* Damit die Person die Argumente bearbeiten kann, übergib `dataclasses.replace(message, params=...)` an `call_next`.
* Jede Runde eines [Multi-Roundtrip-Requests](../handlers/multi-round-trip.md) (multi-round-trip request) durchläuft die Middleware. Die Person wird also einmal pro Runde gefragt.

## Requests nach einem Netzwerkfehler wiederholen {#retrying-after-a-network-error}

Über Streamable HTTP kann ein Request fehlschlagen, weil die Verbindung abgebrochen ist oder abgelehnt wurde. Um ihn erneut zu senden, rufe `call_next` noch einmal auf:

```python title="client.py" hl_lines="18-25 30"
--8<-- "docs_src/client_middleware/tutorial003.py"
```

* Übergib [`keep_open_on_network_error=True`](index.md#network-errors). Sonst kann ein Netzwerkfehler den ganzen Client schließen, bevor die Middleware zu einem neuen Versuch kommt.
* Wiederhole nur Requests, bei denen das gefahrlos möglich ist. Der Server hat das Tool womöglich schon vor dem Verbindungsabbruch ausgeführt. Wiederholst du `order_book`, könntest du also zwei Bücher bestellen.
* Wiederhole `subscriptions/listen` nicht, denn der Abonnent wüsste nicht, dass er Ereignisse verpasst hat.

Die erste Middleware in der Liste ist die äußerste: Sie sieht den Request als Erste und das Ergebnis als Letzte. Mit `middleware=[ask_first, retry]` wird die Person bei einer Wiederholung nicht erneut gefragt. **[Middleware-Reihenfolge](../advanced/extension-points.md#middleware-order)** listet jeden Schritt auf.

## Caching {#caching}

Ein Aufruf, der aus dem **[Cache](caching.md)** bedient wird, durchläuft keine Middleware. Deshalb ist der Cache standardmäßig ausgeschaltet, sobald du Middleware hinzufügst oder eine Erweiterung das tut.

Um den Cache einzuschalten, übergib `cache=CacheConfig()`. Mit `retry` ist das sicher, nicht aber mit einer Middleware, durch die identische Aufrufe unterschiedliche Ergebnisse liefern. Fügt sie zum Beispiel die Identität der aktuellen Person hinzu, kann eine Person das gecachte Ergebnis einer anderen bekommen.

## Benachrichtigungen vom Server filtern {#filtering-notifications-from-the-server}

Um die Benachrichtigungen zu lesen, die dein Client *empfängt*, verwende einen **[Callback](callbacks.md)**. Um sie zu ändern oder zu verwerfen, bevor ein Callback, ein Abonnement oder der Cache sie sieht, füge `NotificationFilter(fn)` zur `middleware`-Liste hinzu.

`fn` ist eine normale `def`-Funktion, die `message` entgegennimmt. Gib die Nachricht oder eine geänderte Kopie zurück, um sie zuzustellen. Gib `None` zurück, um sie zu verwerfen.

## Zusammenfassung {#recap}

* Eine Client-Middleware hat die Form `async (message, call_next) -> result` und wird mit `Client(middleware=[...])` übergeben.
* `message.with_meta(...)` ergänzt, ändert und entfernt `_meta`-Einträge.
* Gib ein eigenes Ergebnis zurück, damit ein Request nicht gesendet wird. Rufe `call_next` erneut auf, um einen Request zu wiederholen.
* Ein Client mit Middleware cacht nur, wenn du eine `CacheConfig` übergibst.
* `NotificationFilter(fn)` ändert oder verwirft Benachrichtigungen vom Server.
