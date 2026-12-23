---
translation:
  sections: [e81da19630149750, 8ecdd311dd3a1cb2, 32662ab4ec7acd30, 683a41491a442156, a07f3f5b151ab746, bf6e476b712930c0, 6de30c69c075f6ce]
  tool: 1
---
# MCP Python SDK {#mcp-python-sdk}

**O SDK Python oficial para construir servidores e clientes MCP.**

!!! info "Esta documentação é da v2"
    Vindo da v1? Veja **[Novidades da v2](whats-new.md)**, o **[Guia de migração](migration.md)** ou a **[documentação da v1](https://py.sdk.modelcontextprotocol.io/v1/)**.

## O que é o MCP? {#what-is-mcp}

O [Model Context Protocol](https://modelcontextprotocol.io) permite construir servidores que expõem dados e funcionalidades para aplicações de LLM de um jeito seguro e padronizado. Pense nele como uma API web, mas desenhada para interações com LLMs. Com este SDK você pode:

* **Construir servidores MCP** que expõem ferramentas, recursos e prompts para qualquer host MCP.
* **Construir clientes MCP** que se conectam a qualquer servidor MCP.
* Falar todos os transportes padrão: stdio, Streamable HTTP e SSE.

## Funcionalidades {#features}

* **Schemas a partir de anotações de tipo.** Escreva [ferramentas](servers/tools.md), [recursos](servers/resources.md) e [prompts](servers/prompts.md) como funções Python. O SDK gera os schemas e valida os argumentos.
* **Funciona com qualquer host MCP.** [Conecte seu servidor](get-started/real-host.md) ao Claude, ao Cursor, ao VS Code e a outros. Seu servidor suporta a versão atual do protocolo e [versões anteriores](run/legacy-clients.md).
* **Local ou remoto.** [Execute seu servidor](run/index.md) por stdio ou Streamable HTTP, ou [adicione-o a um app FastAPI ou Starlette](run/asgi.md).
* **Um cliente com OAuth.** [Conecte-se a qualquer servidor MCP](client/index.md). O [cliente OAuth](client/oauth.md) obtém, armazena e renova os tokens de acesso para você.
* **Pronto para produção.** Exija [autorização](run/authorization.md), rastreie requisições com [OpenTelemetry](run/opentelemetry.md) e [execute múltiplos workers](run/deploy.md).
* **Extensões.** Adicione UIs interativas com [MCP Apps](advanced/apps.md), sirva [Skills](advanced/skills.md) ou [escreva sua própria extensão](advanced/writing-extensions.md).
* **Fácil de testar.** [Chame seu servidor a partir do pytest](get-started/testing.md) em memória, sem subprocesso nem porta.

O SDK tem uma média de mais de 10 milhões de downloads por dia. Entre os projetos que o usam estão o [Claude Agent SDK](https://github.com/anthropics/claude-agent-sdk-python), o [FastMCP](https://github.com/PrefectHQ/fastmcp), o [Google ADK](https://github.com/google/adk-python), o [OpenAI Agents SDK](https://github.com/openai/openai-agents-python) e o [Strands Agents](https://github.com/strands-agents/harness-sdk).

Se o SDK for útil para você, [dê uma estrela no GitHub](https://github.com/modelcontextprotocol/python-sdk).

## Requisitos {#requirements}

Python 3.11+.

## Instalação {#installation}

=== "uv"

    ```bash
    uv add "mcp[cli]"
    ```

=== "pip"

    ```bash
    pip install "mcp[cli]"
    ```

O extra `[cli]` instala o comando `mcp`; você vai precisar dele durante o desenvolvimento.
Veja [Instalação](get-started/installation.md) para saber para que serve cada dependência.

## Exemplo {#example}

### Crie {#create-it}

Crie um arquivo `server.py`:

```python title="server.py"
--8<-- "docs_src/index/tutorial001.py"
```

Esse é um servidor MCP completo.

Ele expõe uma **ferramenta**, `add`, e um **recurso** com template, `greeting://{name}`.

### Execute {#run-it}

```console
uv run mcp dev server.py
```

Isso inicia o seu servidor e abre o [MCP Inspector](https://github.com/modelcontextprotocol/inspector), uma interface interativa para explorá-lo. Abra a URL que ele imprime.

!!! note
    O Inspector é um app Node.js, então `mcp dev` precisa do `npx` no seu `PATH`.

### Experimente {#try-it}

No Inspector, vá em **Tools** e chame `add` com `a=1`, `b=2`.

Você recebe `3` de volta. ✨

O Inspector montou esse formulário (um campo inteiro obrigatório para `a`, outro para `b`) a partir das suas anotações de tipo. O Claude faz o mesmo, assim como qualquer outro host MCP.

Agora vá em **Resources** e leia `greeting://World`:

```text
Hello, World!
```

### Recapitulando {#recap}

Repare de novo no que você **não** escreveu:

* Nenhum JSON Schema. `a: int, b: int` *é* o schema.
* Nenhum parsing de requisição, nenhuma serialização, nenhum código de validação.
* Absolutamente nenhum tratamento do protocolo.

Você escreveu duas funções Python com anotações de tipo e uma docstring. O SDK faz o resto.

## Para onde ir agora {#where-to-go-next}

* **[Comece por aqui](get-started/index.md)** leva você da instalação até um servidor funcionando e testado.
* Construindo uma aplicação que *usa* servidores MCP? Comece por **[Clientes](client/index.md)**.
* Já tem um app FastAPI ou Starlette? **[Adicionar a um app existente](run/asgi.md)** monta um servidor MCP dentro dele.
* Atrás de uma mensagem de erro específica? **[Solução de problemas](troubleshooting.md)** é organizada pelo texto exato das mensagens.
* Quer saber o que mudou na v2? **[Novidades da v2](whats-new.md)** é o tour de cinco minutos.
* Migrando da v1? Comece pelo **[Guia de migração](migration.md)**.
* Quer entender como este SDK se relaciona com o FastMCP? Veja **[MCPServer e FastMCP](fastmcp.md)**.
* Atrás de uma assinatura exata? A **[Referência da API](api/mcp/index.md)** é gerada a partir do código-fonte.
* Lendo com um LLM? Esta documentação também é publicada no formato [llms.txt](https://llmstxt.org/):
  [llms.txt](https://py.sdk.modelcontextprotocol.io/llms.txt) é um índice das páginas, e
  [llms-full.txt](https://py.sdk.modelcontextprotocol.io/llms-full.txt) contém todas as páginas em um único arquivo.
