---
translation:
  sections: [91b80dbbd2aa1aa1]
  tool: 1
---
# Avançado {#advanced}

As outras seções cobrem tudo o que um servidor ou cliente comum precisa.
Esta seção reúne as saídas de emergência a que você recorre quando a camada de conveniência
do `MCPServer` atrapalha:

* **[O Server de baixo nível](low-level-server.md)**: a classe sobre a qual o `MCPServer` é construído.
  Schemas escritos à mão, handlers `on_*`, nada verificado para você e métodos JSON-RPC
  personalizados criados por você.
* **[Paginação](pagination.md)**: retorne uma lista longa em páginas a partir do `Server` de baixo nível.
* **[Middleware](middleware.md)**: execute seu próprio código em volta de cada requisição e notificação.
* **[Parâmetros de cabeçalho](header-parameters.md)**: permitem que um gateway roteie uma chamada de ferramenta com base em um
  dos argumentos dela.

Algumas coisas que você poderia, com razão, procurar aqui ficam onde você de fato
as usaria:

* **MCP Apps**, **Skills** e **escrever uma extensão** estão em **[Extensões](extensions.md)**.
* **Autorização** está em **[Executar e fazer o deploy](../run/index.md)**, porque você
  protege um servidor onde faz o deploy dele.
* **OAuth**, **asserção de identidade**, conexão a **vários servidores** e o
  **cache** de respostas estão todos em **[Clientes](../client/index.md)**.
* **Requisições com várias idas e voltas** e **Assinaturas** estão em
  **[Dentro do seu handler](../handlers/index.md)**, porque ambas são coisas que um
  handler *faz*.
* **Templates de URI** está em **[Servidores](../servers/index.md)**, ao lado de Recursos.
* **[Versões do protocolo](../protocol-versions.md)** e
  **[Funcionalidades descontinuadas](../deprecated.md)** estão em **Comece por aqui**.

Se você não tem certeza de que precisa desta seção, não precisa.
