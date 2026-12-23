---
translation:
  sections: [e81da19630149750, 8ecdd311dd3a1cb2, 32662ab4ec7acd30, 683a41491a442156, a07f3f5b151ab746, bf6e476b712930c0, 6de30c69c075f6ce]
  tool: 1
---
# MCP Python SDK {#mcp-python-sdk}

**Le SDK Python officiel pour construire des serveurs et des clients MCP.**

!!! info "Cette documentation décrit la v2"
    Vous venez de la v1 ? Voir **[Nouveautés de la v2](whats-new.md)**, le **[Guide de migration](migration.md)** ou la **[documentation v1](https://py.sdk.modelcontextprotocol.io/v1/)**.

## Qu’est-ce que MCP ? {#what-is-mcp}

Le [Model Context Protocol](https://modelcontextprotocol.io) vous permet de construire des serveurs qui exposent des données et des fonctionnalités aux applications LLM de façon sécurisée et standardisée. Voyez cela comme une API web, mais conçue pour les interactions avec les LLM. Avec ce SDK, vous pouvez :

* **Construire des serveurs MCP** qui exposent des outils, des ressources et des prompts à n’importe quel hôte MCP.
* **Construire des clients MCP** qui se connectent à n’importe quel serveur MCP.
* Parler tous les transports standards : stdio, Streamable HTTP et SSE.

## Fonctionnalités {#features}

* **Des schémas à partir des annotations de type.** Écrivez vos [outils](servers/tools.md), [ressources](servers/resources.md) et [prompts](servers/prompts.md) comme des fonctions Python. Le SDK génère les schémas et valide les arguments.
* **Compatible avec n’importe quel hôte MCP.** [Connectez votre serveur](get-started/real-host.md) à Claude, Cursor, VS Code et d’autres. Votre serveur prend en charge la version actuelle du protocole ainsi que les [versions antérieures](run/legacy-clients.md).
* **En local ou à distance.** [Exécutez votre serveur](run/index.md) sur stdio ou Streamable HTTP, ou [ajoutez-le à une application FastAPI ou Starlette](run/asgi.md).
* **Un client avec OAuth.** [Connectez-vous à n’importe quel serveur MCP](client/index.md). Le [client OAuth](client/oauth.md) obtient, stocke et actualise les jetons d’accès à votre place.
* **Prêt pour la production.** Exigez une [autorisation](run/authorization.md), tracez les requêtes avec [OpenTelemetry](run/opentelemetry.md) et [exécutez plusieurs workers](run/deploy.md).
* **Extensions.** Ajoutez des interfaces interactives avec [MCP Apps](advanced/apps.md), servez des [Skills](advanced/skills.md) ou [écrivez votre propre extension](advanced/writing-extensions.md).
* **Facile à tester.** [Appelez votre serveur depuis pytest](get-started/testing.md) en mémoire, sans sous-processus ni port.

Le SDK dépasse les 10 millions de téléchargements par jour en moyenne. Parmi les projets qui l’utilisent : le [Claude Agent SDK](https://github.com/anthropics/claude-agent-sdk-python), [FastMCP](https://github.com/PrefectHQ/fastmcp), [Google ADK](https://github.com/google/adk-python), l’[OpenAI Agents SDK](https://github.com/openai/openai-agents-python) et [Strands Agents](https://github.com/strands-agents/harness-sdk).

Si le SDK vous est utile, [ajoutez-lui une étoile sur GitHub](https://github.com/modelcontextprotocol/python-sdk).

## Prérequis {#requirements}

Python 3.11+.

## Installation {#installation}

=== "uv"

    ```bash
    uv add "mcp[cli]"
    ```

=== "pip"

    ```bash
    pip install "mcp[cli]"
    ```

L’extra `[cli]` vous fournit la commande `mcp` ; vous en aurez besoin pour le développement.
Consultez [Installation](get-started/installation.md) pour savoir à quoi sert chaque dépendance.

## Exemple {#example}

### Le créer {#create-it}

Créez un fichier `server.py` :

```python title="server.py"
--8<-- "docs_src/index/tutorial001.py"
```

C’est un serveur MCP complet.

Il expose un **outil**, `add`, et une **ressource** paramétrée, `greeting://{name}`.

### L’exécuter {#run-it}

```console
uv run mcp dev server.py
```

Cette commande démarre votre serveur et ouvre le [MCP Inspector](https://github.com/modelcontextprotocol/inspector), une interface interactive pour l’explorer. Ouvrez l’URL qu’elle affiche.

!!! note
    L’Inspector est une application Node.js : `mcp dev` a donc besoin de `npx` dans votre `PATH`.

### Essayer {#try-it}

Dans l’Inspector, allez dans **Tools** et appelez `add` avec `a=1`, `b=2`.

Vous obtenez `3` en retour. ✨

L’Inspector a construit ce formulaire (un champ entier obligatoire pour `a`, un autre pour `b`) à partir de vos annotations de type. Claude fera de même, ainsi que tous les autres hôtes MCP.

Allez maintenant dans **Resources** et lisez `greeting://World` :

```text
Hello, World!
```

### Récapitulatif {#recap}

Regardez à nouveau ce que vous n’avez **pas** écrit :

* Aucun JSON Schema. `a: int, b: int` *est* le schéma.
* Aucune analyse de requête, aucune sérialisation, aucun code de validation.
* Aucune gestion du protocole.

Vous avez écrit deux fonctions Python avec des annotations de type et une docstring. Le SDK fait le reste.

## Et ensuite {#where-to-go-next}

* **[Prise en main](get-started/index.md)** vous mène de l’installation à un serveur fonctionnel et testé.
* Vous construisez une application qui *utilise* des serveurs MCP ? Commencez par **[Clients](client/index.md)**.
* Vous avez déjà une application FastAPI ou Starlette ? **[Ajouter à une application existante](run/asgi.md)** y monte un serveur MCP.
* Vous cherchez un message d’erreur précis ? **[Dépannage](troubleshooting.md)** est indexé par le texte exact.
* Vous vous demandez ce qui a changé dans la v2 ? **[Nouveautés de la v2](whats-new.md)** en fait le tour en cinq minutes.
* Vous migrez depuis la v1 ? Commencez par le **[Guide de migration](migration.md)**.
* Vous vous demandez comment ce SDK se situe par rapport à FastMCP ? Voir **[MCPServer et FastMCP](fastmcp.md)**.
* Vous cherchez une signature exacte ? La **[Référence de l’API](api/mcp/index.md)** est générée à partir du code source.
* Vous lisez avec un LLM ? Cette documentation est aussi publiée au format [llms.txt](https://llmstxt.org/) :
  [llms.txt](https://py.sdk.modelcontextprotocol.io/llms.txt) est un index des pages, et
  [llms-full.txt](https://py.sdk.modelcontextprotocol.io/llms-full.txt) contient toutes les pages dans un seul fichier.
