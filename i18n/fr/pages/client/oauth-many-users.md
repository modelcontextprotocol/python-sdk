---
translation:
  sections: [0eaf37e097c20322, a6f7c72e30945644, ff99fab46ad6ec90, 6fd69059c55b635a, d48f63011585c294, a49f73607ba7d060]
  tool: 1
---
# OAuth pour de nombreux utilisateurs {#oauth-for-many-users}

Une application web se connecte à des serveurs MCP au nom de nombreuses personnes, et chacune d’elles a ses propres jetons.

**`OAuthApp`** obtient, stocke et actualise ces jetons. Vous en créez une seule instance et l’utilisez pour tous les utilisateurs et tous les serveurs MCP.

Pour un script ou une CLI à un seul utilisateur, consultez plutôt **[OAuth](oauth.md)**.

## Une application web {#a-web-application}

Votre application a besoin de deux routes. Dans cet exemple, `tools` appelle le serveur MCP, ou renvoie un lien si l’utilisateur doit d’abord donner son autorisation. `callback` est la route sur laquelle son navigateur revient ensuite.

L’exemple utilise Starlette, mais `OAuthApp` ne dépend d’aucun framework web. Remplacez `signed_in` par les sessions de votre propre application.

```python title="app.py" hl_lines="15-19 31 35-37 44"
--8<-- "docs_src/oauth_many_users/tutorial001.py"
```

