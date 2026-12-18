---
translation:
  sections: [a838d57f003aed44, 4cbb50dd093bab6d, 42d9efcb9f542867, 7dea0ab08c0bf6ec, 91be9b73602abcf1, 6cdbad079f7b47f0, 5655ce552c12f75d, a2acf69ee0a51f7b, 1e3200649d4d888b, 35e0c9af6f89c40f, c851964bb3301907, 67affcf4d4f33626, d715db6f8dccc9cc, bbe63f3b131c72ae]
  tool: 1
---
# Sortie structurée {#structured-output}

Un outil (tool) qui renvoie une simple `str` produit le résultat deux fois : sous forme de texte dans `content`, et sous la forme `{"result": "..."}` dans `structured_content`.

Cette page porte sur ce second canal : d’où il vient, toutes les formes qu’il peut prendre et la façon dont le SDK en garantit l’exactitude.

En bref : **l’annotation du type de retour est le schéma de sortie**. Vous l’avez déjà écrite.

## Le schéma de sortie {#the-output-schema}

```python title="server.py" hl_lines="9"
--8<-- "docs_src/structured_output/tutorial001.py"
```

La ligne qui compte est la signature : `-> int`.

Grâce à elle, l’outil que le SDK envoie lors de `tools/list` porte un `output_schema` à côté du schéma d’entrée qu’il construit à partir de vos paramètres (la page **[Outils](tools.md)** traite de celui-là) :

```json
{
  "properties": {
    "result": {"type": "integer"}
  },
  "required": ["result"],
  "type": "object"
}
```

Un `int` seul n’est pas un objet JSON, le SDK l’**enveloppe** donc dans `{"result": ...}`. Appelez l’outil et les deux canaux sont remplis :

```python
result.content             # [TextContent(text="17")]
result.structured_content  # {"result": 17}
```

Tous les scalaires reçoivent la même enveloppe : `str`, `int`, `float`, `bool`, `bytes`, `None`.

Une valeur `bytes` est envoyée sous forme de texte, pas en base64 : elle doit donc être de l’UTF-8 valide, sinon l’appel échoue. Pour des données binaires, renvoyez plutôt un objet `Image`, `Audio` ou `EmbeddedResource` (voir **[Images, audio et icônes](media.md)**).

## Deux canaux {#two-channels}

Pourquoi envoyer la même valeur deux fois ?

* `content` est destiné au **modèle**. Un modèle de langage lit du texte ; c’est la seule partie du résultat qu’il voit.
* `structured_content` est destiné à l’**application** dans laquelle le modèle s’exécute : du code qui veut `17`, pas une phrase contenant « 17 ».
* `output_schema` est le contrat entre les deux, publié avant même le premier appel de l’outil.

Vous renvoyez une seule valeur Python. Le SDK remplit les trois.

## Renvoyer un modèle {#return-a-model}

Déclarez la forme comme un `BaseModel` Pydantic et renvoyez une instance :

```python title="server.py" hl_lines="8-11 15"
--8<-- "docs_src/structured_output/tutorial002.py"
```

`WeatherData` **est** désormais le schéma. Pas d’enveloppe, pas de clé `result` :

```json
{
  "properties": {
    "temperature": {"description": "Degrees Celsius.", "type": "number"},
    "humidity": {"description": "Relative humidity, 0 to 1.", "type": "number"},
    "conditions": {"type": "string"}
  },
  "required": ["temperature", "humidity", "conditions"],
  "title": "WeatherData",
  "type": "object"
}
```

`structured_content` est l’objet, champ pour champ :

```python
result.structured_content  # {"temperature": 16.2, "humidity": 0.83, "conditions": "Overcast"}
```

Et le modèle n’est pas oublié. Le SDK sérialise le même objet en texte JSON pour `content` :

```json
{
  "temperature": 16.2,
  "humidity": 0.83,
  "conditions": "Overcast"
}
```

