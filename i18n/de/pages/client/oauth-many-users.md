---
translation:
  sections: [0eaf37e097c20322, a6f7c72e30945644, ff99fab46ad6ec90, 6fd69059c55b635a, d48f63011585c294, a49f73607ba7d060]
  tool: 1
---
# OAuth für viele Personen {#oauth-for-many-users}

Eine Webanwendung verbindet sich im Namen vieler Personen mit MCP-Servern, und jede von ihnen hat eigene Tokens.

**`OAuthApp`** holt, speichert und erneuert diese Tokens. Du erzeugst eine einzige Instanz und verwendest sie für jede Person und jeden MCP-Server.

Für ein Skript oder CLI, das nur eine Person nutzt, lies stattdessen **[OAuth](oauth.md)**.

## Eine Webanwendung {#a-web-application}

Deine Anwendung braucht zwei Routen. In diesem Beispiel ruft `tools` den MCP-Server auf oder gibt einen Link zurück, wenn die Person den Zugriff erst autorisieren muss. Zu `callback` kehrt ihr Browser danach zurück.

Das Beispiel verwendet Starlette, aber `OAuthApp` hängt von keinem Web-Framework ab. Ersetze `signed_in` durch die eigenen Sessions deiner Anwendung.

```python title="app.py" hl_lines="15-19 31 35-37 44"
--8<-- "docs_src/oauth_many_users/tutorial001.py"
```

