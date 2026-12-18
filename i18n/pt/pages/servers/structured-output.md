---
translation:
  sections: [a838d57f003aed44, 4cbb50dd093bab6d, 42d9efcb9f542867, 7dea0ab08c0bf6ec, 91be9b73602abcf1, 6cdbad079f7b47f0, 5655ce552c12f75d, a2acf69ee0a51f7b, 1e3200649d4d888b, 35e0c9af6f89c40f, c851964bb3301907, 67affcf4d4f33626, d715db6f8dccc9cc, bbe63f3b131c72ae]
  tool: 1
---
# Saída estruturada {#structured-output}

Uma ferramenta (tool) que retorna uma `str` simples produz o resultado duas vezes: como texto em `content` e como `{"result": "..."}` em `structured_content`.

Esta página trata desse segundo canal: de onde ele vem, todas as formas que ele pode assumir e como o SDK garante que ele seja confiável.

A versão curta: **a anotação do tipo de retorno é o schema de saída**. Você já a escreveu.

## O schema de saída {#the-output-schema}

```python title="server.py" hl_lines="9"
--8<-- "docs_src/structured_output/tutorial001.py"
```

A linha que importa é a assinatura: `-> int`.

Por causa dela, a ferramenta que o SDK envia durante `tools/list` carrega um `output_schema` ao lado do schema de entrada que ele monta a partir dos seus parâmetros (**[Ferramentas](tools.md)** cobre esse):

```json
{
  "properties": {
    "result": {"type": "integer"}
  },
  "required": ["result"],
  "type": "object"
}
```

Um `int` sozinho não é um objeto JSON, então o SDK o **envolve** em `{"result": ...}`. Chame a ferramenta e os dois canais vêm preenchidos:

```python
result.content             # [TextContent(text="17")]
result.structured_content  # {"result": 17}
```

Todo escalar recebe o mesmo wrapper: `str`, `int`, `float`, `bool`, `bytes`, `None`.

Um valor `bytes` é enviado como texto, não em base64, então precisa ser UTF-8 válido, senão a chamada falha. Para dados binários, retorne um `Image`, `Audio` ou `EmbeddedResource` no lugar dele (veja **[Imagens, áudio e ícones](media.md)**).

## Dois canais {#two-channels}

Por que enviar o mesmo valor duas vezes?

* `content` é para o **modelo**. Um modelo de linguagem lê texto; essa é a única parte do resultado que ele vê.
* `structured_content` é para a **aplicação** dentro da qual o modelo roda: código que quer `17`, não uma frase contendo "17".
* `output_schema` é o contrato entre os dois, publicado antes mesmo de a ferramenta ser chamada.

Você retorna um único valor Python. O SDK preenche os três.

## Retorne um modelo {#return-a-model}

Declare a forma como um `BaseModel` do Pydantic e retorne uma instância:

```python title="server.py" hl_lines="8-11 15"
--8<-- "docs_src/structured_output/tutorial002.py"
```

`WeatherData` agora **é** o schema. Sem wrapper, sem chave `result`:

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

`structured_content` é o objeto, campo por campo:

```python
result.structured_content  # {"temperature": 16.2, "humidity": 0.83, "conditions": "Overcast"}
```

E o modelo não fica de fora. O SDK serializa o mesmo objeto como texto JSON para `content`:

```json
{
  "temperature": 16.2,
  "humidity": 0.83,
  "conditions": "Overcast"
}
```

Repare que o `Field(description=...)` em `temperature` e `humidity` foi parar no schema. O mesmo `Field` que descrevia as suas **entradas** descreve as suas saídas.

!!! info
    Se você já usou o `response_model` do FastAPI, já conhece isso: um modelo Pydantic como a resposta
    declarada, serializado e documentado para você. A única diferença é que aqui a anotação de retorno
    é a declaração inteira.

## Um `TypedDict` {#a-typeddict}

Nem toda forma merece uma classe. Um `TypedDict` produz o mesmo schema:

```python title="server.py" hl_lines="8"
--8<-- "docs_src/structured_output/tutorial003.py"
```

Um `TypedDict` é um `dict` comum em tempo de execução, então é isso que você monta e retorna. O schema, a validação e o `structured_content` seguem as mesmas regras da versão com `BaseModel`: adicione uma docstring à classe ou `Annotated[..., Field(description=...)]` e elas viram as descrições, e uma chave `NotRequired` que você deixa de fora do dict fica de fora do `structured_content`.

## Uma dataclass {#a-dataclass}

