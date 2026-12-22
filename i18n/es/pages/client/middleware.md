---
translation:
  sections: [a44904076ac54679, b82249c9c882e37a, a7422f48bdb124b6, 0dd44fa998d6fb6d, 2b0059a0560667d5, 64a2f2f450577faa, 6c1e542cf5e91956]
  tool: 1
---
# Middleware de cliente {#client-middleware}

Un **middleware de cliente** es una función asíncrona que envuelve las solicitudes y notificaciones que envía tu `Client`. Úsalo para registrar, aprobar o reintentar cada llamada, incluidas las que un framework de agentes hace con tu cliente.

Trabaja con mensajes MCP, así que es igual en todos los transportes. Para configurar encabezados HTTP, consulta **[Transportes del cliente](transports.md#bring-your-own-httpx2asyncclient)**. Para servidores, consulta **[Middleware](../advanced/middleware.md)**.

!!! warning
    El middleware es **provisional**: puede cambiar en una versión menor 2.x.

## Enviar un ID de conversación con cada solicitud {#sending-a-conversation-id-with-every-request}

Supón que quieres que los logs del servidor muestren de qué conversación viene cada solicitud. En lugar de pasar `meta=` en cada llamada, añade el ID en un middleware:

```python title="client.py" hl_lines="12-14 18-19"
--8<-- "docs_src/client_middleware/tutorial001.py"
```

* `message.with_meta(...)` devuelve una copia del mensaje con esas entradas de `_meta` definidas. Una herramienta del servidor las lee de `ctx.request_context.meta`.
* `call_next(message)` envía el mensaje y devuelve el resultado como un `dict`. Si el servidor responde con un error, `call_next` lanza `MCPError`.
* El middleware ve las variables de contexto de la tarea que hizo la llamada, así que cada conversación concurrente envía su propio ID.

El valor `None` elimina una entrada. También funciona con las entradas que añade el SDK, como un `traceparent` que no quieras enviar a un servidor de terceros.

## Preguntar al usuario antes de ejecutar una herramienta {#asking-the-user-before-a-tool-runs}

Cuando un modelo elige a qué herramientas llamar, el usuario debería poder decir que no. Este middleware deja pasar las búsquedas y pide confirmación para todas las demás herramientas:

```python title="client.py" hl_lines="19-25 29"
--8<-- "docs_src/client_middleware/tutorial002.py"
```

```text
Run 'order_book' with {'title': 'Dune'}? [y/N]
```

* `message` contiene `method` y `params`, con los nombres de los campos tal como se transmiten.
* Si el usuario se niega, `ask_first` no llama a `call_next`, así que el servidor nunca recibe la solicitud. `call_tool` devuelve el resultado de error, que le indica al modelo lo que pasó.
* Para que el usuario pueda editar los argumentos, pasa `dataclasses.replace(message, params=...)` a `call_next`.
* Cada ronda de una [solicitud de varias idas y vueltas](../handlers/multi-round-trip.md) (multi-round-trip) pasa por el middleware, así que se le pregunta al usuario una vez por ronda.

## Reintentar tras un error de red {#retrying-after-a-network-error}

Con Streamable HTTP, una solicitud puede fallar porque la conexión se cortó o se rechazó. Para enviarla de nuevo, vuelve a llamar a `call_next`:

```python title="client.py" hl_lines="18-25 30"
--8<-- "docs_src/client_middleware/tutorial003.py"
```

* Pasa [`keep_open_on_network_error=True`](index.md#network-errors). Sin esa opción, un error de red puede cerrar todo el cliente antes de que el middleware llegue a reintentar.
* Reintenta solo las solicitudes que se puedan repetir sin riesgo. Puede que el servidor haya ejecutado la herramienta antes de que se cortara la conexión, así que al reintentar `order_book` podrían pedirse dos libros.
* No reintentes `subscriptions/listen`, porque el suscriptor no sabría que se perdió eventos.

El primer middleware de la lista es el más externo: es el primero en ver la solicitud y el último en ver el resultado. Con `middleware=[ask_first, retry]`, un reintento no vuelve a preguntar al usuario. **[Orden del middleware](../advanced/extension-points.md#middleware-order)** enumera todos los pasos.

## Almacenamiento en caché {#caching}

Una llamada que se atiende desde la **[caché](caching.md)** no ejecuta ningún middleware. Por eso la caché está desactivada por defecto si añades algún middleware o si lo hace una extensión.

Para activar la caché, pasa `cache=CacheConfig()`. Es seguro con `retry`, pero no con un middleware que haga que llamadas idénticas devuelvan resultados distintos. Por ejemplo, si alguno añade el usuario actual, un usuario puede recibir el resultado en caché de otro.

## Filtrar las notificaciones del servidor {#filtering-notifications-from-the-server}

Para leer las notificaciones que el cliente *recibe*, usa un **[callback](callbacks.md)**. Para modificarlas o descartarlas antes de que lleguen a cualquier callback o suscripción, o a la caché, añade `NotificationFilter(fn)` a la lista `middleware`.

`fn` es una función `def` normal que recibe `message`. Para entregar el mensaje, devuélvelo tal cual o como una copia modificada. Para descartarlo, devuelve `None`.

## Resumen {#recap}

* Un middleware de cliente es `async (message, call_next) -> result` y se pasa como `Client(middleware=[...])`.
* `message.with_meta(...)` añade, modifica y elimina entradas de `_meta`.
* Devuelve tu propio resultado para impedir que se envíe una solicitud. Vuelve a llamar a `call_next` para reintentarla.
* Un cliente con middleware solo usa la caché si le pasas un `CacheConfig`.
* `NotificationFilter(fn)` modifica o descarta las notificaciones del servidor.
