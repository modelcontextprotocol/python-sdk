# Server Cards & discovery

A **Server Card** is a small static JSON document that describes a remote MCP
server — its identity, where it can be reached, and which protocol versions it
speaks — so a client can learn all of that *before* it connects. An **AI
Catalog** is the index that lists a host's cards at a well-known URL, so a client
that knows only a domain can discover the servers behind it.

The SDK provides server-side publishing helpers for
[SEP-2127](https://github.com/modelcontextprotocol/modelcontextprotocol/pull/2127).
Client discovery helpers are not included.

!!! warning "Experimental"

    Server Cards and AI Catalogs are **experimental**. Everything on this page
    lives under `mcp.server.experimental` and `mcp.shared.experimental`,
    and may change — or be removed — in any release,
    without a deprecation cycle. Opt in deliberately, and pin your SDK version if
    you ship on top of it.

A card describes *connectivity*, not capability: it never lists tools, resources,
or prompts. Those stay subject to the normal runtime `list` calls after you
connect. The card only tells a client **how** to reach a server, not what it can
do once connected.

## How discovery works

```mermaid
sequenceDiagram
    participant C as Client
    participant H as Host (example.com)
    C->>H: GET /.well-known/ai-catalog.json
    H-->>C: AI Catalog { entries: [ { url, type } ] }
    C->>H: GET the card URL from a catalog entry
    H-->>C: Server Card { name, version, remotes[] }
    C->>H: connect to remotes[].url (Streamable HTTP or legacy SSE)
```

An AI Catalog entry can also embed a card inline. Cards are advisory; the live
connection takes precedence.

## What's in a card

| Field | Meaning |
| --- | --- |
| `name` | Reverse-DNS `namespace/name` identifier, e.g. `com.example/dice-roller`. |
| `version` | Exact server version (SHOULD be semver; ranges/wildcards are rejected). |
| `description` | One-line human summary (≤ 100 chars). |
| `title` | Optional display name. |
| `website_url` | Optional homepage / documentation link. |
| `repository` | Optional source-repository metadata. |
| `icons` | Optional sized icons for a UI. |
| `remotes` | Reachable HTTP endpoints. Use `streamable-http` for new servers; `sse` describes legacy servers. |
| `meta` | Optional `_meta` extension metadata, reverse-DNS namespaced. |

When constructing a `ServerCard` directly, supply `name`, `version`, and
`description`. The model emits the canonical `$schema` by default.

## Building and serving a card

Build a card from a server's identity with `build_server_card`, then attach it to
the server's ASGI app with `mount_server_card` and advertise it in an AI Catalog
with `mount_ai_catalog`. `build_server_card` takes any object exposing the
standard identity attributes — the low-level `Server` here, but a high-level
`MCPServer` works too:

```python title="server.py"
--8<-- "docs_src/server_cards/tutorial001.py"
```

`build_server_card` reads `version`, `title`, `description`, `website_url`, and
`icons` off the server, and raises `ValueError` if `version` or `description` is
unset — a card cannot exist without them. The `name` you pass is the reverse-DNS
identifier and is validated against the `namespace/name` pattern. Pass the
public MCP endpoint as an absolute `url`, without credentials or template
variables. It becomes the card's Streamable HTTP remote unless you supply
`remotes` explicitly. The builder does not infer a URL from incoming requests.

Because discovery happens *before* authentication, a client must be able to read
both routes **unauthenticated**. `mount_server_card` and `mount_ai_catalog` place
their routes before existing routes, including catch-all routes. They do **not**
exempt them from authentication enforced as global ASGI middleware. If you gate
the app with auth middleware, either exclude
the discovery paths there (e.g. skip enforcement for the card path and
`/.well-known/ai-catalog.json`) or serve the card and catalog from a separate,
unauthenticated sub-app mounted alongside the protected one. If you mount the MCP
endpoint at a non-default path, pass a matching `path` to `mount_server_card` (the
convention is `<streamable-http-url>/server-card`); the catalog entry carries the
real URL, so any reachable path works.

For mounting the MCP app itself into a larger Starlette/FastAPI application, see
[Add to an existing app](../run/asgi.md).

## Hosting a card as a static file

Nothing requires a running server. A card and catalog are plain Pydantic models,
so you can serialize them and serve the JSON from any web server or CDN:

```python title="publish.py"
--8<-- "docs_src/server_cards/tutorial002.py"
```

Serialize with `by_alias=True` so the wire names (`$schema`, `_meta`, `type`) are
emitted, and `exclude_none=True` so unset optional fields are dropped.

## Discovery HTTP semantics

The routes `mount_server_card` and `mount_ai_catalog` install serve their payload
with a fixed set of discovery headers (`DISCOVERY_HEADERS`):

| Header | Value | Why |
| --- | --- | --- |
| `Access-Control-Allow-Origin` | `*` | Browser clients fetch cards cross-origin. |
| `Access-Control-Allow-Methods` | `GET` | Discovery is read-only. |
| `Access-Control-Allow-Headers` | `Content-Type, If-None-Match` | Allows the negotiated content type and cross-origin conditional GETs. |
| `Access-Control-Expose-Headers` | `ETag` | Lets browser scripts read the `ETag` to revalidate later. |
| `Cache-Control` | `public, max-age=3600` | Cards change rarely; let clients and CDNs cache. |

The routes also answer the `OPTIONS` preflight (with `204 No Content` and these
headers) that a browser sends before a cross-origin conditional GET, because
`If-None-Match` is not a CORS-safelisted request header.

The card route responds with `application/mcp-server-card+json`; the catalog route
with `application/ai-catalog+json`.

Each response also carries a **strong `ETag`** — the SHA-256 of the serialized
body. A client that sends `If-None-Match` with the stored ETag gets a `304 Not
Modified` when the document is unchanged, so an unchanged card costs no payload:

```text
GET /.well-known/ai-catalog.json
If-None-Match: "6b86b273ff34fce19d6b804eff5a3f57…"

304 Not Modified
```

The catalog is served from the well-known path
`/.well-known/ai-catalog.json`.

## Catalog identifiers

Each MCP entry in a catalog is identified by a `urn:air:` URN derived from the
card's `name`. The reverse-DNS namespace is flipped to forward-DNS and the name
suffix appended:

| Card `name` | Catalog identifier |
| --- | --- |
| `com.example/weather` | `urn:air:example.com:mcp:weather` |
| `example/dice` | `urn:air:example:mcp:dice` |

`server_card_entry` computes this for you and emits only the identifier, type,
and card URL. Human-readable fields remain on the card so the catalog cannot
drift from it.
