---
translation:
  sections: [5594ce924bb2abd5, 3dbd3d5cbc2b9182, c22912d66c8373fc, a626adceabbeccf1, f50fa93a7896c526, b367f901200b7ce0, fc67a09466450745, ca2b3293fcca6284, 920e6f429a645f41]
  tool: 1
---
# Migrando do OAuthClientProvider {#migrating-from-oauthclientprovider}

O `OAuthClientProvider` e os outros provedores de `mcp.client.auth` estão obsoletos, e o **[`mcp.client.oauth`](oauth.md)** os substitui. Eles ainda funcionam, então você pode migrar uma parte da sua aplicação por vez.

| Se você usa | Substitua por |
| --- | --- |
| `OAuthClientProvider` em um script, CLI ou aplicação desktop | [`BrowserAuth`](#a-cli) |
| `OAuthClientProvider` em uma aplicação web | [`OAuthApp`](#a-web-application) |
| `ClientCredentialsOAuthProvider` | [`ClientCredentialsAuth`](#a-background-job) |
| `PrivateKeyJWTOAuthProvider` | [`ClientCredentialsAuth` com `assertion_provider`](#with-a-private-key) |
| `IdentityAssertionOAuthProvider` | [`OAuthApp` com `jwt_bearer`](#identity-assertion) |

Depois da substituição do `OAuthClientProvider`, cada usuário faz login mais uma vez, a menos que você [copie os tokens dele](#keeping-users-signed-in). Nos dois casos, termine excluindo os tokens que o seu `TokenStorage` salvou.

## Uma CLI {#a-cli}

Esta CLI faz buscas em uma loja de livros e salva os tokens do usuário entre as execuções:

```python title="cli.py (before)"
--8<-- "docs_src/oauth_migration/tutorial001.py"
```

Substitua o provedor e os dois handlers dele por **`BrowserAuth`**, e a sua classe de armazenamento por **`FileOAuthStore`**:

```python title="cli.py (after)" hl_lines="10-12"
--8<-- "docs_src/oauth_migration/tutorial002.py"
```

* O `BrowserAuth` abre o navegador e aguarda o redirecionamento. Se você escreveu um servidor de callback local, exclua-o.
* O `FileOAuthStore` criptografa os tokens. [A chave de criptografia](oauth.md#the-encryption-key) mostra como criar a chave e mantê-la no keychain do usuário.
* Se a sua CLI roda via SSH, você pode [continuar pedindo ao usuário que cole a URL](oauth-customising.md#your-own-sign-in-interface).

## Uma aplicação web {#a-web-application}

Este assistente de chat faz buscas na loja de livros para vários usuários. Substitua `Chat` pela classe de sessão da sua própria aplicação.

Com o `OAuthClientProvider`, a busca espera enquanto o usuário faz login, então o callback precisa chegar ao mesmo processo:

```python title="assistant.py (before)"
--8<-- "docs_src/oauth_migration/tutorial003.py"
```

Com o **`OAuthApp`**, a busca lança `AuthorizationRequiredError` em vez de esperar. Você envia o link e executa a busca de novo depois do callback:

```python title="assistant.py (after)" hl_lines="9-13 24 28-33 41-45 49-50"
--8<-- "docs_src/oauth_migration/tutorial004.py"
```

* Um único `OAuthApp` e um único armazenamento substituem o provedor e o `TokenStorage` que você tinha para cada usuário. Para manter os tokens no seu banco de dados, [escreva um `OAuthStore`](oauth-many-users.md#writing-a-store).
* Qualquer processo que compartilhe o armazenamento pode tratar o callback. O `data` que você passa para `start_authorization()` volta como `result.data`.
* `result.repeated` é verdadeiro se o usuário recarregar a página de callback. Verifique esse valor para que a ferramenta não rode duas vezes.
* A sua URI de redirecionamento agora precisa ter [`{issuer_hash}`](oauth.md#redirect-uris) no caminho. O SDK preenche esse trecho com um valor diferente para cada servidor de autorização, então declare-o como parâmetro de caminho na sua rota de callback.
* Mostre a URL de autorização como um link em vez de redirecionar para ela, porque é o servidor MCP que escolhe essa URL.

**[OAuth para vários usuários](oauth-many-users.md)** traz uma aplicação completa, incluindo as rotas.

## Um job em segundo plano {#a-background-job}

Este job noturno informa quais livros estão sem estoque. Ele tem ID de cliente e segredo próprios:

```python title="job.py (before)"
--8<-- "docs_src/oauth_migration/tutorial005.py"
```

Substitua o provedor por **`ClientCredentialsAuth`**, que mantém o token em memória:

```python title="job.py (after)" hl_lines="10-17"
--8<-- "docs_src/oauth_migration/tutorial006.py"
```

* `issuer` é a URL do servidor de autorização que forneceu o seu ID de cliente. `scopes` lista as permissões de que o seu job precisa, que o provedor antigo obtinha do servidor MCP.
* Se você passava `token_endpoint_auth_method`, remova-o. O SDK escolhe o método.
* O SDK solicita um token para `SERVER_URL`. Se o servidor MCP espera um token para outra URL, você recebe um `OAuthError`. Veja [quando passar `resource`](oauth.md#machine-to-machine).

### Com uma chave privada {#with-a-private-key}

O `ClientCredentialsAuth` também substitui o `PrivateKeyJWTOAuthProvider`. Passe o `assertion_provider` que você já tem em vez de um segredo:

```python title="auth.py" hl_lines="11"
--8<-- "docs_src/oauth_migration/tutorial007.py"
```

`SignedJWTParameters` e `static_assertion_provider` não estão obsoletos.

## Asserção de identidade {#identity-assertion}

Para a **[Asserção de identidade](identity-assertion.md)**, substitua o `IdentityAssertionOAuthProvider` por um `OAuthApp` que use o grant **`jwt_bearer`**:

```python title="auth.py" hl_lines="13-14 25-27"
--8<-- "docs_src/oauth_migration/tutorial008.py"
```

* `get_assertion` substitui o seu `assertion_provider`. Leia a audiência em `context.issuer` e o recurso em `context.resource`.
* Crie o `OAuthApp` uma única vez. Para cada usuário, passe `oauth.auth(SERVER_URL, user_id=...)` ao `Client` como `auth`.
* Liste todos os escopos de que você precisa, porque o SDK não adiciona os escopos que o servidor MCP pede.

## Outras opções {#other-options}

Algumas opções agora ficam em [`ServerSettings`](oauth-customising.md#settings-for-one-server). Passe essas opções para `BrowserAuth` ou `OAuthApp` como `server_settings={SERVER_URL: ServerSettings(...)}`.

| Se você usa | Substitua por |
| --- | --- |
| Um ID de cliente que você registrou manualmente e retorna em `get_client_info()` | [`ServerSettings(client=...)`](oauth.md#a-pre-registered-client) |
| `client_metadata_url` | [O mesmo argumento](oauth.md#a-client-id-metadata-document), que só é usado se o servidor de autorização tiver suporte a `iss` |
| `redirect_uris` | `redirect_uri`, com [`{issuer_hash}`](oauth.md#redirect-uris) no caminho |
| `scope="read write"` | `ServerSettings(scopes=["read", "write"])` |
| Outros campos de `OAuthClientMetadata`, como `logo_uri` | `registration_params={"logo_uri": ...}` |
| `select_scopes` | [`OAuthSteps.select_scopes`](oauth-customising.md#changing-a-step) |
| `generate_state` | `start_authorization(data=...)` |
| `validate_resource_url` | `ServerSettings(resource=...)` |
| Uma subclasse de `OAuthClientProvider` | [Uma subclasse de `OAuthSteps`](oauth-customising.md#changing-a-step) |

## Antes de fazer o deploy {#before-you-deploy}

* **Registre a sua nova URI de redirecionamento.** Se você [registrou o seu cliente manualmente](oauth.md#a-pre-registered-client) ou publica um [Client ID Metadata Document](oauth.md#a-client-id-metadata-document), adicione a nova URI lá. Se não puder mudar a URI, veja [Uma URI de redirecionamento fixa](oauth.md#a-fixed-redirect-uri).
* **Passe as suas configurações de proxy e TLS.** As requisições OAuth agora usam um cliente HTTP separado. Configure-o com `http_client_factory=lambda: httpx2.AsyncClient(...)`.
* **Capture [`OAuthError`](oauth.md#handling-errors).** Ele substitui o `OAuthFlowError` e as exceções do `httpx2` que as requisições OAuth lançavam.
* **Reconecte depois de um [`SessionNotFoundError`](oauth.md#handling-errors).** Com o registro dinâmico de clientes, fazer login de novo agora pode mudar o seu ID de cliente, por exemplo, para adicionar um escopo. Isso pode encerrar uma sessão aberta da era 2025.
* **Verifique se há URLs `http://`.** Exceto em um endereço de loopback como `localhost`, elas precisam de `allow_insecure_http=True` em `ServerSettings` ou `ClientCredentialsAuth`. Para um servidor de autorização `http://`, defina também `issuer`.
* **Teste o login em cada servidor MCP.** O SDK recusa um servidor de autorização que [não anuncia suporte a PKCE](oauth-customising.md#servers-that-dont-advertise-pkce).

## Mantendo os usuários autenticados {#keeping-users-signed-in}

Se você confia no servidor MCP e sabe qual servidor de autorização emitiu os seus tokens salvos, pode copiá-los para o novo armazenamento com **`set_tokens`**. Caso contrário, por exemplo, se os usuários adicionam os próprios servidores MCP, deixe que eles façam login de novo.

```python title="migrate.py" hl_lines="4 29"
--8<-- "docs_src/oauth_migration/tutorial009.py"
```

* Chame `copy_tokens` uma vez para cada usuário e servidor MCP. Para obter `auth`, chame `.for_server(url)` no seu `BrowserAuth` ou `.auth(url, user_id=...)` no seu `OAuthApp`.
* `ISSUER` é o servidor de autorização que emitiu os tokens. Defina você mesmo esse valor em vez de lê-lo de `discovery`, para que `set_tokens` lance `OAuthError` se o servidor MCP agora usar outro. O exemplo ignora tokens e clientes que foram salvos com outro emissor.
* O exemplo é para um cliente registrado dinamicamente. Se o seu cliente está em `ServerSettings`, omita `client`.
* `overwrite=False` mantém os tokens que já estiverem no novo armazenamento.

Pode ser que um refresh token funcione uma única vez, então pare de usar o provedor antigo antes de copiar os tokens dele e, depois, exclua a cópia antiga.

## Recapitulando {#recap}

* Use `BrowserAuth` para um usuário, `OAuthApp` para vários usuários e `ClientCredentialsAuth` para um job ou serviço.
* Uma aplicação web captura `AuthorizationRequiredError` em vez de esperar pelo callback.
* A sua URI de redirecionamento muda, então atualize-a em todos os lugares em que você a registrou.
* Os usuários fazem login mais uma vez, a menos que você copie os tokens deles com `set_tokens`.
