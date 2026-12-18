---
translation:
  sections: [2467763d5c1fe5f1, 6846b4ff55185c2b, 2df3fddd59cb6482, d9b83c73a342726c, f8f071199d8e912d, 106db03ce4844544, c57e35de58b660e3, c2a5c28dc7042b60, 68258173e450a061, c1c5b2037b15ebcd, 67ff79c54c6663c7, 5f181fec18761bd0, 59765abbae95f912, ad754ae768a84e7e]
  tool: 1
---
# Escrevendo uma extensão {#writing-an-extension}

Uma **extensão** adiciona uma funcionalidade que o MCP não tem, como um novo tipo de requisição. Esta página mostra como escrever
uma. Para ativar uma que já existe, veja **[Usando extensões](extensions.md)**.

Uma extensão só funciona se o **host** (o programa com que o usuário conversa e que executa o cliente) também tiver suporte a ela.
A maioria das funcionalidades não precisa de uma extensão:

| Você quer | Use |
| --- | --- |
| Permitir que o modelo faça algo | Uma **[ferramenta](../servers/tools.md)** (tool) |
| Dar ao host algo para ler | Um **[recurso](../servers/resources.md)** |
| Registrar em log, limitar ou recusar requisições | Middleware de **[servidor](middleware.md)** ou de **[cliente](../client/middleware.md)** |
| Adicionar uma requisição, ou dados extras, que muitos servidores e hosts adotem em comum | Uma extensão |

