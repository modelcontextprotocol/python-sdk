---
translation:
  sections: [9b3d13d43c5f9d2e, 48cac35269e1efdf, 45d6d76a0e8431c1, 8aeed5c49bd91c90, fa102601892d12ba, 115c93b2aec8c2ef, e8bb927474522468, 142a320bcea5ae57]
  tool: 1
---
# Personnaliser OAuth {#customising-oauth}

[`BrowserAuth`](oauth.md) et [`OAuthApp`](oauth-many-users.md) découvrent ce dont ils ont besoin auprès du serveur MCP, si bien que la plupart des serveurs ne nécessitent aucune configuration.

Si vos besoins sont différents, vous pouvez modifier les réglages d’un serveur, la façon dont l’utilisateur se connecte ou n’importe quelle étape du flux.

## Réglages propres à un serveur {#settings-for-one-server}

Passez **`server_settings`**, une table de correspondance qui associe l’URL exacte d’un serveur MCP à son objet `ServerSettings` :

```python title="client.py" hl_lines="8-9"
--8<-- "docs_src/oauth_customising/tutorial001.py"
```

* `scopes` remplace les portées que suggère le serveur MCP. Incluez la portée `offline_access` si le serveur d’autorisation en a besoin pour émettre un jeton d’actualisation, qui permet à l’utilisateur de rester connecté. Si le serveur MCP indique qu’une requête nécessite d’autres portées, le SDK les demande aussi.
* `authorization_params` ajoute des paramètres à l’URL d’autorisation, et `None` en supprime un. Par exemple, le SDK envoie `prompt=consent` lorsqu’il demande `offline_access`. Si seul un administrateur peut donner son consentement, supprimez ce paramètre avec `{"prompt": None}`.
* Les serveurs absents de la table de correspondance utilisent les valeurs par défaut.

