---
translation:
  sections: [af8b459d2fd1f994, 80e73abaca6e0652, a5315d109c7b363d, e8c66530f48f7b22, 54a6697833fcc1d9, 6788d41d9204b7ed, 7f1509248a4837f4, 6d72268df19466e0]
  tool: 1
---
# Autorisierung {#authorization}

Über Streamable HTTP ist dein MCP-Server ein ganz gewöhnlicher Webdienst, und du schützt ihn so, wie du jeden Webdienst schützt: mit OAuth-2.1-Bearer-Tokens.

In der Sprache von OAuth ist dein Server ein **Resource Server**. Er meldet nie jemanden an und stellt nie ein Token aus. Er tut genau eine Sache: Er sieht sich bei jedem Request den `Authorization`-Header an und entscheidet, ob das Token darin gültig ist.

Diese Seite behandelt die Server-Seite. Ein Client, der deinen Authorization Server findet und das Token holt, steht unter **[OAuth](../client/oauth.md)**.

## Die drei Beteiligten {#the-three-parties}

* Der **Authorization Server** meldet Personen an und stellt Access Tokens aus. Den schreibst du nicht. Das ist dein Identity Provider (Auth0, Keycloak, Entra, dein eigener).
* Der **Resource Server** ist dein MCP-Server. Er prüft das Token bei jedem Request.
* Der **Client** findet heraus, welchem Authorization Server du vertraust, holt sich dort ein Token und schickt es dir als `Authorization: Bearer <token>` zurück.

Das ist das ganze Dreieck. Alles auf dieser Seite betrifft den mittleren Punkt.

## Ein Token-Verifier {#a-token-verifier}

Das SDK hat keine Meinung dazu, wie ein gültiges Token aussieht. Das sagst du ihm, indem du **`TokenVerifier`** implementierst:

```python title="server.py" hl_lines="14-16 21-27"
--8<-- "docs_src/authorization/tutorial001.py"
```

* `TokenVerifier` ist ein Protokoll mit einer einzigen asynchronen Methode. `verify_token` bekommt das rohe Token aus dem `Authorization`-Header und gibt ein **`AccessToken`** zurück, wenn es gültig ist, und `None`, wenn nicht. Mehr gibt es nicht zu implementieren.
* Dieser hier schlägt das Token in einer Tabelle nach; jeder Eintrag hält fest, für welche Ressource es ausgestellt wurde. Ein echter prüft eine JWT-Signatur oder ruft den Token-Introspection-Endpunkt des Authorization Servers auf und meldet in `AccessToken.resource`, für wen das Token ausgestellt wurde (sein `aud`). Dieser Code gehört dir; das SDK ruft ihn nur auf.
* `token_verifier=` und `auth=` treten immer gemeinsam auf. Übergibst du das eine ohne das andere, löst `MCPServer(...)` einen `ValueError` aus, bevor auch nur ein Request bedient wird.

`AuthSettings` ist das öffentliche Gesicht deines Resource Servers:

