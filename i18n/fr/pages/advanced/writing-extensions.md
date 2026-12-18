---
translation:
  sections: [2467763d5c1fe5f1, 6846b4ff55185c2b, 2df3fddd59cb6482, d9b83c73a342726c, f8f071199d8e912d, 106db03ce4844544, c57e35de58b660e3, c2a5c28dc7042b60, 68258173e450a061, c1c5b2037b15ebcd, 67ff79c54c6663c7, 5f181fec18761bd0, 59765abbae95f912, ad754ae768a84e7e]
  tool: 1
---
# Écrire une extension {#writing-an-extension}

Une **extension** ajoute une fonctionnalité que MCP n’a pas, par exemple un nouveau type de requête. Cette page montre comment en écrire
une. Pour activer une extension existante, consultez **[Utiliser des extensions](extensions.md)**.

Une extension ne fonctionne que si **l’hôte** (le programme avec lequel l’utilisateur dialogue, et qui exécute le client) la prend lui aussi en charge.
La plupart des fonctionnalités n’ont pas besoin d’extension :

| Objectif | À utiliser |
| --- | --- |
| Permettre au modèle d’agir | Un **[outil](../servers/tools.md)** |
| Donner à l’hôte quelque chose à lire | Une **[ressource](../servers/resources.md)** |
| Journaliser, limiter ou refuser des requêtes | Un middleware **[serveur](middleware.md)** ou **[client](../client/middleware.md)** |
| Ajouter une requête, ou des données supplémentaires, sur lesquelles de nombreux serveurs et hôtes s’accordent | Une extension |

