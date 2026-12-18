---
translation:
  sections: [816faf914657884c, e9cdafe473ce700f, a9fc800843674cd8, 9ce6dad829b7c640, 13175843d3588af4, 252e717889ee2f9c, 1ca0a92153792d95, 758f06399b513c1f, 501acfa2aaf4e2ed]
  tool: 1
---
# OAuthClientProvider {#oauthclientprovider}

!!! warning "Obsolète"
    Les fournisseurs de cette page sont obsolètes, mais fonctionnent toujours. Pour du nouveau code, voyez **[OAuth](oauth.md)**.
    Pour mettre à jour du code existant, voyez **[Migrer depuis OAuthClientProvider](oauth-migration.md)**.

Certains serveurs MCP sont protégés. Envoyez-leur une requête sans jeton et ils répondent `401 Unauthorized`.

**`OAuthClientProvider`** est l’un des moyens d’obtenir ce jeton. Ce n’est pas du tout un objet MCP. C’est un `httpx2.Auth`, le hook standard de httpx2 pour « faire quelque chose à chaque requête ». Vous l’attachez à un `httpx2.AsyncClient`, vous confiez ce client au transport Streamable HTTP, et vous n’y pensez plus.

Cette page couvre le côté client. Pour que votre propre serveur exige un jeton, voyez **[Autorisation](../run/authorization.md)**.

## Le fournisseur {#the-provider}

```python title="client.py" hl_lines="44-53"
--8<-- "docs_src/oauth_clients/tutorial001.py"
```

Vous lui donnez quatre choses :

* `server_url` : le point de terminaison MCP auquel vous vous connectez. Le fournisseur découvre tout le reste à partir de lui.
* `client_metadata` : ce que vous saisiriez dans le formulaire « enregistrer une application » d’un serveur d’autorisation.
* `storage` : là où les jetons vivent entre deux exécutions.
* `redirect_handler` et `callback_handler` : les deux moments où un humain intervient.

Rien d’autre dans le fichier ne mentionne OAuth. `main()` ne voit jamais un jeton.

### Métadonnées du client {#client-metadata}