[`ServerSettings`](../api/mcp/client/oauth/index.md#mcp.client.oauth.ServerSettings) comporte d’autres champs, dont un [client préenregistré](oauth.md#a-pre-registered-client).

Si vos réglages se trouvent dans une base de données, passez une fonction asynchrone plutôt qu’une table de correspondance. Elle reçoit un objet `AuthContext` contenant `server_url` et `user_id`, et renvoie un objet `ServerSettings`, ou `None` pour utiliser les valeurs par défaut. Le SDK l’appelle à chaque requête : veillez donc à ce qu’elle reste rapide.

Le SDK fait confiance aux réglages que vous renvoyez. Si les clients de votre service saisissent les leurs, consultez la référence de `ServerSettings` pour connaître les champs qu’ils peuvent remplir sans risque.

## Serveurs qui n’annoncent pas PKCE {#servers-that-dont-advertise-pkce}

**PKCE** garantit que seule l’application qui a lancé une procédure de connexion peut la terminer. La spécification MCP impose aux clients de refuser un serveur d’autorisation dont les métadonnées ne mentionnent pas PKCE. Le SDK lève donc une exception `OAuthError` dont le message indique, à propos du serveur : « does not advertise PKCE with S256 ».

Certains serveurs d’autorisation prennent en charge PKCE sans le mentionner. Pour ceux-là, activez **`assume_pkce_support`** :

```python title="client.py" hl_lines="5"
--8<-- "docs_src/oauth_customising/tutorial006.py"
```

Microsoft Entra ID a besoin de ce réglage si son URL d’émetteur se termine par `/v2.0`.

!!! warning
    N’activez ce réglage que si la documentation du serveur d’autorisation indique qu’il prend en charge PKCE avec `S256`. Le SDK
    envoie toujours les paramètres PKCE, mais il ne peut pas savoir si un serveur les ignore.

## Votre propre interface de connexion {#your-own-sign-in-interface}

Une CLI exécutée via SSH n’a aucun navigateur à ouvrir. Pour utiliser votre propre interface de connexion, fournissez à `OAuthApp` un **`authorization_handler`** :

```python title="client.py" hl_lines="9-13 21"
--8<-- "docs_src/oauth_customising/tutorial002.py"
```

Lorsqu’une requête nécessite l’autorisation de l’utilisateur, le SDK appelle votre gestionnaire (handler) au lieu de lever `AuthorizationRequiredError`. Il envoie de nouveau la requête quand le gestionnaire rend la main.

* `auth` est l’objet que vous avez passé à `Client`.
* `challenge` est la forme analysée de l’en-tête `WWW-Authenticate` du serveur MCP, qui indique ce dont la requête a besoin, ou `None`. Passez-le à `start_authorization()`.
* `finish_authorization()` prend l’URL vers laquelle le navigateur a été redirigé. Comme rien n’écoute sur le port 3030, la page ne se charge pas et l’utilisateur copie l’URL depuis la barre d’adresse.
* Avec un seul utilisateur, `user_id` peut être n’importe quel nom fixe. Pour partager les jetons avec un objet `BrowserAuth`, utilisez `"local"` et le même stockage.

Dans une application de bureau, votre gestionnaire peut afficher une boîte de dialogue, puis attendre la fonction `authorize_in_browser(auth, challenge)` du SDK. Elle exécute tout le flux dans le navigateur de l’utilisateur, comme le fait `BrowserAuth`. Certains serveurs d’autorisation bloquent la connexion depuis un navigateur intégré à une application.

## Échanger un JWT contre un jeton {#exchanging-a-jwt-for-a-token}

Si votre plateforme fournit déjà un JWT signé à votre charge de travail, vous pouvez l’échanger contre un jeton d’accès grâce à **l’octroi par JWT porteur** ([RFC 7523](https://datatracker.ietf.org/doc/html/rfc7523)). Personne n’a besoin de se connecter :

```python title="client.py" hl_lines="11-13 17"
--8<-- "docs_src/oauth_customising/tutorial003.py"
```

`grant=jwt_bearer(read_jwt)` remplace la connexion. Chaque fois que le SDK a besoin d’un nouveau jeton d’accès, il appelle `read_jwt` et envoie le JWT à `issuer`. Comme il n’y a pas d’utilisateur, `user_id` peut être n’importe quel nom fixe.

**[L’assertion d’identité](identity-assertion.md)** utilise le même type d’octroi. Dans ce cas, affectez votre `RegisteredClient` à `client` et faites en sorte que votre fonction renvoie le JWT (un ID-JAG) que votre fournisseur d’identité émet pour `context.user_id`, `context.issuer` et `context.resource`.

## Modifier une étape {#changing-a-step}

**`OAuthSteps`** comporte une méthode par étape du flux. Redéfinissez celles que vous voulez modifier, puis passez une instance au paramètre `steps` :

```python title="client.py" hl_lines="5-8 12"
--8<-- "docs_src/oauth_customising/tutorial004.py"
```

`super().select_scopes()` renvoie les portées que le SDK demanderait, et `discovery` est le résultat de l’étape `discover`. Cette redéfinition demande toujours `books:read`, accepte deux portées supplémentaires et écarte toutes les autres, comme `billing:admin`. Si vous renvoyez une liste vide, le serveur d’autorisation utilise ses portées par défaut.

| Méthode | Rôle |
| --- | --- |
| `discover` | Trouve le serveur d’autorisation et ses points de terminaison. |
| `select_scopes` | Choisit les portées à demander. |
| `get_client` | Choisit ou enregistre le client. |
| `start_authorization` | Construit l’URL d’autorisation. |
| `finish_authorization` | Valide le rappel OAuth et échange son code contre des jetons. |
| `refresh` | Échange le jeton d’actualisation contre de nouveaux jetons. |
| `request_tokens` | Obtient des jetons avec un type d’octroi qui ne nécessite pas de se connecter. |
| `revoke` | Révoque des jetons. |

Une seule instance gère tous les utilisateurs et tous les serveurs MCP. `ctx.user_id` et `ctx.server_url` vous indiquent l’utilisateur et le serveur concernés par un appel.

## Appeler les étapes vous-même {#calling-the-steps-yourself}

Les étapes ne stockent rien. Si vous disposez déjà d’un système qui stocke et actualise les jetons, laissez `OAuthApp` de côté et appelez-les directement :

```python title="tokens.py" hl_lines="12-15 19 23"
--8<-- "docs_src/oauth_customising/tutorial005.py"
```

`PendingAuthorization` et `Tokens` sont des modèles Pydantic : vous pouvez donc les enregistrer avec `model_dump_json()` et les charger avec `model_validate_json()`. Le reste est à votre charge :

* Présentez à l’utilisateur un lien vers `pending.url` et conservez l’objet `pending` lui-même sur votre serveur. Utilisez-le une seule fois, et uniquement pour la session de navigateur qui en est à l’origine.
* Un jeton d’actualisation peut ne fonctionner qu’une seule fois : maintenez donc un verrou depuis le chargement des jetons jusqu’à ce que vous ayez enregistré les nouveaux.
* Fournissez `tokens.access_token` à `Client` avec [`BearerAuth`](oauth.md#a-token-you-already-have).

## Récapitulatif {#recap}

* `ServerSettings` configure un seul serveur MCP. Passez une table de correspondance ou une fonction asynchrone au paramètre `server_settings`.
* `authorization_handler` connecte l’utilisateur avec votre propre interface pendant que la requête attend.
* `grant=jwt_bearer(...)` échange un JWT contre un jeton d’accès.
* Dérivez la classe `OAuthSteps` pour modifier une étape, ou appelez ses méthodes pour gérer les jetons vous-même.
