---
translation:
  sections: [3915ee81a7a7cafa, 42288e2fbd9043b3, d42ec9bbba09d71b, 82cfd88f5a321655]
  tool: 1
---
# Erweiterungspunkte {#extension-points}

Ein **Erweiterungspunkt** ist eine öffentliche API, über die ein separates Paket einem Client oder einem
Server Verhalten hinzufügen kann. [SEP-3371](https://github.com/modelcontextprotocol/modelcontextprotocol/pull/3371) definiert
drei davon: Registrierung, eigene Methoden und Middleware.

Das SDK implementiert SEP-3371 sowohl für die Client- als auch für die Server-Rolle, mit
[einigen Abweichungen](#differences-from-the-sep). Beispiele findest du in **[Erweiterungen verwenden](extensions.md)** und
**[Eine Erweiterung schreiben](writing-extensions.md)**.

| | Server | Client |
| --- | --- | --- |
| **Registrierung** | | |
| Eine Erweiterung aktivieren | `MCPServer(extensions=...)`, `apply_extensions()` | `Client(extensions=...)` |
| Ihre Capability deklarieren | `identifier`, `settings()` | `identifier`, `settings()` |
| Abhängigkeiten deklarieren | `requires_extensions`, `requires_capabilities` | `requires_extensions`, `requires_capabilities` |
| Registrierte Erweiterungen auflisten | `server.extensions`, `on_extensions_registered()` | `client.extensions`, `on_extensions_registered()` |
| Die Capabilities der Gegenseite lesen | `client_capabilities` von `ctx.session` | `client.server_capabilities` |
| **Eigene Methoden** | | |
| Verarbeiten | `Method.server_binding()` in `methods()`, `Server.add_method()` | `Method.client_binding()` in `notifications()` |
| Senden | `ctx.session.notify()` | `client.request()`, `client.notify()` |
| **Middleware** | | |
| Aus einer Anwendung hinzufügen | `MCPServer(middleware=...)`, `server.middleware` | `Client(middleware=...)` |
| Aus einer Erweiterung hinzufügen | `middleware_layers()` | `middleware_layers()` |
| Die Nachrichten des Clients umschließen | `MethodMiddleware`, `async (ctx, call_next)` | `async (message, call_next)` |
| Die Benachrichtigungen des Servers umschließen | `OutgoingMiddleware` | `NotificationFilter` |

## Vorläufige APIs {#provisional-apis}

Eine **vorläufige** API kann sich in einem 2.x-Minor-Release ändern. Middleware ist vorläufig. Auch diese APIs sind
vorläufig, bis SEP-3371 den Status Final hat:

* `Method`, `client.request()`, `client.notify()`, `ctx.session.notify()` und jeder andere Aufruf, der ein
  `Method`-Objekt entgegennimmt.
* `apply_extensions`, `ResourceProvider`, `MCPServer.extensions`, `ctx.extension_state()`, `ctx.with_meta()`
  und `client.extension()`.
* `extension_lifespan`, `requires_extensions`, `requires_capabilities` und `on_extensions_registered` einer Erweiterung.

Für einige davon gibt es eine stabile Alternative:

| Ziel | Alternative |
| --- | --- |
| Einen eigenen Request verarbeiten | `MethodBinding(name, params_type, handler)`, zurückgegeben von `methods()` |
| Einen eigenen Request senden | `client.session.send_request()` mit einer Unterklasse von `Request` |
| Eine eigene Benachrichtigung auf dem Client verarbeiten | Ein `NotificationBinding`, zurückgegeben von `notifications()` |
| Auf dem Server Code vor und nach einem Tool-Aufruf ausführen | `Extension.intercept_tool_call()` überschreiben |

## Reihenfolge der Middleware {#middleware-order}

Auf beiden Seiten läuft zuerst die Middleware der Anwendung, in der Reihenfolge der Liste. Danach folgt die Middleware
jeder Erweiterung, geordnet nach `extensions=[...]` und dann nach ihrer eigenen Liste. Ergebnisse, Fehler und
die Benachrichtigungen des Servers nehmen den umgekehrten Weg. Abhängigkeiten beeinflussen die Reihenfolge nicht.

Wenn der Client einen Request sendet:

1. Der Client prüft seinen Cache, serialisiert die Parameter und fügt seine eigenen `_meta`-Einträge hinzu, darunter
   den Trace-Kontext.
2. Die Middleware der Anwendung läuft.
3. Die Middleware der Erweiterungen läuft.
4. Der Client fügt die Request-ID, das Fortschritts-Token und die HTTP-Header hinzu und sendet den Request.
5. Das Ergebnis läuft durch die Middleware zurück, dann validiert der Client es.

Wenn der Server einen Request empfängt:

1. Der Transport prüft die Autorisierung und parst die JSON-RPC-Nachricht.
2. Die eingebaute Middleware des SDK läuft, danach die der Anwendung.
3. Der Server ermittelt den Handler und validiert die Parameter.
4. Die Middleware der Erweiterungen läuft.
5. `intercept_tool_call`-Hooks oder Ressourcen-Provider laufen, danach der Handler.
6. Das Ergebnis läuft durch die Middleware der Erweiterungen zurück. Dann validiert und
   serialisiert der Server es und gibt es durch die Middleware der Anwendung zurück.

Um deine eigene Middleware zwischen zwei Erweiterungen auszuführen, leite eine Unterklasse von der ersten Erweiterung ab und gib
`[*super().middleware_layers(), your_middleware]` aus `middleware_layers()` zurück.

Die Nachrichten im Response-Stream eines einzelnen Requests behalten ihre Reihenfolge. Separate Requests
und Benachrichtigungen verarbeitet der Server nebenläufig, ihre Handler können also in beliebiger Reihenfolge starten.

## Abweichungen vom SEP {#differences-from-the-sep}

Diese Abweichungen betreffen deine Erweiterung am ehesten:

* Ist ein Tool-Name oder Ressourcen-URI bereits registriert, loggt `MCPServer` eine Warnung und behält den
  ersten Eintrag, statt einen Fehler auszulösen. Gib deinen Tools und Ressourcen ein Präfix.
* Ein `NotificationFilter` ist synchron und hat kein `call_next`. Um beim Eintreffen einer eigenen
  Benachrichtigung mit `await` auf etwas zu warten, verwende `Method.client_binding()`.
* Client-Middleware sieht die Benachrichtigung `notifications/cancelled` nicht, die das SDK sendet. Um nach einem
  abgebrochenen Request aufzuräumen, setze `call_next` in ein `try`/`finally`.
* In Requests und Ergebnissen des Kernprotokolls verwirft das SDK `_meta`-Einträge mit dem Wert `null`. Behandle einen fehlenden
  Eintrag genauso wie `null`.