!!! warning
    A maioria das APIs desta página é [provisória](extension-points.md#provisional-apis) e pode mudar em uma versão
    minor da série 2.x.

## Como uma extensão funciona {#how-an-extension-works}

Você escreve uma subclasse de `Extension` e **sobrescreve** alguns dos métodos dela. Quando alguém passa sua extensão para
`MCPServer(extensions=[...])`, o SDK chama esses métodos para descobrir o que adicionar ao servidor. Você nunca os chama
diretamente.

As versões da classe base não adicionam nada, então sobrescreva apenas os métodos de que precisar:

| Sobrescreva | O que você retorna | Quando o SDK o chama |
| --- | --- | --- |
| [`methods()`](#your-first-extension) | Novas requisições e seus handlers | Quando o servidor é criado |
| [`settings()`](#sending-settings-to-clients) | Um dicionário que os clientes podem ler | Quando o servidor é criado |
| [`middleware_layers()`](#changing-existing-requests-and-results) | Middlewares a adicionar | Quando o servidor é criado |
| [`tools()`, `resources()`](#adding-tools-and-fixed-resources) | Ferramentas e recursos a adicionar | Quando o servidor é criado |
| [`extension_lifespan()`](#sharing-an-http-client-or-a-database-pool) | Um gerenciador de contexto assíncrono | Quando o servidor inicia |

O cliente tem sua própria classe base, [`ClientExtension`](#writing-a-client-extension), que funciona do mesmo jeito.

## Sua primeira extensão {#your-first-extension}

Suponha que seu host exiba recursos e que você queira dar a ele um botão Salvar. O MCP tem uma requisição que lê um recurso, mas
nenhuma que grave um. Uma ferramenta não serve, porque o modelo também poderia chamá-la.

Então você adiciona uma nova requisição, `com.example/editing/save`. O MCP chama o nome de uma requisição de **método**, e é daí que vêm os nomes `Method`
e `methods()`.

### Escreva a extensão {#write-the-extension}

```python title="mcp_editing.py" hl_lines="15 19 24-25 32-35"
--8<-- "docs_src/extensions/mcp_editing.py"
```

São quatro partes:

1. **`SAVE` descreve a requisição.** Um `Method` contém o nome da requisição, o modelo Pydantic dos parâmetros e o
   modelo Pydantic do resultado. Tanto o servidor quanto o cliente o usam.
2. **`identifier` é o nome único da extensão.** Use um domínio que seja seu, invertido, seguido de uma barra e um nome. Comece
   o nome de cada requisição com o identificador.
3. **`handle_save` é o handler**, a função `async` que o servidor chama quando a requisição chega. Ele recebe
   um `ServerRequestContext` (uma versão de nível mais baixo do `Context` de uma ferramenta) e os parâmetros. Retorna o resultado ou
   lança `MCPError` para responder com um erro.
4. **`methods()` é o método sobrescrito que entrega seu handler ao servidor.** `SAVE.server_binding(self.handle_save)` retorna um
   `MethodBinding`, uma dataclass que contém `SAVE` e `self.handle_save`. O servidor registra cada `MethodBinding` que
   `methods()` retorna. A partir daí, ele chama `handle_save` sempre que chega uma requisição `SAVE`.

### Adicione-a a um servidor {#add-it-to-a-server}

```python title="server.py" hl_lines="1 7"
--8<-- "docs_src/extensions/tutorial001.py"
```

`MCPServer(...)` chama seu `methods()` e registra o handler. Também adiciona seu `identifier` às
**capacidades** do servidor, que informam aos clientes o que o servidor suporta.

### Envie a requisição {#send-the-request}

Passe o `Method` e os parâmetros dele para `client.request()`. O cliente não precisa de `extensions=[...]` para isso:

```python title="client.py" hl_lines="9"
--8<-- "docs_src/extensions/tutorial001_client.py"
```

Coloque os três arquivos no mesmo diretório e inicie o servidor:

```console
uv run mcp run server.py --transport streamable-http
```

Depois execute `uv run client.py` em um segundo terminal:

```text
Saved. The previous text was: Open 9 to 5.
```

O cliente enviou uma requisição `com.example/editing/save`. O servidor validou os parâmetros com `SaveParams` e chamou
`handle_save`, e `client.request()` retornou o `SaveResult` correspondente.

!!! warning
    Qualquer cliente conectado pode enviar essa requisição. Em um servidor real, verifique
    [o token de acesso de quem faz a chamada](../run/authorization.md#the-callers-identity) no handler.

Essa é uma extensão completa. O resto desta página trata de funcionalidades opcionais, então leia apenas as seções de que precisar.

## Enviando configurações aos clientes {#sending-settings-to-clients}

As **configurações** de uma extensão são um dicionário que o servidor envia aos clientes. Suponha que o host precise saber quais recursos são
editáveis. Para listá-los, sobrescreva `settings()` na [classe `Editing`](#write-the-extension):

```python
# Overrides Extension.settings().
def settings(self) -> dict[str, list[str]]:
    return {"uris": list(self.documents)}
```

O SDK chama `settings()` uma vez e coloca o dicionário nas capacidades do servidor, sob o seu identificador. Um cliente
conectado pode lê-lo:

```python
print(client.server_capabilities.extensions)
# {'com.example/editing': {'uris': ['shop://hours']}}
```

## Escrevendo uma extensão de cliente {#writing-a-client-extension}

`client.request()` consegue enviar sua requisição sem uma `ClientExtension`. Escreva uma para oferecer uma API mais simples aos desenvolvedores, para
informar aos servidores que o cliente tem suporte à sua funcionalidade ou para mudar o que o cliente faz.

Crie uma subclasse de `ClientExtension`, dê a ela o mesmo `identifier` da classe do servidor e defina os métodos de que precisar:

| Defina | O que você retorna | Quando o SDK o chama |
| --- | --- | --- |
| [`bind(client)`](#adding-a-client-api) | Um objeto que envia suas requisições | Na primeira chamada a `client.extension()` |
| [`settings()`](#checking-that-a-client-has-your-extension) | Um dicionário que os servidores podem ler | Quando o cliente é criado |
| [`middleware_layers()`](#on-the-client) | Middlewares a adicionar | Quando o cliente é criado |
| [`notifications()`](#from-the-server-to-the-client) | Notificações e seus handlers | Quando o cliente é criado |
| [`claims()`](#handling-a-new-type-of-tool-result) | Novos tipos de resultado e seus handlers | Quando o cliente é criado |

### Adicionando uma API de cliente {#adding-a-client-api}

Os desenvolvedores que usam sua extensão preferem escrever `editor.save(uri, text)` a montar uma requisição. Coloque `save` em uma
classe comum e retorne uma instância dela em `bind()`:

```python title="mcp_editing_client.py" hl_lines="18-20"
--8<-- "docs_src/extensions/mcp_editing_client.py"
```

Um host usa a extensão assim:

```python
async def main() -> None:
    async with Client("http://localhost:8000/mcp", extensions=[EditingClientExtension()]) as client:
        editor = client.extension(EditingClientExtension)
        await editor.save("shop://hours", "Open 9 to 8.")
```

`client.extension(EditingClientExtension)` chama seu `bind()` com o cliente conectado e retorna o que `bind()` retornou: o
`Editor`.

São duas classes porque `EditingClientExtension()` é criada antes de o cliente existir, e `Editor` precisa do cliente para
enviar requisições.

### Verificando se um cliente tem sua extensão {#checking-that-a-client-has-your-extension}

Um cliente envia ao servidor os identificadores das extensões que tem. Esta função retorna `True` se o seu estiver entre eles.
Chame-a em um handler de requisição:

```python
from mcp.types import ClientCapabilities


def supports_editing(ctx: ServerRequestContext) -> bool:
    wanted = ClientCapabilities(extensions={"com.example/editing": {}})
    return ctx.session.check_client_capability(wanted)
```

Para recusar clientes que não têm a extensão, chame no lugar dela a função `require_client_extension(ctx, "com.example/editing")`, que lança
`MCPError` para esses clientes. Importe-a de `mcp.server.mcpserver`.

O dicionário retornado pelo `settings()` do cliente fica em `ctx.session.client_capabilities.extensions`, sob o seu identificador.

## Alterando requisições e resultados existentes {#changing-existing-requests-and-results}

`methods()` apenas adiciona novas requisições e notificações. Para alterar uma requisição que o MCP já tem, como `tools/call`,
use **middleware**: código que roda antes e depois de cada requisição. Sobrescreva `middleware_layers()` para retornar uma lista de
middlewares, e o SDK os adiciona
[depois dos middlewares do próprio servidor ou cliente](extension-points.md#middleware-order).

Suponha que as ferramentas custem créditos e que você queira que todo servidor informe o custo do mesmo jeito, para que os hosts possam mostrar aos usuários quanto
eles gastaram.

### No servidor {#on-the-server}

Esta extensão coloca o custo no `_meta` de cada resultado, o campo que o MCP oferece para dados extras:

```python title="mcp_costs.py" hl_lines="16-20 29-31"
--8<-- "docs_src/extensions/mcp_costs.py"
```

* `AddCost` é o **[middleware](middleware.md)**. A classe base dele, `MethodMiddleware`, tem métodos que você sobrescreve
  para requisições específicas. O servidor chama `on_call_tool` a cada chamada de ferramenta.
* `call_next(ctx, params)` executa a ferramenta e retorna o resultado dela. `result.meta` é o campo `_meta`.
* `Costs` é a extensão. Ela retorna um `AddCost` em `middleware_layers()`, e o servidor o instala.
  `ExtensionMiddleware` é a anotação de tipo dos itens dessa lista.

Com `extensions=[Costs({"translate": 5})]`, um servidor informa 5 créditos para cada chamada à ferramenta `translate` dele.

Se você só precisa executar código antes e depois das chamadas de ferramenta, pode, em vez disso, sobrescrever o método
`Extension.intercept_tool_call(params, ctx, call_next)`, que não é provisório. Nele, `await call_next(ctx)` executa a
ferramenta e retorna o resultado dela.

### No cliente {#on-the-client}

Esta extensão soma os custos:

```python title="mcp_costs_client.py" hl_lines="12-15 17-19"
--8<-- "docs_src/extensions/mcp_costs_client.py"
```

Um **[middleware de cliente](../client/middleware.md)** é uma função, que pode ter qualquer nome. O cliente chama `add_to_total`
para cada mensagem que envia. `call_next` envia a mensagem e retorna o resultado como um dicionário.

O host mantém a extensão em uma variável para poder ler o total:

```python
async def main() -> None:
    costs = CostTracker()
    async with Client("http://localhost:8000/mcp", extensions=[costs]) as client:
        await client.call_tool("translate", {"title": "Dune"})
        await client.call_tool("translate", {"title": "Emma"})
    print(costs.total)  # 10
```

Adicionar um middleware de cliente [desativa o cache padrão do cliente](../client/middleware.md#caching).

## Enviando notificações {#sending-notifications}

Uma **notificação** é uma mensagem que não recebe resposta. Para descrever uma, crie um `Method` sem modelo de resultado.

### Do cliente para o servidor {#from-the-client-to-the-server}

Seu host tem botões de "gostei" e "não gostei" em cada resultado de ferramenta, e os autores de servidores querem essas avaliações. O servidor
trata uma notificação do mesmo jeito que uma requisição, só que o handler não retorna nada:

```python title="mcp_feedback.py" hl_lines="15 21-22"
--8<-- "docs_src/extensions/mcp_feedback.py"
```

O host a envia com `client.notify()`:

```python
async def on_thumbs_down(client: Client, tool: str) -> None:
    await client.notify(RATED, Rating(tool=tool, helpful=False))
```

### Do servidor para o cliente {#from-the-server-to-the-client}

Um servidor quer avisar ao usuário, durante uma chamada de ferramenta, que os créditos dele estão acabando. Para receber essa notificação,
sobrescreva `notifications()` em uma extensão de cliente:

```python title="mcp_billing.py" hl_lines="19-21"
--8<-- "docs_src/extensions/mcp_billing.py"
```

`LOW_BALANCE.client_binding(self.show_warning)` retorna um `NotificationBinding`, uma dataclass que contém o
nome da notificação, o modelo dos parâmetros dela e o seu handler. O cliente chama `show_warning` sempre que essa notificação
chega.

O servidor envia a notificação com `ctx.session.notify()`, neste caso de dentro de uma ferramenta:

```python
from mcp.server.mcpserver import Context


@mcp.tool()
async def translate(title: str, ctx: Context) -> str:
    """Translate a book."""
    await ctx.session.notify(LOW_BALANCE, Balance(credits=3))
    return f"Translated {title}."
```

Um servidor que [roda com `json_response=True`](../run/index.md) descarta essas notificações.

## Compartilhando um cliente HTTP ou um pool de banco de dados {#sharing-an-http-client-or-a-database-pool}

Para compartilhar um único cliente HTTP ou pool de banco de dados entre seus handlers, sobrescreva `extension_lifespan()`. O código antes do `yield`
roda quando o servidor inicia, e o resto roda quando o servidor para.

Esta versão da [extensão de avaliações](#from-the-client-to-the-server) envia cada avaliação a um serviço de analytics:

```python title="mcp_analytics.py" hl_lines="16-20 23"
--8<-- "docs_src/extensions/mcp_analytics.py"
```

`ctx.extension_state(self)` retorna o valor que você passou no yield. Não armazene esse valor em `self`, porque alguns transportes
executam `extension_lifespan()` separadamente para cada cliente MCP.

## Adicionando ferramentas e recursos fixos {#adding-tools-and-fixed-resources}

Uma extensão não tem acesso ao `MCPServer`, então não pode usar `@mcp.tool()`. Em vez disso, sobrescreva `tools()`. Para permitir que
o modelo consulte um preço antes de gastar créditos, adicione isto à [classe `Costs`](#on-the-server):

```python
def get_price(self, tool: str) -> int:
    """Look up how many credits a tool costs."""
    return self.prices.get(tool, 0)


# Overrides Extension.tools().
def tools(self) -> list[ToolBinding]:
    return [ToolBinding(self.get_price)]
```

Um `ToolBinding` contém uma função. O servidor adiciona essa função como ferramenta, do mesmo jeito que `@mcp.tool()` faria.

Para adicionar recursos, sobrescreva `resources()` e retorne uma lista de `ResourceBinding`. Cada um contém um
objeto de **[recurso](../servers/resources.md)**, como um `TextResource`. Importe `ToolBinding` e `ResourceBinding` de
`mcp.server.extension`.

## Servindo recursos que mudam {#serving-resources-that-change}

O SDK chama `resources()` apenas uma vez. Se sua extensão cria recursos enquanto o servidor está rodando, use uma subclasse de
`ResourceProvider` em vez disso. Essa classe é uma `Extension` com mais um método para sobrescrever, `read_resource()`, que o servidor
chama toda vez que um cliente lê um recurso.

Esta extensão permite que um host mostre versões anteriores de um recurso. Ela adiciona uma requisição que lista a URI de cada versão,
e o host lê uma versão com `client.read_resource()`:

```python title="mcp_history.py" hl_lines="19 39-45"
--8<-- "docs_src/extensions/mcp_history.py"
```

* Retorne `None` para uma URI que não seja sua. O servidor então procura o recurso normalmente.
* Esses recursos não aparecem em `client.list_resources()`, a menos que você também sobrescreva `list_resources()`.
* Qualquer cliente pode lê-los. Se os seus forem privados, verifique em `read_resource()` quem faz a chamada.

## Tratando um novo tipo de resultado de ferramenta {#handling-a-new-type-of-tool-result}

Suponha que um servidor responda a uma chamada de ferramenta demorada com um ID de job em vez do resultado da ferramenta, como faz a
[extensão Tasks](https://modelcontextprotocol.io/extensions/tasks/overview) oficial. Você quer que `client.call_tool()` espere
pelo job e retorne o resultado real. Esta seção trata apenas do cliente.

O campo `resultType` de um resultado diz de que tipo ele é, e o cliente rejeita um tipo que não conhece. Para
**reivindicar** um tipo, o que significa que sua extensão cuida dele, sobrescreva `claims()` em uma extensão de cliente:

```python title="mcp_jobs.py" hl_lines="11 38-40"
--8<-- "docs_src/extensions/mcp_jobs.py"
```

* Um `ResultClaim` contém um tipo de resultado, o modelo dele e uma função a chamar. Quando um resultado de ferramenta tem o tipo
  `com.example/job`, o cliente o interpreta como um `JobStarted` e o passa para `wait`.
* `wait` envia requisições `GET_JOB` até o job terminar. `ctx.session.request()` funciona como `client.request()`, e
  `ctx.read_timeout_seconds` é o timeout que o host passou para `client.call_tool()`.
* `client.call_tool()` retorna o resultado de `wait`.

Novos tipos de resultado exigem a versão 2026-07-28 do protocolo ou posterior.

## Declarando dependências {#declaring-dependencies}

Se sua extensão precisa de uma funcionalidade do MCP ou de outra extensão, declare isso com dois atributos de classe. Esta extensão para
editar skills precisa de recursos e da extensão **[Skills](skills.md)**:

```python
class SkillEditing(Extension):
    identifier = "com.example/skill-editing"
    requires_capabilities = ["resources"]
    requires_extensions = ["io.modelcontextprotocol/skills"]
```

Se faltar uma dependência no servidor, ele lança `RuntimeError` ao iniciar. Em uma `ClientExtension`, os mesmos
atributos listam o que o próprio cliente precisa ter, como `"elicitation"`.

## Publicando uma extensão {#publishing-an-extension}

Uma extensão é um pacote Python comum. Coloque nele as classes do servidor e do cliente e declare as versões do SDK com que
ele é compatível:

```toml title="pyproject.toml"
[project]
name = "mcp-editing"
version = "1.0.0"
dependencies = ["mcp>=2.4,<2.5"]
```

Permita apenas as versões minor que você testou, porque as [APIs provisórias](extension-points.md#provisional-apis) podem
mudar de uma para outra.

Você não precisa registrar seu identificador em lugar nenhum. O prefixo `io.modelcontextprotocol/` é reservado para as
[extensões oficiais](https://modelcontextprotocol.io/extensions/overview).

## Recapitulando {#recap}

* Crie uma subclasse de `Extension` para o servidor e uma de `ClientExtension` para o cliente, e dê às duas o mesmo `identifier`.
* Sobrescreva apenas o que precisar. O SDK chama os métodos que você sobrescreveu para descobrir o que adicionar.
* Um `Method` descreve uma nova requisição ou notificação. `server_binding()` o associa a um handler em um `MethodBinding`,
  que você retorna em `methods()`.
* O cliente envia uma requisição com `client.request()` e uma notificação com `client.notify()`.
