---
translation:
  sections: [3915ee81a7a7cafa, 42288e2fbd9043b3, d42ec9bbba09d71b, 82cfd88f5a321655]
  tool: 1
---
# Puntos de extensión {#extension-points}

Un **punto de extensión** es una API pública que permite a un paquete independiente añadir comportamiento a un cliente o a un
servidor. [SEP-3371](https://github.com/modelcontextprotocol/modelcontextprotocol/pull/3371) define
tres: registro, métodos personalizados y middleware.

El SDK implementa SEP-3371 tanto para el rol de cliente como para el de servidor, con
[algunas diferencias](#differences-from-the-sep). Para ver ejemplos, consulta **[Usar extensiones](extensions.md)** y
**[Escribir una extensión](writing-extensions.md)**.

| | Servidor | Cliente |
| --- | --- | --- |
| **Registro** | | |
| Habilitar una extensión | `MCPServer(extensions=...)`, `apply_extensions()` | `Client(extensions=...)` |
| Declarar su capacidad | `identifier`, `settings()` | `identifier`, `settings()` |
| Declarar dependencias | `requires_extensions`, `requires_capabilities` | `requires_extensions`, `requires_capabilities` |
| Listar las extensiones registradas | `server.extensions`, `on_extensions_registered()` | `client.extensions`, `on_extensions_registered()` |
| Leer las capacidades del otro extremo | `client_capabilities` en `ctx.session` | `client.server_capabilities` |
| **Métodos personalizados** | | |
| Manejar | `Method.server_binding()` en `methods()`, `Server.add_method()` | `Method.client_binding()` en `notifications()` |
| Enviar | `ctx.session.notify()` | `client.request()`, `client.notify()` |
| **Middleware** | | |
| Añadir desde una aplicación | `MCPServer(middleware=...)`, `server.middleware` | `Client(middleware=...)` |
| Añadir desde una extensión | `middleware_layers()` | `middleware_layers()` |
| Envolver los mensajes del cliente | `MethodMiddleware`, `async (ctx, call_next)` | `async (message, call_next)` |
| Envolver las notificaciones del servidor | `OutgoingMiddleware` | `NotificationFilter` |

## API provisionales {#provisional-apis}

Una API **provisional** puede cambiar en una versión menor 2.x. El middleware es provisional. Estas API también son
provisionales hasta que SEP-3371 tenga el estado Final:

* `Method`, `client.request()`, `client.notify()`, `ctx.session.notify()` y cualquier otra llamada que reciba un
  `Method`.
* `apply_extensions`, `ResourceProvider`, `MCPServer.extensions`, `ctx.extension_state()`, `ctx.with_meta()`
  y `client.extension()`.
* `extension_lifespan`, `requires_extensions`, `requires_capabilities` y `on_extensions_registered` de una extensión.

Algunas tienen una alternativa estable:

| Para | Usa |
| --- | --- |
| Manejar una solicitud personalizada | `MethodBinding(name, params_type, handler)`, devuelto desde `methods()` |
| Enviar una solicitud personalizada | `client.session.send_request()` con una subclase de `Request` |
| Manejar una notificación personalizada en el cliente | Un `NotificationBinding`, devuelto desde `notifications()` |
| Ejecutar código antes y después de una llamada a una herramienta en el servidor | Una sobrescritura de `Extension.intercept_tool_call()` |

## Orden del middleware {#middleware-order}

En ambos lados, el middleware de la aplicación se ejecuta primero, en el orden de la lista. Le sigue el middleware
de cada extensión, en el orden de `extensions=[...]` y luego en el de su propia lista. Los resultados, los errores y
las notificaciones del servidor pasan en orden inverso. Las dependencias no influyen en el orden.

Cuando el cliente envía una solicitud:

1. El cliente consulta su caché, serializa los parámetros y añade sus propias entradas de `_meta`, incluido
   el contexto de traza.
2. Se ejecuta el middleware de la aplicación.
3. Se ejecuta el middleware de las extensiones.
4. El cliente añade el ID de solicitud, el token de progreso y los encabezados HTTP, y envía la solicitud.
5. El resultado vuelve a través del middleware y luego el cliente lo valida.

Cuando el servidor recibe una solicitud:

1. El transporte comprueba la autorización y analiza el mensaje JSON-RPC.
2. Se ejecuta el middleware integrado del SDK y luego el de la aplicación.
3. El servidor localiza el handler y valida los parámetros.
4. Se ejecuta el middleware de las extensiones.
5. Se ejecutan los hooks `intercept_tool_call` o los proveedores de recursos, y luego el handler.
6. El resultado vuelve a través del middleware de las extensiones. Después, el servidor lo valida, lo
   serializa y lo devuelve a través del middleware de la aplicación.

Para ejecutar tu propio middleware entre dos extensiones, crea una subclase de la primera y devuelve
`[*super().middleware_layers(), your_middleware]` desde `middleware_layers()`.

Los mensajes del flujo de respuesta de una misma solicitud mantienen el orden. El servidor maneja las distintas solicitudes
y notificaciones de forma concurrente, así que sus handlers pueden empezar en cualquier orden.

## Diferencias con la SEP {#differences-from-the-sep}

Estas son las diferencias que con más probabilidad afectarán a tu extensión:

* Si un nombre de herramienta o una URI de recurso ya están registrados, `MCPServer` escribe una advertencia en el log y conserva el
  primero en lugar de lanzar un error. Ponles un prefijo a tus herramientas y recursos.
* Un `NotificationFilter` es síncrono y no tiene `call_next`. Para esperar algo con `await` cuando llegue una
  notificación personalizada, usa `Method.client_binding()`.
* El middleware del cliente no ve la notificación `notifications/cancelled` que envía el SDK. Para hacer limpieza tras una
  solicitud cancelada, pon `call_next` dentro de un `try`/`finally`.
* En las solicitudes y los resultados del protocolo base, el SDK descarta las entradas de `_meta` cuyo valor es `null`. Trata igual una
  entrada ausente y un `null`.
