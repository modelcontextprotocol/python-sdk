---
translation:
  sections: [0cca7ca283e95b40, 59b883c1363f6d63, 812b414557fb0c35, 6859e3451a3d025a, a7bfc888bd48be8f, dec1de370098f8d0, c26345c1fea6dad5, a71241e595dae604, e2e37abf718ac775]
  tool: 1
---
# Middleware {#middleware}

Um **middleware** é uma única função async que envolve toda mensagem que o seu servidor recebe.

Você o escreve como `async (ctx, call_next)` e o adiciona ao fim de `server.middleware`.
Para envolver um único método com params e resultados tipados, [crie uma subclasse de `MethodMiddleware`](#showing-different-tools-to-different-users).
Para clientes, veja **[Middleware do cliente](../client/middleware.md)**.

!!! warning
    A lista de middlewares está marcada como **provisória** no código-fonte: a assinatura e a
    semântica podem mudar em uma versão minor 2.x.

`MCPServer` recebe a lista na construção (`MCPServer(name, middleware=[...])`) e a expõe como
`mcp.middleware`; o `Server` de baixo nível expõe a mesma lista como `server.middleware`. Alguns dos
exemplos usam o `Server` de baixo nível; se `Server(name, on_call_tool=...)` é novidade para você, leia
**[O Server de baixo nível](low-level-server.md)** primeiro.

## Um middleware de medição de tempo {#a-timing-middleware}

Um servidor, uma ferramenta, um middleware que registra no log quanto tempo cada mensagem levou:

```python title="server.py" hl_lines="39-45 49"
--8<-- "docs_src/middleware/tutorial001.py"
```

* `ctx` é o mesmo `ServerRequestContext` que os seus handlers recebem. `ctx.method` é a string
  bruta do método; `ctx.params` são os params brutos, **antes** de qualquer validação.
* `call_next(ctx)` executa o restante da cadeia: a validação, a busca do handler, o seu handler.
  Retorne o que ele retornou e a resposta fica intacta.
* O `try`/`finally` é proposital: um handler que lança exceção ainda é cronometrado, porque a falha
  chega ao seu middleware como a exceção que sai de `call_next`.
* `server.middleware.append(...)` faz o registro. A lista executa do mais externo para o mais
  interno, então `middleware[0]` é o que fica mais perto do fio.

### Experimente {#try-it}

Conecte um cliente, liste as ferramentas, chame uma. O seu log tem **três** linhas:

```text
server/discover took 18.3 ms
tools/list took 0.1 ms
tools/call took 0.1 ms
```

Você fez duas chamadas e recebeu três linhas. A primeira é `server/discover`: a requisição que o
cliente enviou para estabelecer a conexão, antes de você pedir qualquer coisa.

É justamente esse o ponto. O middleware envolve **toda** mensagem de entrada:

* O estabelecimento da conexão: `server/discover`, ou `initialize` e `notifications/initialized`
  em uma sessão legada.
* Toda requisição e toda notificação que chega ao servidor. Para uma notificação,
  `ctx.request_id is None`, `call_next(ctx)` retorna `None` e o que quer que você retorne é
  descartado. (Via Streamable HTTP em `2026-07-28`, uma notificação só chega ao servidor se estiver
  registrada como um [`Method`](writing-extensions.md#sending-notifications).)
* Até um método para o qual o servidor não tem handler: `call_next` lança o
  `MCPError(-32601, "Method not found")` *através* do seu middleware a caminho do cliente.

## Um limite de concorrência {#a-concurrency-cap}

Um middleware não precisa chamar `call_next(ctx)`. Em vez disso, lance um `MCPError` e essa única
mensagem é **recusada**: a conexão continua de pé e a próxima mensagem passa.

Digamos que cada busca ocupe uma conexão de um pool de quatro. Este middleware deixa quatro
chamadas de ferramenta rodarem ao mesmo tempo e recusa a quinta:

```python title="server.py" hl_lines="15-16 40-55 59"
--8<-- "docs_src/middleware/tutorial002.py"
```

* Só `tools/call` é contado, então o servidor continua respondendo a `server/discover` e
  `tools/list` enquanto recusa chamadas de ferramenta.
* O MCP não define nenhum código de erro de "servidor ocupado", então `SERVER_BUSY` é um código
  próprio deste servidor.
* Recusar avisa o cliente na hora de que o servidor está sobrecarregado. Se você prefere fazer os
  chamadores esperarem, segure um `anyio.CapacityLimiter` em volta de `call_next(ctx)`.

Um `MCPError` lançado vai para a aplicação cliente, não para o modelo. Se o modelo deve ler a
mensagem, retorne um resultado de ferramenta com `is_error=True`: esse é o **Responder**, mais abaixo.

## Mostrando ferramentas diferentes para usuários diferentes {#showing-different-tools-to-different-users}

Digamos que compradores e funcionários usem o mesmo servidor, mas só os funcionários devam ver ou chamar `restock`.

Crie uma subclasse de `MethodMiddleware`, que tem um **hook** para cada método, com params e resultados tipados. Estes
dois hooks procuram o escopo `staff` no
[token de acesso](../run/authorization.md#the-callers-identity) do chamador:

```python title="server.py" hl_lines="18 25-28 36-39 42"
--8<-- "docs_src/middleware/tutorial004.py"
```

* A lista varia de um usuário para outro, então `on_list_tools` define `cache_scope` como `"private"`. Isso impede que um
  [cache compartilhado](../client/caching.md) entregue a lista de um usuário a outro.
* Um cliente pode chamar uma ferramenta que não está listada, então `on_call_tool` também verifica. Ele retorna um resultado de erro,
  porque `ToolError` só funciona dentro de uma ferramenta.
* Até você configurar a **[Autorização](../run/authorization.md)**, nenhum chamador tem token, então todos
  veem apenas `search_books`.

Prompts e recursos também têm hooks. Qualquer hook pode editar `params` ou o resultado, retornar um resultado próprio
ou lançar `MCPError` para recusar.

| Funcionalidade | Hooks |
| --- | --- |
| Ferramentas | `on_list_tools`, `on_call_tool` |
| Prompts | `on_list_prompts`, `on_get_prompt` |
| Recursos | `on_list_resources`, `on_list_resource_templates`, `on_read_resource` |
| Autocompletar | `on_completion` |
| Assinaturas | `on_subscriptions_listen` |

!!! warning
    Para restringir as URIs que um chamador pode ler ou os argumentos que ele pode passar, verifique-os no handler, porque
    `MCPServer` decodifica ambos depois que o middleware executa. Um hook que bloqueia `files://payroll.csv` ainda permite `files://payroll%2Ecsv`.

## Limitando o tamanho dos resultados de ferramentas {#limiting-the-size-of-tool-results}

Uma única busca ampla pode retornar texto suficiente para encher a janela de contexto do modelo. Para definir um só limite para todas
as suas ferramentas, verifique o resultado em `on_call_tool`:

```python title="server.py" hl_lines="14-20 23"
--8<-- "docs_src/middleware/tutorial005.py"
```

Uma busca por `Book` encontra todos os 10.000 títulos, então o modelo recebe o erro e pode tentar uma consulta mais específica.

A verificação com `isinstance` está ali porque uma chamada de ferramenta também pode retornar um `InputRequiredResult` ou um
`Result` de uma extensão. `on_get_prompt` e `on_read_resource` precisam de uma verificação parecida.

!!! warning
    Se você editar um resultado em vez de substituí-lo, por exemplo para ocultar endereços de e-mail, altere tanto
    `content` quanto `structured_content`. A saída da ferramenta está nos dois.

## Interrompendo as notificações quando um usuário perde o acesso {#stopping-notifications-when-a-user-loses-access}

Um stream de `subscriptions/listen` pode ficar aberto por horas. Se você verifica as permissões apenas
[quando ele é aberto](../handlers/subscriptions.md#deciding-who-may-watch), um usuário que perde o acesso a um
recurso continua sendo avisado toda vez que esse recurso muda.

Para verificar antes do envio de cada notificação, adicione um `OutgoingMiddleware`:

```python title="server.py" hl_lines="17-20 23"
--8<-- "docs_src/middleware/tutorial003.py"
```

Configure a [autorização](../run/authorization.md) com um verificador de tokens que defina `subject` como o nome do usuário,
e tanto Alice quanto Bob podem assinar o relatório.
Remova Bob de `READERS` e só Alice é notificada da próxima venda.

* `check_access` recebe cada mensagem que o servidor envia antes do resultado de uma requisição: eventos de
  assinatura, atualizações de progresso e notificações personalizadas. `message.context` é o `ctx` dessa requisição.
* `call_next(message)` envia a notificação. Retornar sem chamá-lo descarta a notificação, e
  o stream continua aberto.
* `get_access_token()` retorna o token com que o assinante abriu o stream. Os escopos desse token podem estar
  desatualizados, então `can_read` consulta as permissões atuais do usuário.

## O que você pode fazer dentro de um {#what-you-can-do-inside-one}

Uma função `(ctx, call_next)` pode fazer quatro coisas. Em ordem crescente do quanto você deveria hesitar:

* **Observar.** Cronometre, conte, registre no log. O middleware de medição de tempo acima.
* **Recusar.** Lance um `MCPError` *em vez de* chamar `call_next(ctx)` e essa única mensagem é
  respondida com um erro JSON-RPC. A conexão continua de pé; a próxima mensagem passa. O limite
  de concorrência acima. É também assim que um servidor controla o acesso a
  `subscriptions/listen` por chamador:
  **[Decidindo quem pode observar](../handlers/subscriptions.md#deciding-who-may-watch)**, na
  página de Assinaturas, percorre o passo a passo.
* **Reescrever.** `ctx` é uma dataclass: `await call_next(dataclasses.replace(ctx, params=...))`
  entrega ao restante da cadeia params diferentes dos que o cliente enviou. Para alterar `_meta`, passe
  `ctx.with_meta({key: value})` no lugar; o valor `None` remove a entrada. Nunca reescreva
  `initialize`: o resultado que o cliente recebe de volta é construído a partir dos seus params
  reescritos, mas o servidor grava o estado da conexão a partir dos params originais do fio. Os
  dois lados podem terminar o handshake discordando sobre o que negociaram.
* **Responder.** Retorne um resultado sem chamar `call_next(ctx)` e ele vai para o cliente como a
  sua resposta. `call_next` entrega a você a forma final do fio, e o pipeline nunca altera o que
  você retorna, então o envelope inteiro é seu: em uma conexão da era 2026 isso inclui o carimbo
  `_meta` de `serverInfo`, que o SDK adiciona aos resultados dos handlers, mas não aos seus.

!!! check
    `initialize` é uma das coisas que o middleware envolve, e esse é o *único* hook que você tem
    para ele. Tente assumi-lo com `add_request_handler` e o SDK recusa:

    ```text
    ValueError: 'initialize' is handled by the server runner and cannot be overridden;
    use Server.middleware to observe or wrap initialization
    ```

!!! warning
    `initialize` é tratado inline: o servidor não lê mais nenhuma mensagem de entrada até a sua
    cadeia de middlewares retornar. Aguardar uma requisição do servidor para o cliente
    (`ctx.session.send_request(...)`, uma elicitação (elicitation)) enquanto trata `initialize`,
    portanto, **trava a conexão em deadlock**: a resposta que você está esperando nunca poderá ser
    lida. Notificações do tipo fire-and-forget não têm problema.

## O único middleware que já vem ligado por padrão {#the-one-middleware-that-ships-on-by-default}

Um middleware já está na lista de todo servidor: o que emite um span
do OpenTelemetry para cada mensagem. Você não o adiciona, e na maior parte do tempo nem pensa
nele. Ele é um no-op até você instalar um exportador, e tem a própria página:
**[OpenTelemetry](../run/opentelemetry.md)**.

!!! info
    Se você já escreveu middleware ASGI, já conhece esse formato. O `(scope, receive, send)`
    do Starlette virou `(ctx, call_next)`, e ele executa *depois* do transporte, sobre a mensagem
    decodificada em vez da requisição HTTP bruta. Os dois se compõem: o middleware do Starlette
    em `streamable_http_app()` enxerga HTTP; este enxerga MCP.

## Recapitulando {#recap}

* Um middleware é `async (ctx, call_next) -> result`, passado como `MCPServer(middleware=[...])` (ou
  adicionado a `mcp.middleware`) e adicionado a `server.middleware` no `Server` de baixo nível.
* Ele envolve **toda** mensagem de entrada que chega ao servidor (`server/discover`, `initialize`,
  requisições, notificações, métodos desconhecidos) e executa do mais externo para o mais interno.
* Crie uma subclasse de `MethodMiddleware` para envolver um único método com params e resultados tipados.
* `ctx.request_id is None` é como você distingue uma notificação de uma requisição.
* Lance uma exceção em vez de chamar `call_next` para recusar uma mensagem; a conexão sobrevive.
* `OutgoingMiddleware(fn)` envolve as mensagens que um handler envia antes do resultado.
* Os middlewares das extensões executam dentro dos seus. **[Ordem dos middlewares](extension-points.md#middleware-order)**
  lista todas as etapas.
* O tracing do OpenTelemetry do próprio SDK também é um middleware, já na lista. Veja
  **[OpenTelemetry](../run/opentelemetry.md)**.
* O middleware é provisório: pode mudar em uma versão minor 2.x.

Isso é tudo o que envolve uma requisição. **[Autorização](../run/authorization.md)** é o que decide
se a requisição chega a ser executada.
