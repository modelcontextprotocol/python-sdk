# OAuthClientProvider

!!! tip
    For new code, start with **[OAuth](oauth.md)**, which needs less setup and also covers
    [applications with many users](oauth-many-users.md). The providers on this page are still
    supported, and you can [move to `mcp.client.oauth`](#moving-to-mcpclientoauth) when it suits you.

Some MCP servers are protected. Send them a request without a token and they answer `401 Unauthorized`.

**`OAuthClientProvider`** is one way to get the token. It is not an MCP object at all. It is an `httpx2.Auth`, the standard httpx2 hook for "do something to every request". You attach it to an `httpx2.AsyncClient`, hand that client to the Streamable HTTP transport, and stop thinking about it.

This page is the client side. Making your own server demand a token is **[Authorization](../run/authorization.md)**.

## The provider

```python title="client.py" hl_lines="44-53"
--8<-- "docs_src/oauth_clients/tutorial001.py"
```

You give it four things:

* `server_url`: the MCP endpoint you are connecting to. The provider discovers everything else from it.
* `client_metadata`: what you would type into an authorization server's "register an application" form.
* `storage`: where tokens live between runs.
* `redirect_handler` and `callback_handler`: the two moments a human is involved.

Nothing else in the file mentions OAuth. `main()` never sees a token.

### Client metadata

`OAuthClientMetadata` is the real [RFC 7591](https://datatracker.ietf.org/doc/html/rfc7591) registration document, as a Pydantic model.

You set two fields. The defaults fill in the rest: `grant_types` is already `["authorization_code", "refresh_token"]` and `response_types` is already `["code"]`, which is exactly the flow this provider runs.

!!! check
    Because it is a Pydantic model, it validates **before a single byte goes over the network**.
    Leave out `redirect_uris` and construction fails on the spot with a `ValidationError` that
    names the field:

    ```text
    redirect_uris
      Field required [type=missing, input_value={'client_name': 'Bookshop Agent'}, input_type=dict]
    ```

    No browser opened, no half-finished registration left behind on the authorization server.

### Token storage

**`TokenStorage`** is a `Protocol` with four async methods. You don't inherit from anything; write the methods and any class is a token store:

* `get_tokens` / `set_tokens` hold the `OAuthToken`: access token, refresh token, expiry, scope, and who issued it to which client (`bound_issuer`, `bound_client_id`). Store every field. If `get_tokens` returns a token without `bound_issuer` and `bound_client_id`, the provider doesn't refresh it, and the user has to sign in again when it expires.
* `get_client_info` / `set_client_info` hold the `OAuthClientInformationFull` the authorization server issued when the provider registered you, including your `client_id`.

The in-memory version above works. It also forgets everything when the process exits, so the next run does the whole dance again. Persist it to a file or your platform's keyring and the next run is silent.

!!! tip
    Store `client_info`, not only the tokens. The provider registers dynamically the first time it
    finds no stored `client_info`. Throw it away and you mint a fresh registration on every run.

### The two handlers

The authorization code flow needs a human exactly once: someone has to sign in and click "allow".

* **`redirect_handler`** is awaited with the fully-built authorization URL. The `client_id`, the `redirect_uri`, the `state` and the PKCE challenge are already in it. Your only job is to get a browser there. A desktop app calls `webbrowser.open`; this file prints it.
* **`callback_handler`** is awaited next. It waits until the user lands back on your `redirect_uri` and returns that redirect's query parameters as an `AuthorizationCodeResult`.

A real client runs a small local HTTP server on the redirect URI instead of calling `input()`. The shape is identical: get redirected, hand back `code`, `state`, and `iss`.

!!! warning
    Pass `state` and `iss` through exactly as they arrived. The provider compares `state` to the one
    it generated and `iss` to the issuer it discovered, and refuses a mismatch. They are the CSRF
    and server-mix-up defences.

### Into the `Client`

Look at `main()`. The provider goes on the **httpx2 client**, the httpx2 client goes into `streamable_http_client(url, http_client=...)`, and that transport goes into `Client`.

`streamable_http_client` has no `auth=` keyword. Anything HTTP-level (auth, headers, timeouts, proxies) belongs on the `httpx2.AsyncClient` you bring. That layering is **[Client transports](transports.md)**. If auth is all you need to set, `Client(url, auth=oauth)` builds the HTTP client for you.

## What the provider does for you

The first time `Client` sends a request, the server answers `401`. The provider takes over:

1. **Discovery.** It reads the `WWW-Authenticate` header, fetches the server's Protected Resource Metadata from `/.well-known/oauth-protected-resource`, learns which authorization server protects this resource, and fetches *that* server's metadata. (An older server that publishes no resource metadata is asked for authorization server metadata at its own origin instead.) Either way the metadata must name, as its `issuer`, the server it was fetched for; anything else is refused.
2. **Registration.** Nothing in storage? It registers you dynamically with your `OAuthClientMetadata` and stores the result.
3. **Authorization.** It generates the PKCE pair and a `state`, builds the authorization URL, awaits your `redirect_handler`, then awaits your `callback_handler` for the code.
4. **Exchange.** It trades the code for an `OAuthToken`, stores it, and replays your original request with `Authorization: Bearer ...`.

After that it is quiet. Tokens come out of storage, an expired access token is refreshed with the refresh token, and only when none of that works does it run the flow again. Refreshing also works after your client restarts: when the MCP server rejects a stored token with a `401`, the provider runs discovery, checks that the authorization server is still the one that issued the token, and refreshes the token.

One transport rule applies to all of these requests: like the MCP request they run inside, they follow a redirect only when it stays on the same origin and keeps the method (a trailing-slash 307/308, say), and treat any other redirect as that URL not answering.

They also carry that MCP request's `User-Agent`. No other header is copied from it, because the authorization server may be a third party.

You wrote none of it. The remaining keyword arguments are optional. `select_scopes`, `client_metadata_url` and `generate_state` each have a section below.

### Try it

The in-memory `Client(server)` your tests use is no help here: the whole point of the flow is an HTTP `401`, and there is no HTTP between an in-memory client and its server.

The repository ships the live version. `examples/servers/simple-auth/` runs a standalone authorization server and a protected MCP server; `examples/clients/simple-auth-client/` is this page's client grown into a small CLI. Its README has the two commands: start the servers, run the client against them, and you watch the four steps go by.

## Choosing scopes

By default, the MCP server decides which scopes you request. The provider requests the scopes in the `WWW-Authenticate` header of the `401`, or else all the ones in the server's Protected Resource Metadata. They overwrite any `scope` you configured.

To choose for yourself, pass **`select_scopes`**:

```python title="client.py" hl_lines="44-45 57"
--8<-- "docs_src/oauth_clients/tutorial003.py"
```

It receives the scopes the provider is about to request and returns the ones you want. If the server advertises `books:read`, `books:write` and `billing:admin`, this client registers and signs in with only `books:read`. A token or registration you already have in storage keeps its scopes.

You can also add scopes, or ignore the argument and return a fixed list. Keep `offline_access` when it's there: some authorization servers won't issue a refresh token without it.

Your function runs again when the server answers a request with a `403` asking for more scopes. If you leave those out, the request fails and the provider keeps the token it has.

!!! warning
    An empty list doesn't mean "no access". It sends no `scope` at all, and the authorization
    server may grant its defaults.

If the MCP server doesn't specify any scopes, the provider falls back to every scope the *authorization server* lists. That fallback is **[deprecated](../deprecated.md#deprecated-sdk-helpers)**, so for such a server, return a fixed list.

## Client ID Metadata Documents

The 2026-07-28 revision of the spec deprecates dynamic client registration in favor of **Client ID Metadata Documents** (CIMD). Instead of POSTing a fresh registration to every authorization server it meets, your client publishes one JSON document about itself at a stable HTTPS URL, and that URL *is* its `client_id`. The authorization server fetches the document; the provider never touches it.

The SDK already speaks it: pass the URL as `client_metadata_url=` when you construct the provider. When the authorization server's metadata advertises `client_id_metadata_document_supported: true`, the provider skips the `/register` request entirely: the URL goes into the flow as the `client_id`, and there is no `client_secret`. When the server doesn't advertise it (most don't yet), or you never pass a URL, the provider falls back to dynamic registration **silently**, and everything above works exactly as described. Stored `client_info` still wins over both.

The URL must be HTTPS with a non-root path; anything else is a `ValueError` at construction, before any network happens. The shipped `examples/clients/simple-auth-client/` takes it as the `MCP_CLIENT_METADATA_URL` environment variable.

## Your own `state`

Say your app signs in many bookshops through one redirect URI. When a user is redirected there, you need to know which shop is signing in.

The authorization server sends `state` back unchanged, so you can put the shop's ID in it. Pass **`generate_state`**:

```python title="client.py" hl_lines="17-18 29"
--8<-- "docs_src/oauth_clients/tutorial004.py"
```

The provider calls your function for each sign-in. Your redirect endpoint reads the shop's ID from `state` and passes `code`, `state` and `iss` to that shop's waiting `callback_handler`. The provider still checks that `state` is exactly what your function returned.

!!! warning
    `state` is the CSRF defence, so it has to be unguessable and new every time. Always include
    a random part. It is also visible in the URL, so keep secrets out of it.

    In your redirect endpoint, check that the browser's session belongs to the shop whose ID is in
    `state`. Otherwise one shop can send its authorization URL to another and get that shop's token.

## Machine to machine

A nightly job, a CI step, another service. There is no browser and nobody to click "allow". That is the **client credentials** grant: you already hold a `client_id` and a `client_secret`, and the token endpoint is the whole flow.

`ClientCredentialsOAuthProvider` is the same `httpx2.Auth`, minus the human:

```python title="client.py" hl_lines="4 27-33"
--8<-- "docs_src/oauth_clients/tutorial002.py"
```

What changed:

* No `OAuthClientMetadata`, no handlers. You pass `client_id` and `client_secret`; the provider builds a minimal `client_credentials` registration around them and skips dynamic registration entirely.
* `issuer` names the authorization server that issued those credentials; use the `issuer` value its `/.well-known/oauth-authorization-server` document returns. Discovery still runs as above, but token requests are only ever built from metadata for *that* issuer; if the MCP server points anywhere else, the flow stops with an `OAuthFlowError` instead. Leaving it out is deprecated and it becomes required in 3.0 (see **[Deprecated features](../deprecated.md#deprecated-sdk-helpers)**); until then the provider warns and uses whichever authorization server discovery finds.
* Everything downstream is identical: the same `TokenStorage`, the same [`select_scopes`](#choosing-scopes), the same `httpx2.AsyncClient(auth=...)`, the same `streamable_http_client`.

By default the secret travels as HTTP Basic auth on the token request (`client_secret_basic`). Pass `token_endpoint_auth_method="client_secret_post"` to put it in the form body instead. Some authorization servers only accept one of the two.

!!! tip
    Read `client_secret` from the environment or a secret manager, never from source control.

!!! info
    One more provider lives in `mcp.client.auth.extensions.client_credentials`:
    **`PrivateKeyJWTOAuthProvider`**, for clients that authenticate with a JWT instead of a
    shared secret (`private_key_jwt`, the key-pair and workload-identity flavour). It follows
    the same pattern: construct one (it takes the same optional `issuer`), put it on `auth=`. The same module ships
    `SignedJWTParameters` and `static_assertion_provider`, two helpers that build its assertion.

There is one more no-human situation: the client belongs to an enterprise whose identity provider, not the user, decides which MCP servers it may reach. That is a different grant with its own trust model and its own page, **[Identity assertion](identity-assertion.md)**.

## When it fails

When the OAuth flow goes wrong, the provider raises an `OAuthFlowError` from `mcp.client.auth`. It has two subclasses. `OAuthRegistrationError` means registration did not yield a client you can use: the authorization server refused to register you, or it did register you but with credentials this flow cannot use (for instance an authentication method it does not implement). `OAuthTokenError` means a token could not be obtained: the token endpoint said no, or a stored client record carries an authentication method this client cannot apply, which is reported while building the token request rather than sent. One `except OAuthFlowError:` covers discovery, registration, authorization, and exchange.

Not everything is a flow error. The network can still fail; those are ordinary `httpx2` exceptions and pass through untouched.

## Moving to `mcp.client.oauth`

| `mcp.client.auth` | `mcp.client.oauth` |
| --- | --- |
| `OAuthClientProvider` | [`BrowserAuth`](oauth.md#signing-in-with-a-browser), or [`OAuthApp`](oauth-many-users.md) for many users |
| `TokenStorage` | [`FileOAuthStore`](oauth.md#staying-signed-in), or [your own `OAuthStore`](oauth-many-users.md#writing-a-store) |
| `redirect_handler` and `callback_handler` | Built into `BrowserAuth`, or an [`authorization_handler`](oauth-customising.md#your-own-sign-in-interface) |
| `ClientCredentialsOAuthProvider` | [`ClientCredentialsAuth`](oauth.md#machine-to-machine) |
| OAuth requests use your HTTP client's proxy and TLS settings | Pass `http_client_factory=lambda: httpx2.AsyncClient(...)` with those settings |
| `OAuthFlowError` | [`OAuthError`](oauth.md#handling-errors) |

The two packages store tokens differently, so after you switch, each user signs in once more. To avoid that, copy their tokens with **`set_tokens`**:

```python title="migrate.py" hl_lines="27"
--8<-- "docs_src/oauth_clients/tutorial005.py"
```

* `auth` comes from `BrowserAuth.for_server(url)` or `OAuthApp.auth(url, user_id=...)`.
* The example is for a dynamically registered client. It copies tokens only if their client ID and issuer match the stored client's. Version 2.3 and earlier didn't store those with the tokens, so users with older tokens sign in again.
* `overwrite=False` keeps any tokens that are already in the new store.
* `set_tokens` raises `OAuthError` if the MCP server now uses a different authorization server.

Then delete the old copy, because a refresh token may work only once.

## Recap

* `OAuthClientProvider` is an `httpx2.Auth`. Put it on an `httpx2.AsyncClient`, pass that to `streamable_http_client(url, http_client=...)`, and `Client` never knows OAuth happened.
* You supply four things: the server URL, an `OAuthClientMetadata`, a `TokenStorage`, and the redirect/callback handler pair.
* `TokenStorage` is a `Protocol`: four async methods, no base class. Persist `client_info` as well as the tokens.
* Discovery, registration (dynamic, or via a **Client ID Metadata Document**), PKCE, the `state` and `iss` checks, and token refresh are the provider's job, not yours.
* The server decides which scopes you request, unless you pass `select_scopes`.
* `ClientCredentialsOAuthProvider` is the no-human version: `client_id` + `client_secret`, no handlers, no browser.
* `generate_state` puts your own data in `state`, for when many sign-ins share one redirect URI.
* Every OAuth failure is an `OAuthFlowError`; `OAuthRegistrationError` and `OAuthTokenError` are its subclasses.

The other half of this handshake, making your *server* demand the token, is **[Authorization](../run/authorization.md)**.
