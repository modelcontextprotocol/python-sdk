---
translation:
  sections: [5594ce924bb2abd5, 3dbd3d5cbc2b9182, c22912d66c8373fc, a626adceabbeccf1, f50fa93a7896c526, b367f901200b7ce0, fc67a09466450745, ca2b3293fcca6284, 920e6f429a645f41]
  tool: 1
---
# Migrer depuis OAuthClientProvider {#migrating-from-oauthclientprovider}

`OAuthClientProvider` et les autres fournisseurs de `mcp.client.auth` sont obsolètes, et **[`mcp.client.oauth`](oauth.md)** les remplace. Ils fonctionnent toujours : vous pouvez donc migrer votre application partie par partie.

| Ce que vous utilisez | À remplacer par |
| --- | --- |
| `OAuthClientProvider` dans un script, une CLI ou une application de bureau | [`BrowserAuth`](#a-cli) |
| `OAuthClientProvider` dans une application web | [`OAuthApp`](#a-web-application) |
| `ClientCredentialsOAuthProvider` | [`ClientCredentialsAuth`](#a-background-job) |
| `PrivateKeyJWTOAuthProvider` | [`ClientCredentialsAuth` avec `assertion_provider`](#with-a-private-key) |
| `IdentityAssertionOAuthProvider` | [`OAuthApp` avec `jwt_bearer`](#identity-assertion) |

Après le remplacement de `OAuthClientProvider`, chaque utilisateur se reconnecte une fois, sauf si vous [copiez ses jetons](#keeping-users-signed-in). Dans les deux cas, terminez en supprimant les jetons que votre `TokenStorage` a enregistrés.

## Une CLI {#a-cli}

Cette CLI fait des recherches dans une boutique de livres et conserve les jetons de l’utilisateur d’une exécution à l’autre :

```python title="cli.py (before)"
--8<-- "docs_src/oauth_migration/tutorial001.py"
```

Remplacez le fournisseur et ses deux gestionnaires (handlers) par **`BrowserAuth`**, et votre classe de stockage par **`FileOAuthStore`** :

```python title="cli.py (after)" hl_lines="10-12"
--8<-- "docs_src/oauth_migration/tutorial002.py"
```

* `BrowserAuth` ouvre le navigateur et attend la redirection. Si vous avez écrit un serveur local pour le rappel OAuth, supprimez-le.
* `FileOAuthStore` chiffre les jetons. La section [La clé de chiffrement](oauth.md#the-encryption-key) montre comment créer la clé et la conserver dans le trousseau de l’utilisateur.
* Si votre CLI s’exécute via SSH, vous pouvez [continuer à demander à l’utilisateur de coller l’URL](oauth-customising.md#your-own-sign-in-interface).

## Une application web {#a-web-application}

Cet assistant conversationnel fait des recherches dans la boutique de livres pour de nombreux utilisateurs. Remplacez `Chat` par la classe de session propre à votre application.

Avec `OAuthClientProvider`, la recherche attend pendant que l’utilisateur se connecte. Le rappel OAuth doit donc parvenir au même processus :

```python title="assistant.py (before)"
--8<-- "docs_src/oauth_migration/tutorial003.py"
```

Avec **`OAuthApp`**, la recherche lève `AuthorizationRequiredError` au lieu d’attendre. Vous envoyez le lien, puis vous relancez la recherche après le rappel OAuth :

```python title="assistant.py (after)" hl_lines="9-13 24 28-33 41-45 49-50"
--8<-- "docs_src/oauth_migration/tutorial004.py"
```

* Un seul objet `OAuthApp` et un seul stockage remplacent le fournisseur et le `TokenStorage` que vous aviez pour chaque utilisateur. Pour conserver les jetons dans votre base de données, [écrivez un `OAuthStore`](oauth-many-users.md#writing-a-store).
* Tout processus qui partage le stockage peut traiter le rappel OAuth. La valeur `data` que vous passez à `start_authorization()` vous revient dans `result.data`.
* `result.repeated` est vrai si l’utilisateur recharge la page de rappel. Vérifiez cette valeur pour que l’outil ne s’exécute pas deux fois.
* Votre URI de redirection doit désormais contenir [`{issuer_hash}`](oauth.md#redirect-uris) dans son chemin. Le SDK y insère une valeur différente pour chaque serveur d’autorisation : faites-en donc un paramètre de chemin dans votre route de rappel.
* Affichez l’URL d’autorisation sous forme de lien au lieu d’y rediriger l’utilisateur, car c’est le serveur MCP qui choisit cette URL.

La page **[OAuth pour de nombreux utilisateurs](oauth-many-users.md)** présente une application complète, routes comprises.

## Une tâche d’arrière-plan {#a-background-job}

Cette tâche nocturne signale les livres en rupture de stock. Elle a son propre identifiant client et son propre secret :

```python title="job.py (before)"
--8<-- "docs_src/oauth_migration/tutorial005.py"
```

Remplacez le fournisseur par **`ClientCredentialsAuth`**, qui garde son jeton en mémoire :

```python title="job.py (after)" hl_lines="10-17"
--8<-- "docs_src/oauth_migration/tutorial006.py"
```

* `issuer` est l’URL du serveur d’autorisation qui vous a attribué l’identifiant client. `scopes` énumère les permissions dont votre tâche a besoin, que l’ancien fournisseur obtenait du serveur MCP.
* Si vous passiez `token_endpoint_auth_method`, retirez-le. Le SDK choisit la méthode.
* Le SDK demande un jeton pour `SERVER_URL`. Si le serveur MCP attend un jeton pour une autre URL, vous obtenez une exception `OAuthError`. Consultez [les cas où passer `resource`](oauth.md#machine-to-machine).

### Avec une clé privée {#with-a-private-key}

`ClientCredentialsAuth` remplace aussi `PrivateKeyJWTOAuthProvider`. Passez votre `assertion_provider` existant à la place d’un secret :

```python title="auth.py" hl_lines="11"
--8<-- "docs_src/oauth_migration/tutorial007.py"
```

`SignedJWTParameters` et `static_assertion_provider` ne sont pas obsolètes.

## Assertion d’identité {#identity-assertion}

Pour une **[assertion d’identité](identity-assertion.md)**, remplacez `IdentityAssertionOAuthProvider` par un objet `OAuthApp` qui utilise le type d’octroi **`jwt_bearer`** :

```python title="auth.py" hl_lines="13-14 25-27"
--8<-- "docs_src/oauth_migration/tutorial008.py"
```

* `get_assertion` remplace votre `assertion_provider`. Lisez l’audience dans `context.issuer` et la ressource dans `context.resource`.
* Créez l’objet `OAuthApp` une seule fois. Pour chaque utilisateur, passez `oauth.auth(SERVER_URL, user_id=...)` à `Client` comme argument `auth`.
* Indiquez toutes les portées dont vous avez besoin, car le SDK n’ajoute pas celles que le serveur MCP demande.

## Autres options {#other-options}

Certaines options se trouvent désormais dans [`ServerSettings`](oauth-customising.md#settings-for-one-server). Passez-les à `BrowserAuth` ou à `OAuthApp` sous la forme `server_settings={SERVER_URL: ServerSettings(...)}`.

| Ce que vous utilisez | À remplacer par |
| --- | --- |
| Un identifiant client que vous avez enregistré à la main et que vous renvoyez depuis `get_client_info()` | [`ServerSettings(client=...)`](oauth.md#a-pre-registered-client) |
| `client_metadata_url` | [Le même argument](oauth.md#a-client-id-metadata-document), utilisé uniquement si le serveur d’autorisation prend en charge `iss` |
| `redirect_uris` | `redirect_uri`, avec [`{issuer_hash}`](oauth.md#redirect-uris) dans son chemin |
| `scope="read write"` | `ServerSettings(scopes=["read", "write"])` |
| D’autres champs de `OAuthClientMetadata`, comme `logo_uri` | `registration_params={"logo_uri": ...}` |
| `select_scopes` | [`OAuthSteps.select_scopes`](oauth-customising.md#changing-a-step) |
| `generate_state` | `start_authorization(data=...)` |
| `validate_resource_url` | `ServerSettings(resource=...)` |
| Une sous-classe de `OAuthClientProvider` | [Une sous-classe de `OAuthSteps`](oauth-customising.md#changing-a-step) |

## Avant de déployer {#before-you-deploy}

* **Enregistrez votre nouvel URI de redirection.** Si vous avez [enregistré votre client à la main](oauth.md#a-pre-registered-client) ou si vous publiez un [Client ID Metadata Document](oauth.md#a-client-id-metadata-document), ajoutez-y le nouvel URI. Si vous ne pouvez pas modifier l’URI, consultez [Un URI de redirection fixe](oauth.md#a-fixed-redirect-uri).
* **Passez vos paramètres de proxy et de TLS.** Les requêtes OAuth utilisent désormais un client HTTP distinct. Configurez-le avec `http_client_factory=lambda: httpx2.AsyncClient(...)`.
* **Interceptez [`OAuthError`](oauth.md#handling-errors).** Cette exception remplace `OAuthFlowError` ainsi que les exceptions `httpx2` que levaient les requêtes OAuth.
* **Rétablissez la connexion après une exception [`SessionNotFoundError`](oauth.md#handling-errors).** Avec l’enregistrement dynamique des clients, une reconnexion de l’utilisateur peut désormais changer votre identifiant client, par exemple pour ajouter une portée. Cela peut mettre fin à une session ouverte de génération 2025.
* **Repérez les URL en `http://`.** Sauf sur une adresse de bouclage comme `localhost`, elles nécessitent `allow_insecure_http=True` dans `ServerSettings` ou `ClientCredentialsAuth`. Pour un serveur d’autorisation en `http://`, définissez aussi `issuer`.
* **Essayez de vous connecter à chaque serveur MCP.** Le SDK refuse un serveur d’autorisation qui [n’annonce pas PKCE](oauth-customising.md#servers-that-dont-advertise-pkce).

## Garder les utilisateurs connectés {#keeping-users-signed-in}

Si vous faites confiance au serveur MCP et que vous savez quel serveur d’autorisation a émis vos jetons enregistrés, vous pouvez les copier dans le nouveau stockage avec **`set_tokens`**. Sinon, par exemple si les utilisateurs ajoutent leurs propres serveurs MCP, laissez-les se reconnecter.

```python title="migrate.py" hl_lines="4 29"
--8<-- "docs_src/oauth_migration/tutorial009.py"
```

* Appelez `copy_tokens` une fois par utilisateur et par serveur MCP. Pour obtenir `auth`, appelez `.for_server(url)` sur votre `BrowserAuth` ou `.auth(url, user_id=...)` sur votre `OAuthApp`.
* `ISSUER` est le serveur d’autorisation qui a émis les jetons. Définissez-le vous-même au lieu de le lire dans `discovery`, pour que `set_tokens` lève `OAuthError` si le serveur MCP en utilise désormais un autre. L’exemple ignore les jetons et les clients enregistrés avec un autre émetteur.
* L’exemple concerne un client enregistré dynamiquement. Si votre client figure dans `ServerSettings`, omettez `client`.
* `overwrite=False` conserve les jetons déjà présents dans le nouveau stockage.

Un jeton d’actualisation peut ne fonctionner qu’une seule fois : cessez donc d’utiliser l’ancien fournisseur avant de copier ses jetons, puis supprimez l’ancienne copie.

## Récapitulatif {#recap}

* Utilisez `BrowserAuth` pour un seul utilisateur, `OAuthApp` pour de nombreux utilisateurs et `ClientCredentialsAuth` pour une tâche ou un service.
* Une application web intercepte `AuthorizationRequiredError` au lieu d’attendre le rappel OAuth.
* Votre URI de redirection change : mettez-le donc à jour partout où vous l’avez enregistré.
* Les utilisateurs se reconnectent une fois, sauf si vous copiez leurs jetons avec `set_tokens`.
