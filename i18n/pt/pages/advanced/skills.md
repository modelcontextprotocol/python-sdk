---
translation:
  sections: [2722d5d7fb74790d, d54f1177c87ab916, 91e9c95830abf522, 42d9894749a7519f, 441ff7210ee07748, 000a1780e3e47260, 9fa6b74cc452c232, be92559917b06ef6]
  tool: 1
---
# Skills {#skills}

Uma **skill** é um diretório de instruções que ensina um agente a realizar uma tarefa. O agente vê o nome e a descrição dela logo de início e só lê o resto quando precisa.

A [extensão Skills](https://modelcontextprotocol.io/extensions/skills/overview) permite que seu servidor distribua skills junto com as ferramentas (tools) que elas descrevem.

!!! warning
    A API de Skills é **provisória** e pode mudar em uma versão minor da série 2.x. A extensão está em
    [Beta](https://modelcontextprotocol.io/extensions/overview#extension-lifecycle), então a
    especificação dela ainda pode ter mudanças incompatíveis.

Instale o extra `skills`, que adiciona um parser de YAML:

```bash
uv add "mcp[cli,skills]"
```

Se um **[host inicia seu servidor](../get-started/real-host.md)**, o servidor roda fora do ambiente do seu projeto, então adicione `--with pyyaml` ao comando `uv run` ou `mcp install`.

## Servindo uma skill {#serving-a-skill}

O servidor da sua loja de livros tem ferramentas para consultar uma compra e solicitar um reembolso. O agente também precisa da sua política de devolução e dos passos que deve seguir, que são longos demais para a descrição de uma ferramenta. Coloque-os em uma skill, em um diretório próprio:

```text
server.py
skills/
└── refunds/
    ├── SKILL.md
    └── references/
        └── policy.md
```

O `SKILL.md` segue o formato [Agent Skills](https://agentskills.io/). O **frontmatter** YAML dele tem um `name`, que precisa ser igual ao nome do diretório, e uma `description`:

```markdown title="skills/refunds/SKILL.md"
--8<-- "docs_src/skills/skills/refunds/SKILL.md"
```

Escreva sua política de devolução em `references/policy.md` e depois passe o diretório `skills/` para `Skills`:

```python title="server.py" hl_lines="6"
--8<-- "docs_src/skills/tutorial001.py"
```

* Todo diretório com um `SKILL.md` é uma skill, em qualquer profundidade. Para carregar skills de mais de um caminho, escreva `Skills(first, second)`.
* Todo arquivo de uma skill vira um recurso, como `skill://refunds/references/policy.md`. Arquivos ocultos como `.env` ficam de fora, e um link simbólico lança `ValueError` por padrão.
* Os arquivos são lidos uma única vez, na inicialização. Reinicie o servidor para aplicar uma edição.

Uma skill inválida impede o servidor de iniciar, e o erro diz o que corrigir:

```text
ValueError: refunds/SKILL.md: name must be 'refunds', to match its directory
```

## Escrevendo uma skill em Python {#writing-a-skill-in-python}

Para montar uma skill a partir do seu código ou dos seus dados, crie uma `SkillDefinition` e passe-a para `Skills`. O SDK escreve o `SKILL.md`, usando `instructions` como corpo.

Esta skill explica ao agente como escrever seu arquivo de importação de estoque. Gerar o JSON Schema do arquivo a partir da sua classe `Book` mantém os dois sincronizados:

```python title="server.py" hl_lines="17-26 28"
--8<-- "docs_src/skills/tutorial002.py"
```

* `files` mapeia o caminho de cada arquivo de apoio para o texto ou os bytes dele.
* Para definir outros campos do frontmatter, passe `frontmatter={"license": "MIT"}` para `SkillDefinition`.
* Para servir um diretório e uma lista de definições juntos, escreva `Skills(directory, *definitions)`.
* Se você já tem o texto de um `SKILL.md`, passe um dicionário no lugar: `Skills({"refunds/SKILL.md": text})`.

## Usando skills no seu agente {#using-skills-in-your-agent}

Se você está construindo o agente, precisa dizer ao modelo quais skills existem e dar a ele uma ferramenta para lê-las.

### Listando skills no prompt de sistema {#listing-skills-in-the-system-prompt}

Registre a extensão `SkillsClientExtension` e coloque a descrição de cada skill no seu prompt de sistema:

```python title="client.py" hl_lines="10 15-16"
--8<-- "docs_src/skills/tutorial001_client.py"
```

Inicie o servidor de **[Servindo uma skill](#serving-a-skill)** com `uv run mcp run server.py --transport streamable-http` e depois execute `client.py`:

```text
The Bookshop MCP server has these skills. To use one, call read_skill with its URI.
- refunds (skill://refunds/SKILL.md): Handle a refund. Use when a customer wants to return a book.
```

`client.extension(SkillsClientExtension)` tem três métodos para encontrar skills e seus arquivos:

* `list_skills()` busca todas as páginas, deixando de fora as skills inválidas. Cada `Skill` é uma **entrada**: o frontmatter da skill, mais o tamanho e o digest SHA-256 de cada arquivo. Nenhum arquivo é baixado.
* `get_skill(uri)` busca uma entrada pela URI do `SKILL.md` dela, mesmo que o servidor não a liste.
* `read_directory(uri)` lista um diretório, como `skill://refunds/references`, nos servidores que têm suporte a isso.

Os três lançam `ValueError` se a resposta estiver malformada ou se o servidor não tiver suporte a Skills. Para conferir se há suporte a Skills, use `SkillsClientExtension.identifier in (client.server_capabilities.extensions or {})`.

### Deixando o modelo ler uma skill {#letting-the-model-read-a-skill}

Escreva a ferramenta `read_skill` com o método `read_file` da extensão:

```python title="skill_reader.py" hl_lines="19"
--8<-- "docs_src/skills/tutorial002_client.py"
```

Dentro do bloco `async with` em `client.py`, crie um `SkillReader(client)` e passe o método `read_skill` dele ao seu modelo como ferramenta. Quando um cliente da loja pede um reembolso, o modelo chama `read_skill` para obter as instruções e depois chama de novo para obter `references/policy.md`.

`read_file` **verifica** cada arquivo antes de retorná-lo. O método confere se a entrada lista o arquivo e compara o tamanho e o digest do arquivo com os da entrada. No caso do `SKILL.md`, compara também o frontmatter. Se alguma verificação falhar, você recebe um `SkillVerificationError`.

Uma skill pode mudar no servidor, por isso `read_skill` busca a entrada atual sempre que o modelo lê o `SKILL.md` e confere os outros arquivos com base nessa entrada. Se seus usuários aprovam as skills, peça a aprovação de novo quando `skill.resources` mudar.

* `file.content` contém os bytes brutos, para arquivos como imagens.
* Uma skill cujo `resources` é `"dynamic"` não tem digests, então `read_file` lança `SkillVerificationError`, a menos que você passe `allow_dynamic=True`.
* Para verificar bytes que você já tem, como uma cópia em cache, chame `verify_file(skill, path, content)`, de `mcp.extensions.skills.client`.
* Para arquivos acima de aproximadamente 1 MB, talvez você precise aumentar `max_sse_event_size` no **[transporte](../client/transports.md)**.

!!! warning "Skills são dados de entrada não confiáveis"
    Um digest que confere mostra que o arquivo é aquele que o servidor descreveu, não que ele é seguro. Diga
    ao modelo de qual servidor a skill veio e pergunte ao usuário antes de executar os scripts ou acatar
    o `allowed-tools` dela. Leia as
    [considerações de segurança](https://modelcontextprotocol.io/extensions/skills/overview#security-considerations)
    da extensão antes de construir um host.

## No Server de baixo nível {#on-the-low-level-server}

Registre a mesma extensão em um **[Server de baixo nível](low-level-server.md)** com `apply_extensions`:

```python title="server.py" hl_lines="7"
--8<-- "docs_src/skills/tutorial003.py"
```

Se o servidor tiver seus próprios handlers de recursos, eles continuam servindo os recursos que não são arquivos de skills.

## Skills diferentes para usuários diferentes {#different-skills-for-different-users}

Clientes da loja e funcionários usam o mesmo servidor, mas só os funcionários devem ver a skill de aplicar descontos.

`Skills(directory)` é um atalho para `Skills(SkillCatalog(directory))`. Um **catálogo** mantém na memória um conjunto de skills e seus arquivos.

Para escolher um catálogo a cada requisição, passe uma função assíncrona como `get_catalog`. Depois que você adiciona **[Autorização](../run/authorization.md)** a este servidor, os chamadores com o escopo `staff` recebem skills extras:

```python title="server.py" hl_lines="12-14 17"
--8<-- "docs_src/skills/tutorial004.py"
```

Um chamador só pode listar e ler as skills do catálogo que você retorna. Para não dar nenhuma skill a um chamador, retorne um `SkillCatalog()` vazio.

Você também pode usar `get_catalog` para atualizar as skills sem reiniciar: monte um novo catálogo quando os arquivos mudarem e passe a retorná-lo.

## Escrevendo seus próprios handlers {#writing-your-own-handlers}

Se suas skills não cabem na memória, ou se o conteúdo delas é gerado a cada leitura, passe handlers com `Skills(list_skills=..., get_skill=...)`. Cada um é uma função assíncrona que recebe `(ctx, params)` e retorna um `ListSkillsResult` ou um `GetSkillResult`, de `mcp.extensions.skills.types`.

* Registre os arquivos como recursos por conta própria. Verifique o acesso também no handler de recursos, porque deixar uma skill fora da listagem não impede ninguém de lê-la.
* Monte cada entrada com `Skill(uri=..., frontmatter=..., resources=...)`. `resources` lista todos os arquivos, ou é `"dynamic"` quando o conteúdo não tem um digest estável.
* `get_skill` precisa retornar uma entrada para toda skill que o chamador pode usar, mesmo que `list_skills` a deixe de fora.
* Passe também `read_directory=` para permitir que os clientes listem diretórios. Se esse handler ler do disco, monte o caminho com `mcp.shared.path_security.safe_join`.
* Defina `ttl_ms` em um resultado para permitir que os clientes o armazenem em cache. Use `cache_scope="public"` apenas quando ele for igual para todos os usuários.

## Recapitulando {#recap}

* `Skills(directory)` serve um diretório de skills, no `MCPServer` ou em um `Server` de baixo nível.
* `Skills(SkillDefinition(...))` serve uma skill escrita em Python.
* `Skills(get_catalog=...)` escolhe as skills para cada requisição.
* `Skills(list_skills=..., get_skill=...)` permite que você responda a cada requisição por conta própria.
* `client.extension(SkillsClientExtension)` lista as skills de um servidor, e seu método `read_file` baixa e verifica um arquivo.