Remarquez que les `Field(description=...)` de `temperature` et `humidity` ont atterri dans le schéma. Le même `Field` qui décrivait vos **entrées** décrit vos sorties.

!!! info
    Si vous avez utilisé le `response_model` de FastAPI, vous connaissez déjà cela : un modèle Pydantic
    comme réponse déclarée, sérialisé et documenté pour vous. La seule différence est qu’ici
    l’annotation de retour constitue toute la déclaration.

## Un `TypedDict` {#a-typeddict}

Toutes les formes ne méritent pas une classe. Un `TypedDict` produit le même schéma :

```python title="server.py" hl_lines="8"
--8<-- "docs_src/structured_output/tutorial003.py"
```

Un `TypedDict` est un simple `dict` à l’exécution : c’est donc ce que vous construisez et renvoyez. Le schéma, la validation et `structured_content` suivent les mêmes règles que la version `BaseModel` : ajoutez une docstring de classe ou `Annotated[..., Field(description=...)]` et elles deviennent les descriptions, et une clé `NotRequired` que vous omettez du dict reste absente de `structured_content`.

## Une dataclass {#a-dataclass}

Les dataclasses fonctionnent aussi, tout comme n’importe quelle classe ordinaire dont les attributs portent des annotations de type. Le SDK construit en coulisses un modèle Pydantic à partir des annotations.

```python title="server.py" hl_lines="8-9"
--8<-- "docs_src/structured_output/tutorial004.py"
```

Trois écritures, un seul schéma. Utilisez celle que votre base de code emploie déjà.

## Listes {#lists}

Une `list[...]` n’est pas non plus un objet JSON : elle reçoit donc l’enveloppe `{"result": ...}`, avec votre type d’élément sous forme de référence `$defs` à l’intérieur :

```python title="server.py" hl_lines="15"
--8<-- "docs_src/structured_output/tutorial005.py"
```

```json
{
  "$defs": {
    "WeatherData": {
      "properties": {
        "temperature": {"type": "number"},
        "humidity": {"type": "number"},
        "conditions": {"type": "string"}
      },
      "required": ["temperature", "humidity", "conditions"],
      "title": "WeatherData",
      "type": "object"
    }
  },
  "properties": {
    "result": {"items": {"$ref": "#/$defs/WeatherData"}, "type": "array"}
  },
  "required": ["result"],
  "type": "object"
}
```

Demandez une prévision sur deux jours et `structured_content` vaut `{"result": [{...}, {...}]}`. `content` devient **deux** blocs `TextContent`, un par élément : une liste est aplatie pour le modèle plutôt que déversée en une seule chaîne. Une liste vide devient un unique bloc `[]`, de sorte que le modèle obtient tout de même une réponse.

