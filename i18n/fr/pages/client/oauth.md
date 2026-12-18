---
translation:
  sections: [250244bd99956dd0, 17baf110c2a74b9f, f32a14a47df5f5d1, 69317aad2e630b7d, 418dff7bf30b8c2a, 181a6bc60dfc8144, 13bd03950c0a212b, 4805db0d6c48fb0b]
  tool: 1
---
# OAuth {#oauth}

Un serveur MCP protégé répond `401 Unauthorized` tant que vous ne lui envoyez pas de **jeton d’accès**.

Passez `auth=` à `Client` et le SDK gère le jeton pour vous. La valeur à passer dépend de ce que vous construisez :

| Votre situation | À utiliser |
| --- | --- |
| Un script, une CLI ou une application de bureau, avec une personne pour se connecter | [`BrowserAuth`](#signing-in-with-a-browser) |
| Un service qui dispose de ses propres identifiants | [`ClientCredentialsAuth`](#machine-to-machine) |
| Un jeton obtenu ailleurs | [`BearerAuth`](#a-token-you-already-have) |
| Une application web avec de nombreux utilisateurs | [`OAuthApp`](oauth-many-users.md) |

Cette page traite du côté client. Pour protéger votre propre serveur, consultez **[Autorisation](../run/authorization.md)**.

## Se connecter avec un navigateur {#signing-in-with-a-browser}

```python title="client.py" hl_lines="8-9"
--8<-- "docs_src/oauth/tutorial001.py"
```

`"Bookshop Agent"` est le nom de votre application, que l’utilisateur est susceptible de voir au moment de l’approuver.

Lorsque le serveur MCP répond `401`, `BrowserAuth` :

1. Découvre le **serveur d’autorisation**, qui émet les jetons pour ce serveur MCP.
2. Enregistre votre application auprès de lui.
3. Ouvre le navigateur de l’utilisateur et attend son approbation sur un port local.
4. Obtient les jetons et envoie de nouveau votre requête.

Ensuite, il actualise le jeton d’accès au besoin. Le navigateur se rouvre si les jetons ne peuvent plus être actualisés ou si une requête nécessite davantage de **portées** (des permissions, comme `books:read`). Si l’utilisateur s’est déjà connecté cinq fois à ce serveur MCP au cours des cinq dernières minutes, la requête lève `OAuthError` à la place.

!!! tip
    `Client` n’accepte `auth=` qu’avec une URL. Si vous
    [fournissez votre propre client HTTP](transports.md#bring-your-own-httpx2asyncclient), passez plutôt le même
    objet à celui-ci : `httpx2.AsyncClient(auth=auth)`. Les requêtes OAuth utilisent un client HTTP
    distinct ; si vous avez besoin d’un proxy ou d’une autorité de certification privée, passez donc aussi
    `http_client_factory=lambda: httpx2.AsyncClient(...)` à `BrowserAuth`.

### Rester connecté {#staying-signed-in}

Par défaut, les jetons sont conservés en mémoire : l’utilisateur se connecte donc à chaque exécution. Pour les conserver d’une exécution à l’autre, passez un **magasin** :

```python title="client.py" hl_lines="8-9 19"
--8<-- "docs_src/oauth/tutorial002.py"
```

* `FileOAuthStore` chiffre les jetons et les conserve dans un fichier de ce répertoire. Plusieurs processus peuvent le partager.
* Chaque URL de serveur MCP a ses propres jetons : un seul `BrowserAuth` suffit donc pour tous vos serveurs.
* `for_server()` renvoie un objet qui gère les jetons d’un serveur. Sa méthode `authorize()` connecte l’utilisateur immédiatement. Sa méthode `delete_tokens()` supprime les jetons et demande au serveur d’autorisation de les révoquer.

Pour conserver les jetons ailleurs, [écrivez votre propre magasin](oauth-many-users.md#writing-a-store).

### La clé de chiffrement {#the-encryption-key}

Générez la clé une seule fois avec `secrets.token_hex(32)` et gardez-la hors de votre code et du répertoire du magasin. Sur un serveur ou dans un conteneur, lisez-la avec `os.environ[...]`. N’utilisez pas `os.environ.get()`, car `None` désactive le chiffrement.

Dans une CLI ou une application de bureau, générez la clé à la première exécution et conservez-la dans le trousseau du système d’exploitation. Cet exemple utilise le paquet [`keyring`](https://pypi.org/project/keyring/), à installer séparément :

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

`keyring` lève une erreur sur une machine sans trousseau : dans ce cas, utilisez une variable d’environnement.

Si vous ajoutez, changez ou perdez la clé, les utilisateurs se connectent de nouveau. Supprimez l’ancien fichier, car le magasin ne peut ni lire ni révoquer les jetons qu’il contient.

Pour stocker les jetons sans les chiffrer, passez `encryption_key=None`. Quiconque possède une copie du fichier peut alors les utiliser.

## Obtenir un identifiant client {#getting-a-client-id}

Un serveur d’autorisation reconnaît votre application à son **identifiant client**. Par défaut, le SDK en demande un à la première connexion de l’utilisateur, au moyen de l’enregistrement dynamique des clients (Dynamic Client Registration). Cela ne nécessite aucune configuration, mais certains serveurs d’autorisation ne le permettent pas. Il existe donc deux autres méthodes : publier un [Client ID Metadata Document](#a-client-id-metadata-document) ou [enregistrer l’application à la main](#a-pre-registered-client). Dans les deux cas, vous devez connaître votre URI de redirection.

### URI de redirection {#redirect-uris}

Après l’approbation de l’utilisateur, le serveur d’autorisation dirige son navigateur vers votre **URI de redirection** avec un code, que le SDK échange contre des jetons. Le SDK doit savoir quel serveur d’autorisation a émis le code, pour ne l’envoyer qu’à ce serveur ([RFC 9700](https://datatracker.ietf.org/doc/html/rfc9700#section-4.4.2)).

C’est pourquoi le chemin d’un `redirect_uri` doit contenir l’espace réservé **`{issuer_hash}`**. Le SDK le remplace par une empreinte de l’**émetteur**, c’est-à-dire de l’URL qui identifie le serveur d’autorisation. Par défaut, `BrowserAuth` utilise `http://127.0.0.1/{issuer_hash}/callback` sur un port libre.

### Un Client ID Metadata Document {#a-client-id-metadata-document}

La spécification MCP recommande cette méthode et déclare obsolète l’enregistrement dynamique des clients. Vous publiez à une URL HTTPS un document JSON qui décrit votre application, et cette URL est votre identifiant client :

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

Dans `redirect_uris`, écrivez `cimd` à la place de `{issuer_hash}`. Tous les serveurs d’autorisation redirigent vers ce même URI : chacun doit donc s’identifier en ajoutant un paramètre `iss` ([RFC 9207](https://datatracker.ietf.org/doc/html/rfc9207)).

Passez l’URL du document dans `client_metadata_url` :

```python title="client.py" hl_lines="8"
--8<-- "docs_src/oauth/tutorial003.py"
```

Le SDK l’utilise avec les serveurs d’autorisation qui prennent en charge les Client ID Metadata Documents et le paramètre `iss`, et s’enregistre dynamiquement auprès des autres.

### Un client préenregistré {#a-pre-registered-client}

Certains serveurs d’autorisation vous demandent d’enregistrer votre application à la main. Donnez-leur votre URI de redirection, complété avec l’empreinte. **`issuer_hash()`** renvoie cette empreinte :

```python
from mcp.client.oauth import issuer_hash

value = issuer_hash("https://auth.example.com")
print(f"http://127.0.0.1:3030/{value}/callback")
```

Placez ensuite l’identifiant client que vous avez reçu dans un objet **`ServerSettings`**, qui regroupe vos options pour un serveur MCP donné :

```python title="client.py" hl_lines="9-13"
--8<-- "docs_src/oauth/tutorial004.py"
```

* `issuer` est le serveur d’autorisation auprès duquel vous avez enregistré l’application. Si le serveur MCP en utilise un autre, vous obtenez une `OAuthError`.
* `redirect_uri` est l’URI que vous avez enregistré, où l’empreinte s’écrit `{issuer_hash}`. `BrowserAuth` écoute à cette adresse au lieu de choisir un port libre.
* Si vous avez reçu un secret, ajoutez `client_secret=` à l’objet `RegisteredClient`, ainsi que `token_endpoint_auth_method=` si vous en connaissez la valeur.

### Un URI de redirection fixe {#a-fixed-redirect-uri}

Si vous ne pouvez pas modifier un URI que vous avez enregistré, ou si le serveur d’autorisation n’accepte que certains chemins, définissez `redirect_uri` et **`allow_fixed_redirect_uri=True`** dans l’objet `ServerSettings` de ce serveur MCP. Cette option permet aussi au SDK d’utiliser votre Client ID Metadata Document avec un serveur d’autorisation qui ne prend pas en charge `iss`. Ne l’activez que pour un serveur MCP auquel vous faites confiance, car le SDK risque de ne pas pouvoir déterminer quel serveur d’autorisation a émis un code.

## De machine à machine {#machine-to-machine}

Avec une tâche nocturne, personne n’est là pour se connecter. Elle utilise le type d’octroi **client credentials**, avec son propre identifiant client et son propre secret :

```python title="client.py" hl_lines="10-16"
--8<-- "docs_src/oauth/tutorial005.py"
```

`issuer` est le serveur d’autorisation qui vous a fourni ces identifiants. Le SDK obtient un jeton d’accès auprès de lui, même si le serveur MCP indique un autre serveur d’autorisation, et remplace le jeton à son expiration.

Si votre client possède une clé privée au lieu d’un secret, [passez `assertion_provider`](oauth-migration.md#with-a-private-key).

Créez un `ClientCredentialsAuth` par serveur MCP et n’indiquez dans `scopes` que les portées dont il a besoin. Le SDK n’ajoute pas les portées que demande le serveur MCP, car il n’y a aucun utilisateur pour les approuver.

La **ressource** d’un jeton est l’URL pour laquelle il est valide. Le SDK demande un jeton uniquement pour l’URL du serveur MCP. Si les métadonnées du serveur indiquent une autre ressource, par exemple son origine (`https://mcp.example.com`), vous obtenez une `OAuthError`. Si personne d’autre n’exploite de serveur sur cette origine, vous pouvez la passer dans `resource=`.

## Un jeton que vous avez déjà {#a-token-you-already-have}

Pour une clé d’API ou un jeton d’accès personnel, utilisez `BearerAuth` :

```python title="client.py" hl_lines="8"
--8<-- "docs_src/oauth/tutorial006.py"
```

Il envoie `Authorization: Bearer <token>` avec chaque requête et lève `AuthorizationRequiredError` si le serveur rejette le jeton. L’URL doit utiliser HTTPS ou une adresse de bouclage, sauf si vous passez `allow_insecure_http=True`.

Si le jeton change au fil du temps, passez une fonction asynchrone qui le renvoie. Le SDK appelle cette fonction avant chaque requête.

## Gérer les erreurs {#handling-errors}

Lorsque l’autorisation échoue, vous obtenez une **`OAuthError`**. Un simple `except` l’intercepte, à l’intérieur comme à l’extérieur du bloc `async with Client(...)` :

```python title="client.py" hl_lines="10-11"
--8<-- "docs_src/oauth/tutorial007.py"
```

`error.reason` est un nom court qui désigne la cause. Si l’utilisateur refuse, ce code affiche `Could not sign in: access_denied`. La [référence de la classe `OAuthError`](../api/mcp/client/oauth/index.md#mcp.client.oauth.OAuthError) répertorie les valeurs sur lesquelles votre code peut compter.

Une `OAuthError` ne fait échouer que la requête en cours : un `Client` connecté reste donc ouvert. Quatre sous-classes vous indiquent la marche à suivre :

| Exception | Ce qui s’est passé | Que faire |
| --- | --- | --- |
| `AuthorizationRequiredError` | Il n’y a aucun jeton utilisable, ou le jeton a besoin de portées supplémentaires. | Demandez à l’utilisateur de donner son autorisation. `BrowserAuth` s’en charge pour vous. |
| `AuthorizationFailedError` | L’utilisateur a refusé, ou la connexion n’a pas abouti. | Proposez de recommencer. |
| `OAuthUnavailableError` | Un serveur ou votre magasin est temporairement indisponible. | Réessayez plus tard. Les jetons stockés sont conservés. |
| `PreRegistrationRequiredError` | Le SDK n’a pas pu obtenir d’identifiant client. | [Préenregistrez un client](#a-pre-registered-client) auprès de l’émetteur `error.issuer`. |

Si l’autorisation échoue après que le serveur MCP a accepté votre requête, vous obtenez à la place une `ConnectionClosedError` ou une `RuntimeError`. L’outil s’est peut-être déjà exécuté : une nouvelle tentative risque donc de l’exécuter une seconde fois. Un [appel à plusieurs allers-retours](../handlers/multi-round-trip.md) (multi-round-trip) peut encore lever `OAuthError` après son premier aller-retour, car chaque aller-retour est une nouvelle requête.

Avec l’enregistrement dynamique des clients, le SDK réutilise généralement l’identifiant client lorsqu’un utilisateur se connecte de nouveau. Il peut enregistrer un nouveau client si, par exemple, le serveur MCP exige une portée avec laquelle l’ancien client n’a pas été enregistré, ou si la connexion précédente n’a pas abouti. Un serveur MCP qui utilise une version 2025 du protocole peut avoir lié votre session à l’ancien identifiant client. Dans ce cas, la requête lève [`SessionNotFoundError`](../troubleshooting.md#sessionnotfounderror-session-not-found) et vous devez rétablir la connexion.

## Ce que choisit le serveur MCP {#what-the-mcp-server-chooses}

Lorsqu’un utilisateur se connecte, le serveur MCP choisit le serveur d’autorisation, la ressource et les portées du jeton qu’il reçoit. Vous pouvez restreindre chacun de ces choix :

* **Le serveur d’autorisation.** Si vous savez lequel le serveur MCP devrait utiliser, définissez `issuer` dans son objet [`ServerSettings`](oauth-customising.md#settings-for-one-server).
* **La ressource**, c’est-à-dire l’endroit où le jeton est valide. Le serveur MCP peut choisir son origine, par exemple `https://mcp.example.com`. Si quelqu’un d’autre exploite un serveur sur cette origine, indiquez l’URL du serveur MCP dans `resource`.
* **Les portées.** Le serveur MCP peut en demander plus que n’en contient `scopes` dans son objet `ServerSettings`. Pour fixer une limite, [redéfinissez `select_scopes`](oauth-customising.md#changing-a-step).

!!! warning
    Le SDK compte sur le serveur d’autorisation pour restreindre chaque jeton à sa valeur `resource`, comparer les URI de redirection
    de façon exacte et envoyer `iss`. Sinon, un serveur MCP risque de recevoir un jeton valide pour d’autres API.

## Récapitulatif {#recap}

* `Client(url, auth=...)` se connecte à un serveur protégé.
* `BrowserAuth` connecte une personne. Ajoutez un `FileOAuthStore` pour qu’elle reste connectée d’une exécution à l’autre.
* Pour l’identifiant client, le SDK essaie d’abord votre objet `ServerSettings`, puis votre Client ID Metadata Document et enfin l’enregistrement dynamique des clients.
* `ClientCredentialsAuth` est destiné aux services, et `BearerAuth` à un jeton que vous gérez vous-même.
* Interceptez `OAuthError` ou l’une de ses sous-classes.

Pour choisir les portées ou modifier une étape, consultez **[Personnaliser OAuth](oauth-customising.md)**. Si votre code contient des imports depuis `mcp.client.auth`, consultez **[Migrer depuis OAuthClientProvider](oauth-migration.md)**.
