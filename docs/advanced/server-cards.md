# Server Cards & discovery

A **Server Card** describes a remote MCP server and its connection endpoints.
An **AI Catalog** advertises cards at `/.well-known/ai-catalog.json`. Each entry
links to a card or embeds one inline. Clients find card URLs in the catalog,
not by guessing the path.

!!! warning "Experimental"

    The SDK provides publishing and client discovery for
    [SEP-2127](https://github.com/modelcontextprotocol/modelcontextprotocol/pull/2127).
    These APIs may change without notice.

Cards only describe connectivity. Use normal MCP requests to list tools,
resources, and prompts. If the card and the live connection disagree, the
live connection takes precedence.

## Publish a card and catalog

`build_server_card` copies identity from a `Server` or `MCPServer` with a
version and description. Pass a reverse-DNS `namespace/name` and the public
Streamable HTTP URL explicitly. For multiple remotes or legacy SSE, construct
a `ServerCard` directly.

```python title="server.py"
--8<-- "docs_src/server_cards/tutorial001.py"
```

In this example, the recommended card path is `/mcp/server-card` because the
MCP endpoint is `/mcp`. `server_card_entry` derives the catalog identifier
from the card's name, e.g. `com.example/dice-roller` becomes
`urn:air:example.com:mcp:dice-roller`.

The route factories serve the discovery media types with CORS, caching and
conditional `ETag` responses. Register both routes before catch-all routes and
make them accessible without authentication. Adding a route does not bypass
global auth middleware. See [Add to an existing app](../run/asgi.md) for ASGI
composition.

To publish static JSON instead, call
`model_dump_json(by_alias=True, exclude_none=True)` on both models and serve the
files at the same URLs.

## Discover cards as a client

`mcp.client.experimental.server_card` fetches and validates catalogs and cards
with an `httpx2.AsyncClient`. Pass `http_client=` to reuse your own client, for
example with custom TLS or a proxy.

```python title="client.py"
--8<-- "docs_src/server_cards/tutorial002.py"
```

- `fetch_ai_catalog("example.com")` fetches
  `https://example.com/.well-known/ai-catalog.json`. `fetch_server_card(url)`
  fetches one card, such as `<mcp-url>/server-card`.
- Only HTTPS URLs are accepted, plus HTTP on `localhost`, `127.0.0.1` and
  `[::1]` for local development.
- Redirects are never followed, even if your client follows them. A 3xx
  response raises `ServerCardError`.
- Pass `etag=` from a previous result to send `If-None-Match`. On a 304,
  `not_modified` is true and you keep your copy.
- `trusted_extensions_info` returns a remote's `extensions_info` only when the
  card came over HTTPS from the remote's own origin. Inline catalog entries are
  never trusted.

Card contents are advisory. After connecting, compare what matters to you
with the live connection, for example `card.version` with the initialize
result's `server_info.version`. If they differ, the live connection wins.
