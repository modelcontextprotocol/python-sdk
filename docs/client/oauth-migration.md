# Migrating from OAuthClientProvider

`OAuthClientProvider` and the other providers in `mcp.client.auth` are deprecated, and **[`mcp.client.oauth`](oauth.md)** replaces them. They still work, so you can migrate one part of your application at a time.

| If you use | Replace it with |
| --- | --- |
| `OAuthClientProvider` in a script, CLI or desktop application | [`BrowserAuth`](#a-cli) |
| `OAuthClientProvider` in a web application | [`OAuthApp`](#a-web-application) |
| `ClientCredentialsOAuthProvider` | [`ClientCredentialsAuth`](#a-background-job) |
| `PrivateKeyJWTOAuthProvider` | [`ClientCredentialsAuth` with `assertion_provider`](#with-a-private-key) |
| `IdentityAssertionOAuthProvider` | [`OAuthApp` with `jwt_bearer`](#identity-assertion) |

After you replace `OAuthClientProvider`, each user signs in once more, unless you [copy their tokens](#keeping-users-signed-in). Either way, finish by deleting the tokens that your `TokenStorage` saved.

## A CLI

This CLI searches a bookshop, and saves the user's tokens between runs:

```python title="cli.py (before)"
--8<-- "docs_src/oauth_migration/tutorial001.py"
```

Replace the provider and its two handlers with **`BrowserAuth`**, and your storage class with **`FileOAuthStore`**:

```python title="cli.py (after)" hl_lines="10-12"
--8<-- "docs_src/oauth_migration/tutorial002.py"
```

* `BrowserAuth` opens the browser and listens for the redirect. If you wrote a local callback server, delete it.
* `FileOAuthStore` encrypts the tokens. [The encryption key](oauth.md#the-encryption-key) shows how to create the key and keep it in the user's keychain.
* If your CLI runs over SSH, you can [keep asking the user to paste the URL](oauth-customising.md#your-own-sign-in-interface).

## A web application

This chat assistant searches the bookshop for many users. Replace `Chat` with your application's own session class.

With `OAuthClientProvider`, the search waits while the user signs in, so the callback has to reach the same process:

```python title="assistant.py (before)"
--8<-- "docs_src/oauth_migration/tutorial003.py"
```

With **`OAuthApp`**, the search raises `AuthorizationRequiredError` instead of waiting. You send the link, and run the search again after the callback:

```python title="assistant.py (after)" hl_lines="9-13 24 28-33 41-45 49-50"
--8<-- "docs_src/oauth_migration/tutorial004.py"
```

* One `OAuthApp` and one store replace the provider and `TokenStorage` that you had for each user. To keep tokens in your database, [write an `OAuthStore`](oauth-many-users.md#writing-a-store).
* Any process that shares the store can handle the callback. The `data` that you pass to `start_authorization()` comes back as `result.data`.
* `result.repeated` is true if the user reloads the callback page. Check it so that the tool doesn't run twice.
* Your redirect URI now needs [`{issuer_hash}`](oauth.md#redirect-uris) in its path. The SDK fills in a different value for each authorization server, so make it a path parameter in your callback route.
* Show the authorization URL as a link instead of redirecting to it, because the MCP server chooses that URL.

**[OAuth for many users](oauth-many-users.md)** has a complete application, including the routes.

## A background job

This nightly job reports which books are out of stock. It has its own client ID and secret:

```python title="job.py (before)"
--8<-- "docs_src/oauth_migration/tutorial005.py"
```

Replace the provider with **`ClientCredentialsAuth`**, which keeps its token in memory:

```python title="job.py (after)" hl_lines="10-17"
--8<-- "docs_src/oauth_migration/tutorial006.py"
```

* `issuer` is the URL of the authorization server that gave you the client ID. `scopes` lists the permissions that your job needs, which the old provider took from the MCP server.
* If you passed `token_endpoint_auth_method`, remove it. The SDK chooses the method.
* The SDK requests a token for `SERVER_URL`. If the MCP server expects a token for a different URL, you get an `OAuthError`. See [when to pass `resource`](oauth.md#machine-to-machine).

### With a private key

`ClientCredentialsAuth` also replaces `PrivateKeyJWTOAuthProvider`. Pass your existing `assertion_provider` instead of a secret:

```python title="auth.py" hl_lines="11"
--8<-- "docs_src/oauth_migration/tutorial007.py"
```

`SignedJWTParameters` and `static_assertion_provider` are not deprecated.

## Identity assertion

For **[Identity assertion](identity-assertion.md)**, replace `IdentityAssertionOAuthProvider` with an `OAuthApp` that uses the **`jwt_bearer`** grant:

```python title="auth.py" hl_lines="13-14 25-27"
--8<-- "docs_src/oauth_migration/tutorial008.py"
```

* `get_assertion` replaces your `assertion_provider`. Read the audience from `context.issuer`, and the resource from `context.resource`.
* Create the `OAuthApp` once. For each user, pass `oauth.auth(SERVER_URL, user_id=...)` to `Client` as `auth`.
* List every scope that you need, because the SDK doesn't add scopes that the MCP server asks for.

## Other options

Some options are now in [`ServerSettings`](oauth-customising.md#settings-for-one-server). Pass those to `BrowserAuth` or `OAuthApp` as `server_settings={SERVER_URL: ServerSettings(...)}`.

| If you use | Replace it with |
| --- | --- |
| A client ID that you registered by hand and return from `get_client_info()` | [`ServerSettings(client=...)`](oauth.md#a-pre-registered-client) |
| `client_metadata_url` | [The same argument](oauth.md#a-client-id-metadata-document), which is used only if the authorization server supports `iss` |
| `redirect_uris` | `redirect_uri`, with [`{issuer_hash}`](oauth.md#redirect-uris) in its path |
| `scope="read write"` | `ServerSettings(scopes=["read", "write"])` |
| Other `OAuthClientMetadata` fields, such as `logo_uri` | `registration_params={"logo_uri": ...}` |
| `select_scopes` | [`OAuthSteps.select_scopes`](oauth-customising.md#changing-a-step) |
| `generate_state` | `start_authorization(data=...)` |
| `validate_resource_url` | `ServerSettings(resource=...)` |
| A subclass of `OAuthClientProvider` | [A subclass of `OAuthSteps`](oauth-customising.md#changing-a-step) |

## Before you deploy

* **Register your new redirect URI.** If you [registered your client by hand](oauth.md#a-pre-registered-client), or publish a [Client ID Metadata Document](oauth.md#a-client-id-metadata-document), add the new URI there. If you can't change the URI, see [A fixed redirect URI](oauth.md#a-fixed-redirect-uri).
* **Pass your proxy and TLS settings.** OAuth requests now use a separate HTTP client. Configure it with `http_client_factory=lambda: httpx2.AsyncClient(...)`.
* **Catch [`OAuthError`](oauth.md#handling-errors).** It replaces `OAuthFlowError`, and the `httpx2` exceptions that OAuth requests raised.
* **Reconnect after [`SessionNotFoundError`](oauth.md#handling-errors).** With Dynamic Client Registration, signing in again can now change your client ID, for example to add a scope. That can end an open 2025-era session.
* **Check for `http://` URLs.** Except on a loopback address such as `localhost`, they need `allow_insecure_http=True` in `ServerSettings` or `ClientCredentialsAuth`. For an `http://` authorization server, also set `issuer`.
* **Try signing in to each MCP server.** The SDK refuses an authorization server that [doesn't advertise PKCE](oauth-customising.md#servers-that-dont-advertise-pkce).

## Keeping users signed in

If you trust the MCP server and know which authorization server issued your saved tokens, you can copy them to the new store with **`set_tokens`**. Otherwise, for example if users add their own MCP servers, let them sign in again.

```python title="migrate.py" hl_lines="4 29"
--8<-- "docs_src/oauth_migration/tutorial009.py"
```

* Call `copy_tokens` once for each user and MCP server. To get `auth`, call `.for_server(url)` on your `BrowserAuth`, or `.auth(url, user_id=...)` on your `OAuthApp`.
* `ISSUER` is the authorization server that issued the tokens. Set it yourself instead of reading it from `discovery`, so that `set_tokens` raises `OAuthError` if the MCP server now uses a different one. The example skips tokens and clients that were saved with another issuer.
* The example is for a dynamically registered client. If your client is in `ServerSettings`, leave out `client`.
* `overwrite=False` keeps any tokens that are already in the new store.

A refresh token may work only once, so stop using the old provider before you copy its tokens, and delete the old copy afterwards.

## Recap

* Use `BrowserAuth` for one user, `OAuthApp` for many users, and `ClientCredentialsAuth` for a job or service.
* A web application catches `AuthorizationRequiredError` instead of waiting for the callback.
* Your redirect URI changes, so update it wherever you registered it.
* Users sign in once more, unless you copy their tokens with `set_tokens`.