1. `oauth.auth()` renvoie un objet **`UserAuth`**, qui envoie le jeton d’accès d’un seul utilisateur à un seul serveur MCP. Donnez à chaque utilisateur son propre `Client`.
2. Si l’utilisateur n’a aucun jeton utilisable, ou s’il lui faut des portées supplémentaires, la requête lève `AuthorizationRequiredError`.
3. `error.start_authorization()` renvoie un objet contenant l’adresse `url` à laquelle l’utilisateur approuve votre application. L’URL ne fonctionne qu’une fois et expire au bout de 30 minutes. Affichez-la sous forme de lien, ou faites-la ouvrir par votre frontend. **Ne répondez pas par une redirection vers cette URL.** C’est le serveur MCP qui la choisit : votre route serait donc une [redirection ouverte](https://datatracker.ietf.org/doc/html/rfc9700#section-4.11.1).
4. Le serveur d’autorisation envoie le navigateur vers votre `redirect_uri`, où [`{issuer_hash}`](oauth.md#redirect-uris) est remplacé par sa valeur. C’est là que `finish_authorization()` obtient les jetons et les stocke.

`data` est un dictionnaire facultatif contenant vos propres valeurs JSON, que vous récupérez dans `result.data`. L’exemple s’en sert pour mémoriser la page à laquelle revenir.

Aucune requête ni aucune tâche n’a besoin de rester active pendant que l’utilisateur se connecte. L’autorisation en attente se trouve dans le **magasin** : tout processus qui partage ce magasin peut donc traiter le rappel OAuth. Donnez la même [clé de chiffrement](oauth.md#the-encryption-key) à tous les processus.

!!! warning
    Récupérez `user_id` et `session_id` dans votre propre session, jamais dans l’URL. Le SDK s’en sert
    pour vérifier que le navigateur qui termine l’autorisation est bien celui qui l’a lancée.

`OAuthApp` accepte les mêmes paramètres `client_metadata_url` et `server_settings` que `BrowserAuth`. Consultez [Obtenir un identifiant client](oauth.md#getting-a-client-id), ainsi que [Gérer les erreurs](oauth.md#handling-errors) pour les autres exceptions.

## Se connecter et se déconnecter {#connecting-and-disconnecting}

Une page de paramètres comporte généralement un bouton par serveur MCP. L’objet `UserAuth` renvoyé par `oauth.auth()` fournit des méthodes pour afficher l’état, se connecter et se déconnecter :

```python title="settings.py" hl_lines="7 12 17"
--8<-- "docs_src/oauth_many_users/tutorial002.py"
```

* `status()` se contente de lire le magasin et ne peut donc pas savoir qu’un jeton a été révoqué tant qu’une actualisation n’a pas échoué. `"expired"` signifie que les jetons ne peuvent pas être actualisés et que l’utilisateur doit de nouveau donner son autorisation.
* `start_authorization()` lance le flux sans attendre qu’une requête échoue. Renvoyez son URL à la page au lieu de rediriger. Le navigateur revient sur la même route de rappel.
* `delete_tokens()` supprime les jetons et demande au serveur d’autorisation de les révoquer.

Lorsqu’une requête nécessite des portées supplémentaires, le serveur MCP les énumère dans un **défi**, que le SDK ne stocke pas. Pour demander ces portées plus tard depuis un bouton « Se reconnecter », enregistrez sur votre serveur l’attribut `challenge` (un modèle Pydantic) de l’exception `AuthorizationRequiredError`, puis appelez `auth.start_authorization(challenge, session_id=...)`.

Si un utilisateur possède plusieurs comptes sur un même serveur MCP, donnez un libellé à chacun : `oauth.auth(url, user_id=user_id, account="work")`. Chaque compte a ses propres jetons.

## Écrire un magasin {#writing-a-store}

`FileOAuthStore` convient aux processus d’une même machine. Avec plusieurs machines, conservez les jetons dans votre base de données.

Un **`OAuthStore`** est un magasin clé-valeur de chaînes de caractères. Écrivez une classe dotée de ces deux méthodes asynchrones, puis passez-en une instance au paramètre `store=` :

* `get(key)` renvoie la valeur la plus récente, ou `None` si elle est absente ou a expiré. Ne la lisez pas depuis un cache ou un réplica.
* `compare_and_set(key, expected, value, ttl)` écrit `value` uniquement dans le cas où `get` renverrait `expected`, et renvoie une valeur indiquant si l’écriture a eu lieu. Si `value` vaut `None`, la clé est supprimée. `ttl` est le nombre de secondes avant son expiration, ou `None` si elle n’expire jamais.

Cet exemple conserve les valeurs dans une table SQL, sous `str(key)`. Vous fournissez `fetch_value`, une fonction qui exécute une instruction avec votre bibliothèque de base de données, valide la transaction et renvoie l’unique valeur du résultat, ou `None` :

```python title="store.py" hl_lines="27 30"
--8<-- "docs_src/oauth_many_users/tutorial003.py"
```

La comparaison et l’écriture doivent former une opération **atomique**, pour qu’un seul processus à la fois actualise les jetons d’un utilisateur. L’exemple n’écrit que si la ligne n’a pas changé depuis qu’il l’a lue.

Les valeurs contiennent des jetons, et le SDK les transmet en clair à votre magasin : l’exemple les chiffre donc. Créez la clé de chiffrement une seule fois avec `Fernet.generate_key()` et donnez la même à tous les processus. Chiffrer deux fois la même valeur donne des résultats différents : comparez donc `expected` à la valeur déchiffrée.

Supprimez de temps en temps les lignes expirées.

## Serveurs auxquels vous ne faites pas confiance {#servers-you-dont-trust}

Si les utilisateurs peuvent ajouter leurs propres serveurs MCP, ce sont ces serveurs qui décident des URL auxquelles votre application envoie des requêtes. Faites passer ces requêtes par un **proxy de sortie** qui bloque les adresses privées :

```python title="app.py" hl_lines="16 22"
--8<-- "docs_src/oauth_many_users/tutorial004.py"
```

Configurez le proxy sur les deux clients HTTP : `OAuthApp` utilise l’un pour les requêtes OAuth, et le transport utilise l’autre pour les requêtes MCP.

Un proxy ne limite pas les jetons qu’un serveur peut demander. Pour cela, consultez [Ce que choisit le serveur MCP](oauth.md#what-the-mcp-server-chooses).

## Récapitulatif {#recap}

* Créez un seul objet `OAuthApp` et appelez `oauth.auth(url, user_id=...)` pour chaque utilisateur et chaque serveur MCP.
* Interceptez `AuthorizationRequiredError` et présentez à l’utilisateur un lien vers l’URL fournie par `start_authorization()`.
* Appelez `finish_authorization()` à votre URI de redirection, avec l’utilisateur et la session issus de votre propre système de connexion.
* `status()` vous indique si un utilisateur est connecté, et `delete_tokens()` le déconnecte.
* Un magasin a besoin de deux méthodes : `get` et une méthode `compare_and_set` atomique.
* Si les utilisateurs ajoutent leurs propres serveurs, utilisez un proxy de sortie.

Pour les paramètres qui varient selon le serveur ou selon le client de votre service, consultez **[Personnaliser OAuth](oauth-customising.md)**.