Dataclasses também funcionam, assim como qualquer classe comum cujos atributos tenham anotações de tipo. O SDK monta um modelo Pydantic a partir das anotações por baixo dos panos.

```python title="server.py" hl_lines="8-9"
--8<-- "docs_src/structured_output/tutorial004.py"
```

Três formas de escrever, um schema só. Use a que a sua base de código já tem.

## Listas {#lists}

Uma `list[...]` também não é um objeto JSON, então ela recebe o wrapper `{"result": ...}`, com o tipo dos seus itens como uma referência `$defs` dentro dele:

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

Peça uma previsão de dois dias e `structured_content` vem como `{"result": [{...}, {...}]}`. `content` vira **dois** blocos `TextContent`, um por item: uma lista é achatada para o modelo em vez de ser despejada como uma única string. Uma lista vazia vira um único bloco `[]`, então o modelo ainda recebe uma resposta.

`tuple[...]`, `set[...]`, `frozenset[...]`, uniões e `Optional[...]` são envolvidos da mesma forma. Sem parâmetros de tipo, `list`, `tuple`, `set` e `frozenset` não geram saída estruturada, a menos que você passe `structured_output=True`. No caso de `list` ou `tuple`, leia antes **[Blocos de conteúdo e mídia](#content-blocks-and-media)**.

## Dicionários {#dictionaries}

`dict[str, ...]` (ou `typing.Dict[str, ...]`) é o único genérico que já *é* um objeto JSON, então ele não é envolvido:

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

As chaves precisam ser `str`. Um `dict[int, float]` não pode ser um objeto JSON, então ele recai no wrapper `{"result": ...}`. Um `dict` sem parâmetros de tipo não diz nada sobre as chaves nem sobre os valores, por isso não gera saída estruturada. Para ter um schema, escreva `dict[str, Any]` ou passe `structured_output=True`, que trata `dict` como `dict[str, Any]`.

Resultados do tipo dicionário usam o `TypeAdapter` do Pydantic para validação e serialização. Se você inspecionar o `FuncMetadata.output_model` de uma ferramenta, ele contém a própria anotação de tipo do dicionário.

## Um `RootModel` {#a-rootmodel}

Um `RootModel` do Pydantic é um modelo, então ele não é envolvido, mesmo quando a raiz é uma lista, um escalar ou uma união. Retorne um `RootModel[list[str]]` e `structured_content` é a própria lista: `["rain", "wind"]`.

**[Clientes legados](../run/legacy-clients.md)** só aceitam um objeto nesse campo, então, para eles, o SDK envolve o schema e o valor: `{"result": ["rain", "wind"]}`.

## Validação {#validation}

`output_schema` não é documentação. O que quer que a sua função retorne é **validado contra ele** antes de sair do servidor.

Você não percebe enquanto monta o valor à mão: o Pydantic já garantiu que o seu `WeatherData` era um `WeatherData`. Você percebe no dia em que os dados vêm de algum lugar que você não controla:

```python title="server.py" hl_lines="9 21"
--8<-- "docs_src/structured_output/tutorial007.py"
```

A anotação promete `WeatherData`. A resposta do serviço upstream parou de enviar `humidity`.

!!! check
    Chame `get_weather` e ela não entrega discretamente ao cliente um objeto pela metade. A chamada falha:
    o cliente recebe `is_error=True` com `Error executing tool get_weather`, então o modelo sabe que a
    chamada falhou em vez de ler, com toda a confiança, um clima que não existe. O nome do campo é para você,
    no log do servidor em nível `ERROR`:

    ```text
    Tool 'get_weather' raised an unexpected exception
    ...
    pydantic_core._pydantic_core.ValidationError: 1 validation error for WeatherData
    humidity
      Field required [type=missing, input_value={'temperature': 16.2, 'conditions': 'Overcast'}, input_type=dict]
    ```

Retornar um `dict` comum de uma ferramenta `-> WeatherData` não tem problema, aliás. É exatamente isso que `json.loads` produziu. A validação é feita sobre o valor, não sobre o tipo Python.

### NaN e infinito {#nan-and-infinity}

O JSON não tem como representar `nan` nem `inf`, então em `structured_content` eles são enviados como `null`.

O servidor não detecta isso, porque os dois são floats válidos em Python. Mas o schema de um `float` simples não permite `null`, então um cliente que verifica o resultado o rejeita. O `Client` deste SDK levanta um `RuntimeError`.

Se um número pode ser indefinido, declare-o como `float | None`:

```python title="server.py" hl_lines="11"
--8<-- "docs_src/structured_output/tutorial010.py"
```

Consulte Reykjavik e a chamada funciona:

```python
result.structured_content  # {"result": None}
```

## Desativando {#opting-out}

Às vezes a anotação de retorno é para o seu verificador de tipos, não para o protocolo. Passe `structured_output=False` e a ferramenta fica só com texto:

```python title="server.py" hl_lines="6"
--8<-- "docs_src/structured_output/tutorial008.py"
```

Sem `output_schema`, sem wrapper, sem validação. `structured_content` é `None` e `content` é a string que você retornou.

O oposto, `structured_output=True`, transforma a detecção automática em exigência: uma ferramenta cujo tipo de retorno não consegue produzir um schema levanta uma exceção no momento do import em vez de recair para texto.

## Blocos de conteúdo e mídia {#content-blocks-and-media}

Blocos de conteúdo e mídia (`TextContent`, `EmbeddedResource`, `Image`, `Audio` e companhia, sozinhos, como itens de uma `list`, `tuple` ou `Sequence`, ou como membros de uma união) já ficam de fora para você: eles são para o modelo ler, então a detecção automática não deriva nenhum schema deles (**[Imagens, áudio e ícones](media.md)** cobre `Image` e `Audio`). `structured_output=True` ainda força um para as classes de bloco de conteúdo.

Uma `list` ou `tuple` sem parâmetros de tipo também fica de fora, porque os itens dela podem ser blocos de conteúdo. Com um schema de saída, o SDK enviaria cada imagem duas vezes: uma como bloco para o modelo e outra como base64 em `structured_content`. Escreva o tipo dos itens (`list[str]`, `tuple[int, ...]`) para ter um schema, ou passe `structured_output=True` para permitir itens de qualquer tipo. Nesse caso, o SDK precisa serializar cada item como JSON, então um item `Image` ou `Audio` faz a chamada falhar. Uma `list` ou `tuple` sem parâmetros de tipo só fica de fora quando é a anotação inteira: `list | None` é envolvida como qualquer outra união.

## Uma classe sem anotações de tipo {#a-class-without-type-hints}

Existe um jeito de acabar sem estrutura sem ter pedido por isso: retornar uma classe que **não tem anotações no corpo**.

```python title="server.py" hl_lines="6-9"
--8<-- "docs_src/structured_output/tutorial009.py"
```

`Station` define `name` e `online` dentro de `__init__`, mas a *classe* não declara nada. O SDK lê as anotações da classe, não encontra nenhuma e desiste.

!!! warning
    Ele desiste **em silêncio**. `output_schema` é `None`, `structured_content` é `None`, e o texto
    que o modelo lê é o `repr` do objeto:

    ```text
    "<server.Station object at 0x7f539d75b230>"
    ```

    Nenhum erro, nenhum aviso, uma ferramenta inútil. Mova as anotações para o corpo da classe, ou passe
    `structured_output=True`, que transforma isso em um erro de verdade no momento em que o módulo é importado:
    `Function get_station: return type <class 'server.Station'> is not serializable for structured output`.

!!! tip
    Precisa de controle total (montar o `CallToolResult` você mesmo, ou anexar um `_meta` que a
    aplicação enxerga mas o modelo não)? Isso está em **[O Server de baixo nível](../advanced/low-level-server.md)**.

## Recapitulando {#recap}

* A **anotação do tipo de retorno** é o schema de saída. Ela é publicada em `tools/list` como `output_schema`.
* Escalares, `list[...]`, `tuple[...]`, `set[...]` e uniões são envolvidos em `{"result": ...}`. Modelos, `TypedDict`s, dataclasses, classes anotadas e `dict[str, ...]` já são objetos e ficam como estão.
* Todo resultado carrega `content` (texto, para o modelo) **e** `structured_content` (dados, para a aplicação).
* O que você retorna é validado contra o schema. Uma divergência vira um erro de ferramenta, não um resultado corrompido.
* `structured_output=False` deixa uma ferramenta de fora. Blocos de conteúdo, `Image` e `Audio` ficam de fora por padrão, assim como `dict`, `list`, `tuple`, `set` ou `frozenset` sem parâmetros de tipo; uma classe sem anotações de tipo fica de fora em silêncio, então fique atento a isso.

Agora você domina tudo o que uma ferramenta pode dizer de volta. A seguir, a segunda primitiva: **[Recursos](resources.md)**.
