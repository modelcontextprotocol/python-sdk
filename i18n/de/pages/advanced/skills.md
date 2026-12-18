---
translation:
  sections: [2722d5d7fb74790d, d54f1177c87ab916, 91e9c95830abf522, 42d9894749a7519f, 441ff7210ee07748, 000a1780e3e47260, 9fa6b74cc452c232, be92559917b06ef6]
  tool: 1
---
# Skills {#skills}

Ein **Skill** ist ein Verzeichnis mit Anweisungen, das einem Agenten beibringt, eine bestimmte Aufgabe zu erledigen. Der Agent sieht vorab den Namen und die Beschreibung und liest den Rest erst, wenn er ihn braucht.

Mit der [Skills-Erweiterung](https://modelcontextprotocol.io/extensions/skills/overview) kann dein Server Skills zusammen mit den darin beschriebenen Tools ausliefern.

!!! warning
    Die Skills-API ist **vorläufig** und kann sich in einem 2.x-Minor-Release ändern. Die Erweiterung ist in der
    [Beta-Phase](https://modelcontextprotocol.io/extensions/overview#extension-lifecycle), daher sind an ihrer
    Spezifikation noch inkompatible Änderungen möglich.

Installiere das Extra `skills`, das einen YAML-Parser mitbringt:

```bash
uv add "mcp[cli,skills]"
```

Wenn ein **[Host deinen Server startet](../get-started/real-host.md)**, läuft der Server außerhalb der Umgebung deines Projekts. Ergänze deshalb `--with pyyaml` im Befehl `uv run` oder `mcp install`.

## Einen Skill bereitstellen {#serving-a-skill}

Der Server deiner Buchhandlung hat Tools, um eine Bestellung nachzuschlagen und eine Erstattung anzufordern. Der Agent braucht außerdem deine Rückgabebedingungen und die nötigen Schritte, doch die sind zu lang für eine Tool-Beschreibung. Lege sie in einem Skill mit eigenem Verzeichnis ab:

```text
server.py
skills/
└── refunds/
    ├── SKILL.md
    └── references/
        └── policy.md
```

`SKILL.md` folgt dem Format [Agent Skills](https://agentskills.io/). Das YAML-**Frontmatter** der Datei enthält das Feld `name`, das mit dem Verzeichnisnamen übereinstimmen muss, und das Feld `description`:

```markdown title="skills/refunds/SKILL.md"
--8<-- "docs_src/skills/skills/refunds/SKILL.md"
```

Schreibe deine Rückgabebedingungen in `references/policy.md` und übergib dann das Verzeichnis `skills/` an `Skills`:

```python title="server.py" hl_lines="6"
--8<-- "docs_src/skills/tutorial001.py"
```

* Jedes Verzeichnis mit einer `SKILL.md` ist ein Skill, egal auf welcher Ebene. Um Skills aus mehreren Pfaden zu laden, schreibe `Skills(first, second)`.
* Jede Datei in einem Skill wird zu einer Ressource, etwa `skill://refunds/references/policy.md`. Versteckte Dateien wie `.env` werden ausgelassen, und ein Symlink löst standardmäßig einen `ValueError` aus.
* Die Dateien werden einmal beim Start gelesen. Starte den Server neu, um eine Änderung zu übernehmen.

Ein ungültiger Skill verhindert den Start des Servers, und der Fehler sagt dir, was zu korrigieren ist:

```text
ValueError: refunds/SKILL.md: name must be 'refunds', to match its directory
```

## Einen Skill in Python schreiben {#writing-a-skill-in-python}

Um einen Skill aus deinem Code oder deinen Daten zu erstellen, erzeuge eine `SkillDefinition` und übergib sie an `Skills`. Das SDK schreibt die `SKILL.md`, mit `instructions` als Haupttext.

Dieser Skill erklärt dem Agenten, wie er die Importdatei für deinen Lagerbestand schreibt. Weil das JSON-Schema der Datei aus deiner Klasse `Book` generiert wird, bleiben beide synchron:

```python title="server.py" hl_lines="17-26 28"
--8<-- "docs_src/skills/tutorial002.py"
```

* `files` ordnet dem Pfad jeder Begleitdatei ihren Text oder ihre Bytes zu.
* Um weitere Frontmatter-Felder zu setzen, übergib `frontmatter={"license": "MIT"}` an `SkillDefinition`.
* Um ein Verzeichnis und eine Liste von Definitionen gemeinsam bereitzustellen, schreibe `Skills(directory, *definitions)`.
* Wenn du den Text einer `SKILL.md` schon hast, übergib stattdessen ein Dictionary: `Skills({"refunds/SKILL.md": text})`.

## Skills im eigenen Agenten verwenden {#using-skills-in-your-agent}

Wenn du den Agenten entwickelst, musst du dem Modell mitteilen, welche Skills es gibt, und ihm ein Tool geben, das sie liest.

### Skills im System-Prompt auflisten {#listing-skills-in-the-system-prompt}

Registriere die Erweiterung `SkillsClientExtension` und nimm die Beschreibung jedes Skills in den System-Prompt auf:

```python title="client.py" hl_lines="10 15-16"
--8<-- "docs_src/skills/tutorial001_client.py"
```

Starte den Server aus **[Einen Skill bereitstellen](#serving-a-skill)** mit `uv run mcp run server.py --transport streamable-http` und führe dann `client.py` aus:

```text
The Bookshop MCP server has these skills. To use one, call read_skill with its URI.
- refunds (skill://refunds/SKILL.md): Handle a refund. Use when a customer wants to return a book.
```

`client.extension(SkillsClientExtension)` hat drei Methoden, um Skills und ihre Dateien zu finden:

* `list_skills()` ruft alle Seiten ab und lässt ungültige Skills aus. Jeder `Skill` ist ein **Eintrag**: das Frontmatter des Skills sowie die Größe und der SHA-256-Hashwert jeder Datei. Dabei wird keine Datei heruntergeladen.
* `get_skill(uri)` ruft einen einzelnen Eintrag über den URI seiner `SKILL.md` ab, auch wenn der Server ihn nicht auflistet.
* `read_directory(uri)` listet ein Verzeichnis wie `skill://refunds/references` auf, sofern der Server das unterstützt.

Alle drei lösen einen `ValueError` aus, wenn die Response fehlerhaft aufgebaut ist oder der Server keine Skills unterstützt. Um zu prüfen, ob er Skills unterstützt, verwende `SkillsClientExtension.identifier in (client.server_capabilities.extensions or {})`.

### Das Modell einen Skill lesen lassen {#letting-the-model-read-a-skill}

Schreibe das Tool `read_skill` mit der Methode `read_file` der Erweiterung:

```python title="skill_reader.py" hl_lines="19"
--8<-- "docs_src/skills/tutorial002_client.py"
```

Erzeuge im `async with`-Block in `client.py` einen `SkillReader(client)` und gib dessen Methode `read_skill` deinem Modell als Tool. Bittet jemand um eine Erstattung, ruft das Modell `read_skill` für die Anweisungen auf und dann noch einmal für `references/policy.md`.

`read_file` **verifiziert** jede Datei vor der Rückgabe. Die Methode prüft, ob der Eintrag die Datei aufführt, und vergleicht Größe und Hashwert der Datei mit dem Eintrag. Bei `SKILL.md` vergleicht sie auch das Frontmatter. Schlägt eine Prüfung fehl, bekommst du einen `SkillVerificationError`.

Ein Skill kann sich auf dem Server ändern. Deshalb ruft `read_skill` jedes Mal den aktuellen Eintrag ab, wenn das Modell `SKILL.md` liest, und prüft die übrigen Dateien anhand dieses Eintrags. Wenn die Personen, die deinen Agenten nutzen, Skills freigeben, frage sie erneut, sobald sich `skill.resources` ändert.

* `file.content` enthält die rohen Bytes, etwa für Bilddateien.
* Ein Skill, bei dem `resources` den Wert `"dynamic"` hat, besitzt keine Hashwerte. Daher löst `read_file` einen `SkillVerificationError` aus, sofern du nicht `allow_dynamic=True` übergibst.
* Um Bytes zu prüfen, die du schon hast, etwa eine gecachte Kopie, rufe `verify_file(skill, path, content)` aus `mcp.extensions.skills.client` auf.
* Bei Dateien über etwa 1 MB musst du unter Umständen `max_sse_event_size` am **[Transport](../client/transports.md)** erhöhen.

!!! warning "Skills sind nicht vertrauenswürdige Eingaben"
    Ein passender Hashwert zeigt, dass eine Datei die vom Server beschriebene ist, nicht aber, dass sie sicher ist. Teile
    dem Modell mit, von welchem Server ein Skill stammt, und frage die Person am Host, bevor du die Skripte des Skills ausführst oder
    seine `allowed-tools` berücksichtigst. Lies die
    [Sicherheitshinweise](https://modelcontextprotocol.io/extensions/skills/overview#security-considerations)
    der Erweiterung, bevor du einen Host entwickelst.

## Auf dem Low-Level-Server {#on-the-low-level-server}

Registriere dieselbe Erweiterung mit `apply_extensions` auf einem **[Low-Level-Server](low-level-server.md)**:

```python title="server.py" hl_lines="7"
--8<-- "docs_src/skills/tutorial003.py"
```

Hat der Server eigene Ressourcen-Handler, stellen diese weiterhin die Ressourcen bereit, die keine Skill-Dateien sind.

## Unterschiedliche Skills für unterschiedliche Personen {#different-skills-for-different-users}

Kundschaft und Personal nutzen denselben Server, aber nur das Personal sollte den Skill zum Gewähren von Rabatten sehen.

`Skills(directory)` ist die Kurzform von `Skills(SkillCatalog(directory))`. Ein **Katalog** hält eine Sammlung von Skills und deren Dateien im Arbeitsspeicher.

Um für jeden Request einen Katalog auszuwählen, übergib eine asynchrone Funktion als `get_catalog`. Sobald du diesen Server um **[Autorisierung](../run/authorization.md)** ergänzt, bekommen alle, die ihn mit dem Scope `staff` aufrufen, zusätzliche Skills:

```python title="server.py" hl_lines="12-14 17"
--8<-- "docs_src/skills/tutorial004.py"
```

Wer den Server aufruft, kann nur die Skills aus dem Katalog auflisten und lesen, den du zurückgibst. Soll jemand keine Skills bekommen, gib einen leeren `SkillCatalog()` zurück.

Mit `get_catalog` kannst du Skills auch ohne Neustart aktualisieren: Erstelle einen neuen Katalog, wenn sich die Dateien ändern, und gib diesen zurück.

## Eigene Handler schreiben {#writing-your-own-handlers}

Wenn deine Skills nicht in den Arbeitsspeicher passen oder ihr Inhalt bei jedem Lesen generiert wird, übergib Handler mit `Skills(list_skills=..., get_skill=...)`. Jeder davon ist eine asynchrone Funktion, die `(ctx, params)` entgegennimmt und ein `ListSkillsResult` oder `GetSkillResult` aus `mcp.extensions.skills.types` zurückgibt.

* Registriere die Dateien selbst als Ressourcen. Prüfe den Zugriff auch im Ressourcen-Handler, denn dass ein Skill in der Auflistung fehlt, hindert niemanden daran, ihn zu lesen.
* Erstelle jeden Eintrag mit `Skill(uri=..., frontmatter=..., resources=...)`. `resources` listet alle Dateien auf oder ist `"dynamic"`, wenn der Inhalt keinen stabilen Hashwert hat.
* `get_skill` muss für jeden Skill, den die aufrufende Seite nutzen kann, einen Eintrag zurückgeben – auch für einen, den `list_skills` auslässt.
* Übergib zusätzlich `read_directory=`, damit Clients Verzeichnisse auflisten können. Wenn dieser Handler vom Datenträger liest, setze den Pfad mit `mcp.shared.path_security.safe_join` zusammen.
* Setze `ttl_ms` in einem Ergebnis, damit Clients es cachen können. Verwende `cache_scope="public"` nur, wenn das Ergebnis für alle Personen gleich ist.

## Zusammenfassung {#recap}

* `Skills(directory)` stellt ein Verzeichnis mit Skills bereit, auf `MCPServer` oder einem Low-Level-`Server`.
* `Skills(SkillDefinition(...))` stellt einen in Python geschriebenen Skill bereit.
* `Skills(get_catalog=...)` wählt die Skills für jeden Request aus.
* Mit `Skills(list_skills=..., get_skill=...)` kannst du jeden Request selbst beantworten.
* `client.extension(SkillsClientExtension)` listet die Skills eines Servers auf, und die zugehörige Methode `read_file` lädt eine Datei herunter und verifiziert sie.
