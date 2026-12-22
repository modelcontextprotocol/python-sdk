---
translation:
  sections: [d3263b27556c70c3, 015d349b2dda83ce, 6e562895b0edf3a0, 23baab78107ff2e3, 79f5223a8739e511, 51848ceb46f5050b, 9a1b13e1f60d8a8a]
  tool: 1
---
# Usando extensões {#using-extensions}

Uma **extensão** adiciona uma funcionalidade opcional ao MCP. Ela funciona quando tanto o servidor quanto o cliente oferecem suporte a essa funcionalidade.

O SDK inclui duas extensões, e você pode instalar outras como pacotes Python:

* **[Skills](skills.md)** permite que um servidor dê a um agente instruções para uma tarefa, como processar um reembolso.
* **[MCP Apps](apps.md)** permite que uma ferramenta (tool) mostre ao usuário uma interface HTML interativa.

As extensões vêm desativadas por padrão. Para ativar uma, passe-a em `extensions=[...]` ao criar seu servidor ou cliente.

Os exemplos desta página usam a extensão Skills, que precisa do extra `skills`:

```bash
uv add "mcp[cli,skills]"
```

## Em um servidor {#using-an-extension}

Crie a extensão e passe-a para o `MCPServer`:

```python title="server.py" hl_lines="3 6"
--8<-- "docs_src/skills/tutorial001.py"
```

Cada extensão recebe seus próprios argumentos. `Skills` recebe o diretório que contém suas skills. Crie uma skill nele:

```markdown title="skills/refunds/SKILL.md"
---
name: refunds
description: Handle a refund. Use when a customer wants to return a book.
---

Call `get_order`. If the book arrived in the last 30 days, call `request_refund`.
```

Ativar a extensão muda duas coisas:

* O servidor passa a tratar novas requisições. Por exemplo, Skills adiciona uma requisição que lista as skills do servidor.
* O servidor lista a extensão nas suas **capacidades**, que informam aos clientes a que ele oferece suporte.

Um cliente sem suporte a Skills ainda pode se conectar e chamar as ferramentas.

## Em um cliente {#using-a-client-extension}

O cliente usa uma classe diferente da do servidor. Para Skills, é a `SkillsClientExtension`:

```python title="client.py" hl_lines="4 8-10"
--8<-- "docs_src/extensions/skills_client.py"
```

* `extensions=[SkillsClientExtension()]` ativa a extensão. O cliente informa ao servidor que oferece suporte a Skills.
* `client.extension(SkillsClientExtension)` encontra a extensão que você ativou e retorna o objeto que envia as requisições dela: aqui,
  um `SkillsClient`. Só funciona dentro do bloco `async with`.
* `skills.list_skills()` pede ao servidor as skills dele.

Inicie o servidor:

```console
uv run mcp run server.py --transport streamable-http
```

Depois execute `uv run client.py` em um segundo terminal:

```text
refunds: Handle a refund. Use when a customer wants to return a book.
```

### Verificando se um servidor oferece suporte a uma extensão {#checking-that-a-server-supports-an-extension}

Toda extensão tem um **identificador**, como `io.modelcontextprotocol/skills`. Se você se conecta a servidores que
não controla, procure o identificador nas capacidades do servidor antes de usar a extensão:

```python
def supports_skills(client: Client) -> bool:
    extensions = client.server_capabilities.extensions or {}
    return "io.modelcontextprotocol/skills" in extensions
```

### Extensões sem classe de cliente {#extensions-without-a-client-class}

MCP Apps não tem classe de cliente, porque é o seu próprio código que exibe o HTML. Para informar ao servidor que seu cliente oferece suporte a
MCP Apps, use `advertise()`. Essa função recebe o identificador e as configurações que a especificação da extensão exigir, e
retorna uma extensão para você passar ao `Client`:

```python
from mcp import Client
from mcp.client import advertise

apps = advertise("io.modelcontextprotocol/ui", {"mimeTypes": ["text/html;profile=mcp-app"]})
client = Client("http://localhost:8000/mcp", extensions=[apps])
```

## No Server de baixo nível {#on-the-low-level-server}

**[O Server de baixo nível](low-level-server.md)** não tem o argumento `extensions`. Chame `apply_extensions` uma única vez, com todas as
suas extensões, antes de o servidor iniciar:

```python title="server.py" hl_lines="7"
--8<-- "docs_src/skills/tutorial003.py"
```

Uma extensão que adiciona ferramentas, como MCP Apps, só funciona no `MCPServer`.

## Antes de ativar uma extensão {#what-an-extension-cannot-do}

Uma extensão roda no seu processo. Ela pode ler e alterar requisições e resultados, mesmo depois que o seu próprio
**[middleware](middleware.md)** já os verificou, então ative apenas extensões em que você confia.

`client.extension()` e `apply_extensions` são [provisórios](extension-points.md#provisional-apis), ou seja,
podem mudar em uma versão menor da série 2.x.

## Escrevendo a sua própria extensão {#writing-your-own}

<span id="the-identifier"></span><span id="contributing-tools"></span><span id="serving-your-own-methods"></span>
<span id="the-client-side"></span><span id="intercepting-toolscall"></span><span id="extension-verbs"></span>
<span id="writing-a-client-extension"></span>
Para adicionar sua própria funcionalidade ao MCP, veja **[Escrevendo uma extensão](writing-extensions.md)**.

## Recapitulando {#recap}

* Passe as extensões em `extensions=[...]` para o `MCPServer` ou o `Client`. Para o `Server` de baixo nível, chame `apply_extensions`.
* `client.extension(...)` retorna o objeto que envia as requisições de uma extensão.
* `client.server_capabilities.extensions` informa a quais extensões um servidor oferece suporte.
