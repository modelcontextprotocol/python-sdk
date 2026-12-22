---
translation:
  sections: [816faf914657884c, e9cdafe473ce700f, a9fc800843674cd8, 9ce6dad829b7c640, 13175843d3588af4, 252e717889ee2f9c, 1ca0a92153792d95, 758f06399b513c1f, 501acfa2aaf4e2ed]
  tool: 1
---
# OAuthClientProvider {#oauthclientprovider}

!!! warning "Veraltet"
    Die Provider auf dieser Seite sind veraltet, funktionieren aber weiterhin. Für neuen Code siehe **[OAuth](oauth.md)**.
    Wie du bestehenden Code aktualisierst, steht in **[Von OAuthClientProvider migrieren](oauth-migration.md)**.

Manche MCP-Server sind geschützt. Schickst du ihnen einen Request ohne Token, antworten sie mit `401 Unauthorized`.

**`OAuthClientProvider`** ist eine Möglichkeit, das Token zu bekommen. Das ist überhaupt kein MCP-Objekt. Es ist ein `httpx2.Auth`, der Standard-Hook von httpx2 für „tu etwas mit jedem Request“. Du hängst ihn an einen `httpx2.AsyncClient`, übergibst diesen Client dem Streamable-HTTP-Transport und denkst nicht mehr darüber nach.

Diese Seite ist die Client-Seite. Wie dein eigener Server ein Token verlangt, steht in **[Autorisierung](../run/authorization.md)**.

## Der Provider {#the-provider}

```python title="client.py" hl_lines="44-53"
--8<-- "docs_src/oauth_clients/tutorial001.py"
```

Du gibst ihm vier Dinge:

* `server_url`: der MCP-Endpunkt, mit dem du dich verbindest. Alles Weitere findet der Provider von dort aus selbst heraus.
* `client_metadata`: das, was du in das Formular „Anwendung registrieren“ eines Autorisierungsservers eintragen würdest.
* `storage`: wo Tokens zwischen den Läufen liegen.
* `redirect_handler` und `callback_handler`: die beiden Momente, in denen ein Mensch beteiligt ist.

Sonst erwähnt nichts in der Datei OAuth. `main()` sieht nie ein Token.

### Client-Metadaten {#client-metadata}

