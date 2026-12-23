---
translation:
  sections: [91b80dbbd2aa1aa1]
  tool: 1
---
# Für Fortgeschrittene {#advanced}

Die anderen Abschnitte decken alles ab, was ein gewöhnlicher Server oder Client braucht.
Dieser Abschnitt versammelt die Notausgänge, zu denen du greifst, wenn die Komfortschicht
von `MCPServer` im Weg ist:

* **[Der Low-Level-Server](low-level-server.md)**: die Klasse, auf der `MCPServer` aufbaut.
  Handgeschriebene Schemas, `on_*`-Handler, keine Prüfungen, die dir abgenommen werden, und
  eigene JSON-RPC-Methoden.
* **[Paginierung](pagination.md)**: eine lange Liste seitenweise aus dem Low-Level-`Server` zurückgeben.
* **[Middleware](middleware.md)**: eigenen Code um jeden Request und jede Benachrichtigung herum ausführen.
* **[Header-Parameter](header-parameters.md)**: ein Gateway einen Tool-Aufruf anhand
  eines seiner Argumente routen lassen.

Einiges, was du mit gutem Grund hier suchen könntest, steht stattdessen dort, wo du es
tatsächlich einsetzt:

* **MCP Apps**, **Skills** und das **Schreiben einer Erweiterung** stehen unter **[Erweiterungen](extensions.md)**.
* **Autorisierung** steht unter **[Betreiben und bereitstellen](../run/index.md)**, weil du
  einen Server dort schützt, wo du ihn bereitstellst.
* **OAuth**, **Identity Assertion**, die Verbindung zu **mehreren Servern** und der
  Response-**Cache** stehen alle unter **[Clients](../client/index.md)**.
* **Multi-Roundtrip-Requests** (multi-round-trip requests) und **Abonnements** stehen unter
  **[Im Handler](../handlers/index.md)**, weil beides etwas ist, das ein
  Handler *tut*.
* **URI-Templates** steht unter **[Server](../servers/index.md)**, neben den Ressourcen.
* **[Protokollversionen](../protocol-versions.md)** und
  **[Veraltete Features](../deprecated.md)** stehen unter **Einstieg**.

Wenn du nicht sicher bist, ob du diesen Abschnitt brauchst, brauchst du ihn nicht.
