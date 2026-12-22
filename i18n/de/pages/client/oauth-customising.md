---
translation:
  sections: [9b3d13d43c5f9d2e, 48cac35269e1efdf, 45d6d76a0e8431c1, 8aeed5c49bd91c90, fa102601892d12ba, 115c93b2aec8c2ef, e8bb927474522468, 142a320bcea5ae57]
  tool: 1
---
# OAuth anpassen {#customising-oauth}

[`BrowserAuth`](oauth.md) und [`OAuthApp`](oauth-many-users.md) ermitteln über den MCP-Server, was sie brauchen. Die meisten Server kommen daher ohne Konfiguration aus.

Wenn du etwas anderes brauchst, kannst du die Einstellungen eines einzelnen Servers, die Art der Anmeldung oder jeden beliebigen Schritt des Ablaufs ändern.

## Einstellungen für einen einzelnen Server {#settings-for-one-server}

Übergib **`server_settings`**, ein Mapping von der exakten URL eines MCP-Servers auf seine `ServerSettings`:

```python title="client.py" hl_lines="8-9"
--8<-- "docs_src/oauth_customising/tutorial001.py"
```

* `scopes` ersetzt die Scopes, die der MCP-Server vorschlägt. Nimm den Scope `offline_access` auf, wenn der Autorisierungsserver ihn braucht, um ein Refresh-Token auszustellen, mit dem die Person angemeldet bleibt. Meldet der MCP-Server, dass ein Request weitere Scopes braucht, fordert das SDK auch diese an.
* `authorization_params` fügt der Autorisierungs-URL Parameter hinzu, und `None` entfernt einen. Zum Beispiel sendet das SDK `prompt=consent`, wenn es `offline_access` anfordert. Kann nur eine Person mit Administratorrechten zustimmen, entferne den Parameter mit `{"prompt": None}`.
* Für Server, die nicht im Mapping stehen, gelten die Standardwerte.

