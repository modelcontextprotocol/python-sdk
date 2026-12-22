# OAuth for many users

A web application connects to MCP servers on behalf of many people, and each of them has their own tokens.

**`OAuthApp`** gets, stores and refreshes those tokens. You create one, and use it for every user and every MCP server.

For a script or CLI with one user, see **[OAuth](oauth.md)** instead.

## A web application

Your application needs two routes. In this example, `tools` calls the MCP server, or returns a link if the user has to authorize first. `callback` is where their browser comes back afterwards.

The example uses Starlette, but `OAuthApp` doesn't depend on a web framework. Replace `signed_in` with your application's own sessions.

```python title="app.py" hl_lines="15-19 31 35-37 44"
--8<-- "docs_src/oauth_many_users/tutorial001.py"
```

1. `oauth.auth()` returns a **`UserAuth`**, which sends one user's access token to one MCP server. Give each user their own `Client`.
2. If the user has no usable tokens, or needs more scopes, the request raises `AuthorizationRequiredError`.
3. `error.start_authorization()` returns an object with the `url` where the user approves your application. The URL works once, and expires after 30 minutes. Show it as a link, or have your frontend open it. **Don't respond with a redirect to it.** The MCP server chooses the URL, so your route would be an [open redirect](https://datatracker.ietf.org/doc/html/rfc9700#section-4.11.1).
4. The authorization server sends the browser to your `redirect_uri`, with [`{issuer_hash}`](oauth.md#redirect-uris) filled in. There, `finish_authorization()` gets the tokens and stores them.

`data` is an optional dictionary of your own JSON values, which you get back as `result.data`. The example uses it to remember which page to return to.

No request or task has to keep running while the user signs in. The pending authorization is in the **store**, so any process that shares the store can handle the callback. Give every process the same [encryption key](oauth.md#the-encryption-key).

!!! warning
    Take `user_id` and `session_id` from your own session, never from the URL. The SDK uses them
    to check that the browser finishing the authorization is the one that started it.

`OAuthApp` takes the same `client_metadata_url` and `server_settings` as `BrowserAuth`. See [Getting a client ID](oauth.md#getting-a-client-id), and [Handling errors](oauth.md#handling-errors) for the other exceptions.

## Connecting and disconnecting

A settings page usually has a button for each MCP server. The `UserAuth` from `oauth.auth()` has methods to show the status, connect and disconnect:

```python title="settings.py" hl_lines="7 12 17"
--8<-- "docs_src/oauth_many_users/tutorial002.py"
```

* `status()` only reads the store, so it can't tell that a token was revoked until a refresh fails. `"expired"` means the tokens can't be refreshed, and the user has to authorize again.
* `start_authorization()` starts the flow without waiting for a request to fail. Return its URL to the page instead of redirecting. The browser comes back to the same callback route.
* `delete_tokens()` deletes the tokens, and asks the authorization server to revoke them.

When a request needs more scopes, the MCP server lists them in a **challenge**, which the SDK doesn't store. To request those scopes later from a Reconnect button, save the `AuthorizationRequiredError`'s `challenge` (a Pydantic model) on your server, and call `auth.start_authorization(challenge, session_id=...)`.

If a user has several accounts on one MCP server, give each a label: `oauth.auth(url, user_id=user_id, account="work")`. Each account has its own tokens.

## Writing a store

`FileOAuthStore` works for processes on one machine. For several machines, keep the tokens in your database.

An **`OAuthStore`** is a key-value store for strings. Write a class with these two async methods, and pass an instance as `store=`:

* `get(key)` returns the latest value, or `None` if it is missing or has expired. Don't read it from a cache or a replica.
* `compare_and_set(key, expected, value, ttl)` writes `value` only if `get` would return `expected`, and returns whether it did. A `value` of `None` deletes the key. `ttl` is the number of seconds until it expires, or `None` if it never does.

This example keeps the values in a SQL table, under `str(key)`. You supply `fetch_value`, a function that runs one statement with your database library, commits, and returns the single value in the result, or `None`:

```python title="store.py" hl_lines="27 30"
--8<-- "docs_src/oauth_many_users/tutorial003.py"
```

The comparison and the write must be **atomic**, so that only one process refreshes a user's tokens at a time. The example writes only if the row hasn't changed since it read it.

Values contain tokens, and the SDK passes them to your store unencrypted, so the example encrypts them. Create the encryption key once with `Fernet.generate_key()`, and give every process the same one. Encrypting the same value twice gives different results, so compare `expected` with the decrypted value.

Delete expired rows from time to time.

## Servers you don't trust

If users can add their own MCP servers, those servers decide which URLs your application requests. Send those requests through an **egress proxy** that blocks private addresses:

```python title="app.py" hl_lines="16 22"
--8<-- "docs_src/oauth_many_users/tutorial004.py"
```

Set the proxy on both HTTP clients: `OAuthApp` uses one for OAuth requests, and the transport uses the other for MCP requests.

A proxy doesn't limit which tokens a server can ask for. For that, see [What the MCP server chooses](oauth.md#what-the-mcp-server-chooses).

## Recap

* Create one `OAuthApp`, and call `oauth.auth(url, user_id=...)` for each user and MCP server.
* Catch `AuthorizationRequiredError`, and show the user a link to the URL from `start_authorization()`.
* Call `finish_authorization()` at your redirect URI, with the user and session from your own sign-in.
* `status()` tells you whether a user is connected, and `delete_tokens()` disconnects them.
* A store needs two methods: `get` and an atomic `compare_and_set`.
* If users add their own servers, use an egress proxy.

For settings that differ by server or by customer, see **[Customising OAuth](oauth-customising.md)**.
