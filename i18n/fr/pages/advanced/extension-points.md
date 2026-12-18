---
translation:
  sections: [3915ee81a7a7cafa, 42288e2fbd9043b3, d42ec9bbba09d71b, 82cfd88f5a321655]
  tool: 1
---
# Points d’extension {#extension-points}

Un **point d’extension** est une API publique qui permet à un paquet distinct d’ajouter un comportement à un client ou à un
serveur. La [SEP-3371](https://github.com/modelcontextprotocol/modelcontextprotocol/pull/3371) en définit
trois : l’enregistrement, les méthodes personnalisées et le middleware.

Le SDK implémente la SEP-3371 pour le rôle de client comme pour celui de serveur, à
[quelques différences](#differences-from-the-sep) près. Pour des exemples, consultez **[Utiliser des extensions](extensions.md)** et
**[Écrire une extension](writing-extensions.md)**.

| | Serveur | Client |
| --- | --- | --- |
| **Enregistrement** | | |
| Activer une extension | `MCPServer(extensions=...)`, `apply_extensions()` | `Client(extensions=...)` |
| Déclarer sa capacité | `identifier`, `settings()` | `identifier`, `settings()` |
| Déclarer des dépendances | `requires_extensions`, `requires_capabilities` | `requires_extensions`, `requires_capabilities` |
| Lister les extensions enregistrées | `server.extensions`, `on_extensions_registered()` | `client.extensions`, `on_extensions_registered()` |
| Lire les capacités du pair | `client_capabilities` sur `ctx.session` | `client.server_capabilities` |
| **Méthodes personnalisées** | | |
| Traiter | `Method.server_binding()` dans `methods()`, `Server.add_method()` | `Method.client_binding()` dans `notifications()` |
| Envoyer | `ctx.session.notify()` | `client.request()`, `client.notify()` |
| **Middleware** | | |
| Ajouter depuis une application | `MCPServer(middleware=...)`, `server.middleware` | `Client(middleware=...)` |
| Ajouter depuis une extension | `middleware_layers()` | `middleware_layers()` |
| Envelopper les messages du client | `MethodMiddleware`, `async (ctx, call_next)` | `async (message, call_next)` |
| Envelopper les notifications du serveur | `OutgoingMiddleware` | `NotificationFilter` |

## API provisoires {#provisional-apis}

Une API **provisoire** peut changer dans une version mineure 2.x. Le middleware est provisoire. Les API suivantes sont elles aussi
provisoires tant que la SEP-3371 n’a pas le statut Final :

* `Method`, `client.request()`, `client.notify()`, `ctx.session.notify()` et tout autre appel qui prend un objet
  `Method`.
* `apply_extensions`, `ResourceProvider`, `MCPServer.extensions`, `ctx.extension_state()`, `ctx.with_meta()`
  et `client.extension()`.
* Les membres `extension_lifespan`, `requires_extensions`, `requires_capabilities` et `on_extensions_registered` d’une extension.

Certaines d’entre elles ont une alternative stable :

| Pour | Utiliser |
| --- | --- |
| Traiter une requête personnalisée | `MethodBinding(name, params_type, handler)`, renvoyé par `methods()` |
| Envoyer une requête personnalisée | `client.session.send_request()` avec une sous-classe de `Request` |
| Traiter une notification personnalisée côté client | Un objet `NotificationBinding`, renvoyé par `notifications()` |
| Exécuter du code avant et après un appel d’outil côté serveur | Une redéfinition de la méthode `Extension.intercept_tool_call()` |

## Ordre des middlewares {#middleware-order}

Des deux côtés, les middlewares de l’application s’exécutent en premier, dans l’ordre de la liste. Ceux de chaque extension
viennent ensuite, dans l’ordre donné par `extensions=[...]`, puis dans celui de la liste propre à l’extension. Les résultats, les erreurs et
les notifications du serveur les traversent en sens inverse. Les dépendances n’influent pas sur l’ordre.

Lorsque le client envoie une requête :

1. Le client consulte son cache, sérialise les paramètres et ajoute ses propres entrées `_meta`, dont
   le contexte de trace.
2. Les middlewares de l’application s’exécutent.
3. Les middlewares des extensions s’exécutent.
4. Le client ajoute l’identifiant de requête, le jeton de progression et les en-têtes HTTP, puis envoie la requête.
5. Le résultat repasse par les middlewares, puis le client le valide.

Lorsque le serveur reçoit une requête :

1. Le transport vérifie l’autorisation et analyse le message JSON-RPC.
2. Les middlewares intégrés au SDK s’exécutent, puis ceux de l’application.
3. Le serveur trouve le gestionnaire (handler) et valide les paramètres.
4. Les middlewares des extensions s’exécutent.
5. Les hooks `intercept_tool_call` ou les fournisseurs de ressources s’exécutent, puis le gestionnaire.
6. Le résultat repasse par les middlewares des extensions. Ensuite, le serveur le valide,
   le sérialise et le renvoie à travers les middlewares de l’application.

Pour exécuter votre propre middleware entre deux extensions, créez une sous-classe de la première et renvoyez
`[*super().middleware_layers(), your_middleware]` depuis `middleware_layers()`.

Les messages du flux de réponse d’une même requête restent dans l’ordre. Le serveur traite les différentes requêtes
et notifications de manière concurrente : leurs gestionnaires peuvent donc démarrer dans n’importe quel ordre.

## Différences par rapport à la SEP {#differences-from-the-sep}

Voici les différences les plus susceptibles d’affecter votre extension :

* Si un nom d’outil ou un URI de ressource est déjà enregistré, `MCPServer` journalise un avertissement et conserve le
  premier au lieu de lever une erreur. Donnez un préfixe à vos outils et à vos ressources.
* Un `NotificationFilter` est synchrone et n’a pas de `call_next`. Pour attendre une opération avec `await` à l’arrivée d’une
  notification personnalisée, utilisez `Method.client_binding()`.
* Les middlewares du client ne voient pas la notification `notifications/cancelled` qu’envoie le SDK. Pour faire le nettoyage après une
  requête annulée, placez `call_next` dans un bloc `try`/`finally`.
* Dans les requêtes et les résultats du protocole de base, le SDK supprime les entrées `_meta` dont la valeur est `null`. Traitez de la même façon une entrée
  absente et la valeur `null`.
