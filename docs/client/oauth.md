# OAuth

A protected MCP server answers `401 Unauthorized` until you send it an **access token**.

Pass `auth=` to `Client` and the SDK handles the token for you. What you pass depends on what you're building:

| You have | Use |
| --- | --- |
| A script, CLI or desktop application, with a person to sign in | [`BrowserAuth`](#signing-in-with-a-browser) |
| A service with its own credentials | [`ClientCredentialsAuth`](#machine-to-machine) |
| A token from somewhere else | [`BearerAuth`](#a-token-you-already-have) |
| A web application with many users | [`OAuthApp`](oauth-many-users.md) |

This page is the client side. To protect your own server, see **[Authorization](../run/authorization.md)**.

## Signing in with a browser

```python title="client.py" hl_lines="8-9"
--8<-- "docs_src/oauth/tutorial001.py"
```

`"Bookshop Agent"` is the name of your application, which the user may see when they approve it.

When the MCP server answers `401`, `BrowserAuth`:

1. Discovers the **authorization server**, which issues tokens for that MCP server.
2. Registers your application with it.
3. Opens the user's browser, and waits on a local port for them to approve.
4. Gets the tokens and sends your request again.

After that, it refreshes the access token when needed. The browser opens again if the tokens can no longer be refreshed, or if a request needs more **scopes** (permissions, such as `books:read`). If the user has already signed in to that MCP server five times in the last five minutes, the request raises `OAuthError` instead.

!!! tip
    `Client` takes `auth=` only with a URL. If you
    [bring your own HTTP client](transports.md#bring-your-own-httpx2asyncclient), pass the same
    object to that instead: `httpx2.AsyncClient(auth=auth)`. OAuth requests use a separate HTTP
    client, so if you need a proxy or a private CA, also pass
    `http_client_factory=lambda: httpx2.AsyncClient(...)` to `BrowserAuth`.

### Staying signed in

Tokens are kept in memory by default, so the user signs in on every run. To keep them between runs, pass a **store**:

```python title="client.py" hl_lines="8-9 19"
--8<-- "docs_src/oauth/tutorial002.py"
```

* `FileOAuthStore` encrypts the tokens and keeps them in a file in that directory. Several processes can share it.
* Each MCP server URL gets its own tokens, so one `BrowserAuth` is enough for all your servers.
* `for_server()` returns an object that manages one server's tokens. Its `authorize()` signs the user in now. Its `delete_tokens()` deletes the tokens, and asks the authorization server to revoke them.

To keep tokens somewhere else, [write your own store](oauth-many-users.md#writing-a-store).

### The encryption key

Generate the key once with `secrets.token_hex(32)`, and keep it out of your code and the store's directory. On a server or in a container, read it with `os.environ[...]`. Don't use `os.environ.get()`, because `None` turns encryption off.

In a CLI or desktop application, generate the key on the first run and keep it in the operating system's keychain. This example uses the [`keyring`](https://pypi.org/project/keyring/) package, which you install separately:

```python title="store.py"
import secrets

import keyring

from mcp.client.oauth import FileOAuthStore

key = keyring.get_password("bookshop", "store-key")
if key is None:
    key = secrets.token_hex(32)
    keyring.set_password("bookshop", "store-key", key)

store = FileOAuthStore("~/.bookshop", encryption_key=key)
```

`keyring` raises an error on a machine with no keychain, so use an environment variable there.

If you add, change or lose the key, users sign in again. Delete the old file, because the store can't read or revoke the tokens in it.

To store tokens unencrypted, pass `encryption_key=None`. Anyone with a copy of the file can then use them.

## Getting a client ID

An authorization server knows your application by its **client ID**. By default the SDK asks for one when the user first signs in, with Dynamic Client Registration. That needs no setup, but not every authorization server allows it, so there are two other ways: publish a [Client ID Metadata Document](#a-client-id-metadata-document), or [register by hand](#a-pre-registered-client). For both, you need to know your redirect URI.

### Redirect URIs

After the user approves, the authorization server sends their browser to your **redirect URI** with a code, which the SDK exchanges for tokens. The SDK has to know which authorization server issued the code, so that it sends the code only to that server ([RFC 9700](https://datatracker.ietf.org/doc/html/rfc9700#section-4.4.2)).

That is why a `redirect_uri` needs the placeholder **`{issuer_hash}`** in its path. The SDK replaces it with a hash of the **issuer**, which is the URL that identifies the authorization server. By default, `BrowserAuth` uses `http://127.0.0.1/{issuer_hash}/callback` on a free port.

### A Client ID Metadata Document

The MCP specification recommends this way, and deprecates Dynamic Client Registration. You publish a JSON document about your application at an HTTPS URL, and that URL is your client ID:

```json title="https://app.example.com/client.json"
{
  "client_id": "https://app.example.com/client.json",
  "client_name": "Bookshop Agent",
  "application_type": "native",
  "redirect_uris": ["http://127.0.0.1/cimd/callback"],
  "grant_types": ["authorization_code", "refresh_token"],
  "token_endpoint_auth_method": "none"
}
```

In `redirect_uris`, write `cimd` in place of `{issuer_hash}`. Every authorization server redirects to that same URI, so each one has to identify itself by adding an `iss` parameter ([RFC 9207](https://datatracker.ietf.org/doc/html/rfc9207)).

Pass the document's URL as `client_metadata_url`:

```python title="client.py" hl_lines="8"
--8<-- "docs_src/oauth/tutorial003.py"
```

The SDK uses it with authorization servers that support Client ID Metadata Documents and the `iss` parameter, and registers dynamically with the rest.

### A pre-registered client

Some authorization servers have you register your application by hand. Give them your redirect URI with the hash filled in. **`issuer_hash()`** returns the hash:

```python
from mcp.client.oauth import issuer_hash

value = issuer_hash("https://auth.example.com")
print(f"http://127.0.0.1:3030/{value}/callback")
```

Then put the client ID that you were given in a **`ServerSettings`**, which holds your options for one MCP server:

```python title="client.py" hl_lines="9-13"
--8<-- "docs_src/oauth/tutorial004.py"
```

* `issuer` is the authorization server you registered with. If the MCP server uses a different one, you get an `OAuthError`.
* `redirect_uri` is the one you registered, with the hash written as `{issuer_hash}`. `BrowserAuth` listens there instead of picking a free port.
* If you were given a secret, add `client_secret=` to the `RegisteredClient`, and `token_endpoint_auth_method=` if you know it.

### A fixed redirect URI

If you can't change a URI that you have registered, or the authorization server allows only certain paths, set `redirect_uri` and **`allow_fixed_redirect_uri=True`** in that MCP server's `ServerSettings`. That option also lets the SDK use your Client ID Metadata Document with an authorization server that doesn't support `iss`. Set it only for an MCP server that you trust, because the SDK may be unable to tell which authorization server issued a code.

## Machine to machine

A nightly job has nobody to sign in. It uses the **client credentials** grant, with a client ID and secret of its own:

```python title="client.py" hl_lines="10-16"
--8<-- "docs_src/oauth/tutorial005.py"
```

`issuer` is the authorization server that gave you those credentials. The SDK gets an access token from it, even if the MCP server lists a different authorization server, and replaces the token when it expires.

If your client has a private key instead of a secret, [pass `assertion_provider`](oauth-migration.md#with-a-private-key).

Create one `ClientCredentialsAuth` for each MCP server, and list only the `scopes` that it needs. The SDK doesn't add scopes that the MCP server asks for, because there is no user to approve them.

A token's **resource** is the URL where it is valid. The SDK requests a token for the MCP server's URL only. If the server's metadata has a different resource, such as its origin (`https://mcp.example.com`), you get an `OAuthError`. If nobody else runs a server on that origin, you can pass the origin as `resource=`.

## A token you already have

For an API key or a personal access token, use `BearerAuth`:

```python title="client.py" hl_lines="8"
--8<-- "docs_src/oauth/tutorial006.py"
```

It sends `Authorization: Bearer <token>` with every request, and raises `AuthorizationRequiredError` if the server rejects it. The URL must use HTTPS or a loopback address, unless you pass `allow_insecure_http=True`.

If the token changes over time, pass an async function that returns it. The SDK calls the function before each request.

## Handling errors

When authorization fails, you get an **`OAuthError`**. A plain `except` catches it, inside or outside `async with Client(...)`:

```python title="client.py" hl_lines="10-11"
--8<-- "docs_src/oauth/tutorial007.py"
```

`error.reason` is a short name for the cause. If the user declines, this prints `Could not sign in: access_denied`. The [`OAuthError` reference](../api/mcp/client/oauth/index.md#mcp.client.oauth.OAuthError) lists the values that your code can rely on.

An `OAuthError` fails only the current request, so a connected `Client` stays open. Four subclasses tell you what to do next:

| Exception | What happened | What to do |
| --- | --- | --- |
| `AuthorizationRequiredError` | There is no usable token, or it needs more scopes. | Ask the user to authorize. `BrowserAuth` does this for you. |
| `AuthorizationFailedError` | The user declined, or signing in didn't finish. | Offer to start again. |
| `OAuthUnavailableError` | A server or your store is temporarily unavailable. | Try again later. The stored tokens are kept. |
| `PreRegistrationRequiredError` | The SDK couldn't get a client ID. | [Pre-register a client](#a-pre-registered-client) with `error.issuer`. |

If authorization fails after the MCP server has accepted your request, you get a `ConnectionClosedError` or `RuntimeError` instead. The tool may already have run, so trying again could run it twice. A [multi-round-trip call](../handlers/multi-round-trip.md) can still raise `OAuthError` after its first round, because each round is a new request.

With Dynamic Client Registration, the SDK usually reuses the client ID when a user signs in again. It may register a new client if, for example, the MCP server requires a scope that the old client wasn't registered with, or the previous sign-in didn't finish. An MCP server on a 2025 protocol version may have tied your session to the old client ID. If so, the request raises [`SessionNotFoundError`](../troubleshooting.md#sessionnotfounderror-session-not-found) and you have to reconnect.

## What the MCP server chooses

When a user signs in, the MCP server chooses the authorization server, resource and scopes of the token that it receives. You can restrict each of them:

* **The authorization server.** If you know which one the MCP server should use, set `issuer` in its [`ServerSettings`](oauth-customising.md#settings-for-one-server).
* **The resource**, which is where the token is valid. The MCP server can choose its origin, such as `https://mcp.example.com`. If someone else runs a server on that origin, set `resource` to the MCP server's URL.
* **The scopes.** The MCP server can ask for more than the `scopes` in its `ServerSettings`. To set a limit, [override `select_scopes`](oauth-customising.md#changing-a-step).

During OAuth discovery, the SDK checks IPv4-mapped IPv6 addresses using their underlying IPv4 address. It rejects discovered URLs with unspecified addresses such as `0.0.0.0` or `[::]`.

!!! warning
    The SDK relies on the authorization server to restrict each token to its `resource`, compare redirect URIs
    exactly, and send `iss`. Otherwise, an MCP server may receive a token that is valid for other APIs.

## Recap

* `Client(url, auth=...)` connects to a protected server.
* `BrowserAuth` signs a person in. Add a `FileOAuthStore` to keep them signed in between runs.
* For the client ID, the SDK tries your `ServerSettings` first, then your Client ID Metadata Document, then Dynamic Client Registration.
* `ClientCredentialsAuth` is for services, and `BearerAuth` is for a token you manage.
* Catch `OAuthError`, or one of its subclasses.

To choose scopes or change a step, see **[Customising OAuth](oauth-customising.md)**. If your code imports from `mcp.client.auth`, see **[Migrating from OAuthClientProvider](oauth-migration.md)**.
