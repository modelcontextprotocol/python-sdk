---
translation:
  sections: [9cac816674181eb0, eb2a7808a8afd6c5, 6993a30c9078a642, 10d151f2cc75317f, 5d4728457f10bbe0, 92742ba36533633d, 2d24a863ee28313e]
  tool: 1
---
# Transportes do cliente {#client-transports}

Todo `Client` conversa com seu servidor por meio de um **transporte**: aquilo que de fato carrega as mensagens.

Você nunca configura um transporte separadamente. `Client` recebe um único argumento posicional e deduz o transporte a partir do tipo dele.

O lado do *servidor* de cada um (o que `mcp.run()` faz e o que você coloca no deploy) está em **[Executando seu servidor](../run/index.md)**.

## Streamable HTTP {#streamable-http}

Passe uma string de URL e você tem **Streamable HTTP**, o transporte atrás do qual você faz o deploy e o primeiro a que você deve recorrer:

```python title="client.py" hl_lines="5"
--8<-- "docs_src/client_transports/tutorial002.py"
```

Esse é o cliente de produção inteiro. `Client` envolve a URL em `streamable_http_client(...)` para você, sobre um `httpx2.AsyncClient` configurado do jeito que o MCP precisa: um timeout de 30 segundos para connect/write/pool e um timeout de leitura de 300 segundos, porque o servidor pode manter um stream de resposta aberto.

!!! check
    Um `Client` que você construiu **não** está conectado. A construção só escolhe o transporte;
    é o `async with` que o abre. Tente usar a conexão antes de entrar e o SDK avisa:

    ```text
    RuntimeError: Client must be used within an async context manager
    ```

    Nada foi resolvido, buscado ou iniciado quando você escreveu `Client("http://...")`. Essa linha não custa nada.

### Traga seu próprio `httpx2.AsyncClient` {#bring-your-own-httpx2asyncclient}

Para um token ou OAuth, basta `Client(url, auth=...)`: veja **[OAuth](oauth.md)**.

No momento em que você precisar de headers próprios, um cookie, um proxy, mTLS ou um timeout diferente, construa o `httpx2.AsyncClient` você mesmo e entregue-o a `streamable_http_client`:

```python title="client.py" hl_lines="8-13"
--8<-- "docs_src/client_transports/tutorial003.py"
```

Duas coisas para notar:

* Você é o dono do `httpx2.AsyncClient`, então é **você** quem entra e sai dele. O SDK nunca fecha um cliente que não criou.
* `streamable_http_client(url, http_client=...)` retorna um transporte, e `Client(transport)` o aceita como qualquer outra coisa.

Mantenha o `timeout=`. É o que o próprio cliente do SDK usa (30 segundos, 300 para leituras); um `httpx2.AsyncClient` construído sem ele fica com o padrão de 5 segundos do `httpx2`, e uma chamada de ferramenta que demore mais do que isso falha com um timeout de leitura.