!!! warning
    La plupart des API de cette page sont [provisoires](extension-points.md#provisional-apis) et peuvent changer dans une version
    mineure 2.x.

## Fonctionnement d’une extension {#how-an-extension-works}

Vous écrivez une sous-classe de `Extension` et vous **redéfinissez** certaines de ses méthodes. Lorsque quelqu’un passe votre extension à
`MCPServer(extensions=[...])`, le SDK appelle ces méthodes pour savoir quoi ajouter au serveur. Vous ne les appelez jamais
vous-même.

Les versions de la classe de base n’ajoutent rien ; ne redéfinissez donc que celles dont vous avez besoin :

| À redéfinir | Ce que vous renvoyez | Moment de l’appel par le SDK |
| --- | --- | --- |
| [`methods()`](#your-first-extension) | De nouvelles requêtes et leurs gestionnaires | À la création du serveur |
| [`settings()`](#sending-settings-to-clients) | Un dictionnaire que les clients peuvent lire | À la création du serveur |
| [`middleware_layers()`](#changing-existing-requests-and-results) | Les middlewares à ajouter | À la création du serveur |
| [`tools()`, `resources()`](#adding-tools-and-fixed-resources) | Les outils et les ressources à ajouter | À la création du serveur |
| [`extension_lifespan()`](#sharing-an-http-client-or-a-database-pool) | Un gestionnaire de contexte asynchrone | Au démarrage du serveur |

Le client a sa propre classe de base, [`ClientExtension`](#writing-a-client-extension), qui fonctionne de la même façon.

## Votre première extension {#your-first-extension}

Supposons que votre hôte affiche des ressources et que vous vouliez lui ajouter un bouton Enregistrer. MCP a une requête pour lire une ressource, mais
aucune pour en écrire une. Un outil ne convient pas, car le modèle pourrait lui aussi l’appeler.

Vous ajoutez donc une nouvelle requête, `com.example/editing/save`. Dans MCP, le nom d’une requête s’appelle sa **méthode**, d’où les noms `Method`
et `methods()`.

### Écrire l’extension {#write-the-extension}

```python title="mcp_editing.py" hl_lines="15 19 24-25 32-35"
--8<-- "docs_src/extensions/mcp_editing.py"
```

Elle comporte quatre parties :

1. **`SAVE` décrit la requête.** Un objet `Method` contient le nom de la requête, le modèle Pydantic de ses paramètres et le
   modèle Pydantic de son résultat. Le serveur et le client l’utilisent tous les deux.
2. **`identifier` est le nom unique de l’extension.** Utilisez un domaine qui vous appartient, inversé, suivi d’une barre oblique et d’un nom. Faites commencer
   le nom de chaque requête par cet identifiant.
3. **`handle_save` est le gestionnaire**, la fonction `async` que le serveur appelle lorsque la requête arrive. Il reçoit
   un objet `ServerRequestContext` (une version de plus bas niveau de l’objet `Context` d’un outil) et les paramètres. Il renvoie le résultat, ou
   lève `MCPError` pour répondre par une erreur.
4. **`methods()` est la méthode redéfinie qui fournit votre gestionnaire au serveur.** `SAVE.server_binding(self.handle_save)` renvoie un
   `MethodBinding`, une dataclass qui contient `SAVE` et `self.handle_save`. Le serveur enregistre chaque `MethodBinding` que
   renvoie `methods()`. Dès lors, il appelle `handle_save` chaque fois qu’une requête `SAVE` arrive.

### L’ajouter à un serveur {#add-it-to-a-server}

```python title="server.py" hl_lines="1 7"
--8<-- "docs_src/extensions/tutorial001.py"
```

`MCPServer(...)` appelle votre méthode `methods()` et enregistre le gestionnaire. Il ajoute aussi votre `identifier` aux
**capacités** du serveur, qui indiquent aux clients ce que le serveur prend en charge.

### Envoyer la requête {#send-the-request}

Passez l’objet `Method` et ses paramètres à `client.request()`. Le client n’a pas besoin de `extensions=[...]` pour cela :

```python title="client.py" hl_lines="9"
--8<-- "docs_src/extensions/tutorial001_client.py"
```

Placez les trois fichiers dans un même répertoire et démarrez le serveur :

```console
uv run mcp run server.py --transport streamable-http
```

Lancez ensuite `uv run client.py` dans un second terminal :

```text
Saved. The previous text was: Open 9 to 5.
```

Le client a envoyé une requête `com.example/editing/save`. Le serveur a validé les paramètres avec `SaveParams` et appelé
`handle_save`, puis `client.request()` a renvoyé le `SaveResult` obtenu.

!!! warning
    N’importe quel client connecté peut envoyer cette requête. Sur un vrai serveur, vérifiez
    [le jeton d’accès de l’appelant](../run/authorization.md#the-callers-identity) dans le gestionnaire.

Voilà une extension complète. Le reste de cette page traite de fonctionnalités facultatives : ne lisez que les sections dont vous avez besoin.

## Envoyer des réglages aux clients {#sending-settings-to-clients}

Les **réglages** d’une extension sont un dictionnaire que le serveur envoie aux clients. Supposons que l’hôte ait besoin de savoir quelles ressources sont
modifiables. Pour les lister, redéfinissez `settings()` dans la [classe `Editing`](#write-the-extension) :

```python
# Overrides Extension.settings().
def settings(self) -> dict[str, list[str]]:
    return {"uris": list(self.documents)}
```

Le SDK appelle `settings()` une seule fois et place le dictionnaire dans les capacités du serveur, sous votre identifiant. Un client
connecté peut le lire :

```python
print(client.server_capabilities.extensions)
# {'com.example/editing': {'uris': ['shop://hours']}}
```

## Écrire une extension client {#writing-a-client-extension}

`client.request()` peut envoyer votre requête sans `ClientExtension`. Écrivez-en une pour offrir aux développeurs une API plus simple, pour
indiquer aux serveurs que le client prend en charge votre fonctionnalité ou pour modifier le comportement du client.

Créez une sous-classe de `ClientExtension`, donnez-lui le même `identifier` qu’à la classe du serveur et définissez les méthodes dont vous avez besoin :

| À définir | Ce que vous renvoyez | Moment de l’appel par le SDK |
| --- | --- | --- |
| [`bind(client)`](#adding-a-client-api) | Un objet qui envoie vos requêtes | Au premier appel à `client.extension()` |
| [`settings()`](#checking-that-a-client-has-your-extension) | Un dictionnaire que les serveurs peuvent lire | À la création du client |
| [`middleware_layers()`](#on-the-client) | Les middlewares à ajouter | À la création du client |
| [`notifications()`](#from-the-server-to-the-client) | Des notifications et leurs gestionnaires | À la création du client |
| [`claims()`](#handling-a-new-type-of-tool-result) | De nouveaux types de résultat et leurs gestionnaires | À la création du client |

### Ajouter une API client {#adding-a-client-api}

Les développeurs qui utilisent votre extension préfèrent écrire `editor.save(uri, text)` plutôt que de construire une requête. Placez `save` dans une
classe ordinaire et renvoyez-en une instance depuis `bind()` :

```python title="mcp_editing_client.py" hl_lines="18-20"
--8<-- "docs_src/extensions/mcp_editing_client.py"
```

Un hôte utilise l’extension ainsi :

```python
async def main() -> None:
    async with Client("http://localhost:8000/mcp", extensions=[EditingClientExtension()]) as client:
        editor = client.extension(EditingClientExtension)
        await editor.save("shop://hours", "Open 9 to 8.")
```

`client.extension(EditingClientExtension)` appelle votre méthode `bind()` avec le client connecté et renvoie ce que `bind()` a renvoyé : l’objet
`Editor`.

Il y a deux classes parce que l’objet `EditingClientExtension()` est créé avant que le client n’existe, alors que la classe `Editor` a besoin du client pour
envoyer des requêtes.

### Vérifier qu’un client dispose de votre extension {#checking-that-a-client-has-your-extension}

Un client envoie au serveur les identifiants de ses extensions. Cette fonction renvoie `True` si le vôtre en fait partie.
Appelez-la depuis un gestionnaire de requête :

```python
from mcp.types import ClientCapabilities


def supports_editing(ctx: ServerRequestContext) -> bool:
    wanted = ClientCapabilities(extensions={"com.example/editing": {}})
    return ctx.session.check_client_capability(wanted)
```

Pour refuser les clients qui n’ont pas votre extension, appelez plutôt la fonction `require_client_extension(ctx, "com.example/editing")`, qui lève
`MCPError` pour ces clients. Importez-la depuis `mcp.server.mcpserver`.

Le dictionnaire issu de la méthode `settings()` du client se trouve dans `ctx.session.client_capabilities.extensions`, sous votre identifiant.

## Modifier les requêtes et les résultats existants {#changing-existing-requests-and-results}

`methods()` ne fait qu’ajouter de nouvelles requêtes et notifications. Pour modifier une requête qui existe déjà dans MCP, comme `tools/call`,
utilisez un **middleware** : du code qui s’exécute avant et après chaque requête. Redéfinissez `middleware_layers()` pour renvoyer une liste de
middlewares ; le SDK les ajoute
[après les middlewares propres au serveur ou au client](extension-points.md#middleware-order).

Supposons que les outils coûtent des crédits et que vous vouliez que tous les serveurs indiquent ce coût de la même façon, pour que les hôtes puissent montrer aux utilisateurs ce
qu’ils ont dépensé.

### Côté serveur {#on-the-server}

Cette extension place le coût dans le `_meta` de chaque résultat, le champ que MCP prévoit pour les données supplémentaires :

```python title="mcp_costs.py" hl_lines="16-20 29-31"
--8<-- "docs_src/extensions/mcp_costs.py"
```

* `AddCost` est le **[middleware](middleware.md)**. Sa classe de base, `MethodMiddleware`, possède des méthodes que vous redéfinissez
  pour des requêtes précises. Le serveur appelle `on_call_tool` à chaque appel d’outil.
* `call_next(ctx, params)` exécute l’outil et renvoie son résultat. `result.meta` correspond au champ `_meta`.
* `Costs` est l’extension. Elle renvoie un objet `AddCost` depuis `middleware_layers()`, et le serveur l’installe.
  `ExtensionMiddleware` est l’annotation de type des éléments de cette liste.

Avec `extensions=[Costs({"translate": 5})]`, un serveur indique 5 crédits pour chaque appel à son outil `translate`.

Si vous avez seulement besoin d’exécuter du code avant et après les appels d’outil, vous pouvez à la place redéfinir la méthode
`Extension.intercept_tool_call(params, ctx, call_next)`, qui n’est pas provisoire. Dans cette méthode, `await call_next(ctx)` exécute
l’outil et renvoie son résultat.

### Côté client {#on-the-client}

Cette extension additionne les coûts :

```python title="mcp_costs_client.py" hl_lines="12-15 17-19"
--8<-- "docs_src/extensions/mcp_costs_client.py"
```

Un **[middleware client](../client/middleware.md)** est une fonction, qui peut porter n’importe quel nom. Le client appelle `add_to_total`
pour chaque message qu’il envoie. `call_next` envoie le message et renvoie le résultat sous forme de dictionnaire.

L’hôte conserve l’extension dans une variable pour pouvoir lire le total :

```python
async def main() -> None:
    costs = CostTracker()
    async with Client("http://localhost:8000/mcp", extensions=[costs]) as client:
        await client.call_tool("translate", {"title": "Dune"})
        await client.call_tool("translate", {"title": "Emma"})
    print(costs.total)  # 10
```

Ajouter un middleware client [désactive le cache par défaut du client](../client/middleware.md#caching).

## Envoyer des notifications {#sending-notifications}

Une **notification** est un message qui ne reçoit pas de réponse. Pour en décrire une, créez un objet `Method` sans modèle de résultat.

### Du client vers le serveur {#from-the-client-to-the-server}

Votre hôte affiche des boutons pouce levé et pouce baissé sur chaque résultat d’outil, et les auteurs de serveurs veulent recevoir ces évaluations. Le serveur
traite une notification de la même façon qu’une requête, à ceci près que le gestionnaire ne renvoie rien :

```python title="mcp_feedback.py" hl_lines="15 21-22"
--8<-- "docs_src/extensions/mcp_feedback.py"
```

L’hôte l’envoie avec `client.notify()` :

```python
async def on_thumbs_down(client: Client, tool: str) -> None:
    await client.notify(RATED, Rating(tool=tool, helpful=False))
```

### Du serveur vers le client {#from-the-server-to-the-client}

Pendant un appel d’outil, un serveur veut avertir l’utilisateur que ses crédits sont bientôt épuisés. Pour recevoir cette notification,
redéfinissez `notifications()` dans une extension client :

```python title="mcp_billing.py" hl_lines="19-21"
--8<-- "docs_src/extensions/mcp_billing.py"
```

`LOW_BALANCE.client_binding(self.show_warning)` renvoie un `NotificationBinding`, une dataclass qui contient le
nom de la notification, le modèle de ses paramètres et votre gestionnaire. Le client appelle `show_warning` chaque fois que cette notification
arrive.

Le serveur envoie la notification avec `ctx.session.notify()`, ici depuis un outil :

```python
from mcp.server.mcpserver import Context


@mcp.tool()
async def translate(title: str, ctx: Context) -> str:
    """Translate a book."""
    await ctx.session.notify(LOW_BALANCE, Balance(credits=3))
    return f"Translated {title}."
```

Un serveur qui [s’exécute avec `json_response=True`](../run/index.md) abandonne ces notifications.

## Partager un client HTTP ou un pool de base de données {#sharing-an-http-client-or-a-database-pool}

Pour partager un même client HTTP ou un même pool de base de données entre vos gestionnaires, redéfinissez `extension_lifespan()`. Le code qui précède `yield`
s’exécute au démarrage du serveur, et le reste à son arrêt.

Cette version de [l’extension d’évaluation](#from-the-client-to-the-server) envoie chaque évaluation à un service d’analyse :

```python title="mcp_analytics.py" hl_lines="16-20 23"
--8<-- "docs_src/extensions/mcp_analytics.py"
```

`ctx.extension_state(self)` renvoie la valeur produite par votre générateur. Ne stockez pas cette valeur dans `self`, car certains transports
exécutent `extension_lifespan()` séparément pour chaque client MCP.

## Ajouter des outils et des ressources fixes {#adding-tools-and-fixed-resources}

Une extension n’a pas accès à l’objet `MCPServer` et ne peut donc pas utiliser `@mcp.tool()`. Redéfinissez plutôt `tools()`. Pour permettre
au modèle de vérifier un prix avant de dépenser des crédits, ajoutez ceci à la [classe `Costs`](#on-the-server) :

```python
def get_price(self, tool: str) -> int:
    """Look up how many credits a tool costs."""
    return self.prices.get(tool, 0)


# Overrides Extension.tools().
def tools(self) -> list[ToolBinding]:
    return [ToolBinding(self.get_price)]
```

Un `ToolBinding` contient une fonction. Le serveur ajoute cette fonction en tant qu’outil, comme le ferait `@mcp.tool()`.

Pour ajouter des ressources, redéfinissez `resources()` et renvoyez une liste de `ResourceBinding`. Chacun contient un objet
**[ressource](../servers/resources.md)**, par exemple un `TextResource`. Importez `ToolBinding` et `ResourceBinding` depuis
`mcp.server.extension`.

## Servir des ressources qui changent {#serving-resources-that-change}

Le SDK n’appelle `resources()` qu’une seule fois. Si votre extension crée des ressources pendant que le serveur s’exécute, écrivez plutôt une sous-classe de
`ResourceProvider`. C’est une `Extension` dotée d’une méthode supplémentaire à redéfinir, `read_resource()`, que le serveur
appelle chaque fois qu’un client lit une ressource.

Cette extension permet à un hôte d’afficher les versions antérieures d’une ressource. Elle ajoute une requête qui liste l’URI de chaque version,
et l’hôte lit une version avec `client.read_resource()` :

```python title="mcp_history.py" hl_lines="19 39-45"
--8<-- "docs_src/extensions/mcp_history.py"
```

* Renvoyez `None` pour un URI qui ne vous appartient pas. Le serveur cherche alors la ressource comme d’habitude.
* Ces ressources n’apparaissent pas dans `client.list_resources()`, sauf si vous redéfinissez aussi `list_resources()`.
* N’importe quel client peut les lire. Si les vôtres sont privées, vérifiez l’appelant dans `read_resource()`.

## Gérer un nouveau type de résultat d’outil {#handling-a-new-type-of-tool-result}

Supposons qu’un serveur réponde à un appel d’outil lent par un identifiant de tâche plutôt que par le résultat de l’outil, comme le fait
[l’extension Tasks](https://modelcontextprotocol.io/extensions/tasks/overview) officielle. Vous voulez que `client.call_tool()` attende
la fin de la tâche et renvoie le vrai résultat. Cette section ne traite que du client.

Le champ `resultType` d’un résultat indique son type, et le client rejette tout type qu’il ne connaît pas. Pour
**revendiquer** un type, c’est-à-dire déclarer que votre extension le gère, redéfinissez `claims()` dans une extension client :

```python title="mcp_jobs.py" hl_lines="11 38-40"
--8<-- "docs_src/extensions/mcp_jobs.py"
```

* Un `ResultClaim` contient un type de résultat, son modèle et une fonction à appeler. Lorsqu’un résultat d’outil est de type
  `com.example/job`, le client l’analyse comme un `JobStarted` et le passe à `wait`.
* `wait` envoie des requêtes `GET_JOB` jusqu’à la fin de la tâche. `ctx.session.request()` fonctionne comme `client.request()`, et
  `ctx.read_timeout_seconds` est le délai d’attente que l’hôte a passé à `client.call_tool()`.
* `client.call_tool()` renvoie le résultat de `wait`.

Les nouveaux types de résultat nécessitent la version 2026-07-28 du protocole ou une version ultérieure.

## Déclarer des dépendances {#declaring-dependencies}

Si votre extension a besoin d’une fonctionnalité de MCP ou d’une autre extension, indiquez-le à l’aide de deux attributs de classe. Cette extension, qui sert à
modifier des skills, a besoin des ressources et de l’extension **[Skills](skills.md)** :

```python
class SkillEditing(Extension):
    identifier = "com.example/skill-editing"
    requires_capabilities = ["resources"]
    requires_extensions = ["io.modelcontextprotocol/skills"]
```

S’il lui manque une dépendance, le serveur lève `RuntimeError` au démarrage. Sur une `ClientExtension`, les mêmes
attributs listent ce dont le client lui-même doit disposer, par exemple `"elicitation"`.

## Publier une extension {#publishing-an-extension}

Une extension est un paquet Python ordinaire. Placez-y les classes du serveur et du client, et déclarez les versions du SDK
qu’il prend en charge :

```toml title="pyproject.toml"
[project]
name = "mcp-editing"
version = "1.0.0"
dependencies = ["mcp>=2.4,<2.5"]
```

N’autorisez que les versions mineures que vous avez testées, car les [API provisoires](extension-points.md#provisional-apis) peuvent
changer de l’une à l’autre.

Vous n’avez pas besoin d’enregistrer votre identifiant où que ce soit. Le préfixe `io.modelcontextprotocol/` est réservé aux
[extensions officielles](https://modelcontextprotocol.io/extensions/overview).

## Récapitulatif {#recap}

* Créez une sous-classe de `Extension` pour le serveur et de `ClientExtension` pour le client, et donnez-leur le même `identifier`.
* Ne redéfinissez que ce dont vous avez besoin. Le SDK appelle vos méthodes redéfinies pour savoir quoi ajouter.
* Un objet `Method` décrit une nouvelle requête ou notification. `server_binding()` l’associe à un gestionnaire dans un `MethodBinding`,
  que vous renvoyez depuis `methods()`.
* Le client envoie une requête avec `client.request()` et une notification avec `client.notify()`.
