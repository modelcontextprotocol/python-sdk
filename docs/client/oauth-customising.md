# Customising OAuth

[`BrowserAuth`](oauth.md) and [`OAuthApp`](oauth-many-users.md) discover what they need from the MCP server, so most servers need no configuration.

When you need something different, you can change one server's settings, how the user signs in, or any step of the flow.

## Settings for one server

Pass **`server_settings`**, a mapping from an MCP server's exact URL to its `ServerSettings`:

```python title="client.py" hl_lines="8-9"
--8<-- "docs_src/oauth_customising/tutorial001.py"
```

* `scopes` replaces the scopes that the MCP server suggests. Include the `offline_access` scope if the authorization server needs it to issue a refresh token, which keeps the user signed in. If the MCP server says that a request needs more scopes, the SDK requests those too.
* `authorization_params` adds parameters to the authorization URL, and `None` removes one. For example, the SDK sends `prompt=consent` when it requests `offline_access`. If only an administrator can give consent, remove it with `{"prompt": None}`.
* Servers that aren't in the mapping use the defaults.

[`ServerSettings`](../api/mcp/client/oauth/index.md#mcp.client.oauth.ServerSettings) has more fields, including a [pre-registered client](oauth.md#a-pre-registered-client).

If your settings are in a database, pass an async function instead of a mapping. It receives an `AuthContext` with the `server_url` and `user_id`, and returns a `ServerSettings`, or `None` for the defaults. The SDK calls it on every request, so keep it fast.

The SDK trusts the settings you return. If your customers enter their own, check the `ServerSettings` reference for the fields that they can safely fill in.

## Servers that don't advertise PKCE

**PKCE** ensures that only the application that started a sign-in can finish it. The MCP specification requires clients to refuse an authorization server whose metadata doesn't list PKCE, so the SDK raises an `OAuthError` that says the server "does not advertise PKCE with S256".

Some authorization servers support PKCE but don't list it. For those, set **`assume_pkce_support`**:

```python title="client.py" hl_lines="5"
--8<-- "docs_src/oauth_customising/tutorial006.py"
```

Microsoft Entra ID needs this setting if its issuer URL ends in `/v2.0`.

!!! warning
    Set this only if the authorization server's documentation says that it supports PKCE with `S256`. The SDK
    always sends the PKCE parameters, but it can't tell when a server ignores them.

## Your own sign-in interface

A CLI running over SSH has no browser to open. To use your own sign-in interface, give `OAuthApp` an **`authorization_handler`**:

```python title="client.py" hl_lines="9-13 21"
--8<-- "docs_src/oauth_customising/tutorial002.py"
```

When a request needs the user to authorize, the SDK calls your handler instead of raising `AuthorizationRequiredError`. It sends the request again when the handler returns.

* `auth` is the object that you passed to `Client`.
* `challenge` is the MCP server's parsed `WWW-Authenticate` header, which says what the request needs, or `None`. Pass it to `start_authorization()`.
* `finish_authorization()` takes the URL that the browser was redirected to. Nothing listens on port 3030, so the page fails to load, and the user copies the URL from the address bar.
* With only one user, `user_id` can be any fixed name. To share tokens with a `BrowserAuth`, use `"local"` and the same store.

In a desktop application, your handler can show a dialog and then await the SDK's `authorize_in_browser(auth, challenge)`. It runs the whole flow in the user's own browser, as `BrowserAuth` does. Some authorization servers block sign-in from a browser that is embedded in an application.

## Exchanging a JWT for a token

If your platform already gives your workload a signed JWT, you can exchange it for an access token with the **JWT bearer grant** ([RFC 7523](https://datatracker.ietf.org/doc/html/rfc7523)). Nobody has to sign in:

```python title="client.py" hl_lines="11-13 17"
--8<-- "docs_src/oauth_customising/tutorial003.py"
```

`grant=jwt_bearer(read_jwt)` replaces the sign-in. Whenever the SDK needs a new access token, it calls `read_jwt` and sends the JWT to `issuer`. There is no user, so `user_id` can be any fixed name.

**[Identity assertion](identity-assertion.md)** uses the same grant. For that, set `client` to your `RegisteredClient`, and have your function return the JWT (an ID-JAG) that your identity provider issues for `context.user_id`, `context.issuer` and `context.resource`.

## Changing a step

**`OAuthSteps`** has one method for each step of the flow. Override the ones you want to change, and pass an instance as `steps`:

```python title="client.py" hl_lines="5-8 12"
--8<-- "docs_src/oauth_customising/tutorial004.py"
```

`super().select_scopes()` returns the scopes that the SDK would request, and `discovery` is the result of the `discover` step. This override always requests `books:read`, allows two more scopes, and leaves out any others, such as `billing:admin`. If you return an empty list, the authorization server uses its default scopes.

| Method | What it does |
| --- | --- |
| `discover` | Finds the authorization server and its endpoints. |
| `select_scopes` | Chooses the scopes to request. |
| `get_client` | Chooses or registers the client. |
| `start_authorization` | Builds the authorization URL. |
| `finish_authorization` | Validates the callback, and exchanges its code for tokens. |
| `refresh` | Exchanges the refresh token for new tokens. |
| `request_tokens` | Gets tokens with a grant that needs no sign-in. |
| `revoke` | Revokes tokens. |

One instance handles every user and MCP server. `ctx.user_id` and `ctx.server_url` tell you which user and server a call is for.

## Calling the steps yourself

The steps store nothing. If you already have a system that stores and refreshes tokens, skip `OAuthApp` and call them directly:

```python title="tokens.py" hl_lines="12-15 19 23"
--8<-- "docs_src/oauth_customising/tutorial005.py"
```

`PendingAuthorization` and `Tokens` are Pydantic models, so you can save them with `model_dump_json()` and load them with `model_validate_json()`. The rest is up to you:

* Show the user a link to `pending.url`, and keep `pending` itself on your server. Use it once, and only for the browser session that started it.
* A refresh token may work only once, so hold a lock from loading the tokens until you have saved the new ones.
* Give `tokens.access_token` to `Client` with [`BearerAuth`](oauth.md#a-token-you-already-have).

## Recap

* `ServerSettings` configures one MCP server. Pass a mapping or an async function as `server_settings`.
* `authorization_handler` signs the user in with your own interface while the request waits.
* `grant=jwt_bearer(...)` exchanges a JWT for an access token.
* Subclass `OAuthSteps` to change a step, or call its methods to manage tokens yourself.
