---
translation:
  sections: [af8b459d2fd1f994, 80e73abaca6e0652, a5315d109c7b363d, e8c66530f48f7b22, 54a6697833fcc1d9, 6788d41d9204b7ed, 7f1509248a4837f4, 6d72268df19466e0]
  tool: 1
---
# Autorisation {#authorization}

Sur Streamable HTTP, votre serveur MCP est un service web ordinaire, et vous le protégez comme n’importe quel service web : avec des jetons porteurs OAuth 2.1.

En termes OAuth, votre serveur est un **serveur de ressources**. Il ne connecte jamais personne et n’émet jamais de jeton. Il fait une seule chose : examiner l’en-tête `Authorization` de chaque requête et décider si le jeton qu’il contient est valable.

Cette page traite du côté serveur. Pour un client qui découvre votre serveur d’autorisation et récupère le jeton, consultez **[OAuth](../client/oauth.md)**.

## Les trois parties {#the-three-parties}

* Le **serveur d’autorisation** connecte les utilisateurs et émet les jetons d’accès. Vous ne l’écrivez pas. C’est votre fournisseur d’identité (Auth0, Keycloak, Entra, le vôtre).
* Le **serveur de ressources**, c’est votre serveur MCP. Il vérifie le jeton à chaque requête.
* Le **client** découvre à quel serveur d’autorisation vous faites confiance, en obtient un jeton et vous le renvoie sous la forme `Authorization: Bearer <token>`.

C’est tout le triangle. Toute cette page porte sur le point du milieu.

## Un vérificateur de jetons {#a-token-verifier}

Le SDK n’a aucun avis sur ce à quoi ressemble un jeton valide. C’est vous qui le lui dites, en implémentant **`TokenVerifier`** :

```python title="server.py" hl_lines="14-16 21-27"
--8<-- "docs_src/authorization/tutorial001.py"
```

* `TokenVerifier` est un protocole avec une seule méthode asynchrone. `verify_token` reçoit le jeton brut de l’en-tête `Authorization` et renvoie un **`AccessToken`** s’il est valide, `None` sinon. Il n’y a rien d’autre à implémenter.
* Celui-ci cherche le jeton dans une table ; chaque entrée consigne la ressource pour laquelle le jeton a été émis. Un vérificateur réel vérifie la signature d’un JWT ou appelle le point de terminaison d’introspection de jetons du serveur d’autorisation, et indique pour qui le jeton a été émis (son `aud`) dans `AccessToken.resource`. Ce code est le vôtre ; le SDK ne fait que l’appeler.
* `token_verifier=` et `auth=` vont toujours de pair. Passez l’un sans l’autre et `MCPServer(...)` lève une `ValueError` avant même de servir la moindre requête.

`AuthSettings` est la face publique de votre serveur de ressources :