`tuple[...]`, `set[...]`, `frozenset[...]`, les unions et `Optional[...]` sont enveloppés de la même façon. Un type `list`, `tuple`, `set` ou `frozenset` non paramétré ne produit aucune sortie structurée, sauf si vous passez `structured_output=True`. Pour une `list` ou un `tuple`, lisez d’abord **[Blocs de contenu et médias](#content-blocks-and-media)**.

## Dictionnaires {#dictionaries}

`dict[str, ...]` (ou `typing.Dict[str, ...]`) est le seul générique qui *est* déjà un objet JSON ; il n’est donc pas enveloppé :

```python title="server.py" hl_lines="9"
--8<-- "docs_src/structured_output/tutorial006.py"
```

```json
{
  "additionalProperties": {"type": "number"},
  "type": "object"
}
```

```python
result.structured_content  # {"London": 16.2, "Reykjavik": 4.4}
```

Les clés doivent être des `str`. Un `dict[int, float]` ne peut pas être un objet JSON ; il retombe donc sur l’enveloppe `{"result": ...}`. Un `dict` non paramétré ne dit rien de ses clés ni de ses valeurs ; il ne produit donc aucune sortie structurée. Pour obtenir un schéma, écrivez `dict[str, Any]`, ou passez `structured_output=True`, qui traite `dict` comme `dict[str, Any]`.

Les résultats de type dictionnaire utilisent le `TypeAdapter` de Pydantic pour la validation et la sérialisation. Si vous inspectez le `FuncMetadata.output_model` d’un outil, il contient l’annotation de type du dictionnaire elle-même.

## Un `RootModel` {#a-rootmodel}

Un `RootModel` Pydantic est un modèle : il n’est donc pas enveloppé, même lorsque sa racine est une liste, un scalaire ou une union. Renvoyez un `RootModel[list[str]]` et `structured_content` est la liste elle-même : `["rain", "wind"]`.

Les **[clients historiques](../run/legacy-clients.md)** n’acceptent qu’un objet à cet endroit ; pour eux, le SDK enveloppe donc le schéma et la valeur : `{"result": ["rain", "wind"]}`.

## Validation {#validation}

`output_schema` n’est pas de la documentation. Tout ce que renvoie votre fonction est **validé par rapport à lui** avant de quitter le serveur.

Vous ne le remarquez pas tant que vous construisez la valeur à la main : Pydantic s’est déjà assuré que votre `WeatherData` était bien un `WeatherData`. Vous le remarquez le jour où les données viennent d’un endroit que vous ne contrôlez pas :

```python title="server.py" hl_lines="9 21"
--8<-- "docs_src/structured_output/tutorial007.py"
```

L’annotation promet un `WeatherData`. La réponse en amont a cessé d’envoyer `humidity`.

!!! check
    Appelez `get_weather` : il ne remet pas discrètement au client un objet à moitié vide. L’appel
    échoue : le client reçoit `is_error=True` avec `Error executing tool get_weather`, de sorte que le
    modèle sait que l’appel a échoué au lieu de lire avec assurance une météo qui n’existe pas. Le nom
    du champ est pour vous, dans le journal du serveur au niveau `ERROR` :

    ```text
    Tool 'get_weather' raised an unexpected exception
    ...
    pydantic_core._pydantic_core.ValidationError: 1 validation error for WeatherData
    humidity
      Field required [type=missing, input_value={'temperature': 16.2, 'conditions': 'Overcast'}, input_type=dict]
    ```

Au passage, renvoyer un simple `dict` depuis un outil `-> WeatherData` ne pose aucun problème. C’est exactement ce que `json.loads` a produit. La validation porte sur la valeur, pas sur le type Python.

### NaN et l’infini {#nan-and-infinity}

Le JSON ne permet pas d’écrire `nan` ni `inf` : dans `structured_content`, ces valeurs sont donc envoyées sous la forme `null`.

Le serveur ne le détecte pas, car toutes deux sont des flottants Python valides. Mais le schéma d’un simple `float` n’autorise pas `null` : un client qui vérifie le résultat le rejette donc. Le `Client` de ce SDK lève une exception `RuntimeError`.

Si un nombre peut être indéfini, déclarez-le comme `float | None` :

```python title="server.py" hl_lines="11"
--8<-- "docs_src/structured_output/tutorial010.py"
```

Demandez Reykjavik et l’appel réussit :

```python
result.structured_content  # {"result": None}
```

## Désactiver la sortie structurée {#opting-out}

Parfois, l’annotation de retour est destinée à votre vérificateur de types, pas au protocole. Passez `structured_output=False` et l’outil devient purement textuel :

```python title="server.py" hl_lines="6"
--8<-- "docs_src/structured_output/tutorial008.py"
```

Aucun `output_schema`, aucune enveloppe, aucune validation. `structured_content` vaut `None` et `content` est la chaîne que vous avez renvoyée.

L’inverse, `structured_output=True`, transforme la détection automatique en exigence : un outil dont le type de retour ne peut pas produire de schéma lève une exception à l’import au lieu de se rabattre sur du texte.

## Blocs de contenu et médias {#content-blocks-and-media}

La sortie structurée est désactivée d’office pour les blocs de contenu et les médias (`TextContent`, `EmbeddedResource`, `Image`, `Audio` et consorts, seuls, comme éléments d’une `list`, d’un `tuple` ou d’une `Sequence`, ou comme branches d’une union) : ils sont destinés à être lus par le modèle, la détection automatique n’en tire donc aucun schéma (la page **[Images, audio et icônes](media.md)** traite de `Image` et `Audio`). `structured_output=True` en impose tout de même un pour les classes de blocs de contenu.

La sortie structurée est aussi désactivée pour un type `list` ou `tuple` non paramétré, car ses éléments pourraient être des blocs de contenu. Avec un schéma de sortie, le SDK enverrait chaque image deux fois : une fois sous forme de bloc pour le modèle, puis de nouveau en base64 dans `structured_content`. Indiquez le type des éléments (`list[str]`, `tuple[int, ...]`) pour obtenir un schéma, ou passez `structured_output=True` pour autoriser des éléments de n’importe quel type. Le SDK doit alors sérialiser chaque élément en JSON, si bien qu’un élément `Image` ou `Audio` fait échouer l’appel. Cette désactivation ne s’applique que si le type `list` ou `tuple` non paramétré constitue toute l’annotation : `list | None` est enveloppé comme n’importe quelle autre union.

## Une classe sans annotations de type {#a-class-without-type-hints}

Il existe une façon de se retrouver sans sortie structurée sans l’avoir demandé : renvoyer une classe qui n’a **aucune annotation dans son corps**.

```python title="server.py" hl_lines="6-9"
--8<-- "docs_src/structured_output/tutorial009.py"
```

`Station` définit `name` et `online` dans `__init__`, mais la *classe* ne déclare rien. Le SDK lit les annotations de la classe, n’en trouve aucune et abandonne.

!!! warning
    Il abandonne **silencieusement**. `output_schema` vaut `None`, `structured_content` vaut `None`,
    et le texte que lit le modèle est le `repr` de l’objet :

    ```text
    "<server.Station object at 0x7f539d75b230>"
    ```

    Aucune erreur, aucun avertissement, un outil inutile. Déplacez les annotations dans le corps de la
    classe, ou passez `structured_output=True`, qui transforme cela en erreur franche dès l’import du
    module : `Function get_station: return type <class 'server.Station'> is not serializable for structured output`.

!!! tip
    Besoin d’un contrôle total (construire vous-même le `CallToolResult`, ou attacher un `_meta` que
    l’application voit mais pas le modèle) ? C’est le sujet de **[Le Server de bas niveau](../advanced/low-level-server.md)**.

## Récapitulatif {#recap}

* L’**annotation du type de retour** est le schéma de sortie. Elle est publiée dans `tools/list` sous le nom `output_schema`.
* Les scalaires, `list[...]`, `tuple[...]`, `set[...]` et les unions sont enveloppés dans `{"result": ...}`. Les modèles, les `TypedDict`, les dataclasses, les classes annotées et `dict[str, ...]` sont déjà des objets et restent tels quels.
* Chaque résultat porte `content` (du texte, pour le modèle) **et** `structured_content` (des données, pour l’application).
* Ce que vous renvoyez est validé par rapport au schéma. Une incohérence est une erreur d’outil, pas un résultat corrompu.
* `structured_output=False` désactive la sortie structurée d’un outil. Les blocs de contenu, `Image`, `Audio` et un type `dict`, `list`, `tuple`, `set` ou `frozenset` non paramétré la désactivent par défaut ; une classe sans annotations de type la désactive silencieusement, surveillez donc ce cas.

Vous maîtrisez désormais tout ce qu’un outil peut répondre. Ensuite, la deuxième primitive : **[Ressources](resources.md)**.
