---
translation:
  sections: [250244bd99956dd0, 17baf110c2a74b9f, f32a14a47df5f5d1, 69317aad2e630b7d, 418dff7bf30b8c2a, 181a6bc60dfc8144, 13bd03950c0a212b, 4805db0d6c48fb0b]
  tool: 1
---
# OAuth {#oauth}

Um servidor MCP protegido responde `401 Unauthorized` até você enviar um **token de acesso**.

Passe `auth=` para o `Client` e o SDK cuida do token para você. O que passar depende do que você está construindo:

| Você tem | Use |
| --- | --- |
| Um script, uma CLI ou uma aplicação desktop, com uma pessoa para fazer login | [`BrowserAuth`](#signing-in-with-a-browser) |
| Um serviço com credenciais próprias | [`ClientCredentialsAuth`](#machine-to-machine) |
| Um token obtido em outro lugar | [`BearerAuth`](#a-token-you-already-have) |
| Uma aplicação web com muitos usuários | [`OAuthApp`](oauth-many-users.md) |

Esta página trata do lado do cliente. Para proteger seu próprio servidor, veja **[Autorização](../run/authorization.md)**.

## Fazendo login pelo navegador {#signing-in-with-a-browser}

```python title="client.py" hl_lines="8-9"
--8<-- "docs_src/oauth/tutorial001.py"
```

`"Bookshop Agent"` é o nome da sua aplicação, que o usuário pode ver ao aprová-la.

Quando o servidor MCP responde `401`, o `BrowserAuth`:

1. Descobre o **servidor de autorização**, que emite tokens para esse servidor MCP.
2. Registra sua aplicação nele.
3. Abre o navegador do usuário e aguarda a aprovação em uma porta local.
4. Obtém os tokens e envia sua requisição de novo.

Depois disso, ele renova o token de acesso quando necessário. O navegador abre de novo se não for mais possível renovar os tokens ou se uma requisição precisar de mais **escopos** (permissões, como `books:read`). Se o usuário já tiver feito login nesse servidor MCP cinco vezes nos últimos cinco minutos, a requisição lança `OAuthError` em vez disso.

!!! tip
    O `Client` só aceita `auth=` com uma URL. Se você
    [usa seu próprio cliente HTTP](transports.md#bring-your-own-httpx2asyncclient), passe o mesmo
    objeto para esse cliente: `httpx2.AsyncClient(auth=auth)`. As requisições OAuth usam um cliente HTTP
    separado, então, se precisar de um proxy ou de uma CA privada, passe também
    `http_client_factory=lambda: httpx2.AsyncClient(...)` para o `BrowserAuth`.

### Mantendo o login {#staying-signed-in}

Por padrão, os tokens ficam em memória, então o usuário faz login a cada execução. Para mantê-los entre execuções, passe um **armazenamento**:

```python title="client.py" hl_lines="8-9 19"
--8<-- "docs_src/oauth/tutorial002.py"
```

* O `FileOAuthStore` criptografa os tokens e os mantém em um arquivo nesse diretório. Vários processos podem compartilhá-lo.
* Cada URL de servidor MCP tem seus próprios tokens, então um único `BrowserAuth` basta para todos os seus servidores.
* `for_server()` retorna um objeto que gerencia os tokens de um servidor. O método `authorize()` desse objeto faz o login do usuário na hora. Já o `delete_tokens()` exclui os tokens e pede ao servidor de autorização que os revogue.

Para manter os tokens em outro lugar, [escreva seu próprio armazenamento](oauth-many-users.md#writing-a-store).

### A chave de criptografia {#the-encryption-key}

Gere a chave uma única vez com `secrets.token_hex(32)` e mantenha-a fora do seu código e do diretório do armazenamento. Em um servidor ou contêiner, leia a chave com `os.environ[...]`. Não use `os.environ.get()`, porque `None` desativa a criptografia.

Em uma CLI ou aplicação desktop, gere a chave na primeira execução e mantenha-a no keychain do sistema operacional. Este exemplo usa o pacote [`keyring`](https://pypi.org/project/keyring/), que você instala à parte:

```python title="store.py"
import secrets

import keyring

from mcp.client.oauth import FileOAuthStore

key = keyring.get_password("bookshop", "store-key")
if key is None:
    key = secrets.token_hex(32)
    keyring.set_password("bookshop", "store-key", key)

store = FileOAuthStore("~/.bookshop", encryption_key=key)
```

O `keyring` lança um erro em máquinas sem keychain, então use uma variável de ambiente nelas.

Se você adicionar, trocar ou perder a chave, os usuários fazem login de novo. Exclua o arquivo antigo, porque o armazenamento não consegue ler nem revogar os tokens que estão nele.

Para armazenar os tokens sem criptografia, passe `encryption_key=None`. Nesse caso, qualquer pessoa com uma cópia do arquivo pode usá-los.

## Obtendo um ID de cliente {#getting-a-client-id}

Um servidor de autorização reconhece sua aplicação pelo **ID de cliente**. Por padrão, o SDK pede um no primeiro login do usuário, com o Dynamic Client Registration (registro dinâmico de clientes). Isso não exige configuração, mas nem todo servidor de autorização permite, então existem outras duas formas: publicar um [Client ID Metadata Document](#a-client-id-metadata-document) ou [fazer o registro manualmente](#a-pre-registered-client). Nas duas, você precisa saber qual é sua URI de redirecionamento.

### URIs de redirecionamento {#redirect-uris}

Depois que o usuário aprova, o servidor de autorização envia o navegador dele para sua **URI de redirecionamento** com um código, que o SDK troca por tokens. O SDK precisa saber qual servidor de autorização emitiu o código, para enviá-lo apenas a esse servidor ([RFC 9700](https://datatracker.ietf.org/doc/html/rfc9700#section-4.4.2)).

É por isso que uma `redirect_uri` precisa do placeholder **`{issuer_hash}`** no caminho. O SDK o substitui por um hash do **emissor**, que é a URL que identifica o servidor de autorização. Por padrão, o `BrowserAuth` usa `http://127.0.0.1/{issuer_hash}/callback` em uma porta livre.

### Um Client ID Metadata Document {#a-client-id-metadata-document}

A especificação do MCP recomenda esta forma e marca o Dynamic Client Registration como obsoleto. Você publica um documento JSON sobre sua aplicação em uma URL HTTPS, e essa URL é seu ID de cliente:

```json title="https://app.example.com/client.json"
{
  "client_id": "https://app.example.com/client.json",
  "client_name": "Bookshop Agent",
  "application_type": "native",
  "redirect_uris": ["http://127.0.0.1/cimd/callback"],
  "grant_types": ["authorization_code", "refresh_token"],
  "token_endpoint_auth_method": "none"
}
```

Em `redirect_uris`, escreva `cimd` no lugar de `{issuer_hash}`. Todos os servidores de autorização redirecionam para essa mesma URI, então cada um precisa se identificar adicionando um parâmetro `iss` ([RFC 9207](https://datatracker.ietf.org/doc/html/rfc9207)).

Passe a URL do documento como `client_metadata_url`:

```python title="client.py" hl_lines="8"
--8<-- "docs_src/oauth/tutorial003.py"
```

O SDK usa essa URL com os servidores de autorização que têm suporte a Client ID Metadata Documents e ao parâmetro `iss`, e faz o registro dinâmico nos demais.

### Um cliente pré-registrado {#a-pre-registered-client}

Alguns servidores de autorização exigem que você registre sua aplicação manualmente. Informe a eles sua URI de redirecionamento com o hash preenchido. **`issuer_hash()`** retorna o hash:

```python
from mcp.client.oauth import issuer_hash

value = issuer_hash("https://auth.example.com")
print(f"http://127.0.0.1:3030/{value}/callback")
```

Depois, coloque o ID de cliente que você recebeu em um **`ServerSettings`**, que reúne suas opções para um servidor MCP:

```python title="client.py" hl_lines="9-13"
--8<-- "docs_src/oauth/tutorial004.py"
```

* `issuer` é o servidor de autorização em que você fez o registro. Se o servidor MCP usar outro, você recebe um `OAuthError`.
* `redirect_uri` é a que você registrou, com o hash escrito como `{issuer_hash}`. O `BrowserAuth` escuta nesse endereço em vez de escolher uma porta livre.
* Se você recebeu um segredo, adicione `client_secret=` ao `RegisteredClient`, e também `token_endpoint_auth_method=`, se souber qual é.

### Uma URI de redirecionamento fixa {#a-fixed-redirect-uri}

Se você não puder alterar uma URI que já registrou, ou se o servidor de autorização só permitir certos caminhos, defina `redirect_uri` e **`allow_fixed_redirect_uri=True`** no `ServerSettings` desse servidor MCP. Essa opção também permite que o SDK use seu Client ID Metadata Document com um servidor de autorização sem suporte a `iss`. Ative-a apenas para um servidor MCP em que você confia, porque o SDK pode não conseguir identificar qual servidor de autorização emitiu um código.

## Máquina a máquina {#machine-to-machine}

Um job noturno não tem ninguém para fazer login. Ele usa o grant **client credentials**, com ID de cliente e segredo próprios:

```python title="client.py" hl_lines="10-16"
--8<-- "docs_src/oauth/tutorial005.py"
```

`issuer` é o servidor de autorização que forneceu essas credenciais a você. O SDK obtém dele um token de acesso, mesmo que o servidor MCP liste outro servidor de autorização, e substitui o token quando ele expira.

Se seu cliente tem uma chave privada em vez de um segredo, [passe `assertion_provider`](oauth-migration.md#with-a-private-key).

Crie um `ClientCredentialsAuth` para cada servidor MCP e liste apenas os `scopes` de que ele precisa. O SDK não adiciona os escopos que o servidor MCP pede, porque não há usuário para aprová-los.

O **recurso** de um token é a URL em que ele é válido. O SDK solicita um token apenas para a URL do servidor MCP. Se os metadados do servidor indicarem outro recurso, como a origem dele (`https://mcp.example.com`), você recebe um `OAuthError`. Se ninguém mais roda um servidor nessa origem, você pode passá-la como `resource=`.

## Um token que você já tem {#a-token-you-already-have}

Para uma chave de API ou um token de acesso pessoal, use `BearerAuth`:

```python title="client.py" hl_lines="8"
--8<-- "docs_src/oauth/tutorial006.py"
```

Ele envia `Authorization: Bearer <token>` em todas as requisições e lança `AuthorizationRequiredError` se o servidor rejeitar o token. A URL precisa usar HTTPS ou um endereço de loopback, a menos que você passe `allow_insecure_http=True`.

Se o token muda com o tempo, passe uma função assíncrona que o retorne. O SDK chama a função antes de cada requisição.

## Tratando erros {#handling-errors}

Quando a autorização falha, você recebe um **`OAuthError`**. Um `except` simples o captura, dentro ou fora de `async with Client(...)`:

```python title="client.py" hl_lines="10-11"
--8<-- "docs_src/oauth/tutorial007.py"
```

`error.reason` é um nome curto para a causa. Se o usuário recusar, esse código imprime `Could not sign in: access_denied`. A [referência de `OAuthError`](../api/mcp/client/oauth/index.md#mcp.client.oauth.OAuthError) lista os valores com que seu código pode contar.

Um `OAuthError` faz apenas a requisição atual falhar, então um `Client` conectado continua aberto. Quatro subclasses indicam o que fazer em seguida:

| Exceção | O que aconteceu | O que fazer |
| --- | --- | --- |
| `AuthorizationRequiredError` | Não há token utilizável, ou ele precisa de mais escopos. | Peça ao usuário que autorize. O `BrowserAuth` faz isso por você. |
| `AuthorizationFailedError` | O usuário recusou, ou o login não foi concluído. | Ofereça a opção de recomeçar. |
| `OAuthUnavailableError` | Um servidor ou seu armazenamento está temporariamente indisponível. | Tente de novo mais tarde. Os tokens armazenados são mantidos. |
| `PreRegistrationRequiredError` | O SDK não conseguiu obter um ID de cliente. | [Pré-registre um cliente](#a-pre-registered-client) em `error.issuer`. |

Se a autorização falhar depois que o servidor MCP já aceitou sua requisição, o que você recebe é um `ConnectionClosedError` ou um `RuntimeError`. A ferramenta (tool) pode já ter sido executada, então tentar de novo pode executá-la duas vezes. Uma [chamada com várias idas e voltas](../handlers/multi-round-trip.md) ainda pode lançar `OAuthError` depois da primeira rodada, porque cada rodada é uma nova requisição.

Com o Dynamic Client Registration, o SDK costuma reutilizar o ID de cliente quando um usuário faz login de novo. O SDK pode registrar um novo cliente se, por exemplo, o servidor MCP exigir um escopo com o qual o cliente antigo não foi registrado, ou se o login anterior não tiver sido concluído. Um servidor MCP que usa uma versão de 2025 do protocolo pode ter vinculado sua sessão ao ID de cliente antigo. Nesse caso, a requisição lança [`SessionNotFoundError`](../troubleshooting.md#sessionnotfounderror-session-not-found) e você precisa se reconectar.

## O que o servidor MCP escolhe {#what-the-mcp-server-chooses}

Quando um usuário faz login, o servidor MCP escolhe o servidor de autorização, o recurso e os escopos do token que recebe. Você pode restringir cada um deles:

* **O servidor de autorização.** Se você sabe qual o servidor MCP deve usar, defina `issuer` no [`ServerSettings`](oauth-customising.md#settings-for-one-server) dele.
* **O recurso**, que é onde o token é válido. O servidor MCP pode escolher a própria origem, como `https://mcp.example.com`. Se mais alguém roda um servidor nessa origem, defina `resource` como a URL do servidor MCP.
* **Os escopos.** O servidor MCP pode pedir mais do que os `scopes` do `ServerSettings` dele. Para definir um limite, [sobrescreva `select_scopes`](oauth-customising.md#changing-a-step).

!!! warning
    O SDK conta com o servidor de autorização para restringir cada token ao respectivo `resource`, comparar as URIs de redirecionamento
    de forma exata e enviar `iss`. Sem isso, um servidor MCP pode receber um token válido para outras APIs.

## Recapitulando {#recap}

* `Client(url, auth=...)` se conecta a um servidor protegido.
* O `BrowserAuth` faz o login de uma pessoa. Adicione um `FileOAuthStore` para manter o login entre execuções.
* Para o ID de cliente, o SDK tenta primeiro seu `ServerSettings`, depois seu Client ID Metadata Document e, por fim, o Dynamic Client Registration.
* O `ClientCredentialsAuth` é para serviços, e o `BearerAuth` é para um token que você gerencia.
* Capture `OAuthError` ou uma de suas subclasses.

Para escolher escopos ou alterar uma etapa, veja **[Personalizando o OAuth](oauth-customising.md)**. Se seu código importa de `mcp.client.auth`, veja **[Migrando do OAuthClientProvider](oauth-migration.md)**.
