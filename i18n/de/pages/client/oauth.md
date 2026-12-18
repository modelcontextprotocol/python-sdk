---
translation:
  sections: [250244bd99956dd0, 17baf110c2a74b9f, f32a14a47df5f5d1, 69317aad2e630b7d, 418dff7bf30b8c2a, 181a6bc60dfc8144, 13bd03950c0a212b, 4805db0d6c48fb0b]
  tool: 1
---
# OAuth {#oauth}

Ein geschützter MCP-Server antwortet mit `401 Unauthorized`, bis du ihm ein **Access-Token** sendest.

Übergib `auth=` an `Client`, und das SDK kümmert sich für dich um das Token. Was du übergibst, hängt davon ab, was du baust:

| Ausgangslage | Passende Klasse |
| --- | --- |
| Ein Skript, ein CLI oder eine Desktop-Anwendung mit einer Person, die sich anmeldet | [`BrowserAuth`](#signing-in-with-a-browser) |
| Ein Dienst mit eigenen Zugangsdaten | [`ClientCredentialsAuth`](#machine-to-machine) |
| Ein Token aus einer anderen Quelle | [`BearerAuth`](#a-token-you-already-have) |
| Eine Webanwendung, die viele Personen nutzen | [`OAuthApp`](oauth-many-users.md) |

Hier geht es um die Client-Seite. Wie du deinen eigenen Server schützt, steht in **[Autorisierung](../run/authorization.md)**.

## Mit dem Browser anmelden {#signing-in-with-a-browser}

```python title="client.py" hl_lines="8-9"
--8<-- "docs_src/oauth/tutorial001.py"
```

`"Bookshop Agent"` ist der Name deiner Anwendung. Die Person sieht ihn möglicherweise, wenn sie dem Zugriff zustimmt.

Antwortet der MCP-Server mit `401`, geht `BrowserAuth` so vor:

1. Es ermittelt den **Autorisierungsserver**, der Tokens für diesen MCP-Server ausstellt.
2. Es registriert deine Anwendung dort.
3. Es öffnet den Browser der Person und wartet an einem lokalen Port auf ihre Zustimmung.
4. Es holt die Tokens und sendet deinen Request erneut.

Danach erneuert es das Access-Token bei Bedarf. Der Browser öffnet sich wieder, wenn sich die Tokens nicht mehr erneuern lassen oder wenn ein Request weitere **Scopes** braucht (Berechtigungen wie `books:read`). Hat sich die Person in den letzten fünf Minuten bereits fünfmal bei diesem MCP-Server angemeldet, löst der Request stattdessen einen `OAuthError` aus.

!!! tip
    `Client` akzeptiert `auth=` nur zusammen mit einer URL. Wenn du
    [einen eigenen HTTP-Client mitbringst](transports.md#bring-your-own-httpx2asyncclient), übergib dasselbe
    Objekt stattdessen an diesen: `httpx2.AsyncClient(auth=auth)`. OAuth-Requests laufen über einen separaten
    HTTP-Client. Wenn du einen Proxy oder eine private CA brauchst, übergib deshalb zusätzlich
    `http_client_factory=lambda: httpx2.AsyncClient(...)` an `BrowserAuth`.

### Angemeldet bleiben {#staying-signed-in}

Tokens liegen standardmäßig im Arbeitsspeicher, daher meldet sich die Person bei jedem Start neu an. Damit sie über Neustarts hinweg erhalten bleiben, übergib einen **Store**:

```python title="client.py" hl_lines="8-9 19"
--8<-- "docs_src/oauth/tutorial002.py"
```

* `FileOAuthStore` verschlüsselt die Tokens und legt sie in einer Datei in diesem Verzeichnis ab. Mehrere Prozesse können den Store gemeinsam nutzen.
* Jede MCP-Server-URL bekommt eigene Tokens, also reicht ein `BrowserAuth` für alle deine Server.
* `for_server()` gibt ein Objekt zurück, das die Tokens eines einzelnen Servers verwaltet. Seine Methode `authorize()` meldet die Person sofort an. Seine Methode `delete_tokens()` löscht die Tokens und fordert den Autorisierungsserver auf, sie zu widerrufen.

Um Tokens woanders abzulegen, [schreibe einen eigenen Store](oauth-many-users.md#writing-a-store).

### Der Schlüssel für die Verschlüsselung {#the-encryption-key}

Erzeuge den Schlüssel einmalig mit `secrets.token_hex(32)` und lege ihn weder im Code noch im Verzeichnis des Stores ab. Lies ihn auf einem Server oder in einem Container mit `os.environ[...]` ein. Verwende nicht `os.environ.get()`, denn `None` schaltet die Verschlüsselung ab.

Erzeuge den Schlüssel in einem CLI oder einer Desktop-Anwendung beim ersten Start und bewahre ihn im Schlüsselbund des Betriebssystems auf. Dieses Beispiel verwendet das Paket [`keyring`](https://pypi.org/project/keyring/), das du separat installierst:

```python title="store.py"
import secrets

import keyring

from mcp.client.oauth import FileOAuthStore

key = keyring.get_password("bookshop", "store-key")
if key is None:
    key = secrets.token_hex(32)
    keyring.set_password("bookshop", "store-key", key)

store = FileOAuthStore("~/.bookshop", encryption_key=key)
```

Auf einem Rechner ohne Schlüsselbund löst `keyring` einen Fehler aus. Verwende dort also eine Umgebungsvariable.

Wenn du den Schlüssel hinzufügst, änderst oder verlierst, melden sich alle neu an. Lösche die alte Datei, denn der Store kann die Tokens darin weder lesen noch widerrufen.

Um Tokens unverschlüsselt zu speichern, übergib `encryption_key=None`. Wer eine Kopie der Datei hat, kann die Tokens dann verwenden.

## Eine Client-ID erhalten {#getting-a-client-id}

Ein Autorisierungsserver erkennt deine Anwendung an ihrer **Client-ID**. Standardmäßig fordert das SDK per Dynamic Client Registration eine an, wenn sich die Person zum ersten Mal anmeldet. Dafür musst du nichts einrichten, aber nicht jeder Autorisierungsserver erlaubt es. Deshalb gibt es zwei weitere Wege: Veröffentliche ein [Client ID Metadata Document](#a-client-id-metadata-document) oder [registriere die Anwendung von Hand](#a-pre-registered-client). Für beide musst du deinen Redirect-URI kennen.

### Redirect-URIs {#redirect-uris}

Nachdem die Person zugestimmt hat, leitet der Autorisierungsserver ihren Browser mit einem Code zu deinem **Redirect-URI** weiter. Diesen Code tauscht das SDK gegen Tokens ein. Das SDK muss wissen, welcher Autorisierungsserver den Code ausgestellt hat, damit es ihn nur an diesen Server sendet ([RFC 9700](https://datatracker.ietf.org/doc/html/rfc9700#section-4.4.2)).

Deshalb braucht ein `redirect_uri` den Platzhalter **`{issuer_hash}`** im Pfad. Das SDK ersetzt ihn durch einen Hash des **Issuers**, also der URL, die den Autorisierungsserver identifiziert. Standardmäßig verwendet `BrowserAuth` den URI `http://127.0.0.1/{issuer_hash}/callback` auf einem freien Port.

### Ein Client ID Metadata Document {#a-client-id-metadata-document}

Die MCP-Spezifikation empfiehlt diesen Weg und stuft Dynamic Client Registration als veraltet ein. Du veröffentlichst unter einer HTTPS-URL ein JSON-Dokument über deine Anwendung, und diese URL ist deine Client-ID:

```json title="https://app.example.com/client.json"
{
  "client_id": "https://app.example.com/client.json",
  "client_name": "Bookshop Agent",
  "application_type": "native",
  "redirect_uris": ["http://127.0.0.1/cimd/callback"],
  "grant_types": ["authorization_code", "refresh_token"],
  "token_endpoint_auth_method": "none"
}
```

Schreibe in `redirect_uris` den Wert `cimd` anstelle von `{issuer_hash}`. Alle Autorisierungsserver leiten zu diesem einen URI weiter, daher muss sich jeder mit einem zusätzlichen `iss`-Parameter identifizieren ([RFC 9207](https://datatracker.ietf.org/doc/html/rfc9207)).

Übergib die URL des Dokuments als `client_metadata_url`:

```python title="client.py" hl_lines="8"
--8<-- "docs_src/oauth/tutorial003.py"
```

Das SDK verwendet sie bei Autorisierungsservern, die Client ID Metadata Documents und den `iss`-Parameter unterstützen. Bei allen anderen registriert es sich dynamisch.

### Ein vorab registrierter Client {#a-pre-registered-client}

Bei manchen Autorisierungsservern musst du deine Anwendung von Hand registrieren. Gib dort deinen Redirect-URI mit eingesetztem Hash an. **`issuer_hash()`** gibt den Hash zurück:

```python
from mcp.client.oauth import issuer_hash

value = issuer_hash("https://auth.example.com")
print(f"http://127.0.0.1:3030/{value}/callback")
```

Trage dann die erhaltene Client-ID in ein **`ServerSettings`**-Objekt ein, das deine Optionen für einen einzelnen MCP-Server enthält:

```python title="client.py" hl_lines="9-13"
--8<-- "docs_src/oauth/tutorial004.py"
```

* `issuer` ist der Autorisierungsserver, bei dem du die Anwendung registriert hast. Verwendet der MCP-Server einen anderen, bekommst du einen `OAuthError`.
* `redirect_uri` ist der URI, den du registriert hast, mit `{issuer_hash}` anstelle des Hashes. `BrowserAuth` lauscht dort, statt einen freien Port zu wählen.
* Wenn du ein Secret erhalten hast, ergänze im `RegisteredClient` den Parameter `client_secret=` und, falls du den Wert kennst, auch `token_endpoint_auth_method=`.

### Ein fester Redirect-URI {#a-fixed-redirect-uri}

Wenn du einen bereits registrierten URI nicht ändern kannst oder der Autorisierungsserver nur bestimmte Pfade erlaubt, setze `redirect_uri` und **`allow_fixed_redirect_uri=True`** in den `ServerSettings` dieses MCP-Servers. Mit dieser Option kann das SDK dein Client ID Metadata Document außerdem bei einem Autorisierungsserver verwenden, der `iss` nicht unterstützt. Setze sie nur für einen MCP-Server, dem du vertraust, denn das SDK kann unter Umständen nicht erkennen, welcher Autorisierungsserver einen Code ausgestellt hat.

## Von Maschine zu Maschine {#machine-to-machine}

Bei einem nächtlichen Job ist keine Person da, die sich anmelden könnte. Er verwendet den **Client-Credentials**-Grant mit eigener Client-ID und eigenem Secret:

```python title="client.py" hl_lines="10-16"
--8<-- "docs_src/oauth/tutorial005.py"
```

`issuer` ist der Autorisierungsserver, von dem du diese Zugangsdaten hast. Das SDK holt dort ein Access-Token, auch wenn der MCP-Server einen anderen Autorisierungsserver nennt, und ersetzt das Token, sobald es abläuft.

Hat dein Client einen privaten Schlüssel statt eines Secrets, [übergib `assertion_provider`](oauth-migration.md#with-a-private-key).

Erzeuge für jeden MCP-Server ein eigenes `ClientCredentialsAuth` und gib nur die `scopes` an, die er braucht. Das SDK fügt keine Scopes hinzu, die der MCP-Server anfordert, denn es gibt keine Person, die ihnen zustimmen könnte.

Die **Ressource** eines Tokens ist die URL, für die es gilt. Das SDK fordert ein Token nur für die URL des MCP-Servers an. Steht in den Metadaten des Servers eine andere Ressource, etwa sein Origin (`https://mcp.example.com`), bekommst du einen `OAuthError`. Wenn sonst niemand einen Server auf diesem Origin betreibt, kannst du den Origin als `resource=` übergeben.

## Ein bereits vorhandenes Token {#a-token-you-already-have}

Verwende `BearerAuth` für einen API-Schlüssel oder ein persönliches Access-Token:

```python title="client.py" hl_lines="8"
--8<-- "docs_src/oauth/tutorial006.py"
```

Es sendet `Authorization: Bearer <token>` mit jedem Request und löst einen `AuthorizationRequiredError` aus, wenn der Server das Token ablehnt. Die URL muss HTTPS oder eine Loopback-Adresse verwenden, sofern du nicht `allow_insecure_http=True` übergibst.

Wenn sich das Token mit der Zeit ändert, übergib eine asynchrone Funktion, die es zurückgibt. Das SDK ruft die Funktion vor jedem Request auf.

## Fehler behandeln {#handling-errors}

Schlägt die Autorisierung fehl, bekommst du einen **`OAuthError`**. Ein normales `except` fängt ihn ab, innerhalb wie außerhalb von `async with Client(...)`:

```python title="client.py" hl_lines="10-11"
--8<-- "docs_src/oauth/tutorial007.py"
```

`error.reason` ist eine Kurzbezeichnung der Ursache. Lehnt die Person ab, gibt das Beispiel `Could not sign in: access_denied` aus. Die [Referenz zu `OAuthError`](../api/mcp/client/oauth/index.md#mcp.client.oauth.OAuthError) listet die Werte auf, auf die sich dein Code verlassen kann.

Ein `OAuthError` lässt nur den aktuellen Request fehlschlagen, ein verbundener `Client` bleibt also geöffnet. Vier Unterklassen sagen dir, was als Nächstes zu tun ist:

| Exception | Ursache | Vorgehen |
| --- | --- | --- |
| `AuthorizationRequiredError` | Es gibt kein verwendbares Token, oder das Token braucht weitere Scopes. | Fordere die Person zur Autorisierung auf. `BrowserAuth` übernimmt das für dich. |
| `AuthorizationFailedError` | Die Person hat abgelehnt, oder die Anmeldung wurde nicht abgeschlossen. | Biete an, von vorn zu beginnen. |
| `OAuthUnavailableError` | Ein Server oder dein Store ist vorübergehend nicht verfügbar. | Versuche es später erneut. Die gespeicherten Tokens bleiben erhalten. |
| `PreRegistrationRequiredError` | Das SDK konnte keine Client-ID beziehen. | [Registriere vorab einen Client](#a-pre-registered-client) bei `error.issuer`. |

Schlägt die Autorisierung fehl, nachdem der MCP-Server deinen Request angenommen hat, bekommst du stattdessen einen `ConnectionClosedError` oder `RuntimeError`. Das Tool ist dann möglicherweise schon gelaufen, ein neuer Versuch könnte es also ein zweites Mal ausführen. Ein [Multi-Roundtrip-Aufruf](../handlers/multi-round-trip.md) (multi-round-trip call) kann auch nach seiner ersten Runde noch einen `OAuthError` auslösen, denn jede Runde ist ein neuer Request.

Bei Dynamic Client Registration verwendet das SDK die Client-ID in der Regel weiter, wenn sich eine Person erneut anmeldet. Unter Umständen registriert es einen neuen Client – etwa wenn der MCP-Server einen Scope verlangt, mit dem der alte Client nicht registriert wurde, oder wenn die vorherige Anmeldung nicht abgeschlossen wurde. Ein MCP-Server mit einer Protokollversion von 2025 hat deine Session möglicherweise an die alte Client-ID gebunden. In diesem Fall löst der Request einen [`SessionNotFoundError`](../troubleshooting.md#sessionnotfounderror-session-not-found) aus, und du musst die Verbindung neu aufbauen.

## Was der MCP-Server wählt {#what-the-mcp-server-chooses}

Wenn sich eine Person anmeldet, wählt der MCP-Server den Autorisierungsserver, die Ressource und die Scopes des Tokens, das er erhält. Alle drei kannst du einschränken:

* **Der Autorisierungsserver.** Wenn du weißt, welchen der MCP-Server verwenden sollte, setze `issuer` in seinen [`ServerSettings`](oauth-customising.md#settings-for-one-server).
* **Die Ressource**, also der Ort, an dem das Token gilt. Der MCP-Server kann seinen Origin wählen, etwa `https://mcp.example.com`. Wenn jemand anderes einen Server auf diesem Origin betreibt, setze `resource` auf die URL des MCP-Servers.
* **Die Scopes.** Der MCP-Server kann mehr anfordern als die `scopes` in seinen `ServerSettings`. Um eine Grenze zu setzen, [überschreibe `select_scopes`](oauth-customising.md#changing-a-step).

!!! warning
    Das SDK verlässt sich darauf, dass der Autorisierungsserver jedes Token auf dessen `resource` beschränkt, Redirect-URIs
    exakt vergleicht und `iss` sendet. Andernfalls kann ein MCP-Server ein Token erhalten, das für andere APIs gilt.

## Zusammenfassung {#recap}

* `Client(url, auth=...)` verbindet sich mit einem geschützten Server.
* `BrowserAuth` meldet eine Person an. Ergänze einen `FileOAuthStore`, damit sie über Neustarts hinweg angemeldet bleibt.
* Für die Client-ID probiert das SDK zuerst deine `ServerSettings`, dann dein Client ID Metadata Document und dann Dynamic Client Registration.
* `ClientCredentialsAuth` ist für Dienste gedacht, `BearerAuth` für ein Token, das du selbst verwaltest.
* Fange `OAuthError` oder eine seiner Unterklassen ab.

Wie du Scopes auswählst oder einen Schritt änderst, steht in **[OAuth anpassen](oauth-customising.md)**. Wenn dein Code aus `mcp.client.auth` importiert, lies **[Von OAuthClientProvider migrieren](oauth-migration.md)**.
