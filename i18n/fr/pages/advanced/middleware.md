---
translation:
  sections: [0cca7ca283e95b40, 59b883c1363f6d63, 812b414557fb0c35, 6859e3451a3d025a, a7bfc888bd48be8f, dec1de370098f8d0, c26345c1fea6dad5, a71241e595dae604, e2e37abf718ac775]
  tool: 1
---
# Middleware {#middleware}

Un **middleware** est une fonction asynchrone qui enveloppe chaque message que votre serveur reçoit.

Vous l’écrivez sous la forme `async (ctx, call_next)` et vous l’ajoutez à `server.middleware`.
Pour envelopper une seule méthode avec des paramètres et des résultats typés, [créez une sous-classe de `MethodMiddleware`](#showing-different-tools-to-different-users).
Pour les clients, consultez **[Middleware côté client](../client/middleware.md)**.

!!! warning
    La liste de middlewares est marquée **provisoire** dans le code source : sa signature et sa
    sémantique peuvent changer dans une version mineure 2.x.

`MCPServer` reçoit la liste à la construction (`MCPServer(name, middleware=[...])`) et l’expose sous
`mcp.middleware` ; le `Server` bas niveau expose la même liste sous `server.middleware`. Certains
exemples utilisent le `Server` bas niveau ; si `Server(name, on_call_tool=...)` est nouveau pour
vous, lisez d’abord **[Le Server bas niveau](low-level-server.md)**.

## Un middleware de chronométrage {#a-timing-middleware}

Un serveur, un outil, un middleware qui journalise le temps pris par chaque message :

```python title="server.py" hl_lines="39-45 49"
--8<-- "docs_src/middleware/tutorial001.py"
```

* `ctx` est le même `ServerRequestContext` que celui que reçoivent vos gestionnaires (handlers).
  `ctx.method` est la chaîne de méthode brute ; `ctx.params` contient les paramètres bruts,
  **avant** toute validation.
* `call_next(ctx)` exécute le reste de la chaîne : la validation, la recherche du gestionnaire,
  votre gestionnaire. Renvoyez ce qu’il a renvoyé et la réponse reste intacte.
* Le `try`/`finally` est délibéré : un gestionnaire qui lève une exception est tout de même
  chronométré, car l’échec atteint votre middleware sous la forme de l’exception qui sort de
  `call_next`.
* `server.middleware.append(...)` l’enregistre. La liste s’exécute de l’extérieur vers
  l’intérieur, donc `middleware[0]` est celui qui est le plus proche de la liaison.

### Essayer {#try-it}

Connectez un client, listez les outils, appelez-en un. Votre journal contient **trois** lignes :

```text
server/discover took 18.3 ms
tools/list took 0.1 ms
tools/call took 0.1 ms
```

Vous avez fait deux appels et obtenu trois lignes. La première est `server/discover` : la requête
que le client a envoyée pour établir la connexion, avant que vous ne demandiez quoi que ce soit.

C’est tout l’intérêt. Le middleware enveloppe **chaque** message entrant :

* La mise en place de la connexion : `server/discover`, ou `initialize` et
  `notifications/initialized` sur une session historique.
* Chaque requête et chaque notification qui atteint le serveur. Pour une notification,
  `ctx.request_id is None`, `call_next(ctx)` renvoie `None`, et tout ce que vous renvoyez est
  ignoré. (Sur Streamable HTTP en version `2026-07-28`, une notification n’atteint le serveur que
  si elle est enregistrée en tant que [`Method`](writing-extensions.md#sending-notifications).)
* Même une méthode pour laquelle le serveur n’a pas de gestionnaire : `call_next` lève
  `MCPError(-32601, "Method not found")` *à travers* votre middleware en route vers le client.

## Un plafond de concurrence {#a-concurrency-cap}

Un middleware n’est pas obligé d’appeler `call_next(ctx)`. Levez une `MCPError` à la place et ce
message-là est **refusé** : la connexion reste ouverte et le message suivant passe.

Supposons que chaque recherche occupe une connexion d’un pool de quatre. Ce middleware laisse
quatre appels d’outil s’exécuter en même temps et refuse le cinquième :

```python title="server.py" hl_lines="15-16 40-55 59"
--8<-- "docs_src/middleware/tutorial002.py"
```

* Seul `tools/call` est compté ; le serveur continue donc de répondre à `server/discover` et à
  `tools/list` pendant qu’il refuse des appels d’outil.
* MCP ne définit aucun code d’erreur « serveur occupé » ; `SERVER_BUSY` est donc propre à ce
  serveur.
* Refuser indique tout de suite au client que le serveur est surchargé. Si vous préférez faire
  attendre les appelants, entourez plutôt `call_next(ctx)` d’un `anyio.CapacityLimiter`.

Une `MCPError` levée parvient à l’application cliente, pas au modèle. Si le modèle doit lire le
message, renvoyez plutôt un résultat d’outil avec `is_error=True` : c’est **Répondre**, plus bas.

## Afficher des outils différents selon l’utilisateur {#showing-different-tools-to-different-users}

Supposons que la clientèle et le personnel utilisent le même serveur, mais que seul le personnel soit censé voir ou appeler `restock`.

Créez une sous-classe de `MethodMiddleware`, qui propose un **hook** par méthode, avec des paramètres et
des résultats typés. Ces deux hooks cherchent la portée `staff` dans le
[jeton d’accès](../run/authorization.md#the-callers-identity) de l’appelant :

```python title="server.py" hl_lines="18 25-28 36-39 42"
--8<-- "docs_src/middleware/tutorial004.py"
```

* La liste varie d’un utilisateur à l’autre ; `on_list_tools` définit donc `cache_scope` sur `"private"`.
  Cela empêche un [cache partagé](../client/caching.md) de servir la liste d’un utilisateur à un autre.
* Un client peut appeler un outil absent de la liste ; `on_call_tool` vérifie donc lui aussi. Il renvoie
  un résultat d’erreur, car `ToolError` ne fonctionne qu’à l’intérieur d’un outil.
* Tant que vous n’avez pas configuré l’**[Autorisation](../run/authorization.md)**, aucun appelant n’a
  de jeton ; chacun ne voit donc que `search_books`.

Les prompts et les ressources ont aussi leurs hooks. Tout hook peut modifier `params` ou le résultat,
renvoyer son propre résultat ou lever `MCPError` pour refuser.

| Fonctionnalité | Hooks |
| --- | --- |
| Outils | `on_list_tools`, `on_call_tool` |
| Prompts | `on_list_prompts`, `on_get_prompt` |
| Ressources | `on_list_resources`, `on_list_resource_templates`, `on_read_resource` |
| Complétions | `on_completion` |
| Abonnements | `on_subscriptions_listen` |

!!! warning
    Pour restreindre les URI qu’un appelant peut lire ou les arguments qu’il peut passer, vérifiez-les
    dans le gestionnaire, car `MCPServer` décode les uns comme les autres après l’exécution des
    middlewares. Un hook qui bloque `files://payroll.csv` laisse tout de même passer `files://payroll%2Ecsv`.

## Limiter la taille des résultats d’outil {#limiting-the-size-of-tool-results}

Une seule recherche large peut renvoyer assez de texte pour remplir la fenêtre de contexte du modèle.
Pour fixer une même limite à tous vos outils, vérifiez le résultat dans `on_call_tool` :

```python title="server.py" hl_lines="14-20 23"
--8<-- "docs_src/middleware/tutorial005.py"
```

Une recherche sur `Book` trouve la totalité des 10 000 titres ; le modèle reçoit donc l’erreur et peut tenter une recherche plus ciblée.

La vérification `isinstance` est là parce qu’un appel d’outil peut aussi renvoyer un `InputRequiredResult`
ou un `Result` issu d’une extension. `on_get_prompt` et `on_read_resource` nécessitent une vérification similaire.

!!! warning
    Si vous modifiez un résultat au lieu de le remplacer, par exemple pour masquer des adresses e-mail,
    changez à la fois `content` et `structured_content`. La sortie de l’outil figure dans les deux.

## Arrêter les notifications quand un utilisateur perd l’accès {#stopping-notifications-when-a-user-loses-access}

Un flux `subscriptions/listen` peut rester ouvert pendant des heures. Si vous vérifiez les droits
uniquement [à son ouverture](../handlers/subscriptions.md#deciding-who-may-watch), un utilisateur qui
perd l’accès à une ressource continue d’être averti chaque fois qu’elle change.

Pour les vérifier avant l’envoi de chaque notification, ajoutez un `OutgoingMiddleware` :

```python title="server.py" hl_lines="17-20 23"
--8<-- "docs_src/middleware/tutorial003.py"
```

Configurez l’[autorisation](../run/authorization.md) avec un vérificateur de jetons qui place le nom de l’utilisateur
dans `subject` : Alice et Bob peuvent alors tous deux s’abonner au rapport.
Retirez Bob de `READERS` et seule Alice est avertie de la vente suivante.

* `check_access` reçoit chaque message que le serveur envoie avant le résultat d’une requête : événements
  d’abonnement, mises à jour de progression et notifications personnalisées. `message.context` est le
  `ctx` de cette requête.
* `call_next(message)` envoie la notification. Si la fonction se termine sans l’appeler, la notification
  est abandonnée et le flux reste ouvert.
* `get_access_token()` renvoie le jeton avec lequel l’abonné a ouvert le flux. Ses portées peuvent ne
  plus être à jour ; `can_read` consulte donc les droits actuels de l’utilisateur.

## Ce que vous pouvez y faire {#what-you-can-do-inside-one}

Une fonction `(ctx, call_next)` peut faire quatre choses. Du geste le plus anodin à celui devant lequel vous devriez le plus hésiter :

* **Observer.** Chronométrer, compter, journaliser. C’est le middleware de chronométrage ci-dessus.
* **Refuser.** Levez une `MCPError` *au lieu* d’appeler `call_next(ctx)` et ce message-là
  reçoit pour réponse une erreur JSON-RPC. La connexion reste ouverte ; le message suivant passe.
  C’est le plafond de concurrence ci-dessus. C’est aussi ainsi qu’un serveur contrôle l’accès à
  `subscriptions/listen` appelant par appelant : la section
  **[Décider qui peut observer](../handlers/subscriptions.md#deciding-who-may-watch)** de
  la page Abonnements détaille la démarche.
* **Réécrire.** `ctx` est une dataclass : `await call_next(dataclasses.replace(ctx, params=...))`
  transmet au reste de la chaîne d’autres paramètres que ceux envoyés par le client. Pour modifier
  `_meta`, passez plutôt `ctx.with_meta({key: value})` ; la valeur `None` supprime l’entrée. Ne
  réécrivez jamais `initialize` : le résultat que le client reçoit en retour est construit à
  partir de vos paramètres réécrits, mais le serveur fixe l’état de sa connexion à partir des
  paramètres d’origine reçus sur la liaison. Les deux côtés peuvent terminer la poignée de main
  (handshake) en désaccord sur ce qu’ils ont négocié.
* **Répondre.** Renvoyez un résultat sans appeler `call_next(ctx)` et il part au client comme
  votre réponse. `call_next` vous remet la forme finale telle qu’elle circule sur la liaison, et
  le pipeline ne retouche jamais ce que vous renvoyez ; toute l’enveloppe est donc à votre
  charge : sur une connexion de génération 2026, cela inclut l’estampille `_meta` `serverInfo`,
  que le SDK ajoute aux résultats des gestionnaires mais pas aux vôtres.

!!! check
    `initialize` fait partie de ce que le middleware enveloppe, et c’est le *seul* hook dont
    vous disposez pour lui. Essayez d’en prendre le contrôle avec `add_request_handler` et le
    SDK refuse :

    ```text
    ValueError: 'initialize' is handled by the server runner and cannot be overridden;
    use Server.middleware to observe or wrap initialization
    ```

!!! warning
    `initialize` est traité en ligne : le serveur ne lit aucun autre message entrant tant que
    votre chaîne de middlewares n’est pas revenue. Attendre une requête du serveur vers le client
    (`ctx.session.send_request(...)`, une élicitation (elicitation)) pendant le traitement de
    `initialize` **provoque donc l’interblocage de la connexion** : la réponse que vous attendez
    ne pourra jamais être lue. Les notifications envoyées sans attente de réponse ne posent pas
    de problème.

## Le seul middleware activé par défaut {#the-one-middleware-that-ships-on-by-default}

Un middleware figure déjà dans la liste de chaque serveur : celui
qui émet un span OpenTelemetry pour chaque message. Vous ne l’ajoutez pas et, la plupart du temps,
vous n’y pensez pas. Il ne fait rien tant que vous n’installez pas d’exporteur, et il a sa propre
page : **[OpenTelemetry](../run/opentelemetry.md)**.

!!! info
    Si vous avez déjà écrit un middleware ASGI, vous connaissez cette forme. Le
    `(scope, receive, send)` de Starlette est devenu `(ctx, call_next)`, et il s’exécute *après*
    le transport, sur le message décodé plutôt que sur la requête HTTP brute. Les deux se
    composent : un middleware Starlette sur `streamable_http_app()` voit du HTTP ; celui-ci voit
    du MCP.

## Récapitulatif {#recap}

* Un middleware est `async (ctx, call_next) -> result`, passé via `MCPServer(middleware=[...])`
  (ou ajouté à `mcp.middleware`), et ajouté à `server.middleware` sur le `Server` bas niveau.
* Il enveloppe **chaque** message entrant qui atteint le serveur (`server/discover`,
  `initialize`, requêtes, notifications, méthodes inconnues) et s’exécute de l’extérieur vers
  l’intérieur.
* Créez une sous-classe de `MethodMiddleware` pour envelopper une seule méthode avec des
  paramètres et des résultats typés.
* `ctx.request_id is None` est ce qui distingue une notification d’une requête.
* Levez une exception au lieu d’appeler `call_next` pour refuser un message ; la connexion
  survit.
* `OutgoingMiddleware(fn)` enveloppe les messages qu’un gestionnaire envoie avant son résultat.
* Les middlewares des extensions s’exécutent à l’intérieur des vôtres. La section
  **[Ordre des middlewares](extension-points.md#middleware-order)** énumère toutes les étapes.
* Le traçage OpenTelemetry du SDK est lui aussi un middleware, déjà dans la liste. Voir
  **[OpenTelemetry](../run/opentelemetry.md)**.
* Le mécanisme de middleware est provisoire : il peut changer dans une version mineure 2.x.

C’est tout ce qui enveloppe une requête. Quant à savoir si la requête a seulement le droit de
s’exécuter, c’est l’**[Autorisation](../run/authorization.md)** qui en décide.
