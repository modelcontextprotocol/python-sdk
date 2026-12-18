---
translation:
  sections: [5594ce924bb2abd5, 3dbd3d5cbc2b9182, c22912d66c8373fc, a626adceabbeccf1, f50fa93a7896c526, b367f901200b7ce0, fc67a09466450745, ca2b3293fcca6284, 920e6f429a645f41]
  tool: 1
---
# Von OAuthClientProvider migrieren {#migrating-from-oauthclientprovider}

`OAuthClientProvider` und die anderen Provider in `mcp.client.auth` sind veraltet, an ihre Stelle tritt **[`mcp.client.oauth`](oauth.md)**. Die Provider funktionieren weiterhin, du kannst deine Anwendung also Stück für Stück migrieren.

| Bisher | Ersatz |
| --- | --- |
| `OAuthClientProvider` in einem Skript, einem CLI oder einer Desktop-Anwendung | [`BrowserAuth`](#a-cli) |
| `OAuthClientProvider` in einer Webanwendung | [`OAuthApp`](#a-web-application) |
| `ClientCredentialsOAuthProvider` | [`ClientCredentialsAuth`](#a-background-job) |
| `PrivateKeyJWTOAuthProvider` | [`ClientCredentialsAuth` mit `assertion_provider`](#with-a-private-key) |
| `IdentityAssertionOAuthProvider` | [`OAuthApp` mit `jwt_bearer`](#identity-assertion) |

Nachdem du `OAuthClientProvider` ersetzt hast, meldet sich jede Person noch einmal an, es sei denn, du [kopierst ihre Tokens](#keeping-users-signed-in). Lösche in beiden Fällen zum Schluss die Tokens, die dein `TokenStorage` gespeichert hat.

## Ein CLI {#a-cli}

Dieses CLI durchsucht eine Buchhandlung und speichert die Tokens der Person zwischen den Aufrufen:

```python title="cli.py (before)"
--8<-- "docs_src/oauth_migration/tutorial001.py"
```

Ersetze den Provider und seine beiden Handler durch **`BrowserAuth`** und deine Speicherklasse durch **`FileOAuthStore`**:

```python title="cli.py (after)" hl_lines="10-12"
--8<-- "docs_src/oauth_migration/tutorial002.py"
```

* `BrowserAuth` öffnet den Browser und wartet auf die Weiterleitung. Falls du einen lokalen Callback-Server geschrieben hast, lösche ihn.
* `FileOAuthStore` verschlüsselt die Tokens. [Der Schlüssel für die Verschlüsselung](oauth.md#the-encryption-key) zeigt, wie du den Schlüssel erzeugst und im Schlüsselbund der Person aufbewahrst.
* Wenn dein CLI über SSH läuft, kannst du [die Person weiterhin bitten, die URL einzufügen](oauth-customising.md#your-own-sign-in-interface).

## Eine Webanwendung {#a-web-application}

Dieser Chat-Assistent durchsucht die Buchhandlung für viele Personen. Ersetze `Chat` durch die Session-Klasse deiner eigenen Anwendung.

Mit `OAuthClientProvider` wartet die Suche, während sich die Person anmeldet. Der Callback muss deshalb denselben Prozess erreichen:

```python title="assistant.py (before)"
--8<-- "docs_src/oauth_migration/tutorial003.py"
```

Mit **`OAuthApp`** löst die Suche `AuthorizationRequiredError` aus, statt zu warten. Du sendest den Link und führst die Suche nach dem Callback erneut aus:

```python title="assistant.py (after)" hl_lines="9-13 24 28-33 41-45 49-50"
--8<-- "docs_src/oauth_migration/tutorial004.py"
```

* Eine einzige `OAuthApp` und ein Store ersetzen den Provider und den `TokenStorage`, die du bisher für jede Person hattest. Um Tokens in deiner Datenbank zu speichern, [schreibe einen `OAuthStore`](oauth-many-users.md#writing-a-store).
* Jeder Prozess, der denselben Store nutzt, kann den Callback verarbeiten. Was du als `data` an `start_authorization()` übergibst, kommt als `result.data` zurück.
* `result.repeated` ist wahr, wenn die Person die Callback-Seite neu lädt. Prüfe den Wert, damit das Tool nicht zweimal läuft.
* Dein Redirect-URI braucht jetzt [`{issuer_hash}`](oauth.md#redirect-uris) im Pfad. Das SDK setzt für jeden Autorisierungsserver einen anderen Wert ein. Mache daraus also einen Pfadparameter in deiner Callback-Route.
* Zeige die Autorisierungs-URL als Link an, statt dorthin weiterzuleiten, denn der MCP-Server bestimmt diese URL.

In **[OAuth für viele Personen](oauth-many-users.md)** findest du eine vollständige Anwendung samt Routen.

## Ein Hintergrundjob {#a-background-job}

Dieser nächtliche Job meldet, welche Bücher nicht auf Lager sind. Er hat eine eigene Client-ID und ein eigenes Secret:

```python title="job.py (before)"
--8<-- "docs_src/oauth_migration/tutorial005.py"
```

Ersetze den Provider durch die Klasse **`ClientCredentialsAuth`**, die ihr Token im Arbeitsspeicher hält:

```python title="job.py (after)" hl_lines="10-17"
--8<-- "docs_src/oauth_migration/tutorial006.py"
```

* `issuer` ist die URL des Autorisierungsservers, von dem du die Client-ID bekommen hast. `scopes` listet die Berechtigungen auf, die dein Job braucht. Der alte Provider hat sie vom MCP-Server übernommen.
* Falls du `token_endpoint_auth_method` übergeben hast, entferne das Argument. Das SDK wählt die Methode.
* Das SDK fordert ein Token für `SERVER_URL` an. Erwartet der MCP-Server ein Token für eine andere URL, bekommst du einen `OAuthError`. Lies nach, [wann du `resource` übergibst](oauth.md#machine-to-machine).

### Mit einem privaten Schlüssel {#with-a-private-key}

`ClientCredentialsAuth` ersetzt auch `PrivateKeyJWTOAuthProvider`. Übergib statt eines Secrets deinen vorhandenen `assertion_provider`:

```python title="auth.py" hl_lines="11"
--8<-- "docs_src/oauth_migration/tutorial007.py"
```

`SignedJWTParameters` und `static_assertion_provider` sind nicht veraltet.

## Identity Assertion {#identity-assertion}

Ersetze für **[Identity Assertion](identity-assertion.md)** den `IdentityAssertionOAuthProvider` durch eine `OAuthApp`, die den Grant **`jwt_bearer`** verwendet:

```python title="auth.py" hl_lines="13-14 25-27"
--8<-- "docs_src/oauth_migration/tutorial008.py"
```

* `get_assertion` ersetzt deinen `assertion_provider`. Lies die Audience aus `context.issuer` und die Ressource aus `context.resource`.
* Erzeuge die `OAuthApp` nur einmal. Übergib für jede Person `oauth.auth(SERVER_URL, user_id=...)` als `auth` an `Client`.
* Liste jeden Scope auf, den du brauchst, denn das SDK ergänzt keine Scopes, die der MCP-Server anfordert.

## Weitere Optionen {#other-options}

Einige Optionen liegen jetzt in [`ServerSettings`](oauth-customising.md#settings-for-one-server). Übergib sie als `server_settings={SERVER_URL: ServerSettings(...)}` an `BrowserAuth` oder `OAuthApp`.

| Bisher | Ersatz |
| --- | --- |
| Eine Client-ID, die du von Hand registriert hast und aus `get_client_info()` zurückgibst | [`ServerSettings(client=...)`](oauth.md#a-pre-registered-client) |
| `client_metadata_url` | [Dasselbe Argument](oauth.md#a-client-id-metadata-document), das nur verwendet wird, wenn der Autorisierungsserver `iss` unterstützt |
| `redirect_uris` | `redirect_uri` mit [`{issuer_hash}`](oauth.md#redirect-uris) im Pfad |
| `scope="read write"` | `ServerSettings(scopes=["read", "write"])` |
| Andere `OAuthClientMetadata`-Felder, etwa `logo_uri` | `registration_params={"logo_uri": ...}` |
| `select_scopes` | [`OAuthSteps.select_scopes`](oauth-customising.md#changing-a-step) |
| `generate_state` | `start_authorization(data=...)` |
| `validate_resource_url` | `ServerSettings(resource=...)` |
| Eine Unterklasse von `OAuthClientProvider` | [Eine Unterklasse von `OAuthSteps`](oauth-customising.md#changing-a-step) |

## Vor dem Deployment {#before-you-deploy}

* **Registriere deinen neuen Redirect-URI.** Wenn du [deinen Client von Hand registriert](oauth.md#a-pre-registered-client) hast oder ein [Client ID Metadata Document](oauth.md#a-client-id-metadata-document) veröffentlichst, füge den neuen URI dort hinzu. Falls du den URI nicht ändern kannst, lies [Ein fester Redirect-URI](oauth.md#a-fixed-redirect-uri).
* **Übergib deine Proxy- und TLS-Einstellungen.** OAuth-Requests laufen jetzt über einen separaten HTTP-Client. Konfiguriere ihn mit `http_client_factory=lambda: httpx2.AsyncClient(...)`.
* **Fange [`OAuthError`](oauth.md#handling-errors) ab.** Diese Exception ersetzt `OAuthFlowError` und die `httpx2`-Exceptions, die bisher bei OAuth-Requests ausgelöst wurden.
* **Baue die Verbindung nach einem [`SessionNotFoundError`](oauth.md#handling-errors) neu auf.** Mit Dynamic Client Registration kann eine erneute Anmeldung jetzt deine Client-ID ändern, etwa um einen Scope hinzuzufügen. Das kann eine offene Session der 2025er-Generation beenden.
* **Suche nach `http://`-URLs.** Außer bei einer Loopback-Adresse wie `localhost` brauchen sie `allow_insecure_http=True` in `ServerSettings` oder `ClientCredentialsAuth`. Setze für einen `http://`-Autorisierungsserver außerdem `issuer`.
* **Teste die Anmeldung bei jedem MCP-Server.** Das SDK lehnt einen Autorisierungsserver ab, der [keine PKCE-Unterstützung angibt](oauth-customising.md#servers-that-dont-advertise-pkce).

## Anmeldungen beibehalten {#keeping-users-signed-in}

Wenn du dem MCP-Server vertraust und weißt, welcher Autorisierungsserver deine gespeicherten Tokens ausgestellt hat, kannst du sie mit **`set_tokens`** in den neuen Store kopieren. Andernfalls, etwa wenn Personen ihre eigenen MCP-Server hinzufügen, lass sie sich erneut anmelden.

```python title="migrate.py" hl_lines="4 29"
--8<-- "docs_src/oauth_migration/tutorial009.py"
```

* Rufe `copy_tokens` einmal pro Person und MCP-Server auf. Um `auth` zu erhalten, rufe `.for_server(url)` auf deinem `BrowserAuth`-Objekt oder `.auth(url, user_id=...)` auf deiner `OAuthApp` auf.
* `ISSUER` ist der Autorisierungsserver, der die Tokens ausgestellt hat. Setze den Wert selbst, statt ihn aus `discovery` zu lesen. So löst `set_tokens` einen `OAuthError` aus, falls der MCP-Server inzwischen einen anderen Autorisierungsserver verwendet. Das Beispiel überspringt Tokens und Clients, die mit einem anderen Issuer gespeichert wurden.
* Das Beispiel gilt für einen dynamisch registrierten Client. Steht dein Client in `ServerSettings`, lass `client` weg.
* Mit `overwrite=False` bleiben alle Tokens erhalten, die schon im neuen Store liegen.

Ein Refresh-Token funktioniert unter Umständen nur einmal. Nimm den alten Provider deshalb außer Betrieb, bevor du seine Tokens kopierst, und lösche danach die alte Kopie.

## Zusammenfassung {#recap}

* Verwende `BrowserAuth` für eine Person, `OAuthApp` für viele Personen und `ClientCredentialsAuth` für einen Job oder Dienst.
* Eine Webanwendung fängt `AuthorizationRequiredError` ab, statt auf den Callback zu warten.
* Dein Redirect-URI ändert sich. Aktualisiere ihn also überall, wo du ihn registriert hast.
* Alle melden sich noch einmal an, es sei denn, du kopierst ihre Tokens mit `set_tokens`.
