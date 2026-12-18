---
translation:
  sections: [3915ee81a7a7cafa, 42288e2fbd9043b3, d42ec9bbba09d71b, 82cfd88f5a321655]
  tool: 1
---
# Pontos de extensão {#extension-points}

Um **ponto de extensão** é uma API pública que permite a um pacote separado adicionar comportamento a um cliente ou a um
servidor. A [SEP-3371](https://github.com/modelcontextprotocol/modelcontextprotocol/pull/3371) define
três: registro, métodos personalizados e middleware.

O SDK implementa a SEP-3371 tanto no papel de cliente quanto no de servidor, com
[algumas diferenças](#differences-from-the-sep). Para ver exemplos, consulte **[Usando extensões](extensions.md)** e
**[Escrevendo uma extensão](writing-extensions.md)**.

| | Servidor | Cliente |
| --- | --- | --- |
| **Registro** | | |
| Habilitar uma extensão | `MCPServer(extensions=...)`, `apply_extensions()` | `Client(extensions=...)` |
| Declarar a capacidade dela | `identifier`, `settings()` | `identifier`, `settings()` |
| Declarar dependências | `requires_extensions`, `requires_capabilities` | `requires_extensions`, `requires_capabilities` |
| Listar as extensões registradas | `server.extensions`, `on_extensions_registered()` | `client.extensions`, `on_extensions_registered()` |
| Ler as capacidades do outro lado | `client_capabilities` em `ctx.session` | `client.server_capabilities` |
| **Métodos personalizados** | | |
| Tratar | `Method.server_binding()` em `methods()`, `Server.add_method()` | `Method.client_binding()` em `notifications()` |
| Enviar | `ctx.session.notify()` | `client.request()`, `client.notify()` |
| **Middleware** | | |
| Adicionar a partir de uma aplicação | `MCPServer(middleware=...)`, `server.middleware` | `Client(middleware=...)` |
| Adicionar a partir de uma extensão | `middleware_layers()` | `middleware_layers()` |
| Envolver as mensagens do cliente | `MethodMiddleware`, `async (ctx, call_next)` | `async (message, call_next)` |
| Envolver as notificações do servidor | `OutgoingMiddleware` | `NotificationFilter` |

## APIs provisórias {#provisional-apis}

Uma API **provisória** pode mudar em uma versão menor da série 2.x. O middleware é provisório. Estas APIs também são
provisórias até que a SEP-3371 tenha o status Final:

* `Method`, `client.request()`, `client.notify()`, `ctx.session.notify()` e qualquer outra chamada que receba um
  `Method`.
* `apply_extensions`, `ResourceProvider`, `MCPServer.extensions`, `ctx.extension_state()`, `ctx.with_meta()`
  e `client.extension()`.
* `extension_lifespan`, `requires_extensions`, `requires_capabilities` e `on_extensions_registered` de uma extensão.

Algumas delas têm uma alternativa estável:

| Para | Use |
| --- | --- |
| Tratar uma requisição personalizada | `MethodBinding(name, params_type, handler)`, retornado por `methods()` |
| Enviar uma requisição personalizada | `client.session.send_request()` com uma subclasse de `Request` |
| Tratar uma notificação personalizada no cliente | Um `NotificationBinding`, retornado por `notifications()` |
| Executar código antes e depois de uma chamada de ferramenta no servidor | Uma sobrescrita de `Extension.intercept_tool_call()` |

## Ordem dos middlewares {#middleware-order}

Nos dois lados, os middlewares da aplicação rodam primeiro, na ordem da lista. Os middlewares de cada extensão
vêm em seguida, na ordem de `extensions=[...]` e depois na ordem da lista da própria extensão. Resultados, erros e
notificações do servidor passam por eles na ordem inversa. As dependências não afetam a ordem.

Quando o cliente envia uma requisição:

1. O cliente verifica seu cache, serializa os parâmetros e adiciona suas próprias entradas de `_meta`, incluindo
   o contexto de rastreamento.
2. Os middlewares da aplicação rodam.
3. Os middlewares das extensões rodam.
4. O cliente adiciona o ID da requisição, o token de progresso e os cabeçalhos HTTP, e envia a requisição.
5. O resultado volta pelos middlewares, e depois o cliente o valida.

Quando o servidor recebe uma requisição:

1. O transporte verifica a autorização e faz o parse da mensagem JSON-RPC.
2. Os middlewares nativos do SDK rodam, e depois os da aplicação.
3. O servidor encontra o handler e valida os parâmetros.
4. Os middlewares das extensões rodam.
5. Os hooks `intercept_tool_call` ou os provedores de recursos rodam, e depois o handler.
6. O resultado volta pelos middlewares das extensões. Em seguida, o servidor valida e
   serializa esse resultado e o devolve pelos middlewares da aplicação.

Para executar seu próprio middleware entre duas extensões, crie uma subclasse da primeira extensão e retorne
`[*super().middleware_layers(), your_middleware]` em `middleware_layers()`.

As mensagens no stream de resposta de uma mesma requisição mantêm a ordem. O servidor trata requisições
e notificações distintas de forma concorrente, então os handlers delas podem começar em qualquer ordem.

## Diferenças em relação à SEP {#differences-from-the-sep}

Estas são as diferenças com mais chance de afetar sua extensão:

* Se um nome de ferramenta ou URI de recurso já estiver registrado, o `MCPServer` emite um aviso no log e mantém o
  primeiro, em vez de lançar um erro. Use um prefixo nas suas ferramentas e nos seus recursos.
* Um `NotificationFilter` é síncrono e não tem `call_next`. Para aguardar algo com `await` quando uma notificação
  personalizada chegar, use `Method.client_binding()`.
* O middleware do cliente não vê a notificação `notifications/cancelled` que o SDK envia. Para fazer a limpeza depois de uma
  requisição cancelada, coloque `call_next` em um `try`/`finally`.
* Nas requisições e nos resultados do núcleo do protocolo, o SDK descarta as entradas de `_meta` cujo valor é `null`. Trate uma entrada
  ausente e `null` da mesma forma.
