---
translation:
  sections: [9b3d13d43c5f9d2e, 48cac35269e1efdf, 45d6d76a0e8431c1, 8aeed5c49bd91c90, fa102601892d12ba, 115c93b2aec8c2ef, e8bb927474522468, 142a320bcea5ae57]
  tool: 1
---
# Personalizando o OAuth {#customising-oauth}

[`BrowserAuth`](oauth.md) e [`OAuthApp`](oauth-many-users.md) descobrem o que precisam a partir do servidor MCP, então a maioria dos servidores dispensa configuração.

Quando precisar de algo diferente, você pode alterar as configurações de um servidor, a forma como o usuário faz login ou qualquer etapa do fluxo.

## Configurações para um servidor {#settings-for-one-server}

Passe **`server_settings`**, um mapeamento da URL exata de um servidor MCP para o `ServerSettings` dele:

```python title="client.py" hl_lines="8-9"
--8<-- "docs_src/oauth_customising/tutorial001.py"
```

* `scopes` substitui os escopos que o servidor MCP sugere. Inclua o escopo `offline_access` se o servidor de autorização precisar dele para emitir um refresh token, que mantém o usuário conectado. Se o servidor MCP informar que uma requisição precisa de mais escopos, o SDK solicita esses também.
* `authorization_params` adiciona parâmetros à URL de autorização, e `None` remove um parâmetro. Por exemplo, o SDK envia `prompt=consent` quando solicita `offline_access`. Se apenas um administrador puder dar o consentimento, remova esse parâmetro com `{"prompt": None}`.
* Os servidores que não estão no mapeamento usam os valores padrão.

