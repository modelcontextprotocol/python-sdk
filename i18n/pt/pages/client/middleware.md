---
translation:
  sections: [a44904076ac54679, b82249c9c882e37a, a7422f48bdb124b6, 0dd44fa998d6fb6d, 2b0059a0560667d5, 64a2f2f450577faa, 6c1e542cf5e91956]
  tool: 1
---
# Middleware de cliente {#client-middleware}

Um **middleware de cliente** é uma função assíncrona que envolve as requisições e notificações que o seu `Client` envia. Use um para registrar em log, aprovar ou repetir cada chamada, incluindo as que um framework de agentes faz com o seu cliente.

Ele atua sobre mensagens MCP, então funciona do mesmo jeito em todos os transportes. Para definir cabeçalhos HTTP, veja **[Transportes do cliente](transports.md#bring-your-own-httpx2asyncclient)**. Para servidores, veja **[Middleware](../advanced/middleware.md)**.

!!! warning
    O middleware é **provisório**: pode mudar em uma versão minor da série 2.x.

## Enviando um ID de conversa em cada requisição {#sending-a-conversation-id-with-every-request}

Digamos que você queira que os logs do seu servidor mostrem de qual conversa veio cada requisição. Em vez de passar `meta=` em toda chamada, adicione o ID em um middleware:

```python title="client.py" hl_lines="12-14 18-19"
--8<-- "docs_src/client_middleware/tutorial001.py"
```

* `message.with_meta(...)` retorna uma cópia da mensagem com essas entradas de `_meta` definidas. Uma ferramenta (tool) no servidor lê essas entradas em `ctx.request_context.meta`.
* `call_next(message)` envia a mensagem e retorna o resultado como um `dict`. Se o servidor responder com um erro, `call_next` lança `MCPError`.
* O middleware enxerga as variáveis de contexto da tarefa que fez a chamada, então, em conversas concorrentes, cada uma envia o próprio ID.

O valor `None` remove uma entrada. Isso também vale para as entradas que o SDK adiciona, como um `traceparent` que você não quer enviar a um servidor de terceiros.

## Perguntando ao usuário antes de executar uma ferramenta {#asking-the-user-before-a-tool-runs}

Quando um modelo escolhe quais ferramentas chamar, o usuário deveria poder dizer não. Este middleware deixa as buscas passarem e pede confirmação para todas as outras ferramentas:

```python title="client.py" hl_lines="19-25 29"
--8<-- "docs_src/client_middleware/tutorial002.py"
```

```text
Run 'order_book' with {'title': 'Dune'}? [y/N]
```

* `message` traz o `method` e os `params`, com os nomes dos campos do jeito que trafegam no protocolo.
* Se o usuário recusar, `ask_first` não chama `call_next`, então o servidor nunca recebe a requisição. `call_tool` retorna o resultado de erro, que informa ao modelo o que aconteceu.
* Para deixar o usuário editar os argumentos, passe `dataclasses.replace(message, params=...)` para `call_next`.
* Cada rodada de uma [requisição com várias idas e voltas](../handlers/multi-round-trip.md) passa pelo middleware, então o usuário recebe a pergunta uma vez por rodada.

## Tentando de novo após um erro de rede {#retrying-after-a-network-error}

No Streamable HTTP, uma requisição pode falhar porque a conexão caiu ou foi recusada. Para reenviá-la, chame `call_next` de novo:

```python title="client.py" hl_lines="18-25 30"
--8<-- "docs_src/client_middleware/tutorial003.py"
```

* Passe [`keep_open_on_network_error=True`](index.md#network-errors). Sem isso, um erro de rede pode fechar o cliente inteiro antes que o middleware consiga tentar de novo.
* Reenvie apenas requisições que podem ser repetidas com segurança. O servidor pode ter executado a ferramenta antes de a conexão cair, então repetir `order_book` poderia encomendar dois livros.
* Não repita `subscriptions/listen`, porque o assinante não saberia que perdeu eventos.

O primeiro middleware da lista é o mais externo: é o primeiro a ver a requisição e o último a ver o resultado. Com `middleware=[ask_first, retry]`, uma nova tentativa não repete a pergunta ao usuário. **[Ordem dos middlewares](../advanced/extension-points.md#middleware-order)** lista todas as etapas.

## Cache {#caching}

Uma chamada atendida pelo **[cache](caching.md)** não executa nenhum middleware. Por isso, o cache fica desativado por padrão se você ou uma extensão adicionar qualquer middleware.

Para ativar o cache, passe `cache=CacheConfig()`. Isso é seguro com `retry`, mas não com um middleware que faz chamadas idênticas retornarem resultados diferentes. Se um deles adicionar o usuário atual, por exemplo, um usuário pode receber o resultado em cache de outro.

## Filtrando notificações do servidor {#filtering-notifications-from-the-server}

Para ler as notificações que o seu cliente *recebe*, use um **[callback](callbacks.md)**. Para alterá-las ou descartá-las antes que cheguem a qualquer callback, assinatura ou ao cache, adicione `NotificationFilter(fn)` à lista `middleware`.

`fn` é uma função `def` comum que recebe a `message`. Retorne a mensagem, ou uma cópia alterada, para entregá-la. Retorne `None` para descartá-la.

## Recapitulando {#recap}

* Um middleware de cliente é `async (message, call_next) -> result`, passado como `Client(middleware=[...])`.
* `message.with_meta(...)` adiciona, altera e remove entradas de `_meta`.
* Retorne seu próprio resultado para impedir o envio de uma requisição. Chame `call_next` de novo para repeti-la.
* Um cliente com middleware só usa cache se você passar um `CacheConfig`.
* `NotificationFilter(fn)` altera ou descarta notificações do servidor.