`OAuthClientMetadata` est le véritable document d’enregistrement de la [RFC 7591](https://datatracker.ietf.org/doc/html/rfc7591), sous forme de modèle Pydantic.

Vous définissez deux champs. Les valeurs par défaut remplissent le reste : `grant_types` vaut déjà `["authorization_code", "refresh_token"]` et `response_types` vaut déjà `["code"]`, ce qui correspond exactement au flux qu’exécute ce fournisseur.

!!! check
    Comme c’est un modèle Pydantic, il valide **avant qu’un seul octet ne parte sur le réseau**.
    Omettez `redirect_uris` et la construction échoue immédiatement avec une `ValidationError` qui
    nomme le champ :

    ```text
    redirect_uris
      Field required [type=missing, input_value={'client_name': 'Bookshop Agent'}, input_type=dict]
    ```

    Aucun navigateur ouvert, aucun enregistrement à moitié terminé laissé derrière sur le serveur d’autorisation.

### Stockage des jetons {#token-storage}

**`TokenStorage`** est un `Protocol` avec quatre méthodes asynchrones. Vous n’héritez de rien ; écrivez les méthodes et n’importe quelle classe devient un magasin de jetons :

* `get_tokens` / `set_tokens` conservent l’objet `OAuthToken` : jeton d’accès, jeton d’actualisation, expiration, portée, ainsi que son émetteur et le client pour lequel il a été émis (`bound_issuer`, `bound_client_id`). Stockez tous les champs. Si `get_tokens` renvoie un jeton sans `bound_issuer` ni `bound_client_id`, le fournisseur ne l’actualise pas, et l’utilisateur doit se reconnecter quand ce jeton expire.
* `get_client_info` / `set_client_info` conservent l’objet `OAuthClientInformationFull` que le serveur d’autorisation a émis lorsque le fournisseur vous a enregistré, y compris votre `client_id`.

La version en mémoire ci-dessus fonctionne. Elle oublie aussi tout quand le processus se termine, si bien que l’exécution suivante refait toute la procédure. Persistez-la dans un fichier ou dans le trousseau de votre plateforme et l’exécution suivante est silencieuse.

!!! tip
    Stockez `client_info`, pas seulement les jetons. Le fournisseur s’enregistre dynamiquement la première fois qu’il
    ne trouve aucun `client_info` stocké. Jetez-le et vous créez un nouvel enregistrement à chaque exécution.

### Les deux gestionnaires {#the-two-handlers}

Le flux du code d’autorisation a besoin d’un humain exactement une fois : quelqu’un doit se connecter et cliquer sur « autoriser ».

* **`redirect_handler`** est attendu (await) avec l’URL d’autorisation entièrement construite. Le `client_id`, le `redirect_uri`, le `state` et le défi PKCE y figurent déjà. Votre seul travail est d’y amener un navigateur. Une application de bureau appelle `webbrowser.open` ; ce fichier l’affiche.
* **`callback_handler`** est attendu ensuite. Il patiente jusqu’à ce que l’utilisateur revienne sur votre `redirect_uri` et renvoie les paramètres de requête de cette redirection sous la forme d’un `AuthorizationCodeResult`.

Un vrai client fait tourner un petit serveur HTTP local sur l’URI de redirection au lieu d’appeler `input()`. La forme est identique : recevoir la redirection, rendre `code`, `state` et `iss`.

!!! warning
    Transmettez `state` et `iss` exactement tels qu’ils sont arrivés. Le fournisseur compare `state` à celui
    qu’il a généré et `iss` à l’émetteur qu’il a découvert, et refuse toute divergence. Ce sont les défenses
    contre le CSRF et contre la confusion de serveurs (mix-up).

### Dans le `Client` {#into-the-client}

Regardez `main()`. Le fournisseur va sur le **client httpx2**, le client httpx2 va dans `streamable_http_client(url, http_client=...)`, et ce transport va dans `Client`.

`streamable_http_client` n’a pas de mot-clé `auth=`. Tout ce qui relève du niveau HTTP (authentification, en-têtes, délais d’expiration, proxys) appartient au `httpx2.AsyncClient` que vous apportez. Cette superposition de couches est décrite dans **[Transports client](transports.md)**. Si vous n’avez que l’authentification à configurer, `Client(url, auth=oauth)` construit le client HTTP pour vous.

## Ce que le fournisseur fait pour vous {#what-the-provider-does-for-you}

La première fois que `Client` envoie une requête, le serveur répond `401`. Le fournisseur prend le relais :

1. **Découverte.** Il lit l’en-tête `WWW-Authenticate`, récupère les Protected Resource Metadata du serveur depuis `/.well-known/oauth-protected-resource`, apprend quel serveur d’autorisation protège cette ressource, et récupère les métadonnées de *ce* serveur-là. (Un serveur plus ancien qui ne publie aucune métadonnée de ressource se voit demander, à la place, les métadonnées de serveur d’autorisation à sa propre origine.) Dans les deux cas, les métadonnées doivent désigner, comme `issuer`, le serveur pour lequel elles ont été récupérées ; tout autre cas est refusé.
2. **Enregistrement.** Rien dans le stockage ? Il vous enregistre dynamiquement avec votre `OAuthClientMetadata` et stocke le résultat.
3. **Autorisation.** Il génère la paire PKCE et un `state`, construit l’URL d’autorisation, attend votre `redirect_handler`, puis attend votre `callback_handler` pour obtenir le code.
4. **Échange.** Il échange le code contre un `OAuthToken`, le stocke, et rejoue votre requête d’origine avec `Authorization: Bearer ...`.

Après cela, il se fait discret. Les jetons sortent du stockage, un jeton d’accès expiré est actualisé avec le jeton d’actualisation, et ce n’est que lorsque rien de tout cela ne fonctionne qu’il relance le flux. L’actualisation fonctionne aussi après un redémarrage de votre client : lorsque le serveur MCP rejette un jeton stocké avec un `401`, le fournisseur lance la découverte, vérifie que le serveur d’autorisation est toujours celui qui a émis le jeton, puis actualise ce jeton.

Une règle de transport s’applique à toutes ces requêtes : comme la requête MCP à l’intérieur de laquelle elles s’exécutent, elles ne suivent une redirection que si celle-ci reste sur la même origine et conserve la méthode (un 307/308 pour une barre oblique finale, par exemple), et traitent toute autre redirection comme si cette URL ne répondait pas.

Elles portent aussi l’en-tête `User-Agent` de cette requête MCP. Aucun autre de ses en-têtes n’est copié, car le serveur d’autorisation peut être un tiers.

Vous n’avez rien écrit de tout cela. Les autres arguments nommés sont optionnels. `select_scopes`, `client_metadata_url` et `generate_state` ont chacun leur section plus bas.

### Essayer {#try-it}

Le `Client(server)` en mémoire qu’utilisent vos tests n’est d’aucune aide ici : tout l’intérêt du flux est un `401` HTTP, et il n’y a pas de HTTP entre un client en mémoire et son serveur.

Le dépôt fournit la version réelle. `examples/servers/simple-auth/` exécute un serveur d’autorisation autonome et un serveur MCP protégé ; `examples/clients/simple-auth-client/` est le client de cette page devenu une petite CLI. Son README donne les deux commandes : démarrez les serveurs, lancez le client contre eux, et vous voyez défiler les quatre étapes.

## Choisir les portées {#choosing-scopes}

Par défaut, c’est le serveur MCP qui décide des portées que vous demandez. Le fournisseur demande les portées indiquées dans l’en-tête `WWW-Authenticate` du `401` ou, sinon, toutes celles qui figurent dans les Protected Resource Metadata du serveur. Elles remplacent tout `scope` que vous avez configuré.

Pour choisir vous-même, passez **`select_scopes`** :

```python title="client.py" hl_lines="44-45 57"
--8<-- "docs_src/oauth_clients/tutorial003.py"
```

Cette fonction reçoit les portées que le fournisseur s’apprête à demander et renvoie celles que vous voulez. Si le serveur annonce `books:read`, `books:write` et `billing:admin`, ce client s’enregistre et se connecte uniquement avec `books:read`. Un jeton ou un enregistrement déjà présent dans votre stockage conserve ses portées.

Vous pouvez aussi ajouter des portées, ou ignorer l’argument et renvoyer une liste fixe. Conservez la portée `offline_access` lorsqu’elle est présente : sans elle, certains serveurs d’autorisation n’émettent pas de jeton d’actualisation.

Votre fonction s’exécute de nouveau lorsque le serveur répond à une requête par un `403` réclamant des portées supplémentaires. Si vous les omettez, la requête échoue et le fournisseur garde le jeton dont il dispose.

!!! warning
    Une liste vide ne signifie pas « aucun accès ». Aucun `scope` n’est alors envoyé, et le serveur
    d’autorisation peut accorder ses portées par défaut.

Si le serveur MCP ne précise aucune portée, le fournisseur se rabat sur toutes celles que répertorie le *serveur d’autorisation*. Ce repli est **[obsolète](../deprecated.md#deprecated-sdk-helpers)** ; pour un tel serveur, renvoyez donc une liste fixe.

## Client ID Metadata Documents {#client-id-metadata-documents}

La révision 2026-07-28 de la spécification rend obsolète l’enregistrement dynamique des clients au profit des **Client ID Metadata Documents** (CIMD). Au lieu d’envoyer par POST un nouvel enregistrement à chaque serveur d’autorisation qu’il rencontre, votre client publie un unique document JSON le décrivant à une URL HTTPS stable, et cette URL *est* son `client_id`. Le serveur d’autorisation récupère le document ; le fournisseur n’y touche jamais.

Le SDK le parle déjà : passez l’URL dans `client_metadata_url=` quand vous construisez le fournisseur. Lorsque les métadonnées du serveur d’autorisation annoncent `client_id_metadata_document_supported: true`, le fournisseur saute entièrement la requête `/register` : l’URL entre dans le flux en tant que `client_id`, et il n’y a pas de `client_secret`. Lorsque le serveur ne l’annonce pas (la plupart ne le font pas encore), ou que vous ne passez jamais d’URL, le fournisseur se rabat **silencieusement** sur l’enregistrement dynamique, et tout ce qui précède fonctionne exactement comme décrit. Un `client_info` stocké l’emporte toujours sur les deux.

L’URL doit être en HTTPS avec un chemin autre que la racine ; tout le reste lève une `ValueError` à la construction, avant le moindre échange réseau. L’exemple fourni `examples/clients/simple-auth-client/` la reçoit via la variable d’environnement `MCP_CLIENT_METADATA_URL`.

## Votre propre `state` {#your-own-state}

Supposons que votre application connecte de nombreuses boutiques de livres via un seul URI de redirection. Lorsqu’un utilisateur y est redirigé, vous devez savoir quelle boutique se connecte.

Le serveur d’autorisation renvoie `state` tel quel, vous pouvez donc y placer l’identifiant de la boutique. Passez **`generate_state`** :

```python title="client.py" hl_lines="17-18 29"
--8<-- "docs_src/oauth_clients/tutorial004.py"
```

Le fournisseur appelle votre fonction à chaque connexion. Votre point de terminaison de redirection lit l’identifiant de la boutique dans `state` et transmet `code`, `state` et `iss` au `callback_handler` en attente pour cette boutique. Le fournisseur vérifie toujours que `state` correspond exactement à ce que votre fonction a renvoyé.

!!! warning
    `state` est la défense contre le CSRF : il doit donc être impossible à deviner et différent à chaque fois. Incluez toujours
    une partie aléatoire. Il est aussi visible dans l’URL ; n’y mettez donc aucun secret.

    Dans votre point de terminaison de redirection, vérifiez que la session du navigateur appartient à la boutique dont l’identifiant figure dans
    `state`. Sinon, une boutique peut envoyer son URL d’autorisation à une autre et obtenir le jeton de celle-ci.

## De machine à machine {#machine-to-machine}

Une tâche nocturne, une étape de CI, un autre service. Il n’y a pas de navigateur et personne pour cliquer sur « autoriser ». C’est le type d’octroi **client credentials** : vous détenez déjà un `client_id` et un `client_secret`, et le point de terminaison de jeton constitue tout le flux.

`ClientCredentialsOAuthProvider` est le même `httpx2.Auth`, l’humain en moins :

```python title="client.py" hl_lines="4 27-33"
--8<-- "docs_src/oauth_clients/tutorial002.py"
```

Ce qui a changé :

* Aucun `OAuthClientMetadata`, aucun gestionnaire. Vous passez `client_id` et `client_secret` ; le fournisseur construit autour d’eux un enregistrement `client_credentials` minimal et saute entièrement l’enregistrement dynamique.
* `issuer` désigne le serveur d’autorisation qui a émis ces identifiants ; utilisez la valeur `issuer` que renvoie son document `/.well-known/oauth-authorization-server`. La découverte se déroule toujours comme ci-dessus, mais les requêtes de jeton ne sont jamais construites qu’à partir des métadonnées de *cet* émetteur-là ; si le serveur MCP pointe ailleurs, le flux s’arrête alors avec une `OAuthFlowError`. L’omettre est obsolète et il devient obligatoire en version 3.0 (voir **[Fonctionnalités obsolètes](../deprecated.md#deprecated-sdk-helpers)**) ; d’ici là, le fournisseur émet un avertissement et utilise le serveur d’autorisation que la découverte trouve, quel qu’il soit.
* Tout ce qui se trouve en aval est identique : le même `TokenStorage`, le même [`select_scopes`](#choosing-scopes), le même `httpx2.AsyncClient(auth=...)`, le même `streamable_http_client`.

Par défaut, le secret voyage en authentification HTTP Basic sur la requête de jeton (`client_secret_basic`). Passez `token_endpoint_auth_method="client_secret_post"` pour le placer plutôt dans le corps du formulaire. Certains serveurs d’autorisation n’acceptent que l’une des deux méthodes.

!!! tip
    Lisez `client_secret` depuis l’environnement ou un gestionnaire de secrets, jamais depuis le contrôle de version.

!!! info
    Un fournisseur de plus se trouve dans `mcp.client.auth.extensions.client_credentials` :
    **`PrivateKeyJWTOAuthProvider`**, pour les clients qui s’authentifient avec un JWT plutôt qu’avec un
    secret partagé (`private_key_jwt`, la variante à paire de clés et identité de charge de travail). Il suit
    le même schéma : construisez-en un (il accepte le même `issuer` optionnel), placez-le sur `auth=`. Le même module fournit
    `SignedJWTParameters` et `static_assertion_provider`, deux utilitaires qui construisent son assertion.

Il existe une autre situation sans humain : le client appartient à une entreprise dont le fournisseur d’identité, et non l’utilisateur, décide quels serveurs MCP il peut atteindre. C’est un type d’octroi différent, avec son propre modèle de confiance et sa propre page, **[Assertion d’identité](identity-assertion.md)**.

## En cas d’échec {#when-it-fails}

Quand le flux OAuth tourne mal, le fournisseur lève une `OAuthFlowError` depuis `mcp.client.auth`. Elle a deux sous-classes. `OAuthRegistrationError` signifie que l’enregistrement n’a pas produit un client utilisable : le serveur d’autorisation a refusé de vous enregistrer, ou il vous a bien enregistré mais avec des identifiants que ce flux ne peut pas utiliser (par exemple une méthode d’authentification qu’il n’implémente pas). `OAuthTokenError` signifie qu’un jeton n’a pas pu être obtenu : le point de terminaison de jeton a dit non, ou une fiche client stockée porte une méthode d’authentification que ce client ne peut pas appliquer, ce qui est signalé pendant la construction de la requête de jeton plutôt qu’envoyé. Un seul `except OAuthFlowError:` couvre la découverte, l’enregistrement, l’autorisation et l’échange.

Tout n’est pas une erreur de flux. Le réseau peut toujours échouer ; ce sont des exceptions `httpx2` ordinaires et elles passent sans être modifiées.

## Récapitulatif {#recap}

* `OAuthClientProvider` est un `httpx2.Auth`. Placez-le sur un `httpx2.AsyncClient`, passez celui-ci à `streamable_http_client(url, http_client=...)`, et `Client` ne sait jamais qu’OAuth a eu lieu.
* Vous fournissez quatre choses : l’URL du serveur, un `OAuthClientMetadata`, un `TokenStorage` et la paire de gestionnaires de redirection et de rappel.
* `TokenStorage` est un `Protocol` : quatre méthodes asynchrones, pas de classe de base. Persistez `client_info` en plus des jetons.
* La découverte, l’enregistrement (dynamique, ou via un **Client ID Metadata Document**), PKCE, les vérifications de `state` et `iss` ainsi que l’actualisation des jetons sont l’affaire du fournisseur, pas la vôtre.
* C’est le serveur qui décide des portées que vous demandez, sauf si vous passez `select_scopes`.
* `ClientCredentialsOAuthProvider` est la version sans humain : `client_id` + `client_secret`, pas de gestionnaires, pas de navigateur.
* `generate_state` place vos propres données dans `state`, pour les cas où de nombreuses connexions partagent un même URI de redirection.
* Tout échec OAuth est une `OAuthFlowError` ; `OAuthRegistrationError` et `OAuthTokenError` en sont les sous-classes.

L’autre moitié de cette poignée de main, faire en sorte que votre *serveur* exige le jeton, se trouve dans **[Autorisation](../run/authorization.md)**.