[`ServerSettings`](../api/mcp/client/oauth/index.md#mcp.client.oauth.ServerSettings) tem mais campos, incluindo um [cliente pré-registrado](oauth.md#a-pre-registered-client).

Se as suas configurações estiverem em um banco de dados, passe uma função assíncrona em vez de um mapeamento. Ela recebe um `AuthContext` com `server_url` e `user_id` e retorna um `ServerSettings`, ou `None` para usar os valores padrão. O SDK chama essa função a cada requisição, então cuide para que ela seja rápida.

O SDK confia nas configurações que você retorna. Se os clientes do seu produto informam as próprias configurações, consulte a referência de `ServerSettings` para saber quais campos eles podem preencher com segurança.

## Servidores que não anunciam PKCE {#servers-that-dont-advertise-pkce}

O **PKCE** garante que apenas a aplicação que iniciou um login possa concluí-lo. A especificação do MCP exige que os clientes recusem um servidor de autorização cujos metadados não listem o PKCE, por isso o SDK lança um `OAuthError` dizendo que o servidor "does not advertise PKCE with S256".

Alguns servidores de autorização têm suporte a PKCE, mas não o listam. Para esses, defina **`assume_pkce_support`**:

```python title="client.py" hl_lines="5"
--8<-- "docs_src/oauth_customising/tutorial006.py"
```

O Microsoft Entra ID precisa dessa configuração se a URL do emissor terminar em `/v2.0`.

!!! warning
    Defina essa opção apenas se a documentação do servidor de autorização disser que ele tem suporte a PKCE com `S256`. O SDK
    sempre envia os parâmetros do PKCE, mas não tem como saber quando um servidor os ignora.

## Sua própria interface de login {#your-own-sign-in-interface}

Uma CLI rodando via SSH não tem navegador para abrir. Para usar sua própria interface de login, passe um **`authorization_handler`** para o `OAuthApp`:

```python title="client.py" hl_lines="9-13 21"
--8<-- "docs_src/oauth_customising/tutorial002.py"
```

Quando uma requisição precisa da autorização do usuário, o SDK chama o seu handler em vez de lançar `AuthorizationRequiredError`. Ele reenvia a requisição quando o handler retorna.

* `auth` é o objeto que você passou para `Client`.
* `challenge` é o cabeçalho `WWW-Authenticate` do servidor MCP já interpretado, que indica do que a requisição precisa, ou `None`. Passe-o para `start_authorization()`.
* `finish_authorization()` recebe a URL para a qual o navegador foi redirecionado. Não há nada escutando na porta 3030, então a página não carrega, e o usuário copia a URL da barra de endereços.
* Com apenas um usuário, `user_id` pode ser qualquer nome fixo. Para compartilhar tokens com um `BrowserAuth`, use `"local"` e o mesmo armazenamento.

Em uma aplicação desktop, o seu handler pode mostrar uma caixa de diálogo e depois aguardar a função `authorize_in_browser(auth, challenge)` do SDK. Ela executa o fluxo inteiro no navegador do próprio usuário, como o `BrowserAuth` faz. Alguns servidores de autorização bloqueiam o login a partir de um navegador embutido em uma aplicação.

## Trocando um JWT por um token {#exchanging-a-jwt-for-a-token}

Se a sua plataforma já fornece um JWT assinado à sua carga de trabalho, você pode trocá-lo por um token de acesso com o **grant JWT bearer** ([RFC 7523](https://datatracker.ietf.org/doc/html/rfc7523)). Ninguém precisa fazer login:

```python title="client.py" hl_lines="11-13 17"
--8<-- "docs_src/oauth_customising/tutorial003.py"
```

`grant=jwt_bearer(read_jwt)` substitui o login. Sempre que precisa de um novo token de acesso, o SDK chama `read_jwt` e envia o JWT para `issuer`. Não há usuário, então `user_id` pode ser qualquer nome fixo.

A **[asserção de identidade](identity-assertion.md)** usa o mesmo grant. Nesse caso, defina `client` como o seu `RegisteredClient` e faça a sua função retornar o JWT (um ID-JAG) que o seu provedor de identidade emite para `context.user_id`, `context.issuer` e `context.resource`.

## Alterando uma etapa {#changing-a-step}

**`OAuthSteps`** tem um método para cada etapa do fluxo. Sobrescreva os que você quer alterar e passe uma instância como `steps`:

```python title="client.py" hl_lines="5-8 12"
--8<-- "docs_src/oauth_customising/tutorial004.py"
```

`super().select_scopes()` retorna os escopos que o SDK solicitaria, e `discovery` é o resultado da etapa `discover`. Esse método sobrescrito sempre solicita `books:read`, permite mais dois escopos e deixa de fora todos os outros, como `billing:admin`. Se você retornar uma lista vazia, o servidor de autorização usa os escopos padrão dele.

| Método | O que faz |
| --- | --- |
| `discover` | Encontra o servidor de autorização e seus endpoints. |
| `select_scopes` | Escolhe os escopos a solicitar. |
| `get_client` | Escolhe ou registra o cliente. |
| `start_authorization` | Monta a URL de autorização. |
| `finish_authorization` | Valida o callback e troca o código dele por tokens. |
| `refresh` | Troca o refresh token por novos tokens. |
| `request_tokens` | Obtém tokens com um grant que dispensa login. |
| `revoke` | Revoga tokens. |

Uma única instância atende a todos os usuários e servidores MCP. `ctx.user_id` e `ctx.server_url` indicam a qual usuário e servidor uma chamada se refere.

## Chamando as etapas por conta própria {#calling-the-steps-yourself}

As etapas não armazenam nada. Se você já tem um sistema que armazena e renova tokens, dispense o `OAuthApp` e chame as etapas diretamente:

```python title="tokens.py" hl_lines="12-15 19 23"
--8<-- "docs_src/oauth_customising/tutorial005.py"
```

`PendingAuthorization` e `Tokens` são modelos Pydantic, então você pode salvá-los com `model_dump_json()` e carregá-los com `model_validate_json()`. O resto é com você:

* Mostre ao usuário um link para `pending.url` e mantenha o objeto `pending` em si no seu servidor. Use-o uma única vez, e apenas para a sessão do navegador que o iniciou.
* Pode ser que um refresh token só funcione uma vez, então mantenha um lock desde o momento em que carregar os tokens até terminar de salvar os novos.
* Passe `tokens.access_token` para `Client` com [`BearerAuth`](oauth.md#a-token-you-already-have).

## Recapitulando {#recap}

* `ServerSettings` configura um servidor MCP. Passe um mapeamento ou uma função assíncrona como `server_settings`.
* `authorization_handler` faz o login do usuário com a sua própria interface enquanto a requisição espera.
* `grant=jwt_bearer(...)` troca um JWT por um token de acesso.
* Crie uma subclasse de `OAuthSteps` para alterar uma etapa ou chame os métodos dessa classe para gerenciar os tokens por conta própria.