* `issuer_url`: der Authorization Server, der deine Tokens ausstellt.
* `resource_server_url`: die öffentliche URL dieses MCP-Endpunkts. Sie gibt an, für *welche* Ressource ein Token gilt, und das SDK bildet daraus die URL der [Protected Resource Metadata](#discovery).
* `required_scopes`: jedes Token muss alle davon tragen.
* `validate_token_resource`: lehnt jedes Token ab, dessen `AccessToken.resource` nicht `resource_server_url` ist. Lässt du es ungesetzt, während `resource_server_url` gesetzt ist, gibt es eine Warnung (`MCPDeprecationWarning`) und es verhält sich wie `False`; ab 3.0 ist `True` der Standardwert für Resource Server.
  * Schalte es ein, wenn dein Authorization Server Tokens an die `resource` bindet, die der Client angefordert hat – MCP-Clients senden sie immer. Halte `resource_server_url` exakt auf der URL, mit der sich Clients verbinden.
  * Lass es aus, wenn dein Authorization Server eigene Audience-Bezeichner verwendet (einen Auth0-API-Identifier, eine Entra-Application-ID), und prüfe `aud` stattdessen in deinem Verifier: Gib für ein Token, das nicht für diesen Server bestimmt ist, `None` zurück.
  * Ist `aud` eine Liste, trage in `resource` den Eintrag ein, der `resource_server_url` entspricht.

!!! tip
    `examples/servers/simple-auth/` im SDK-Repository enthält einen `IntrospectionTokenVerifier`, der den
    [RFC-7662](https://datatracker.ietf.org/doc/html/rfc7662)-Endpunkt eines echten Authorization Servers aufruft. Diese Form haben die meisten Verifier in Produktion.

## Was du über HTTP bekommst {#what-you-get-over-http}

Autorisierung steckt in HTTP-Headern, es gibt sie also nur auf den HTTP-Transporten. Betreibe den Server auf dem Transport, den du bereitstellst: `mcp.run(transport="streamable-http")` macht ihn unter `http://127.0.0.1:8000/mcp` erreichbar, und alles Weitere steht in **[Den Server betreiben](index.md)**. Die App hat jetzt zwei Routen:

```text
/mcp
/.well-known/oauth-protected-resource/mcp
```

Du hast ein Tool registriert. Die zweite Route stammt vom SDK.

### Discovery {#discovery}

Schick ein `GET` an diesen Well-Known-Pfad, und du bekommst **Protected Resource Metadata nach [RFC 9728](https://datatracker.ietf.org/doc/html/rfc9728)**, direkt aus deinen `AuthSettings` gebaut:

```json
{
  "resource": "http://127.0.0.1:8000/mcp",
  "authorization_servers": ["https://auth.example.com/"],
  "scopes_supported": ["notes:read"],
  "bearer_methods_supported": ["header"]
}
```

Über dieses Dokument findet ein Client, der noch nie von deinem Server gehört hat, den Weg hinein: Er liest `authorization_servers` und holt sich dort ein Token. Nichts davon hast du geschrieben.

!!! check
    Ruf `/mcp` ohne Token auf, und der Server lehnt den Request ab:

    ```text
    HTTP/1.1 401 Unauthorized
    WWW-Authenticate: Bearer resource_metadata="http://127.0.0.1:8000/.well-known/oauth-protected-resource/mcp"

    {"error": "invalid_token", "error_description": "Authentication required"}
    ```

    Nichts wurde geparst, kein Tool ist gelaufen. Und der `resource_metadata`-Verweis in `WWW-Authenticate`
    macht Discovery automatisch: 401 -> Metadaten-Dokument -> Authorization Server -> Token -> erneuter Versuch.

    Ein Token, für das dein Verifier `None` zurückgegeben hat, führt zur gleichen 401, zusätzlich mit `error="invalid_token"` im
    Header. Ein gültiges Token ohne `notes:read` führt zu einer 403, und `scope="notes:read"` sagt dem Client, was er anfordern soll.

!!! warning
    Nichts davon schützt `stdio`. Eine Pipe hat keinen `Authorization`-Header, also wird `token_verifier` dort nie
    befragt. Die Sicherheitsgrenze eines `stdio`-Servers ist der Prozess, der ihn gestartet hat. Dasselbe
    gilt für den In-Memory-`Client(mcp)`, den du in Tests verwendest: Er verbindet sich direkt mit dem Server-Objekt
    und überspringt die HTTP-Schicht, Autorisierung eingeschlossen.

## Die Identität des Aufrufers {#the-callers-identity}

In jedem Handler ist **`get_access_token()`** das `AccessToken`, das dein Verifier für den aktuellen Request zurückgegeben hat:

```python title="server.py" hl_lines="4 35-38"
--8<-- "docs_src/authorization/tutorial002.py"
```

* Es funktioniert in Tools, Ressourcen und Prompts, und du musst nichts herumreichen: Die Auth-Middleware speichert es pro Request in einer Kontextvariablen.
* Du bekommst **dasselbe Objekt zurück, das dein Verifier gebaut hat**: `client_id`, `scopes`, `subject`, `expires_at` und alle zusätzlichen `claims`, die du angehängt hast. Das ist der Ansatzpunkt für Regeln pro Tool: Lies die Scopes und lehne ab.
* Außerhalb eines authentifizierten HTTP-Requests gibt es `None` zurück. In-Memory und über `stdio` ist es immer `None`.

Ruf `whoami` mit `Authorization: Bearer alice-token` auf, und das Modell liest:

```text
alice (scopes: notes:read)
```

## Optionale Scopes {#optional-scopes}

Wenn sich ein Client anmeldet, fordert er die Scopes aus deinen Protected Resource Metadata an. Standardmäßig sind das deine `required_scopes`.

Um einen Scope bekanntzumachen, ohne ihn bei jedem Request zu verlangen, setze **`scopes_supported`**:

```python title="server.py" hl_lines="30-31 40-42"
--8<-- "docs_src/authorization/tutorial003.py"
```

Clients fordern jetzt beide Scopes an, und der Server akzeptiert weiterhin ein Token, das nur `notes:read` trägt. Das SDK prüft nur `required_scopes`, deshalb prüft `add_note` selbst auf `notes:write`.

Das SDK schreibt `scopes_supported` in die Protected Resource Metadata und als `scope="notes:read notes:write"` in den `WWW-Authenticate`-Header einer 401 oder 403.

Das SDK ergänzt deine Liste nicht um `required_scopes`. Nimm also die Scopes auf, die ein Client anfordern muss, um ein Token zu bekommen, das dein Server akzeptiert. Und halte die Liste kurz: Clients fordern **jeden** Scope darin an.

!!! tip
    Derselbe Scope kann in den beiden Listen unterschiedlich heißen. Bei Microsoft Entra fordert ein Client
    `api://<app-id>/read` an und bekommt ein Token mit dem Scope `read`. Trage den langen Namen in
    `scopes_supported` ein und den kurzen in `required_scopes`.

## Die Hälfte, die das SDK nicht übernimmt {#the-half-the-sdk-doesnt-do}

Das SDK gibt dir die Resource-Server-Hälfte: prüfen, bekanntmachen, ablehnen. Es gibt dir keine Login-Seite, keinen Consent-Screen und kein Token.

Um alle drei Beteiligten in Bewegung zu sehen, starte `examples/servers/simple-auth/` aus dem SDK-Repository (ein kleiner Authorization Server und ein Resource Server, genau wie auf dieser Seite eingerichtet) und richte dann `examples/clients/simple-auth-client/` darauf, um den kompletten Ablauf aus Discovery und Token-Abruf zu sehen.

!!! info
    Es gibt ein zweites Konstruktor-Argument, `auth_server_provider=`, das einen vollständigen Authorization
    Server in deinen MCP-Server einbettet. Es stammt aus der Zeit vor der AS/RS-Trennung, um die herum die
    MCP-Autorisierungsspezifikation gebaut ist. Neue Server sollten nicht danach greifen.

    Auf diesem eingebetteten Server ist ein Client, der sich mit `token_endpoint_auth_method="none"` registriert, ein
    **öffentlicher Client** und bekommt kein Secret. Ein Client, der die Methode weglässt, bekommt
    `client_secret_post` und ein Secret, das er mitschicken muss.

    Wenn du `auth_server_provider=` bereits verwendest und einen neuen Scope bekanntmachst, ergänze diesen Scope im Feld `scope`
    jedes Clients, den dein Provider gespeichert hat. Sonst schlagen die Anmeldungen dieser Clients mit `invalid_scope` fehl. Wenn du
    `ClientRegistrationOptions.valid_scopes` setzt, ergänze ihn auch dort, sonst schlägt die Registrierung fehl.

Ein Authorization Server kann statt einer Person, die sich durch einen Consent-Screen klickt, auch die signierte Assertion eines Unternehmens-Identity-Providers akzeptieren, und das SDK unterstützt beide Seiten dieses Austauschs. Der Grant und der Client, der ihn vorlegt, stehen unter **[Identity Assertion](../client/identity-assertion.md)**.

## Zusammenfassung {#recap}

* Über Streamable HTTP ist dein Server ein OAuth-2.1-**Resource-Server**: Er prüft Tokens, er stellt nie welche aus.
* `TokenVerifier` ist die gesamte Integrationsfläche: eine asynchrone Methode, Token rein, `AccessToken | None` raus.
* `token_verifier=` und `auth=AuthSettings(issuer_url=..., resource_server_url=..., required_scopes=[...])` treten immer gemeinsam auf.
* Das SDK veröffentlicht Protected Resource Metadata nach [RFC 9728](https://datatracker.ietf.org/doc/html/rfc9728) unter `/.well-known/oauth-protected-resource/...` und beantwortet nicht authentifizierte Requests mit einer 401, deren `WWW-Authenticate`-Header darauf zeigt. Das ist die ganze Discovery.
* `get_access_token()` in jedem Handler sagt dir, wer aufruft.
* Autorisierung ist eine HTTP-Angelegenheit. `stdio` und der In-Memory-Test-Client bekommen sie nie zu sehen.

Die Client-Hälfte (deinen Authorization Server finden und das Token für dich holen) steht unter **[OAuth](../client/oauth.md)**. Und ein Client, der eine Identität *behauptet*, statt eine Person danach zu fragen, steht unter **[Identity Assertion](../client/identity-assertion.md)**.
