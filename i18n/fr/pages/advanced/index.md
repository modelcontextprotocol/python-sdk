---
translation:
  sections: [91b80dbbd2aa1aa1]
  tool: 1
---
# Avancé {#advanced}

Les autres sections couvrent tout ce dont un serveur ou un client ordinaire a besoin.
Cette section regroupe les échappatoires vers lesquelles vous vous tournez quand la couche de commodité
de `MCPServer` vous gêne :

* **[Le Server de bas niveau](low-level-server.md)** : la classe sur laquelle `MCPServer` est construit.
  Des schémas écrits à la main, des gestionnaires `on_*`, rien de vérifié à votre place, et vos propres
  méthodes JSON-RPC personnalisées.
* **[Pagination](pagination.md)** : renvoyer une longue liste par pages depuis le `Server` de bas niveau.
* **[Middleware](middleware.md)** : exécuter votre propre code autour de chaque requête et de chaque notification.
* **[Paramètres d’en-tête](header-parameters.md)** : permettre à une passerelle de router un appel d’outil
  selon l’un de ses arguments.

Quelques éléments que vous pourriez légitimement chercher ici se trouvent plutôt là où vous
les utilisez réellement :

* **MCP Apps**, **Skills** et **l’écriture d’une extension** se trouvent sous **[Extensions](extensions.md)**.
* **L’autorisation** se trouve sous **[Exécuter et déployer](../run/index.md)**, parce que vous
  protégez un serveur là où vous le déployez.
* **OAuth**, **l’assertion d’identité**, la connexion à **plusieurs serveurs** et le
  **cache** de réponses se trouvent tous sous **[Clients](../client/index.md)**.
* **Les requêtes à plusieurs allers-retours** (multi-round-trip) et **les abonnements** se trouvent sous
  **[Dans votre gestionnaire](../handlers/index.md)**, parce que ce sont deux choses qu’un
  gestionnaire *fait*.
* **Les modèles d’URI** se trouvent sous **[Serveurs](../servers/index.md)**, à côté des ressources.
* **[Versions du protocole](../protocol-versions.md)** et
  **[Fonctionnalités obsolètes](../deprecated.md)** se trouvent sous **Prise en main**.

Si vous n’êtes pas sûr d’avoir besoin de cette section, c’est que vous n’en avez pas besoin.