`OAuthClientMetadata` ist das echte Registrierungsdokument aus [RFC 7591](https://datatracker.ietf.org/doc/html/rfc7591), als Pydantic-Modell.

Du setzt zwei Felder. Die Standardwerte füllen den Rest: `grant_types` ist bereits `["authorization_code", "refresh_token"]` und `response_types` ist bereits `["code"]` – genau der Flow, den dieser Provider ausführt.

!!! check
    Weil es ein Pydantic-Modell ist, validiert es, **bevor ein einziges Byte über das Netzwerk geht**.
    Lass `redirect_uris` weg, und die Konstruktion scheitert sofort mit einem `ValidationError`, der
    das Feld benennt:

    ```text
    redirect_uris
      Field required [type=missing, input_value={'client_name': 'Bookshop Agent'}, input_type=dict]
    ```

    Kein Browser geöffnet, keine halbfertige Registrierung auf dem Autorisierungsserver zurückgelassen.

### Token-Speicherung {#token-storage}

**`TokenStorage`** ist ein `Protocol` mit vier async-Methoden. Du erbst von nichts; schreib die Methoden, und jede beliebige Klasse ist ein Token-Speicher:

* `get_tokens` / `set_tokens` halten das `OAuthToken`: Access-Token, Refresh-Token, Ablaufzeit, Scope und die Angabe, wer es für welchen Client ausgestellt hat (`bound_issuer`, `bound_client_id`). Speichere jedes Feld. Gibt `get_tokens` ein Token ohne `bound_issuer` und `bound_client_id` zurück, erneuert der Provider es nicht, und die Person muss sich neu anmelden, wenn es abläuft.
* `get_client_info` / `set_client_info` halten die `OAuthClientInformationFull`, die der Autorisierungsserver ausgestellt hat, als der Provider dich registrierte – einschließlich deiner `client_id`.

Die In-Memory-Variante oben funktioniert. Sie vergisst aber auch alles, wenn der Prozess endet, sodass der nächste Lauf das ganze Prozedere noch einmal durchläuft. Speichere sie in einer Datei oder im Schlüsselbund deiner Plattform, und der nächste Lauf bleibt stumm.

!!! tip
    Speichere `client_info`, nicht nur die Tokens. Der Provider registriert sich dynamisch, wenn er
    beim ersten Mal keine gespeicherte `client_info` findet. Wirfst du sie weg, erzeugst du bei jedem Lauf eine neue Registrierung.

### Die zwei Handler {#the-two-handlers}

Der Authorization-Code-Flow braucht genau einmal einen Menschen: Jemand muss sich anmelden und auf „Zulassen“ klicken.

* **`redirect_handler`** wird mit der fertig gebauten Autorisierungs-URL aufgerufen und abgewartet. `client_id`, `redirect_uri`, `state` und die PKCE-Challenge stecken bereits darin. Deine einzige Aufgabe ist, einen Browser dorthin zu bringen. Eine Desktop-App ruft `webbrowser.open` auf; diese Datei gibt sie aus.
* **`callback_handler`** wird als Nächstes aufgerufen und abgewartet. Er wartet, bis die Person wieder auf deinem `redirect_uri` landet, und gibt die Query-Parameter dieses Redirects als `AuthorizationCodeResult` zurück.

Ein echter Client betreibt unter dem Redirect-URI einen kleinen lokalen HTTP-Server, statt `input()` aufzurufen. Die Form ist identisch: weitergeleitet werden, `code`, `state` und `iss` zurückgeben.

!!! warning
    Reiche `state` und `iss` genau so durch, wie sie angekommen sind. Der Provider vergleicht `state` mit dem Wert,
    den er generiert hat, und `iss` mit dem Issuer, den er ermittelt hat, und lehnt eine Abweichung ab. Sie sind die
    Schutzmaßnahmen gegen CSRF und Server-Verwechslung.

### In den `Client` {#into-the-client}

Sieh dir `main()` an. Der Provider kommt an den **httpx2-Client**, der httpx2-Client kommt in `streamable_http_client(url, http_client=...)`, und dieser Transport kommt in `Client`.

`streamable_http_client` hat kein Keyword `auth=`. Alles auf HTTP-Ebene (Auth, Header, Timeouts, Proxys) gehört auf den `httpx2.AsyncClient`, den du mitbringst. Diese Schichtung steht in **[Client-Transporte](transports.md)**. Musst du nur Auth setzen, baut `Client(url, auth=oauth)` den HTTP-Client für dich.

## Was der Provider für dich tut {#what-the-provider-does-for-you}

Wenn `Client` zum ersten Mal einen Request schickt, antwortet der Server mit `401`. Der Provider übernimmt:

1. **Discovery.** Er liest den `WWW-Authenticate`-Header, holt die Protected Resource Metadata des Servers von `/.well-known/oauth-protected-resource`, erfährt, welcher Autorisierungsserver diese Ressource schützt, und holt die Metadaten *dieses* Servers. (Ein älterer Server, der keine Ressourcen-Metadaten veröffentlicht, wird stattdessen an seinem eigenen Origin nach Autorisierungsserver-Metadaten gefragt.) So oder so müssen die Metadaten als `issuer` den Server nennen, für den sie geholt wurden; alles andere wird abgelehnt.
2. **Registrierung.** Nichts im Speicher? Er registriert dich dynamisch mit deiner `OAuthClientMetadata` und speichert das Ergebnis.
3. **Autorisierung.** Er generiert das PKCE-Paar und einen `state`, baut die Autorisierungs-URL, wartet auf deinen `redirect_handler` und dann auf deinen `callback_handler`, der den Code liefert.
4. **Austausch.** Er tauscht den Code gegen ein `OAuthToken`, speichert es und wiederholt deinen ursprünglichen Request mit `Authorization: Bearer ...`.

Danach ist Ruhe. Tokens kommen aus dem Speicher, ein abgelaufenes Access-Token wird mit dem Refresh-Token erneuert, und erst wenn nichts davon klappt, führt er den Flow erneut aus. Das Erneuern funktioniert auch nach einem Neustart deines Clients: Lehnt der MCP-Server ein gespeichertes Token mit einem `401` ab, führt der Provider die Discovery aus, prüft, ob der Autorisierungsserver noch derselbe ist, der das Token ausgestellt hat, und erneuert das Token.

Eine Transportregel gilt für alle diese Requests: Wie der MCP-Request, in dem sie laufen, folgen sie einem Redirect nur, wenn er auf demselben Origin bleibt und die Methode beibehält (etwa ein 307/308 wegen eines Schrägstrichs am Ende), und behandeln jeden anderen Redirect so, als würde diese URL nicht antworten.

Außerdem tragen sie den `User-Agent` dieses MCP-Requests. Kein anderer Header wird daraus übernommen, weil der Autorisierungsserver Dritten gehören kann.

Nichts davon hast du geschrieben. Die übrigen Keyword-Argumente sind optional. `select_scopes`, `client_metadata_url` und `generate_state` haben unten jeweils einen eigenen Abschnitt.

### Ausprobieren {#try-it}

Der In-Memory-`Client(server)`, den deine Tests verwenden, hilft hier nicht: Der ganze Sinn des Flows ist ein HTTP-`401`, und zwischen einem In-Memory-Client und seinem Server gibt es kein HTTP.

Das Repository liefert die Live-Variante mit. `examples/servers/simple-auth/` betreibt einen eigenständigen Autorisierungsserver und einen geschützten MCP-Server; `examples/clients/simple-auth-client/` ist der Client dieser Seite, ausgebaut zu einem kleinen CLI. Sein README enthält die beiden Befehle: Starte die Server, lass den Client gegen sie laufen, und du siehst die vier Schritte vorbeiziehen.

## Scopes auswählen {#choosing-scopes}

Standardmäßig entscheidet der MCP-Server, welche Scopes du anforderst. Der Provider fordert die Scopes aus dem `WWW-Authenticate`-Header der `401`-Response an, andernfalls alle aus den Protected Resource Metadata des Servers. Diese überschreiben jeden `scope`, den du konfiguriert hast.

Um selbst auszuwählen, übergib **`select_scopes`**:

```python title="client.py" hl_lines="44-45 57"
--8<-- "docs_src/oauth_clients/tutorial003.py"
```

Die Funktion erhält die Scopes, die der Provider gleich anfordern will, und gibt die zurück, die du haben möchtest. Kündigt der Server `books:read`, `books:write` und `billing:admin` an, verwendet dieser Client bei Registrierung und Anmeldung nur `books:read`. Tokens oder Registrierungen, die schon im Speicher liegen, behalten ihre Scopes.

Du kannst auch Scopes hinzufügen oder das Argument ignorieren und eine feste Liste zurückgeben. Behalte `offline_access`, wenn es enthalten ist: Manche Autorisierungsserver stellen sonst kein Refresh-Token aus.

Deine Funktion läuft erneut, wenn der Server einen Request mit einem `403` beantwortet und darin weitere Scopes verlangt. Lässt du diese weg, schlägt der Request fehl, und der Provider behält sein bisheriges Token.

!!! warning
    Eine leere Liste bedeutet nicht „kein Zugriff“. Dann wird gar kein `scope` gesendet, und der
    Autorisierungsserver kann seine Standard-Scopes gewähren.

Gibt der MCP-Server keine Scopes an, fällt der Provider auf alle Scopes zurück, die der *Autorisierungsserver* auflistet. Dieser Fallback ist **[veraltet](../deprecated.md#deprecated-sdk-helpers)**. Gib für einen solchen Server deshalb eine feste Liste zurück.

## Client ID Metadata Documents {#client-id-metadata-documents}

Die Revision 2026-07-28 der Spezifikation erklärt die dynamische Client-Registrierung für veraltet, zugunsten von **Client ID Metadata Documents** (CIMD). Statt jedem Autorisierungsserver, dem er begegnet, per POST eine frische Registrierung zu schicken, veröffentlicht dein Client ein einziges JSON-Dokument über sich selbst unter einer stabilen HTTPS-URL, und diese URL *ist* seine `client_id`. Der Autorisierungsserver holt das Dokument; der Provider fasst es nie an.

Das SDK spricht es bereits: Übergib die URL als `client_metadata_url=`, wenn du den Provider erzeugst. Wenn die Metadaten des Autorisierungsservers `client_id_metadata_document_supported: true` ankündigen, überspringt der Provider den `/register`-Request komplett: Die URL geht als `client_id` in den Flow, und es gibt kein `client_secret`. Wenn der Server es nicht ankündigt (die meisten tun das noch nicht) oder du nie eine URL übergibst, fällt der Provider **stillschweigend** auf die dynamische Registrierung zurück, und alles oben funktioniert genau wie beschrieben. Eine gespeicherte `client_info` hat weiterhin Vorrang vor beidem.

Die URL muss HTTPS sein und einen Pfad haben, der nicht das Wurzelverzeichnis ist; alles andere ist ein `ValueError` bei der Konstruktion, bevor irgendein Netzwerkverkehr stattfindet. Das mitgelieferte `examples/clients/simple-auth-client/` nimmt sie als Umgebungsvariable `MCP_CLIENT_METADATA_URL` entgegen.

## Ein eigener `state` {#your-own-state}

Angenommen, deine App meldet viele Buchläden über einen einzigen Redirect-URI an. Wird eine Person dorthin weitergeleitet, musst du wissen, welcher Laden sich gerade anmeldet.

Der Autorisierungsserver schickt `state` unverändert zurück, du kannst also die ID des Ladens darin unterbringen. Übergib **`generate_state`**:

```python title="client.py" hl_lines="17-18 29"
--8<-- "docs_src/oauth_clients/tutorial004.py"
```

Der Provider ruft deine Funktion bei jeder Anmeldung auf. Dein Redirect-Endpunkt liest die ID des Ladens aus `state` und reicht `code`, `state` und `iss` an den wartenden `callback_handler` dieses Ladens weiter. Der Provider prüft weiterhin, ob `state` genau dem entspricht, was deine Funktion zurückgegeben hat.

!!! warning
    `state` ist der Schutz gegen CSRF. Der Wert darf deshalb nicht zu erraten sein und muss jedes Mal neu sein. Nimm immer
    einen zufälligen Teil auf. Außerdem ist der Wert in der URL sichtbar, schreib also keine Secrets hinein.

    Prüfe in deinem Redirect-Endpunkt, ob die Session des Browsers zu dem Laden gehört, dessen ID in
    `state` steht. Sonst kann ein Laden seine Autorisierungs-URL an einen anderen schicken und dessen Token bekommen.

## Maschine zu Maschine {#machine-to-machine}

Ein nächtlicher Job, ein CI-Schritt, ein anderer Dienst. Es gibt keinen Browser und niemanden, der auf „Zulassen“ klickt. Das ist der **Client-Credentials**-Grant: Du besitzt bereits eine `client_id` und ein `client_secret`, und der Token-Endpunkt ist der ganze Flow.

`ClientCredentialsOAuthProvider` ist dasselbe `httpx2.Auth`, ohne den Menschen:

```python title="client.py" hl_lines="4 27-33"
--8<-- "docs_src/oauth_clients/tutorial002.py"
```

Was sich geändert hat:

* Keine `OAuthClientMetadata`, keine Handler. Du übergibst `client_id` und `client_secret`; der Provider baut eine minimale `client_credentials`-Registrierung darum herum und überspringt die dynamische Registrierung komplett.
* `issuer` benennt den Autorisierungsserver, der diese Zugangsdaten ausgestellt hat; verwende den `issuer`-Wert, den sein Dokument unter `/.well-known/oauth-authorization-server` zurückgibt. Die Discovery läuft weiterhin wie oben, aber Token-Requests werden ausschließlich aus Metadaten für *diesen* Issuer gebaut; zeigt der MCP-Server irgendwo anders hin, bricht der Flow stattdessen mit einem `OAuthFlowError` ab. Ihn wegzulassen ist veraltet, und ab 3.0 ist er erforderlich (siehe **[Veraltete Features](../deprecated.md#deprecated-sdk-helpers)**); bis dahin warnt der Provider und verwendet den Autorisierungsserver, den die Discovery findet.
* Alles danach ist identisch: dasselbe `TokenStorage`, dasselbe [`select_scopes`](#choosing-scopes), derselbe `httpx2.AsyncClient(auth=...)`, derselbe `streamable_http_client`.

Standardmäßig reist das Secret als HTTP Basic Auth im Token-Request (`client_secret_basic`). Übergib `token_endpoint_auth_method="client_secret_post"`, um es stattdessen in den Formular-Body zu legen. Manche Autorisierungsserver akzeptieren nur eine der beiden Varianten.

!!! tip
    Lies `client_secret` aus der Umgebung oder einem Secret-Manager, nie aus der Versionsverwaltung.

!!! info
    Ein weiterer Provider liegt in `mcp.client.auth.extensions.client_credentials`:
    **`PrivateKeyJWTOAuthProvider`**, für Clients, die sich mit einem JWT statt einem
    gemeinsamen Secret authentifizieren (`private_key_jwt`, die Variante mit Schlüsselpaar und Workload-Identität). Er folgt
    demselben Muster: einen erzeugen (er nimmt denselben optionalen `issuer` entgegen), auf `auth=` setzen. Dasselbe Modul liefert
    `SignedJWTParameters` und `static_assertion_provider`, zwei Helfer, die seine Assertion bauen.

Es gibt noch eine Situation ohne Menschen: Der Client gehört zu einem Unternehmen, dessen Identity Provider – nicht die Person am Host – entscheidet, welche MCP-Server er erreichen darf. Das ist ein anderer Grant mit eigenem Vertrauensmodell und eigener Seite: **[Identity Assertion](identity-assertion.md)**.

## Wenn es fehlschlägt {#when-it-fails}

Wenn der OAuth-Flow schiefgeht, löst der Provider einen `OAuthFlowError` aus `mcp.client.auth` aus. Er hat zwei Unterklassen. `OAuthRegistrationError` bedeutet, dass die Registrierung keinen Client ergeben hat, den du verwenden kannst: Der Autorisierungsserver hat die Registrierung abgelehnt, oder er hat dich zwar registriert, aber mit Zugangsdaten, die dieser Flow nicht verwenden kann (zum Beispiel eine Authentifizierungsmethode, die er nicht implementiert). `OAuthTokenError` bedeutet, dass kein Token beschafft werden konnte: Der Token-Endpunkt hat abgelehnt, oder ein gespeicherter Client-Eintrag trägt eine Authentifizierungsmethode, die dieser Client nicht anwenden kann – das wird beim Bauen des Token-Requests gemeldet statt gesendet. Ein einziges `except OAuthFlowError:` deckt Discovery, Registrierung, Autorisierung und Austausch ab.

Nicht alles ist ein Flow-Fehler. Das Netzwerk kann weiterhin ausfallen; das sind gewöhnliche `httpx2`-Exceptions, und sie werden unverändert durchgereicht.

## Zusammenfassung {#recap}

* `OAuthClientProvider` ist ein `httpx2.Auth`. Setze ihn auf einen `httpx2.AsyncClient`, übergib diesen an `streamable_http_client(url, http_client=...)`, und `Client` erfährt nie, dass OAuth stattgefunden hat.
* Du lieferst vier Dinge: die Server-URL, eine `OAuthClientMetadata`, ein `TokenStorage` und das Paar aus Redirect- und Callback-Handler.
* `TokenStorage` ist ein `Protocol`: vier async-Methoden, keine Basisklasse. Speichere `client_info` ebenso dauerhaft wie die Tokens.
* Discovery, Registrierung (dynamisch oder über ein **Client ID Metadata Document**), PKCE, die Prüfungen von `state` und `iss` sowie die Token-Erneuerung sind Aufgabe des Providers, nicht deine.
* Der Server entscheidet, welche Scopes du anforderst, es sei denn, du übergibst `select_scopes`.
* `ClientCredentialsOAuthProvider` ist die Variante ohne Menschen: `client_id` + `client_secret`, keine Handler, kein Browser.
* `generate_state` legt deine eigenen Daten in `state` ab – für den Fall, dass sich viele Anmeldungen einen Redirect-URI teilen.
* Jeder OAuth-Fehlschlag ist ein `OAuthFlowError`; `OAuthRegistrationError` und `OAuthTokenError` sind seine Unterklassen.

Die andere Hälfte dieses Handshakes – wie dein *Server* das Token verlangt – steht in **[Autorisierung](../run/authorization.md)**.