* `issuer_url` : le serveur d’autorisation qui émet vos jetons.
* `resource_server_url` : l’URL publique de ce point de terminaison MCP. Elle indique à *quelle* ressource un jeton est destiné, et le SDK s’en sert pour construire l’URL des [métadonnées de ressource protégée](#discovery) (Protected Resource Metadata).
* `required_scopes` : chaque jeton doit tous les porter.
* `validate_token_resource` : refuser tout jeton dont `AccessToken.resource` n’est pas `resource_server_url`. Le laisser non défini alors que `resource_server_url` est défini produit un avertissement (`MCPDeprecationWarning`) et se comporte comme `False` ; la version 3.0 fait de `True` la valeur par défaut pour les serveurs de ressources.
  * Activez-le lorsque votre serveur d’autorisation lie les jetons à la `resource` demandée par le client, que les clients MCP envoient toujours. Gardez dans `resource_server_url` l’URL exacte à laquelle les clients se connectent.
  * Laissez-le désactivé lorsque votre serveur d’autorisation utilise ses propres identifiants d’audience (un identifiant d’API Auth0, un ID d’application Entra) et vérifiez plutôt `aud` dans votre vérificateur, en renvoyant `None` pour un jeton qui n’est pas destiné à ce serveur.
  * Si `aud` est une liste, placez dans `resource` l’entrée égale à `resource_server_url`.

!!! tip
    `examples/servers/simple-auth/` dans le dépôt du SDK contient un `IntrospectionTokenVerifier` qui appelle
    le point de terminaison [RFC 7662](https://datatracker.ietf.org/doc/html/rfc7662) d’un véritable serveur d’autorisation. C’est la forme que prennent la plupart des vérificateurs en production.

## Ce que vous obtenez sur HTTP {#what-you-get-over-http}

L’autorisation vit dans les en-têtes HTTP, elle n’existe donc que sur les transports HTTP. Lancez-la sur celui que vous déployez : `mcp.run(transport="streamable-http")` la place sur `http://127.0.0.1:8000/mcp`, et le reste est dans **[Exécuter votre serveur](index.md)**. L’application possède désormais deux routes :

```text
/mcp
/.well-known/oauth-protected-resource/mcp
```

Vous avez enregistré un seul outil. La seconde route est celle du SDK.

### Découverte {#discovery}

Faites un `GET` sur ce chemin well-known et vous obtenez les **métadonnées de ressource protégée de la [RFC 9728](https://datatracker.ietf.org/doc/html/rfc9728)** (Protected Resource Metadata), construites directement à partir de vos `AuthSettings` :

```json
{
  "resource": "http://127.0.0.1:8000/mcp",
  "authorization_servers": ["https://auth.example.com/"],
  "scopes_supported": ["notes:read"],
  "bearer_methods_supported": ["header"]
}
```

C’est grâce à ce document qu’un client qui n’a jamais entendu parler de votre serveur trouve son chemin : il lit `authorization_servers` et s’y rend pour obtenir un jeton. Vous n’en avez rien écrit.

!!! check
    Appelez `/mcp` sans jeton et le serveur rejette la requête :

    ```text
    HTTP/1.1 401 Unauthorized
    WWW-Authenticate: Bearer resource_metadata="http://127.0.0.1:8000/.well-known/oauth-protected-resource/mcp"

    {"error": "invalid_token", "error_description": "Authentication required"}
    ```

    Rien n’a été analysé et aucun outil n’a été exécuté. Et ce pointeur `resource_metadata` dans `WWW-Authenticate` est
    ce qui rend la découverte automatique : 401 -> document de métadonnées -> serveur d’autorisation -> jeton -> nouvelle tentative.

    Un jeton pour lequel votre vérificateur a renvoyé `None` donne le même 401, avec en plus `error="invalid_token"` dans
    l’en-tête. Un jeton valide sans `notes:read` donne un 403, et `scope="notes:read"` indique au client quoi demander.

!!! warning
    Rien de tout cela ne protège `stdio`. Un tube n’a pas d’en-tête `Authorization`, donc `token_verifier` n’y est
    jamais consulté. La frontière de sécurité d’un serveur `stdio` est le processus qui l’a lancé. Il en va de
    même pour le `Client(mcp)` en mémoire que vous utilisez dans les tests : il se connecte directement à l’objet serveur
    et saute la couche HTTP, autorisation comprise.

## L’identité de l’appelant {#the-callers-identity}

Dans n’importe quel gestionnaire (handler), **`get_access_token()`** est l’objet `AccessToken` que votre vérificateur a renvoyé pour la requête en cours :

```python title="server.py" hl_lines="4 35-38"
--8<-- "docs_src/authorization/tutorial002.py"
```

* Cela fonctionne dans les outils, les ressources et les prompts, et il n’y a rien à transmettre : le middleware d’authentification le stocke dans une variable de contexte par requête.
* Vous récupérez le **même objet que celui construit par votre vérificateur** : `client_id`, `scopes`, `subject`, `expires_at` et tous les `claims` supplémentaires que vous y avez attachés. C’est le point d’accroche pour des règles par outil : lisez les scopes et refusez.
* En dehors d’une requête HTTP authentifiée, elle renvoie `None`. En mémoire et sur `stdio`, c’est toujours `None`.

Appelez `whoami` avec `Authorization: Bearer alice-token` et le modèle lit :

```text
alice (scopes: notes:read)
```

## Scopes facultatifs {#optional-scopes}

Lorsqu’un client se connecte, il demande les scopes qui figurent dans vos métadonnées de ressource protégée. Par défaut, ce sont vos `required_scopes`.

Pour annoncer un scope sans l’exiger à chaque requête, définissez **`scopes_supported`** :

```python title="server.py" hl_lines="30-31 40-42"
--8<-- "docs_src/authorization/tutorial003.py"
```

Les clients demandent désormais les deux scopes, et le serveur continue d’accepter un jeton qui ne porte que `notes:read`. Le SDK ne vérifie que `required_scopes` ; l’outil `add_note` vérifie donc lui-même la présence de `notes:write`.

Le SDK place `scopes_supported` dans les métadonnées de ressource protégée, ainsi que dans l’en-tête `WWW-Authenticate` d’un 401 ou d’un 403, sous la forme `scope="notes:read notes:write"`.

Le SDK n’ajoute pas `required_scopes` à votre liste ; incluez-y donc les scopes qu’un client doit demander pour obtenir un jeton que votre serveur accepte. Et veillez à ce que la liste reste courte : les clients demandent **tous** les scopes qu’elle contient.

!!! tip
    Un même scope peut porter un nom différent dans chaque liste. Avec Microsoft Entra, un client demande
    `api://<app-id>/read` et obtient un jeton avec le scope `read`. Placez le nom long dans
    `scopes_supported` et le nom court dans `required_scopes`.

## La moitié que le SDK ne fait pas {#the-half-the-sdk-doesnt-do}

Le SDK vous donne la moitié serveur de ressources : vérifier, annoncer, refuser. Il ne vous donne ni page de connexion, ni écran de consentement, ni jeton.

Pour voir les trois parties en action, lancez `examples/servers/simple-auth/` depuis le dépôt du SDK (un petit serveur d’autorisation et un serveur de ressources configuré exactement comme sur cette page), puis pointez `examples/clients/simple-auth-client/` dessus pour la chorégraphie complète découverte-puis-jeton.

!!! info
    Il existe un second argument de constructeur, `auth_server_provider=`, qui embarque un serveur d’autorisation
    complet dans votre serveur MCP. Il est antérieur à la séparation AS/RS autour de laquelle la spécification
    d’autorisation MCP est construite. Les nouveaux serveurs ne devraient pas y recourir.

    Sur ce serveur embarqué, un client qui s’enregistre avec `token_endpoint_auth_method="none"` est un
    **client public** et ne reçoit aucun secret. Un client qui omet la méthode se voit attribuer
    `client_secret_post`, ainsi qu’un secret qu’il doit envoyer.

    Si vous utilisez déjà `auth_server_provider=` et annoncez un nouveau scope, ajoutez ce scope au champ `scope`
    de tous les clients stockés par votre fournisseur, sinon leurs connexions échouent avec `invalid_scope`. Si vous définissez
    `ClientRegistrationOptions.valid_scopes`, ajoutez-y aussi ce scope, sinon l’enregistrement échoue.

Un serveur d’autorisation peut aussi accepter l’assertion signée d’un fournisseur d’identité d’entreprise à la place d’un utilisateur qui valide un écran de consentement, et le SDK prend en charge les deux côtés de cet échange. Ce mode d’octroi (grant), et le client qui le présente, c’est **[Assertion d’identité](../client/identity-assertion.md)**.

## Récapitulatif {#recap}

* Sur Streamable HTTP, votre serveur est un **serveur de ressources** OAuth 2.1 : il vérifie les jetons, il n’en émet jamais.
* `TokenVerifier` est toute la surface d’intégration : une méthode asynchrone, un jeton en entrée, `AccessToken | None` en sortie.
* `token_verifier=` et `auth=AuthSettings(issuer_url=..., resource_server_url=..., required_scopes=[...])` vont toujours de pair.
* Le SDK publie les métadonnées de ressource protégée (Protected Resource Metadata) de la [RFC 9728](https://datatracker.ietf.org/doc/html/rfc9728) sur `/.well-known/oauth-protected-resource/...` et répond aux requêtes non authentifiées par un 401 dont l’en-tête `WWW-Authenticate` pointe vers elles. C’est tout le mécanisme de découverte.
* `get_access_token()` dans n’importe quel gestionnaire indique qui appelle.
* L’autorisation est une affaire de HTTP. `stdio` et le client de test en mémoire ne la voient jamais.

La moitié client (découvrir votre serveur d’autorisation et récupérer le jeton pour vous) est décrite dans **[OAuth](../client/oauth.md)**. Et un client qui *affirme* une identité au lieu d’en demander une à un utilisateur, c’est **[Assertion d’identité](../client/identity-assertion.md)**.