1. `oauth.auth()` gibt ein **`UserAuth`**-Objekt zurück, das das Access-Token genau einer Person an genau einen MCP-Server sendet. Gib jeder Person einen eigenen `Client`.
2. Wenn die Person keine verwendbaren Tokens hat oder weitere Scopes braucht, löst der Request `AuthorizationRequiredError` aus.
3. `error.start_authorization()` gibt ein Objekt mit der `url` zurück, unter der die Person deiner Anwendung den Zugriff erlaubt. Die URL funktioniert einmal und läuft nach 30 Minuten ab. Zeige sie als Link an oder lass dein Frontend sie öffnen. **Antworte nicht mit einer Weiterleitung dorthin.** Der MCP-Server bestimmt die URL, deine Route wäre also ein [Open Redirect](https://datatracker.ietf.org/doc/html/rfc9700#section-4.11.1).
4. Der Autorisierungsserver schickt den Browser zu deinem `redirect_uri`, in dem [`{issuer_hash}`](oauth.md#redirect-uris) ausgefüllt ist. Dort holt `finish_authorization()` die Tokens und speichert sie.

`data` ist ein optionales Dictionary mit deinen eigenen JSON-Werten, das du als `result.data` zurückbekommst. Das Beispiel merkt sich damit, zu welcher Seite es zurückkehren soll.

Während sich die Person anmeldet, muss kein Request und kein Task weiterlaufen. Die ausstehende Autorisierung liegt im **Store**, daher kann jeder Prozess, der denselben Store nutzt, den Callback verarbeiten. Gib jedem Prozess denselben [Verschlüsselungsschlüssel](oauth.md#the-encryption-key).

!!! warning
    Nimm `user_id` und `session_id` aus deiner eigenen Session, niemals aus der URL. Das SDK prüft damit,
    ob der Browser, der die Autorisierung abschließt, derselbe ist, der sie gestartet hat.

`OAuthApp` nimmt dieselben Parameter `client_metadata_url` und `server_settings` entgegen wie `BrowserAuth`. Mehr dazu steht in [Eine Client-ID erhalten](oauth.md#getting-a-client-id), die übrigen Exceptions findest du in [Fehler behandeln](oauth.md#handling-errors).

## Verbinden und trennen {#connecting-and-disconnecting}

Eine Einstellungsseite hat meist einen Button für jeden MCP-Server. Das `UserAuth`-Objekt aus `oauth.auth()` hat Methoden, um den Status anzuzeigen, die Verbindung herzustellen und sie zu trennen:

```python title="settings.py" hl_lines="7 12 17"
--8<-- "docs_src/oauth_many_users/tutorial002.py"
```

* `status()` liest nur den Store und erkennt ein widerrufenes Token deshalb erst, wenn das Erneuern fehlschlägt. `"expired"` bedeutet, dass sich die Tokens nicht erneuern lassen und die Person den Zugriff noch einmal autorisieren muss.
* `start_authorization()` startet den Ablauf, ohne darauf zu warten, dass ein Request fehlschlägt. Gib die zugehörige URL an die Seite zurück, statt weiterzuleiten. Der Browser kehrt zur selben Callback-Route zurück.
* `delete_tokens()` löscht die Tokens und fordert den Autorisierungsserver auf, sie zu widerrufen.

Wenn ein Request weitere Scopes braucht, listet der MCP-Server sie in einer **Challenge** auf, die das SDK nicht speichert. Um diese Scopes später über einen Button „Neu verbinden“ anzufordern, speichere die `challenge` des `AuthorizationRequiredError` (ein Pydantic-Modell) auf deinem Server und rufe `auth.start_authorization(challenge, session_id=...)` auf.

Wenn eine Person mehrere Konten auf einem MCP-Server hat, gib jedem eine Bezeichnung: `oauth.auth(url, user_id=user_id, account="work")`. Jedes Konto hat eigene Tokens.

## Einen Store schreiben {#writing-a-store}

`FileOAuthStore` eignet sich für Prozesse auf einem einzelnen Rechner. Lege die Tokens bei mehreren Rechnern in deiner Datenbank ab.

Ein **`OAuthStore`** ist ein Key-Value-Store für Strings. Schreibe eine Klasse mit diesen beiden asynchronen Methoden und übergib eine Instanz als `store=`:

* `get(key)` gibt den neuesten Wert zurück oder `None`, wenn er fehlt oder abgelaufen ist. Lies ihn nicht aus einem Cache oder einem Replikat.
* `compare_and_set(key, expected, value, ttl)` schreibt `value` nur, wenn `get` den Wert `expected` liefern würde, und gibt zurück, ob geschrieben wurde. `None` als `value` löscht den Schlüssel. `ttl` ist die Anzahl der Sekunden, bis er abläuft, oder `None`, wenn er nie abläuft.

Dieses Beispiel legt die Werte in einer SQL-Tabelle unter `str(key)` ab. `fetch_value` lieferst du selbst: eine Funktion, die mit deiner Datenbankbibliothek eine einzelne Anweisung ausführt, sie per Commit festschreibt und den einzigen Wert im Ergebnis oder `None` zurückgibt:

```python title="store.py" hl_lines="27 30"
--8<-- "docs_src/oauth_many_users/tutorial003.py"
```

Vergleich und Schreibvorgang müssen **atomar** sein, damit immer nur ein Prozess die Tokens einer Person erneuert. Das Beispiel schreibt nur, wenn sich die Zeile seit dem Lesen nicht geändert hat.

Die Werte enthalten Tokens, und das SDK übergibt sie unverschlüsselt an deinen Store. Deshalb verschlüsselt das Beispiel sie. Erzeuge den Verschlüsselungsschlüssel einmalig mit `Fernet.generate_key()` und gib jedem Prozess denselben. Denselben Wert zweimal zu verschlüsseln, liefert unterschiedliche Ergebnisse. Vergleiche `expected` daher mit dem entschlüsselten Wert.

Lösche abgelaufene Zeilen von Zeit zu Zeit.

## Server, denen du nicht vertraust {#servers-you-dont-trust}

Wenn Personen eigene MCP-Server hinzufügen können, entscheiden diese Server, welche URLs deine Anwendung anfordert. Leite diese Requests über einen **Egress-Proxy**, der private Adressen blockiert:

```python title="app.py" hl_lines="16 22"
--8<-- "docs_src/oauth_many_users/tutorial004.py"
```

Konfiguriere den Proxy für beide HTTP-Clients: `OAuthApp` verwendet den einen für OAuth-Requests, der Transport den anderen für MCP-Requests.

Ein Proxy schränkt nicht ein, welche Tokens ein Server anfordern kann. Lies dazu [Was der MCP-Server bestimmt](oauth.md#what-the-mcp-server-chooses).

## Zusammenfassung {#recap}

* Erzeuge eine einzige `OAuthApp` und rufe `oauth.auth(url, user_id=...)` für jede Person und jeden MCP-Server auf.
* Fange `AuthorizationRequiredError` ab und zeige der Person einen Link zur URL aus `start_authorization()`.
* Rufe `finish_authorization()` unter deinem Redirect-URI auf, mit der Person und der Session aus deinem eigenen Anmeldeverfahren.
* `status()` sagt dir, ob eine Person verbunden ist, und `delete_tokens()` trennt ihre Verbindung.
* Ein Store braucht zwei Methoden: `get` und ein atomares `compare_and_set`.
* Wenn Personen eigene Server hinzufügen, verwende einen Egress-Proxy.

Mehr zu Einstellungen, die sich je nach Server oder Kundenkonto unterscheiden, steht in **[OAuth anpassen](oauth-customising.md)**.
