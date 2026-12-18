---
translation:
  sections: [0eaf37e097c20322, a6f7c72e30945644, ff99fab46ad6ec90, 6fd69059c55b635a, d48f63011585c294, a49f73607ba7d060]
  tool: 1
---
# OAuth para muitos usuários {#oauth-for-many-users}

Uma aplicação web se conecta a servidores MCP em nome de muitas pessoas, e cada uma delas tem seus próprios tokens.

O **`OAuthApp`** obtém, armazena e renova esses tokens. Você cria um só e o usa para todos os usuários e todos os servidores MCP.

Para um script ou uma CLI com um único usuário, veja **[OAuth](oauth.md)**.

## Uma aplicação web {#a-web-application}

Sua aplicação precisa de duas rotas. Neste exemplo, `tools` chama o servidor MCP ou retorna um link se o usuário precisar autorizar antes. `callback` é para onde o navegador dele volta depois.

O exemplo usa Starlette, mas o `OAuthApp` não depende de nenhum framework web. Substitua `signed_in` pelas sessões da sua própria aplicação.

```python title="app.py" hl_lines="15-19 31 35-37 44"
--8<-- "docs_src/oauth_many_users/tutorial001.py"
```

1. `oauth.auth()` retorna um **`UserAuth`**, que envia o token de acesso de um único usuário a um único servidor MCP. Dê a cada usuário um `Client` próprio.
2. Se o usuário não tiver tokens utilizáveis ou precisar de mais escopos, a requisição lança `AuthorizationRequiredError`.
3. `error.start_authorization()` retorna um objeto com a `url` em que o usuário aprova sua aplicação. A URL funciona uma única vez e expira após 30 minutos. Mostre-a como um link ou faça seu frontend abri-la. **Não responda com um redirecionamento para ela.** Quem escolhe a URL é o servidor MCP, então sua rota seria um [redirecionamento aberto](https://datatracker.ietf.org/doc/html/rfc9700#section-4.11.1).
4. O servidor de autorização envia o navegador para a sua `redirect_uri`, com [`{issuer_hash}`](oauth.md#redirect-uris) preenchido. Lá, `finish_authorization()` obtém os tokens e os armazena.

`data` é um dicionário opcional com seus próprios valores JSON, que você recebe de volta em `result.data`. O exemplo o usa para lembrar para qual página voltar.

Nenhuma requisição ou tarefa precisa continuar rodando enquanto o usuário faz login. A autorização pendente fica no **armazenamento**, então qualquer processo que compartilhe esse armazenamento pode tratar o callback. Use a mesma [chave de criptografia](oauth.md#the-encryption-key) em todos os processos.

!!! warning
    Obtenha `user_id` e `session_id` da sua própria sessão, nunca da URL. O SDK usa esses valores
    para verificar se o navegador que está concluindo a autorização é aquele que a iniciou.

O `OAuthApp` aceita os mesmos `client_metadata_url` e `server_settings` que o `BrowserAuth`. Veja [Obtendo um ID de cliente](oauth.md#getting-a-client-id) e, para as outras exceções, [Tratando erros](oauth.md#handling-errors).

## Conectando e desconectando {#connecting-and-disconnecting}

Uma página de configurações costuma ter um botão para cada servidor MCP. O `UserAuth` que `oauth.auth()` retorna tem métodos para mostrar o status, conectar e desconectar:

```python title="settings.py" hl_lines="7 12 17"
--8<-- "docs_src/oauth_many_users/tutorial002.py"
```

* `status()` apenas lê o armazenamento, por isso não tem como saber que um token foi revogado até que uma renovação falhe. `"expired"` significa que não é possível renovar os tokens e que o usuário precisa autorizar de novo.
* `start_authorization()` inicia o fluxo sem esperar que uma requisição falhe. Retorne a URL resultante para a página em vez de redirecionar. O navegador volta para a mesma rota de callback.
* `delete_tokens()` exclui os tokens e pede ao servidor de autorização que os revogue.

Quando uma requisição precisa de mais escopos, o servidor MCP os lista em um **desafio**, que o SDK não armazena. Para solicitar esses escopos mais tarde por um botão Reconectar, salve no seu servidor o `challenge` (um modelo Pydantic) do `AuthorizationRequiredError` e chame `auth.start_authorization(challenge, session_id=...)`.

Se um usuário tiver várias contas em um mesmo servidor MCP, dê um rótulo a cada uma: `oauth.auth(url, user_id=user_id, account="work")`. Cada conta tem seus próprios tokens.

## Implementando um armazenamento {#writing-a-store}

O `FileOAuthStore` funciona para processos em uma única máquina. Com várias máquinas, mantenha os tokens no seu banco de dados.

Um **`OAuthStore`** é um armazenamento chave-valor para strings. Escreva uma classe com estes dois métodos assíncronos e passe uma instância em `store=`:

* `get(key)` retorna o valor mais recente, ou `None` se ele não existir ou tiver expirado. Não leia esse valor de um cache nem de uma réplica.
* `compare_and_set(key, expected, value, ttl)` grava `value` apenas nos casos em que `get` retornaria `expected`, e o retorno indica se a gravação aconteceu. Um `value` igual a `None` exclui a chave. `ttl` é o número de segundos até ela expirar, ou `None` se ela nunca expira.

Este exemplo mantém os valores em uma tabela SQL, identificados por `str(key)`. Você fornece `fetch_value`, uma função que executa uma instrução com sua biblioteca de banco de dados, faz commit e retorna o único valor do resultado, ou `None`:

```python title="store.py" hl_lines="27 30"
--8<-- "docs_src/oauth_many_users/tutorial003.py"
```

A comparação e a gravação precisam formar uma operação **atômica**, para que apenas um processo por vez renove os tokens de um usuário. O exemplo só grava se a linha não tiver mudado desde a leitura.

Os valores contêm tokens, e o SDK os passa ao seu armazenamento sem criptografia, por isso o exemplo os criptografa. Crie a chave de criptografia uma única vez com `Fernet.generate_key()` e use a mesma chave em todos os processos. Criptografar o mesmo valor duas vezes gera resultados diferentes, então compare `expected` com o valor descriptografado.

Exclua as linhas expiradas de tempos em tempos.

## Servidores em que você não confia {#servers-you-dont-trust}

Se os usuários podem adicionar os próprios servidores MCP, esses servidores decidem para quais URLs sua aplicação faz requisições. Envie essas requisições por um **proxy de saída** que bloqueie endereços privados:

```python title="app.py" hl_lines="16 22"
--8<-- "docs_src/oauth_many_users/tutorial004.py"
```

Configure o proxy nos dois clientes HTTP: o `OAuthApp` usa um para as requisições OAuth, e o transporte usa o outro para as requisições MCP.

Um proxy não limita quais tokens um servidor pode pedir. Para isso, veja [O que o servidor MCP escolhe](oauth.md#what-the-mcp-server-chooses).

## Recapitulando {#recap}

* Crie um único `OAuthApp` e chame `oauth.auth(url, user_id=...)` para cada usuário e servidor MCP.
* Capture `AuthorizationRequiredError` e mostre ao usuário um link para a URL obtida com `start_authorization()`.
* Chame `finish_authorization()` na sua URI de redirecionamento, com o usuário e a sessão do seu próprio sistema de login.
* `status()` informa se um usuário está conectado, e `delete_tokens()` o desconecta.
* Um armazenamento precisa de dois métodos: `get` e um `compare_and_set` atômico.
* Se os usuários adicionam os próprios servidores, use um proxy de saída.

Para configurações que variam por servidor ou por cliente do seu produto, veja **[Personalizando o OAuth](oauth-customising.md)**.
