# Advanced

The other sections cover everything an ordinary server or client needs.
This section is the escape hatches you reach for when `MCPServer`'s convenience
layer is in the way:

* **[The low-level Server](low-level-server.md)**: the class `MCPServer` is built on.
  Hand-written schemas, `on_*` handlers, nothing checked for you, and custom JSON-RPC
  methods of your own.
* **[Pagination](pagination.md)**: return a long list in pages from the low-level `Server`.
* **[Middleware](middleware.md)**: run your own code around every request and notification.
* **[Header parameters](header-parameters.md)**: let a gateway route a tool call on one
  of its arguments.

A few things you might reasonably look for here live where you'd actually use them
instead:

* **MCP Apps**, **Skills** and **writing an extension** are under **[Extensions](extensions.md)**.
* **Authorization** is under **[Run and deploy](../run/index.md)** because you
  protect a server where you deploy it.
* **OAuth**, **identity assertion**, connecting to **multiple servers**, and the
  response **cache** are all under **[Clients](../client/index.md)**.
* **Multi-round-trip requests** and **Subscriptions** are under
  **[Inside your handler](../handlers/index.md)** because both are things a
  handler *does*.
* **URI templates** is under **[Servers](../servers/index.md)**, next to Resources.
* **[Protocol versions](../protocol-versions.md)** and
  **[Deprecated features](../deprecated.md)** are under **Get started**.

If you're not sure whether you need this section, you don't.