[`ServerSettings`](../api/mcp/client/oauth/index.md#mcp.client.oauth.ServerSettings) hat weitere Felder, unter anderem für einen [vorab registrierten Client](oauth.md#a-pre-registered-client).

Liegen deine Einstellungen in einer Datenbank, übergib statt eines Mappings eine asynchrone Funktion. Sie erhält einen `AuthContext` mit `server_url` und `user_id` und gibt ein `ServerSettings`-Objekt zurück, oder `None` für die Standardwerte. Das SDK ruft sie bei jedem Request auf, sorge also dafür, dass sie schnell bleibt.

Das SDK vertraut den Einstellungen, die du zurückgibst. Wenn deine Kundschaft eigene Einstellungen eingibt, sieh in der Referenz zu `ServerSettings` nach, welche Felder sie gefahrlos ausfüllen kann.

## Server, die PKCE nicht angeben {#servers-that-dont-advertise-pkce}

**PKCE** stellt sicher, dass nur die Anwendung eine Anmeldung abschließen kann, die sie auch gestartet hat. Laut MCP-Spezifikation müssen Clients einen Autorisierungsserver ablehnen, dessen Metadaten PKCE nicht aufführen. Deshalb löst das SDK einen `OAuthError` aus, der über den Server meldet: „does not advertise PKCE with S256“.

Manche Autorisierungsserver unterstützen PKCE, führen es aber nicht auf. Setze für diese Server **`assume_pkce_support`**:

```python title="client.py" hl_lines="5"
--8<-- "docs_src/oauth_customising/tutorial006.py"
```

Microsoft Entra ID braucht diese Einstellung, wenn die Issuer-URL auf `/v2.0` endet.

!!! warning
    Setze die Einstellung nur, wenn der Autorisierungsserver laut seiner Dokumentation PKCE mit `S256` unterstützt. Das SDK
    sendet die PKCE-Parameter immer, kann aber nicht erkennen, ob ein Server sie ignoriert.

## Eine eigene Anmeldeoberfläche {#your-own-sign-in-interface}

Ein CLI, das über SSH läuft, hat keinen Browser, den es öffnen könnte. Um eine eigene Anmeldeoberfläche zu verwenden, übergib `OAuthApp` einen **`authorization_handler`**:

```python title="client.py" hl_lines="9-13 21"
--8<-- "docs_src/oauth_customising/tutorial002.py"
```

Wenn ein Request die Autorisierung durch die Person braucht, ruft das SDK deinen Handler auf, statt `AuthorizationRequiredError` auszulösen. Sobald der Handler zurückkehrt, sendet es den Request erneut.

* `auth` ist das Objekt, das du an `Client` übergeben hast.
* `challenge` ist entweder der geparste `WWW-Authenticate`-Header des MCP-Servers, der angibt, was der Request braucht, oder `None`. Übergib den Wert an `start_authorization()`.
* `finish_authorization()` nimmt die URL entgegen, zu der der Browser weitergeleitet wurde. Auf Port 3030 lauscht nichts, daher lädt die Seite nicht, und die Person kopiert die URL aus der Adressleiste.
* Bei nur einer Person kann `user_id` ein beliebiger fester Name sein. Um Tokens mit einem `BrowserAuth`-Objekt zu teilen, verwende `"local"` und denselben Speicher.

In einer Desktop-Anwendung kann dein Handler einen Dialog anzeigen und dann auf die SDK-Funktion `authorize_in_browser(auth, challenge)` warten. Sie führt wie `BrowserAuth` den gesamten Ablauf im eigenen Browser der Person aus. Manche Autorisierungsserver blockieren die Anmeldung über einen Browser, der in eine Anwendung eingebettet ist.

## Ein JWT gegen ein Token eintauschen {#exchanging-a-jwt-for-a-token}

Wenn die Plattform deinem Workload bereits ein signiertes JWT gibt, kannst du es mit dem **JWT-Bearer-Grant** ([RFC 7523](https://datatracker.ietf.org/doc/html/rfc7523)) gegen ein Access-Token eintauschen. Niemand muss sich anmelden:

```python title="client.py" hl_lines="11-13 17"
--8<-- "docs_src/oauth_customising/tutorial003.py"
```

`grant=jwt_bearer(read_jwt)` ersetzt die Anmeldung. Immer wenn das SDK ein neues Access-Token braucht, ruft es `read_jwt` auf und sendet das JWT an `issuer`. Da keine Person beteiligt ist, kann `user_id` ein beliebiger fester Name sein.

**[Identity Assertion](identity-assertion.md)** verwendet denselben Grant. Setze dafür `client` auf deinen `RegisteredClient` und lass deine Funktion das JWT (ein ID-JAG) zurückgeben, das dein Identity-Provider für `context.user_id`, `context.issuer` und `context.resource` ausstellt.

## Einen Schritt ändern {#changing-a-step}

**`OAuthSteps`** hat für jeden Schritt des Ablaufs eine Methode. Überschreibe die Methoden, die du ändern willst, und übergib eine Instanz als `steps`:

```python title="client.py" hl_lines="5-8 12"
--8<-- "docs_src/oauth_customising/tutorial004.py"
```

`super().select_scopes()` gibt die Scopes zurück, die das SDK anfordern würde, und `discovery` ist das Ergebnis des Schritts `discover`. Diese überschriebene Methode fordert immer `books:read` an, erlaubt zwei weitere Scopes und lässt alle anderen weg, etwa `billing:admin`. Gibst du eine leere Liste zurück, verwendet der Autorisierungsserver seine Standard-Scopes.

| Methode | Aufgabe |
| --- | --- |
| `discover` | Findet den Autorisierungsserver und seine Endpunkte. |
| `select_scopes` | Wählt die anzufordernden Scopes aus. |
| `get_client` | Wählt den Client aus oder registriert ihn. |
| `start_authorization` | Erstellt die Autorisierungs-URL. |
| `finish_authorization` | Validiert den Callback und tauscht dessen Code gegen Tokens ein. |
| `refresh` | Tauscht das Refresh-Token gegen neue Tokens ein. |
| `request_tokens` | Holt Tokens mit einem Grant, der keine Anmeldung braucht. |
| `revoke` | Widerruft Tokens. |

Eine einzige Instanz ist für alle Personen und MCP-Server zuständig. An `ctx.user_id` und `ctx.server_url` erkennst du, für welche Person und welchen Server ein Aufruf gilt.

## Die Schritte selbst aufrufen {#calling-the-steps-yourself}

Die Schritte speichern nichts. Wenn du bereits ein System hast, das Tokens speichert und erneuert, lass `OAuthApp` weg und rufe die Schritte direkt auf:

```python title="tokens.py" hl_lines="12-15 19 23"
--8<-- "docs_src/oauth_customising/tutorial005.py"
```

`PendingAuthorization` und `Tokens` sind Pydantic-Modelle. Du kannst sie also mit `model_dump_json()` speichern und mit `model_validate_json()` laden. Um den Rest kümmerst du dich selbst:

* Zeige der Person einen Link zu `pending.url` und behalte `pending` selbst auf deinem Server. Verwende es ein einziges Mal und nur für die Browser-Session, die den Vorgang gestartet hat.
* Ein Refresh-Token funktioniert möglicherweise nur einmal. Halte deshalb ab dem Laden der Tokens ein Lock, bis du die neuen gespeichert hast.
* Übergib `tokens.access_token` mit [`BearerAuth`](oauth.md#a-token-you-already-have) an `Client`.

## Zusammenfassung {#recap}

* `ServerSettings` konfiguriert einen einzelnen MCP-Server. Übergib ein Mapping oder eine asynchrone Funktion als `server_settings`.
* `authorization_handler` meldet die Person über deine eigene Oberfläche an, während der Request wartet.
* `grant=jwt_bearer(...)` tauscht ein JWT gegen ein Access-Token ein.
* Leite von der Klasse `OAuthSteps` ab, um einen Schritt zu ändern, oder rufe ihre Methoden auf, um Tokens selbst zu verwalten.
