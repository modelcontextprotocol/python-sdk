---
translation:
  sections: [ebef1e7a0df854f4, b1aa415b6f2db4b9, f8038e1a3b88c92a, c997859861234b17, 0e844597859e4248, 3a97d9195ddcc92e, 1da08c483e59c141, 84702cc6e0a1fd42, 7f12d8f0741608dd, e93eb763aa5b74ef, 8dee7a31c86ffc5c, fbe03c12d8dab140]
  tool: 1
---
# Le client {#the-client}

Un **`Client`** est le moyen par lequel un programme Python dialogue avec un serveur MCP.

C’est un seul objet avec un seul cycle de vie : vous le construisez, vous entrez dans `async with`, vous appelez des méthodes. Chaque verbe du protocole (lister les outils, en appeler un, lire une ressource, rendre un prompt) est une méthode `async` de cet objet qui renvoie un résultat typé.

## Votre premier client {#your-first-client}

Un client a besoin d’un serveur avec qui dialoguer. Ce serveur Bookshop est celui auquel se connecte chaque extrait de cette page. Enregistrez-le sous le nom `server.py` et laissez-le tourner en HTTP :

```python title="server.py"
--8<-- "docs_src/client/tutorial001.py"
```

```console
uv run mcp run server.py --transport streamable-http
```

Cela le sert à l’adresse `http://localhost:8000/mcp`. Le client est un programme à part. Enregistrez-le sous le nom `client.py` et lancez `python client.py` dans un second terminal :

```python title="client.py" hl_lines="7-11"
--8<-- "docs_src/client/tutorial001_client.py"
```

* `Client("http://localhost:8000/mcp")` reçoit une **URL**, il se connecte donc en Streamable HTTP au serveur que vous venez de démarrer.
* `async with` est le **cycle de vie**. Y entrer connecte et négocie ; en sortir déconnecte. Il n’y a pas de paire `connect()` / `close()`, et un `Client` ne peut pas être réutilisé une fois le bloc terminé.
* À l’intérieur du bloc, les informations de connexion sont déjà là, sous forme de simples propriétés.

### Ce que vous pouvez passer à `Client` {#what-you-can-pass-to-client}

`Client` prend un seul argument positionnel et déduit le transport de son type :

* Une chaîne d’URL (`Client("http://localhost:8000/mcp")`) : Streamable HTTP, le transport derrière lequel vous déployez. Si le serveur exige un jeton, ajoutez `auth=` (voir **[OAuth](oauth.md)**).
* Un `StdioServerParameters` : la commande à lancer comme **sous-processus** local, avec laquelle le client dialogue via son stdin et son stdout.
* Un **transport** : tout ce sur quoi vous pouvez faire `async with ... as (read, write)`, comme `streamable_http_client(url, http_client=...)` autour de votre propre client HTTP.
* Une instance de `MCPServer` (ou du `Server` bas niveau) : connexion **dans le processus**, sans sous-processus ni port. Celle-ci sert aux tests, et **[Tests](../get-started/testing.md)** s’appuie dessus.

Tout le reste de cette page est identique pour les quatre. Les en-têtes, les sous-processus, les délais d’expiration HTTP et le protocole `Transport` ont leur propre page : **[Transports côté client](transports.md)**.

### Ce que porte un client connecté {#whats-on-a-connected-client}

Quatre propriétés en lecture seule, renseignées dès que vous entrez dans le bloc :

