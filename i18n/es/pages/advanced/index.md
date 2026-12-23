---
translation:
  sections: [91b80dbbd2aa1aa1]
  tool: 1
---
# Avanzado {#advanced}

Las demás secciones cubren todo lo que necesita un servidor o un cliente normal.
Esta sección reúne las vías de escape a las que recurres cuando la capa de conveniencia de `MCPServer`
te estorba:

* **[El Server de bajo nivel](low-level-server.md)**: la clase sobre la que está construido `MCPServer`.
  Esquemas escritos a mano, handlers `on_*`, nada se comprueba por ti, y métodos JSON-RPC
  personalizados propios.
* **[Paginación](pagination.md)**: devuelve una lista larga por páginas desde el `Server` de bajo nivel.
* **[Middleware](middleware.md)**: ejecuta tu propio código alrededor de cada solicitud y notificación.
* **[Parámetros de cabecera](header-parameters.md)**: permiten que un gateway enrute una llamada a una
  herramienta según uno de sus argumentos.

Algunas cosas que sería razonable buscar aquí viven, en cambio, donde realmente las
usarías:

* **MCP Apps**, **Skills** y **escribir una extensión** están en **[Extensiones](extensions.md)**.
* La **autorización** está en **[Ejecutar y desplegar](../run/index.md)**, porque un
  servidor se protege donde se despliega.
* **OAuth**, la **aserción de identidad**, la conexión a **varios servidores** y la
  **caché** de respuestas están en **[Clientes](../client/index.md)**.
* Las **solicitudes de varias idas y vueltas (multi-round-trip)** y las **suscripciones** están en
  **[Dentro de tu handler](../handlers/index.md)**, porque ambas son cosas que un
  handler *hace*.
* Las **plantillas de URI** están en **[Servidores](../servers/index.md)**, junto a Recursos.
* **[Versiones del protocolo](../protocol-versions.md)** y
  **[Funcionalidades obsoletas](../deprecated.md)** están en **Empieza aquí**.

Si no tienes claro si necesitas esta sección, no la necesitas.