Uma observação sobre TLS: `httpx2` verifica certificados contra o repositório de confiança do sistema operacional (via
[`truststore`](https://pypi.org/project/truststore/)), não contra uma lista de CAs embutida. Em um ambiente
sem um repositório de CAs do sistema utilizável (alguns contêineres mínimos), defina as variáveis de ambiente padrão
`SSL_CERT_FILE`/`SSL_CERT_DIR` ou passe um `verify=ssl_context` explícito ao seu `httpx2.AsyncClient`
(contexto em
[`httpx` e `httpx-sse` substituídos por `httpx2`](../migration.md#httpx-and-httpx-sse-replaced-by-httpx2)).

### Eventos SSE maiores {#larger-sse-events}

Passe `max_sse_event_size` quando um servidor envia um resultado de ferramenta ou uma notificação grandes em um único evento SSE:

```python title="client.py" hl_lines="6-9"
--8<-- "docs_src/client_transports/tutorial005.py"
```

O padrão é 1 MiB por evento, medido em bytes antes de o evento ser analisado. O limite vale para
respostas de POST, para o stream GET e para streams retomados. Um evento grande demais em uma resposta de POST ou em um
stream retomado faz essa requisição falhar com um erro de SSE. No stream GET em segundo plano, o cliente registra
o erro no log e tenta o stream de novo. Defina `max_sse_event_size=None` para desativar o limite quando você confia no
servidor e precisa de eventos maiores. As respostas JSON não são afetadas. Se você usa `ClientSessionGroup`, defina a
mesma opção em `StreamableHttpParameters`.

!!! warning
    `streamable_http_client` costumava aceitar `headers=` e `timeout=` diretamente. Não aceita mais:
    seus parâmetros são `url`, `http_client`, `terminate_on_close`, `max_sse_event_size` e
    [`keep_open_on_network_error`](index.md#network-errors). Use `headers=` por hábito e você recebe:

    ```text
    TypeError: streamable_http_client() got an unexpected keyword argument 'headers'
    ```

    Headers, autenticação, proxies e timeouts vivem no único `httpx2.AsyncClient` que você passa.
    Já `max_sse_event_size` se aplica aos leitores SSE do transporte MCP.

!!! info
    `httpx2` mantém a API conhecida do `httpx`, então se você conhece `httpx` já sabe como fazer auth,
    proxies, event hooks, retentativas e limites de conexão aqui. O SDK não acrescenta nada por cima nem
    tira nada, exceto o [tratamento de redirecionamentos](#redirects). É também onde o OAuth se encaixa:
    `httpx2.AsyncClient(auth=BrowserAuth(...))`. Esse fluxo inteiro está em **[OAuth](oauth.md)**.

### Um token diferente para cada usuário {#a-different-token-for-each-user}

Quando sua aplicação chama um servidor em nome de muitos usuários, dê a cada usuário um `Client` próprio. Eles ainda podem compartilhar um único **pool de conexões**, um `httpx2.AsyncHTTPTransport`:

```python title="client.py" hl_lines="9-10 17"
--8<-- "docs_src/client_transports/tutorial006.py"
```

As requisições da Alice levam o token dela, e as do Bob levam o dele. Cada novo `Client` custa algumas requisições a mais, então mantenha-o aberto enquanto esse usuário tiver chamadas a fazer. Para obter e renovar esses tokens, veja **[OAuth para muitos usuários](oauth-many-users.md)**.

* Aqui o `async with` fica no **pool**, não em cada `httpx2.AsyncClient`. Fechar qualquer `httpx2.AsyncClient` fecha o pool compartilhado, o que interrompe as chamadas de todos os usuários.
* `verify=`, `proxy=` e `limits=` ficam no pool. Com `transport=`, o `httpx2` ignora `HTTP_PROXY` e `HTTPS_PROXY`, então passe `proxy=` você mesmo se precisar de um.
* Um servidor anterior a 2026 pode manter uma conexão aberta para cada `Client` conectado, por isso o exemplo remove o limite padrão de 100 conexões do pool.

!!! warning
    Não troque tokens em um mesmo `Client` compartilhado. Ele tem um único **[cache](caching.md)**, e o cache
    não leva os headers em conta: um recurso lido para a Alice pode ser entregue ao Bob.

### Headers por requisição {#per-request-headers}

Para um header cujo valor muda entre chamadas, como um ID de correlação, mantenha o valor em uma `ContextVar` e adicione-o por meio de um **hook de requisição**:

```python title="client.py" hl_lines="9 12-14 18 24"
--8<-- "docs_src/client_transports/tutorial007.py"
```

O hook enxerga as variáveis de contexto **da tarefa que fez a chamada**. As duas encomendas compartilham um único `Client`, e cada uma envia seu próprio `X-Correlation-ID`. Se o seu framework web já mantém um ID de requisição em uma `ContextVar`, leia o valor dela.

!!! tip
    Se só o servidor MCP precisa do valor, você não precisa de um header. Passe
    `meta={"com.example/order": "order-1"}` na chamada, e o handler o encontra em
    `ctx.request_context.meta`. Isso funciona em todos os transportes.

### Redirecionamentos {#redirects}

O transporte se conecta à URL que você forneceu, e somente a essa origem.

* Um redirecionamento `307`/`308` que permanece no mesmo esquema, host e porta é seguido, e `http://` → `https://` no mesmo host também. Isso cobre o redirecionamento habitual de barra final `/mcp` → `/mcp/`.
* Um redirecionamento para qualquer outro lugar **não** é seguido. A chamada falha com:

    ```text
    MCPError: Redirect to https://other.example.com/mcp not followed; use that URL as the endpoint if it is the intended server
    ```

    Se essa URL é o servidor que você queria, coloque-a na sua configuração. Se não é, o servidor ou um proxy na frente dele está mal configurado.

Isso vale para qualquer `httpx2.AsyncClient` que você passe: a configuração `follow_redirects` dele não é consultada para requisições MCP, em nenhuma das direções. Os provedores OAuth do SDK aplicam a mesma regra às próprias requisições.

!!! tip
    `Redirect to http://… not followed: it would downgrade this HTTPS endpoint to plain HTTP` significa que o
    servidor está atrás de um proxy com terminação TLS que ele desconhece e está emitindo redirecionamentos `http://`.
    Isso se corrige no servidor (**[Deploy e escala](../run/deploy.md#behind-a-tls-terminating-proxy)**)
    ou usando a URL exata `https://…/` que a mensagem sugere.

### Encerrando a sessão {#ending-the-session}

Nas versões do protocolo anteriores à `2026-07-28`, um servidor pode manter uma sessão para o seu cliente. Sair do bloco `async with` encerra essa sessão com uma requisição `DELETE`.

Isso acontece mesmo quando um escopo de cancelamento, como `anyio.fail_after()`, interrompe o bloco. Nesse caso, o cliente espera no máximo 5 segundos pela resposta do servidor.

Para pular a requisição e deixar a sessão aberta, passe `terminate_on_close=False` a `streamable_http_client`.

## stdio {#stdio}

Um servidor **stdio** é um subprocesso. O cliente o inicia, escreve JSON-RPC no stdin dele e lê JSON-RPC do stdout dele. É assim que um host de desktop executa um servidor na sua máquina: um host *é* este código mais uma interface, e **[Conecte a um host real](../get-started/real-host.md)** é a mesma relação vista do lado do host, como um arquivo de configuração.

Descreva o processo com `StdioServerParameters` e entregue-o ao `Client`:

```python title="client.py" hl_lines="3-7 11"
--8<-- "docs_src/client_transports/tutorial004.py"
```

Entrar no bloco inicia o processo. Sair dele encerra o subprocesso: fecha o stdin, espera e mata o processo se ele demorar. Você nunca limpa isso por conta própria.

O stderr do processo filho vai para o seu. Para mandá-lo para outro lugar, construa o transporte você mesmo com `stdio_client` (de `mcp`) e passe isso no lugar: `Client(stdio_client(server, errlog=log_file))`.

Se um resultado contém bytes que não são UTF-8 válido, você recebe o caractere de substituição (`U+FFFD`) no lugar deles. Para que, em vez disso, a chamada lance um `MCPError`, defina `encoding_error_handler="strict"` no `StdioServerParameters`. Se o servidor usa outra codificação, defina `encoding` com o valor correspondente.

!!! warning
    O processo filho **não** herda o seu ambiente. Ele recebe uma allow-list mínima (`HOME`, `LOGNAME`,
    `PATH`, `SHELL`, `TERM` e `USER` no POSIX), para que nada sensível vaze para um processo que talvez
    não tenha sido escrito por você.

    Um servidor que precise de uma chave de API não vai encontrá-la ali. Passe-a explicitamente com `env=`; essas
    variáveis são mescladas por cima da allow-list. É isso que `BOOKSHOP_API_KEY` está fazendo acima.

No Windows, a allow-list contém variáveis do sistema como `PATH`, `SYSTEMROOT` e `PROGRAMDATA`. Os nomes de variáveis do Windows não diferenciam maiúsculas de minúsculas, então um `Path` em `env=` substitui todo o `PATH` herdado.

## Em memória {#in-memory}

Em um teste não há nada para colocar no deploy nem nada para iniciar. Passe o próprio objeto do servidor:

```python hl_lines="14"
--8<-- "docs_src/client_transports/tutorial001.py"
```

Sem subprocesso, sem porta, sem bytes trafegando na rede. O cliente e o servidor são dois objetos no mesmo processo, e a chamada ainda passa pela camada real do protocolo: `search_books` é listada, validada e invocada exatamente como seria sobre HTTP. A página **[Testes](../get-started/testing.md)** constrói o padrão inteiro em torno disso.

A mesma forma serve também como API de embutimento: uma aplicação que constrói o servidor por conta própria pode chamar as ferramentas dele sem um salto pela rede.

## SSE {#sse}

`sse_client(url)`, de `mcp.client.sse`, é o transporte HTTP que o Streamable HTTP substituiu. Envolva-o da mesma forma, `Client(sse_client("http://localhost:8000/sse"))`, para conversar com um servidor que ainda o fala, e não construa nada novo em cima dele.

Cada mensagem do servidor chega como um único evento, limitado a 1 MiB por padrão. Um evento maior encerra a sessão: o bloco `async with` termina com um `ExceptionGroup` contendo um `httpx2.SSEError` que indica o limite.

Se você espera resultados maiores, passe `max_sse_event_size` (em bytes) a `sse_client`. Para um servidor em que você confia, `None` remove o limite.

Para alterar o limite em um `ClientSessionGroup`, abra essa conexão você mesmo e adicione-a com [`connect_with_session`](session-groups.md#adding-and-removing-servers).

## O protocolo `Transport` {#the-transport-protocol}

Para o `Client`, tudo acima é a mesma coisa.

Um **transporte** é qualquer gerenciador de contexto assíncrono que produz um par `(read, write)` de streams de mensagens: formalmente, o protocolo `Transport` em `mcp.client`. `Client` resolve seu argumento pelo tipo: uma `str` vira `streamable_http_client(url)`, um `StdioServerParameters` vira `stdio_client(params)`, um objeto de servidor conecta no próprio processo e qualquer outra coisa é aberta diretamente como transporte. É por causa dessa última regra que `stdio_client(...)`, `streamable_http_client(...)` e `sse_client(...)` se encaixam todos no mesmo lugar, e que você pode escrever o seu próprio.

## Recapitulando {#recap}

* `Client("http://.../mcp")` (uma URL) conecta por Streamable HTTP, o transporte de produção.
* `Client(url, auth=...)` adiciona autenticação. Headers, proxies e timeouts pertencem a um `httpx2.AsyncClient` que você passa a `streamable_http_client(url, http_client=...)`. Não existe o argumento `headers=`.
* Use `streamable_http_client(url, max_sse_event_size=...)` para alterar o limite de bytes de cada evento SSE.
* Cada usuário recebe um `Client` próprio, e eles podem compartilhar um pool de conexões. Use um hook de requisição do `httpx2` para definir headers por requisição.
* Redirecionamentos só são seguidos dentro da própria origem da URL (um `307`/`308` de barra final), mais `http`→`https` no mesmo host. Qualquer outra coisa falha com `Redirect to … not followed`; configure a URL final.
* stdio é `Client(StdioServerParameters(...))`. Envolva-o em `stdio_client(...)` você mesmo apenas para redirecionar o stderr do processo filho.
* O subprocesso recebe um ambiente em allow-list, não o seu; `env=` acrescenta a ele.
* `Client(mcp)` (o objeto do servidor) conecta em memória. Use em testes, ou para embutir um servidor na aplicação que o construiu.
* Um transporte é qualquer coisa com que você possa fazer `async with x as (read, write)`. `Client` entrega direto a esse protocolo tudo que não for um objeto de servidor, uma URL ou um `StdioServerParameters`.
* Construir um `Client` escolhe o transporte. `async with` o abre.

Depois que o transporte está aberto, os dois lados precisam concordar sobre uma versão do protocolo. Normalmente você nunca pensa nisso; quando pensar, **[Versões do protocolo](../protocol-versions.md)** é a página.