* `client.server_info` : l’identité du serveur, ou `None` pour un serveur de génération 2026 qui n’en déclare pas (les serveurs python-sdk le font par défaut). Ici, `server_info.name` vaut `"Bookshop"` et `server_info.version` est ce que le serveur déclare.
* `client.server_capabilities` : ce que le serveur sait faire (`tools`, `resources`, `prompts`, `completions`…). Une capacité que le serveur n’a pas vaut `None`. Les capacités pour lesquelles `ServerCapabilities` n’a pas de champ, comme `events` de MCP Events, se trouvent dans `client.server_capabilities.model_extra`.
* `client.protocol_version` : la version du protocole sur laquelle les deux côtés se sont mis d’accord. Ici, c’est `"2026-07-28"`.
* `client.instructions` : la chaîne `instructions=` du serveur, ou `None` s’il n’en a pas défini (voir **[Instructions du serveur](../servers/tools.md#server-instructions)**).

Vous n’avez jamais choisi de version du protocole. Par défaut, le `Client` sonde le serveur et se rabat sur la poignée de main (handshake) classique avec les plus anciens, si bien qu’un seul client fonctionne avec un serveur de n’importe quelle génération. Lorsque vous avez besoin de contrôler cela, tous les détails sont dans **[Versions du protocole](../protocol-versions.md)**.

!!! tip
    `client.session` est la `ClientSession` sous-jacente, l’échappatoire bas niveau.
    Vous n’en aurez besoin pour rien sur cette page.

## Lister les outils {#listing-tools}

```python title="client.py" hl_lines="8-13"
--8<-- "docs_src/client/tutorial002.py"
```

`list_tools()` renvoie un `ListToolsResult` ; les outils sont dans `.tools`. Chacun est la définition complète qu’un hôte transmettrait à un modèle. Voici le premier :

```python
tool.name          # 'search_books'
tool.title         # 'Search the catalog'
tool.description   # 'Search the catalog by title or author.'
```

et `tool.input_schema` est le JSON Schema que le serveur a dérivé des annotations de type de la fonction :

```json
{
  "type": "object",
  "properties": {
    "query": {"type": "string"},
    "limit": {"default": 10, "type": "integer"}
  },
  "required": ["query"]
}
```

Ce schéma est tout ce dont une interface a besoin pour afficher un formulaire d’arguments, et tout ce dont un modèle a besoin pour produire des arguments valides.

Le second outil, `lookup_book`, a été enregistré sans `title=`, donc son `tool.title` vaut `None`.

!!! tip
    `title` est facultatif, donc une interface qui présente des outils à un humain doit choisir : le `title` s’il existe,
    le `name` sinon. `from mcp.shared.metadata_utils import get_display_name` fait exactement cela,
    pour les outils, les ressources, les modèles de ressource et les prompts.

## Appeler un outil {#calling-a-tool}

`call_tool(name, arguments)` exécute l’outil et vous renvoie un `CallToolResult`.

```python title="client.py" hl_lines="9-16"
--8<-- "docs_src/client/tutorial003.py"
```

Le `lookup_book` du serveur renvoie un `Book` Pydantic. Voici ce que voit le client :

```python
result.content             # [TextContent(type='text', text='{"title":"Dune","author":"Frank Herbert","year":1965}')]
result.structured_content  # {'title': 'Dune', 'author': 'Frank Herbert', 'year': 1965}
result.is_error            # False
```

Une valeur de retour, trois choses à lire. Chacune a un consommateur différent.

### `content` : ce que lit le modèle {#content-what-the-model-reads}

`content` est une `list` de **blocs de contenu**, et un bloc de contenu est une union : `TextContent`, `ImageContent`, `AudioContent`, `ResourceLink` ou `EmbeddedResource`. Un outil peut en renvoyer plusieurs, de natures différentes.

C’est pourquoi `main` restreint le type avec `isinstance(block, TextContent)` avant de toucher à `block.text`. Remarquez qu’il n’y a pas de `.text` en dehors du `isinstance` : le vérificateur de types ne le permettrait pas, car `ImageContent` a `.data`, pas `.text`. L’union est honnête sur ce qu’un outil a le droit de vous envoyer ; votre code devrait l’être aussi.

### `structured_content` : ce que lit votre application {#structured_content-what-your-application-reads}

`structured_content` est la valeur de retour de l’outil au format JSON, conforme au `output_schema` déclaré par l’outil. Pas d’analyse de chaînes, pas de devinettes.

Quand les deux sont présents, ils disent volontairement deux fois la même chose : `content` est pour un modèle, `structured_content` pour du code. D’où vient la moitié structurée, et comment la contrôler, c’est le sujet de la page **[Sortie structurée](../servers/structured-output.md)**.

`call_tool` vérifie que `structured_content` est conforme au `output_schema` et lève une `RuntimeError` si ce n’est pas le cas. Si vous n’avez pas encore listé l’outil, la méthode envoie une requête `tools/list` pour obtenir le schéma.

Pour vous passer de cette vérification et de cette requête, utilisez `Client(url, validate_tool_results=False)`. C’est utile quand le schéma d’un serveur n’est plus à jour, ou quand vous ne faites que relayer les résultats.

### `is_error` : si l’outil a échoué {#is_error-whether-the-tool-failed}

Un outil qui lève une exception ne lève **rien** dans votre client. Il revient sous la forme d’un résultat ordinaire avec `is_error=True`.

!!! check
    Demandez `"Solaris"` à `lookup_book` (un titre qui n’est pas au catalogue) et la fonction lève
    `ToolError`. L’appel revient pourtant normalement :

    ```python
    result.is_error            # True
    result.content             # [TextContent(type='text', text="Error executing tool lookup_book: No book titled 'Solaris' in the catalog.")]
    result.structured_content  # None
    ```

    Le message de la `ToolError` a atterri dans `content`, où le **modèle** peut le lire et réessayer. C’est
    délibéré : une erreur d’outil fait partie de la conversation, ce n’est pas un plantage. (Si l’outil avait planté avec
    une autre exception, `content` dirait seulement `Error executing tool lookup_book`.) Regardez toujours
    `is_error` avant de faire confiance à `structured_content`.

!!! warning
    `is_error=True` couvre plus que vos propres `raise`. Demandez un outil que le serveur n’a même pas
    (`call_tool("does_not_exist", {})`) et rien n’est levé. Vous obtenez la même forme en retour :
    `is_error=True` avec `Unknown tool: does_not_exist` dans `content`. Une méthode de `Client` lève
    `MCPError` lorsque le serveur répond par une **erreur** JSON-RPC au lieu d’un résultat, et
    **[Gérer les erreurs](../servers/handling-errors.md)** explique quand un serveur produit l’une ou l’autre.

## Ressources {#resources}

Les verbes des ressources vont par paires : deux façons de lister, une façon de lire.

```python title="client.py" hl_lines="9-18"
--8<-- "docs_src/client/tutorial004.py"
```

* `list_resources()` renvoie les ressources **concrètes**, celles qui ont un URI fixe. Ici : `['catalog://genres']`.
* `list_resource_templates()` renvoie les ressources **paramétrées**. Ici : `['catalog://genres/{genre}']`. Ce sont deux listes distinctes parce qu’un modèle n’est pas lisible tant que vous ne l’avez pas rempli.
* `read_resource(uri)` prend un URI sous forme de simple `str` et fonctionne sur les deux : passez `"catalog://genres/poetry"` et le serveur le fait correspondre au modèle.

`read_resource` renvoie `contents`, une liste de `TextResourceContents` ou de `BlobResourceContents`. Même idée que pour le contenu des outils : restreignez le type avec `isinstance`, puis lisez `.text` (ou `.blob`).

Un client peut aussi être prévenu quand une ressource change. Sur les connexions de génération 2025, c’est `subscribe_resource(uri)` / `unsubscribe_resource(uri)` — une paire de méthodes que `MCPServer` n’implémente pas, si bien que sur la liaison en version 2026-07-28 (où ces verbes n’existent plus) la requête reçoit en réponse `-32601`, *Method not found*. Le remplaçant en version 2026 est un flux `subscriptions/listen`, que `MCPServer` sert *bel et bien* — `server_capabilities.resources.subscribe` y vaut `True` — et sa consommation avec `client.listen(...)` fait l’objet de la page **[Abonnements](subscriptions.md)** de cette section.

## Prompts {#prompts}

```python title="client.py" hl_lines="8-13"
--8<-- "docs_src/client/tutorial005.py"
```

`list_prompts()` vous dit ce que le serveur propose et ce dont chaque prompt a besoin :

```python
prompt.name        # 'recommend'
prompt.title       # 'Recommend a book'
prompt.arguments   # [PromptArgument(name='genre', required=True)]
```

`get_prompt(name, arguments)` le rend. Le dictionnaire d’arguments est `str -> str` : les arguments de prompt sont toujours des chaînes. Le résultat est `messages`, une liste de `PromptMessage`, chacun avec un `role` et un bloc `content` :

```python
message.role     # 'user'
message.content  # TextContent(type='text', text='Recommend one poetry book from the catalog and say why.')
```

Un hôte transmet ces messages tels quels au modèle. C’est toute la fonctionnalité.

## Complétions {#completions}

Un serveur doté d’un gestionnaire (handler) de complétion peut compléter automatiquement les arguments des prompts et des modèles de ressource au fil de la saisie de l’utilisateur.

```python title="client.py" hl_lines="9-13"
--8<-- "docs_src/client/tutorial006.py"
```

* `ref` indique *quel* prompt ou modèle vous remplissez : un `PromptReference` ou un `ResourceTemplateReference`.
* `argument` vaut `{"name": ..., "value": ...}` : l’argument et ce que l’utilisateur a saisi jusqu’ici.

La réponse se trouve dans `result.completion.values`. Tapez `"p"` et le serveur revient avec `['poetry']`. Le côté serveur, et la façon dont un gestionnaire utilise les *autres* arguments déjà remplis pour affiner ses suggestions, c’est la page **[Complétions](../servers/completions.md)**.

## Pagination {#pagination}

Chaque méthode `list_*` accepte un argument nommé `cursor=` et chaque résultat porte un `next_cursor`. Quand `next_cursor` vaut `None`, vous avez tout.

```python title="client.py" hl_lines="7-15"
--8<-- "docs_src/client/tutorial007.py"
```

La fonction `list_all_tools` est correcte face à n’importe quel serveur. `MCPServer` renvoie tout en une seule page, donc `next_cursor` vaut `None` et la boucle s’exécute une fois, ce qui explique que la plupart du code ne l’écrive jamais. Les serveurs qui paginent réellement, et les règles auxquelles obéissent les curseurs, sont dans **[Pagination](../advanced/pagination.md)**.

## Délais d’expiration {#timeouts}

Par défaut, un appel n’a **aucune limite de durée**. Si un outil se bloque, `call_tool` continue d’attendre.

Fixez une limite avec `read_timeout_seconds` :

```python title="client.py" hl_lines="8 10 15"
--8<-- "docs_src/client/tutorial008.py"
```

* Sur le `Client`, c’est la durée pendant laquelle chaque requête attend sa réponse. Ici, `30` secondes.
* Sur `call_tool`, ce paramètre remplace cette limite pour un seul appel. La recherche dispose de `120` secondes.
* Une fois le délai écoulé, l’appel lève `RequestTimeoutError` avec un message comme `Request 'tools/call' timed out`. Le client reste utilisable.

Les notifications de progression ne réinitialisent pas le délai d’expiration : prévoyez-le donc assez long pour couvrir tout l’appel.

À l’expiration du délai, le client annule aussi la requête, mais l’outil peut quand même aller jusqu’au bout. Faites donc attention avant de relancer un outil qui modifie quelque chose. La page **[Annulation](../handlers/cancellation.md)** explique ce qui se passe côté serveur.

!!! info
    Le client HTTP a son propre délai d’expiration en lecture, de 300 secondes lorsque vous passez une URL. Ce délai repart de zéro
    chaque fois que le serveur envoie des données, y compris des messages keep-alive. Si votre serveur peut rester plus longtemps sans rien envoyer,
    augmentez aussi `timeout=` sur **[votre propre `httpx2.AsyncClient`](transports.md#bring-your-own-httpx2asyncclient)**.

## Erreurs de délai d’expiration, de connexion et de session {#timeout-connection-and-session-errors}

`RequestTimeoutError` est l’une des trois exceptions, toutes importées depuis `mcp`, qui vous indiquent ce qui est arrivé à la requête :

* `RequestTimeoutError` : le délai `read_timeout_seconds` est écoulé. Vous pouvez continuer à utiliser le client.
* `ConnectionClosedError` : un serveur stdio s’est arrêté, ou un flux SSE ouvert a pris fin, avant l’arrivée de la réponse. Vous pouvez choisir de recevoir aussi cette exception pour d’autres [erreurs réseau](#network-errors).
* `SessionNotFoundError` : le serveur n’a plus votre session (seules les connexions HTTP de génération 2025 en ont une), généralement parce qu’il a redémarré ou que la session a expiré. Sortez du bloc `async with` et connectez-vous avec un nouveau `Client`.

Toutes trois sont des sous-classes de `MCPError` : interceptez-les donc en premier.

Vérifiez la **classe** de l’exception, pas `error.code`. Un serveur peut utiliser les mêmes codes pour ses propres erreurs, qui arrivent alors sous la forme d’une simple `MCPError`.

!!! warning
    L’outil a pu s’exécuter même si vous n’avez reçu aucune réponse. Ne relancez un appel que s’il peut être répété sans risque.

### Erreurs réseau {#network-errors}

En Streamable HTTP, une connexion interrompue ou refusée ferme **tout le client**, sauf si le serveur avait commencé à envoyer sa réponse en flux. L’erreur propre à `httpx2` sort du bloc `async with` dans un `ExceptionGroup` : interceptez-la donc autour du bloc avec `except* httpx2.TransportError`.

Pour qu’une erreur réseau ne fasse échouer que l’appel concerné, passez `keep_open_on_network_error=True` :

```python title="client.py" hl_lines="10 15"
--8<-- "docs_src/client/tutorial009.py"
```

* L’appel lève `ConnectionClosedError`, avec l’erreur `httpx2` dans son attribut `__cause__`.
* Le client reste ouvert. Les autres appels se poursuivent, et vous pouvez en lancer de nouveaux.
* Aucune nouvelle tentative n’a lieu. Si le client ne parvient pas à envoyer le résultat d’une [fonction de rappel](callbacks.md) (callback), le serveur continue de l’attendre : définissez donc aussi un [délai d’expiration](#timeouts).
* Si la connexion ne peut pas être établie, `async with` lève tout de même une exception. Interceptez-la avec `except* ConnectionClosedError`.

Si vous [construisez le transport vous-même](transports.md#bring-your-own-httpx2asyncclient), passez plutôt cet argument nommé à `streamable_http_client`.

## Dans les tests {#in-tests}

Chaque `client.py` de cette page a atteint `server.py` en HTTP. Dans un test, vous vous passez du réseau et donnez à `Client` l’objet serveur lui-même : `from server import mcp`, puis `Client(mcp)`. Pas de processus, pas de port, et chaque méthode ci-dessus fonctionne de la même façon.

Il existe un drapeau du constructeur conçu pour cela : `Client(mcp, raise_exceptions=True)`. Il n’a d’effet que sur les connexions dans le processus, et **[Tests](../get-started/testing.md)** est la page qui l’explique et construit tout le modèle autour de lui.

## Récapitulatif {#recap}

* `Client(x)` se connecte en Streamable HTTP à une chaîne d’URL, lance un sous-processus pour un `StdioServerParameters`, entre directement dans un transport et, dans les tests, prend l’objet serveur lui-même.
* `async with` est tout le cycle de vie. À l’intérieur, `server_capabilities` et `protocol_version` sont déjà renseignés ; `server_info` et `instructions` le sont aussi lorsque le serveur les fournit.
* `list_tools()` vous donne le `name`, le `title`, la `description` et le `input_schema` de chaque outil.
* `call_tool()` renvoie `content` pour le modèle, `structured_content` pour votre code, et `is_error`. Un outil qui lève une exception est un résultat, pas une exception.
* `content` est une union de types de blocs ; restreignez le type avec `isinstance` avant de lire.
* `list_resources` / `list_resource_templates` / `read_resource`, `list_prompts` / `get_prompt` et `complete` complètent la liste des verbes.
* Chaque `list_*` accepte `cursor=` ; bouclez jusqu’à ce que `next_cursor` vaille `None`.
* Un appel n’a aucune limite de durée tant que vous ne définissez pas `read_timeout_seconds`, sur le `Client` ou sur un seul `call_tool`.
* `RequestTimeoutError`, `ConnectionClosedError` et `SessionNotFoundError` sont des sous-classes de `MCPError` : interceptez-les donc avant `MCPError`.
* Avec `keep_open_on_network_error=True`, une erreur réseau fait échouer un seul appel au lieu de fermer le client.

Ce qu’un serveur peut demander au *client*, et la façon d’y répondre, c’est **[Fonctions de rappel du client](callbacks.md)**.
