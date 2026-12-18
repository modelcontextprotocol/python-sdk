---
translation:
  sections: [2722d5d7fb74790d, d54f1177c87ab916, 91e9c95830abf522, 42d9894749a7519f, 441ff7210ee07748, 000a1780e3e47260, 9fa6b74cc452c232, be92559917b06ef6]
  tool: 1
---
# Skills {#skills}

Un **skill** est un répertoire d’instructions qui apprend à un agent à accomplir une tâche précise. L’agent en voit d’emblée le nom et la description, et ne lit le reste que lorsqu’il en a besoin.

L’[extension Skills](https://modelcontextprotocol.io/extensions/skills/overview) permet à votre serveur de fournir des skills aux côtés des outils qu’ils décrivent.

!!! warning
    L’API Skills est **provisoire** et peut changer dans une version mineure 2.x. L’extension est en
    [bêta](https://modelcontextprotocol.io/extensions/overview#extension-lifecycle) : sa
    spécification peut donc encore introduire des changements incompatibles.

Installez l’extra `skills`, qui ajoute un analyseur YAML :

```bash
uv add "mcp[cli,skills]"
```

Si un **[hôte lance votre serveur](../get-started/real-host.md)**, celui-ci s’exécute en dehors de l’environnement de votre projet : ajoutez donc `--with pyyaml` à la commande `uv run` ou `mcp install`.

## Servir un skill {#serving-a-skill}

Le serveur de votre boutique de livres dispose d’outils pour consulter une commande et demander un remboursement. L’agent a aussi besoin de votre politique de retour et des étapes à suivre, trop longues pour une description d’outil. Placez-les dans un skill, avec son propre répertoire :

```text
server.py
skills/
└── refunds/
    ├── SKILL.md
    └── references/
        └── policy.md
```

`SKILL.md` suit le format [Agent Skills](https://agentskills.io/). Son **frontmatter** YAML contient un champ `name`, qui doit correspondre au nom du répertoire, et un champ `description` :

```markdown title="skills/refunds/SKILL.md"
--8<-- "docs_src/skills/skills/refunds/SKILL.md"
```

Rédigez votre politique de retour dans `references/policy.md`, puis passez le répertoire `skills/` à `Skills` :

```python title="server.py" hl_lines="6"
--8<-- "docs_src/skills/tutorial001.py"
```

* Tout répertoire qui contient un fichier `SKILL.md` est un skill, quelle que soit sa profondeur. Pour charger des skills depuis plusieurs chemins, écrivez `Skills(first, second)`.
* Chaque fichier d’un skill devient une ressource, par exemple `skill://refunds/references/policy.md`. Les fichiers cachés comme `.env` sont exclus, et un lien symbolique lève `ValueError` par défaut.
* Les fichiers sont lus une seule fois, au démarrage. Redémarrez le serveur pour prendre en compte une modification.

Un skill invalide empêche le serveur de démarrer, et l’erreur vous indique quoi corriger :

```text
ValueError: refunds/SKILL.md: name must be 'refunds', to match its directory
```

## Écrire un skill en Python {#writing-a-skill-in-python}

Pour construire un skill à partir de votre code ou de vos données, créez un objet `SkillDefinition` et passez-le à `Skills`. Le SDK écrit le fichier `SKILL.md`, avec `instructions` pour corps.

Ce skill explique à l’agent comment écrire votre fichier d’import de stock. Générer le JSON Schema du fichier à partir de votre classe `Book` permet de garder les deux synchronisés :

```python title="server.py" hl_lines="17-26 28"
--8<-- "docs_src/skills/tutorial002.py"
```

* `files` associe le chemin de chaque fichier annexe à son texte ou à ses octets.
* Pour définir d’autres champs du frontmatter, passez `frontmatter={"license": "MIT"}` à `SkillDefinition`.
* Pour servir à la fois un répertoire et une liste de définitions, écrivez `Skills(directory, *definitions)`.
* Si vous avez déjà le texte d’un fichier `SKILL.md`, passez plutôt un dictionnaire : `Skills({"refunds/SKILL.md": text})`.

## Utiliser des skills dans votre agent {#using-skills-in-your-agent}

Si c’est vous qui développez l’agent, vous devez indiquer au modèle quels skills existent et lui donner un outil pour les lire.

### Lister les skills dans le prompt système {#listing-skills-in-the-system-prompt}

Enregistrez l’extension `SkillsClientExtension` et placez la description de chaque skill dans votre prompt système :

```python title="client.py" hl_lines="10 15-16"
--8<-- "docs_src/skills/tutorial001_client.py"
```

Démarrez le serveur de la section **[Servir un skill](#serving-a-skill)** avec `uv run mcp run server.py --transport streamable-http`, puis exécutez `client.py` :

```text
The Bookshop MCP server has these skills. To use one, call read_skill with its URI.
- refunds (skill://refunds/SKILL.md): Handle a refund. Use when a customer wants to return a book.
```

`client.extension(SkillsClientExtension)` propose trois méthodes pour trouver les skills et leurs fichiers :

* `list_skills()` récupère toutes les pages, en écartant les skills invalides. Chaque objet `Skill` est une **entrée** : le frontmatter du skill, ainsi que la taille et l’empreinte SHA-256 de chaque fichier. Aucun fichier n’est téléchargé.
* `get_skill(uri)` récupère une entrée à partir de l’URI de son fichier `SKILL.md`, même si le serveur ne la liste pas.
* `read_directory(uri)` liste le contenu d’un répertoire, par exemple `skill://refunds/references`, sur les serveurs qui prennent en charge cette opération.

Toutes les trois lèvent `ValueError` si la réponse est mal formée ou si le serveur ne prend pas en charge Skills. Pour vérifier la prise en charge de Skills, utilisez `SkillsClientExtension.identifier in (client.server_capabilities.extensions or {})`.

### Permettre au modèle de lire un skill {#letting-the-model-read-a-skill}

Écrivez l’outil `read_skill` à l’aide de la méthode `read_file` de l’extension :

```python title="skill_reader.py" hl_lines="19"
--8<-- "docs_src/skills/tutorial002_client.py"
```

Dans le bloc `async with` de `client.py`, créez `SkillReader(client)` et donnez sa méthode `read_skill` à votre modèle comme outil. Lorsqu’un acheteur demande un remboursement, le modèle appelle `read_skill` pour obtenir les instructions, puis une seconde fois pour `references/policy.md`.

La méthode `read_file` **vérifie** chaque fichier avant de le renvoyer. Elle s’assure que le fichier figure dans l’entrée, et compare sa taille et son empreinte à celles de l’entrée. Pour `SKILL.md`, elle compare aussi le frontmatter. Si une vérification échoue, vous obtenez une exception `SkillVerificationError`.

Un skill peut changer sur le serveur : `read_skill` récupère donc l’entrée à jour chaque fois que le modèle lit `SKILL.md`, et vérifie les autres fichiers par rapport à cette entrée. Si vos utilisateurs approuvent les skills, redemandez-leur leur accord lorsque `skill.resources` change.

* `file.content` contient les octets bruts, pour des fichiers comme les images.
* Un skill dont le champ `resources` vaut `"dynamic"` n’a pas d’empreintes : `read_file` lève donc `SkillVerificationError`, sauf si vous passez `allow_dynamic=True`.
* Pour vérifier des octets dont vous disposez déjà, par exemple une copie en cache, appelez la fonction `verify_file(skill, path, content)` du module `mcp.extensions.skills.client`.
* Pour les fichiers de plus de 1 Mo environ, vous pouvez avoir besoin d’augmenter `max_sse_event_size` sur le **[transport](../client/transports.md)**.

!!! warning "Les skills sont des données non fiables"
    Une empreinte qui correspond montre qu’un fichier est bien celui que le serveur a décrit, pas qu’il est sûr. Indiquez
    au modèle de quel serveur provient un skill, et demandez l’accord de l’utilisateur avant d’en exécuter les scripts ou d’en appliquer
    le champ `allowed-tools`. Lisez les
    [considérations de sécurité](https://modelcontextprotocol.io/extensions/skills/overview#security-considerations)
    de l’extension avant de développer un hôte.

## Sur le Server de bas niveau {#on-the-low-level-server}

Enregistrez la même extension sur un **[Server de bas niveau](low-level-server.md)** avec `apply_extensions` :

```python title="server.py" hl_lines="7"
--8<-- "docs_src/skills/tutorial003.py"
```

Si le serveur a ses propres gestionnaires (handlers) de ressources, ils continuent de servir les ressources qui ne sont pas des fichiers de skill.

## Des skills différents selon les utilisateurs {#different-skills-for-different-users}

Les acheteurs et le personnel utilisent le même serveur, mais seul le personnel devrait voir le skill qui sert à appliquer des remises.

`Skills(directory)` est un raccourci pour `Skills(SkillCatalog(directory))`. Un **catalogue** conserve en mémoire un ensemble de skills et leurs fichiers.

Pour choisir un catalogue à chaque requête, passez une fonction asynchrone au paramètre `get_catalog`. Une fois que vous avez ajouté l’**[autorisation](../run/authorization.md)** à ce serveur, les appelants qui disposent de la portée `staff` obtiennent des skills supplémentaires :

```python title="server.py" hl_lines="12-14 17"
--8<-- "docs_src/skills/tutorial004.py"
```

Un appelant ne peut lister et lire que les skills du catalogue que vous renvoyez. Pour ne donner aucun skill à un appelant, renvoyez un `SkillCatalog()` vide.

Vous pouvez aussi utiliser `get_catalog` pour mettre à jour les skills sans redémarrer : construisez un nouveau catalogue lorsque les fichiers changent, puis renvoyez-le.

## Écrire vos propres gestionnaires {#writing-your-own-handlers}

Si vos skills ne tiennent pas en mémoire, ou si leur contenu est généré à chaque lecture, passez des gestionnaires avec `Skills(list_skills=..., get_skill=...)`. Chacun est une fonction asynchrone qui prend `(ctx, params)` et renvoie un objet `ListSkillsResult` ou `GetSkillResult` du module `mcp.extensions.skills.types`.

* Enregistrez vous-même les fichiers comme ressources. Contrôlez aussi l’accès dans le gestionnaire de ressources, car omettre un skill de la liste n’empêche personne de le lire.
* Construisez chaque entrée avec `Skill(uri=..., frontmatter=..., resources=...)`. `resources` liste tous les fichiers, ou vaut `"dynamic"` lorsque le contenu n’a pas d’empreinte stable.
* `get_skill` doit renvoyer une entrée pour chaque skill que l’appelant peut utiliser, même si `list_skills` l’omet.
* Passez aussi `read_directory=` pour permettre aux clients de lister le contenu des répertoires. Si ce gestionnaire lit sur le disque, construisez le chemin avec `mcp.shared.path_security.safe_join`.
* Définissez `ttl_ms` sur un résultat pour permettre aux clients de le mettre en cache. N’utilisez `cache_scope="public"` que si le résultat est identique pour tous les utilisateurs.

## Récapitulatif {#recap}

* `Skills(directory)` sert un répertoire de skills, sur `MCPServer` ou sur un `Server` de bas niveau.
* `Skills(SkillDefinition(...))` sert un skill écrit en Python.
* `Skills(get_catalog=...)` choisit les skills pour chaque requête.
* `Skills(list_skills=..., get_skill=...)` vous permet de répondre vous-même à chaque requête.
* `client.extension(SkillsClientExtension)` liste les skills d’un serveur, et sa méthode `read_file` télécharge et vérifie un fichier.
