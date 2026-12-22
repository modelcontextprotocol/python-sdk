---
translation:
  sections: [d3263b27556c70c3, 015d349b2dda83ce, 6e562895b0edf3a0, 23baab78107ff2e3, 79f5223a8739e511, 51848ceb46f5050b, 9a1b13e1f60d8a8a]
  tool: 1
---
# Utiliser des extensions {#using-extensions}

Une **extension** ajoute une fonctionnalité facultative à MCP. Cette fonctionnalité est utilisable lorsque le serveur et le client la prennent tous deux en charge.

Le SDK inclut deux extensions, et vous pouvez en installer d’autres sous forme de paquets Python :

* **[Skills](skills.md)** permet à un serveur de donner à un agent des instructions pour une tâche, par exemple traiter un remboursement.
* **[MCP Apps](apps.md)** permet à un outil de présenter à l’utilisateur une interface HTML interactive.

Les extensions sont désactivées par défaut. Pour en activer une, passez-la dans `extensions=[...]` lorsque vous créez votre serveur ou votre client.

Les exemples de cette page utilisent Skills, qui nécessite l’extra `skills` :

```bash
uv add "mcp[cli,skills]"
```

## Sur un serveur {#using-an-extension}

Créez l’extension et passez-la à `MCPServer` :

```python title="server.py" hl_lines="3 6"
--8<-- "docs_src/skills/tutorial001.py"
```

Chaque extension prend ses propres arguments. `Skills` prend le répertoire qui contient vos skills. Créez-y un skill :

```markdown title="skills/refunds/SKILL.md"
---
name: refunds
description: Handle a refund. Use when a customer wants to return a book.
---

Call `get_order`. If the book arrived in the last 30 days, call `request_refund`.
```

Activer l’extension change deux choses :

* Le serveur traite de nouvelles requêtes. Par exemple, Skills ajoute une requête qui liste les skills du serveur.
* Le serveur fait figurer l’extension dans ses **capacités**, qui indiquent aux clients ce qu’il prend en charge.

Un client qui ne prend pas en charge Skills peut tout de même se connecter et appeler les outils.

## Sur un client {#using-a-client-extension}

Le client utilise une classe différente de celle du serveur. Pour Skills, il s’agit de `SkillsClientExtension` :

```python title="client.py" hl_lines="4 8-10"
--8<-- "docs_src/extensions/skills_client.py"
```

* `extensions=[SkillsClientExtension()]` active l’extension. Le client indique au serveur qu’il prend en charge Skills.
* `client.extension(SkillsClientExtension)` retrouve l’extension que vous avez activée et renvoie l’objet qui envoie ses requêtes : ici,
  un `SkillsClient`. Cet appel ne fonctionne qu’à l’intérieur du bloc `async with`.
* `skills.list_skills()` demande au serveur ses skills.

Démarrez le serveur :

```console
uv run mcp run server.py --transport streamable-http
```

Exécutez ensuite `uv run client.py` dans un second terminal :

```text
refunds: Handle a refund. Use when a customer wants to return a book.
```

### Vérifier qu’un serveur prend en charge une extension {#checking-that-a-server-supports-an-extension}

Chaque extension possède un **identifiant**, par exemple `io.modelcontextprotocol/skills`. Si vous vous connectez à des serveurs que vous
ne contrôlez pas, cherchez cet identifiant dans les capacités du serveur avant d’utiliser l’extension :

```python
def supports_skills(client: Client) -> bool:
    extensions = client.server_capabilities.extensions or {}
    return "io.modelcontextprotocol/skills" in extensions
```

### Extensions sans classe côté client {#extensions-without-a-client-class}

MCP Apps n’a pas de classe côté client, car c’est votre propre code qui affiche le HTML. Pour indiquer au serveur que votre client prend en charge
MCP Apps, utilisez `advertise()`. Cette fonction prend l’identifiant ainsi que les éventuels réglages qu’exige la spécification de l’extension, et
renvoie une extension à passer à `Client` :

```python
from mcp import Client
from mcp.client import advertise

apps = advertise("io.modelcontextprotocol/ui", {"mimeTypes": ["text/html;profile=mcp-app"]})
client = Client("http://localhost:8000/mcp", extensions=[apps])
```

## Sur le Server de bas niveau {#on-the-low-level-server}

**[Le Server de bas niveau](low-level-server.md)** n’a pas d’argument `extensions`. Appelez `apply_extensions` une seule fois, avec toutes
vos extensions, avant le démarrage du serveur :

```python title="server.py" hl_lines="7"
--8<-- "docs_src/skills/tutorial003.py"
```

Une extension qui ajoute des outils, comme MCP Apps, ne fonctionne que sur `MCPServer`.

## Avant d’activer une extension {#what-an-extension-cannot-do}

Une extension s’exécute dans votre processus. Elle peut lire et modifier les requêtes et les résultats, même après que votre propre
**[middleware](middleware.md)** les a vérifiés. N’activez donc que des extensions auxquelles vous faites confiance.

`client.extension()` et `apply_extensions` sont [provisoires](extension-points.md#provisional-apis), ce qui signifie que ces API
peuvent changer dans une version mineure 2.x.

## Écrire votre propre extension {#writing-your-own}

<span id="the-identifier"></span><span id="contributing-tools"></span><span id="serving-your-own-methods"></span>
<span id="the-client-side"></span><span id="intercepting-toolscall"></span><span id="extension-verbs"></span>
<span id="writing-a-client-extension"></span>
Pour ajouter votre propre fonctionnalité à MCP, consultez **[Écrire une extension](writing-extensions.md)**.

## Récapitulatif {#recap}

* Passez les extensions à `MCPServer` ou à `Client` dans `extensions=[...]`. Pour le `Server` de bas niveau, appelez `apply_extensions`.
* `client.extension(...)` renvoie l’objet qui envoie les requêtes d’une extension.
* `client.server_capabilities.extensions` vous indique quelles extensions un serveur prend en charge.
