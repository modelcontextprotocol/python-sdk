---
translation:
  sections: [a44904076ac54679, b82249c9c882e37a, a7422f48bdb124b6, 0dd44fa998d6fb6d, 2b0059a0560667d5, 64a2f2f450577faa, 6c1e542cf5e91956]
  tool: 1
---
# Middleware client {#client-middleware}

Un **middleware client** est une fonction asynchrone qui enveloppe les requêtes et les notifications que votre `Client` envoie. Utilisez-en un pour journaliser, approuver ou réessayer chaque appel, y compris ceux qu’un framework d’agents effectue avec votre client.

Il agit sur les messages MCP : il est donc identique sur tous les transports. Pour définir des en-têtes HTTP, consultez **[Transports du client](transports.md#bring-your-own-httpx2asyncclient)**. Pour les serveurs, consultez **[Middleware](../advanced/middleware.md)**.

!!! warning
    Le middleware est **provisoire** : il peut changer dans une version mineure 2.x.

## Envoyer un identifiant de conversation avec chaque requête {#sending-a-conversation-id-with-every-request}

Supposons que vous vouliez voir dans les journaux de votre serveur de quelle conversation provient chaque requête. Au lieu de passer `meta=` à chaque appel, ajoutez l’identifiant dans un middleware :

```python title="client.py" hl_lines="12-14 18-19"
--8<-- "docs_src/client_middleware/tutorial001.py"
```

* `message.with_meta(...)` renvoie une copie du message dans laquelle ces entrées `_meta` sont définies. Côté serveur, un outil les lit dans `ctx.request_context.meta`.
* `call_next(message)` envoie le message et renvoie le résultat sous forme de `dict`. Si le serveur répond par une erreur, `call_next` lève `MCPError`.
* Le middleware voit les variables de contexte de la tâche à l’origine de l’appel : les conversations simultanées envoient donc chacune leur propre identifiant.

La valeur `None` supprime une entrée. Cela vaut aussi pour les entrées que le SDK ajoute, comme un `traceparent` que vous ne voulez pas envoyer à un serveur tiers.

## Consulter l’utilisateur avant l’exécution d’un outil {#asking-the-user-before-a-tool-runs}

Quand un modèle choisit les outils à appeler, l’utilisateur devrait pouvoir dire non. Ce middleware laisse passer les recherches et demande confirmation pour tous les autres outils :

```python title="client.py" hl_lines="19-25 29"
--8<-- "docs_src/client_middleware/tutorial002.py"
```

```text
Run 'order_book' with {'title': 'Dune'}? [y/N]
```

* `message` contient `method` et `params`, avec les noms de champs tels qu’ils circulent sur la liaison.
* Si l’utilisateur refuse, `ask_first` n’appelle pas `call_next` : le serveur ne reçoit donc jamais la requête. `call_tool` renvoie le résultat d’erreur, qui indique au modèle ce qui s’est passé.
* Pour permettre à l’utilisateur de modifier les arguments, passez `dataclasses.replace(message, params=...)` à `call_next`.
* Chaque tour d’une [requête à plusieurs allers-retours](../handlers/multi-round-trip.md) (multi-round-trip) passe par le middleware : l’utilisateur est donc consulté une fois par tour.

## Réessayer après une erreur réseau {#retrying-after-a-network-error}

Avec Streamable HTTP, une requête peut échouer parce que la connexion a été coupée ou refusée. Pour l’envoyer de nouveau, appelez `call_next` une nouvelle fois :

```python title="client.py" hl_lines="18-25 30"
--8<-- "docs_src/client_middleware/tutorial003.py"
```

* Passez [`keep_open_on_network_error=True`](index.md#network-errors). Sans cela, une erreur réseau peut fermer le client tout entier avant que le middleware ait pu réessayer.
* Ne réessayez que les requêtes qui peuvent être répétées sans risque. Le serveur a peut-être exécuté l’outil avant la coupure de la connexion : en réessayant `order_book`, vous pourriez donc commander deux livres.
* Ne réessayez pas `subscriptions/listen`, car l’abonné ne saurait pas qu’il a manqué des événements.

Le premier middleware de la liste est le plus externe : il voit la requête en premier et le résultat en dernier. Avec `middleware=[ask_first, retry]`, une nouvelle tentative ne redemande pas confirmation à l’utilisateur. La section **[Ordre des middlewares](../advanced/extension-points.md#middleware-order)** énumère toutes les étapes.

## Mise en cache {#caching}

Un appel servi depuis le **[cache](caching.md)** n’exécute aucun middleware. Le cache est donc désactivé par défaut dès que vous ajoutez un middleware ou qu’une extension en ajoute un.

Pour activer le cache, passez `cache=CacheConfig()`. C’est sans risque avec `retry`, mais pas avec un middleware qui amène des appels identiques à renvoyer des résultats différents. Si un middleware ajoute l’utilisateur courant, par exemple, un utilisateur peut recevoir le résultat mis en cache pour un autre.

## Filtrer les notifications du serveur {#filtering-notifications-from-the-server}

Pour lire les notifications que votre client *reçoit*, utilisez une **[fonction de rappel](callbacks.md)** (callback). Pour les modifier ou les écarter avant qu’une fonction de rappel, un abonnement ou le cache ne les voie, ajoutez `NotificationFilter(fn)` à la liste `middleware`.

`fn` est une simple fonction `def` qui prend le `message` en argument. Renvoyez le message, ou une copie modifiée, pour le transmettre. Renvoyez `None` pour l’écarter.

## Récapitulatif {#recap}

* Un middleware client est une fonction `async (message, call_next) -> result`, passée via `Client(middleware=[...])`.
* `message.with_meta(...)` ajoute, modifie et supprime des entrées `_meta`.
* Renvoyez votre propre résultat pour empêcher l’envoi d’une requête. Appelez de nouveau `call_next` pour en réessayer une.
* Un client doté d’un middleware n’utilise le cache que si vous passez un objet `CacheConfig`.
* `NotificationFilter(fn)` modifie ou écarte les notifications du serveur.
