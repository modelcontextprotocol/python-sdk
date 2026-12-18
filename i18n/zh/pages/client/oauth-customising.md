---
translation:
  sections: [9b3d13d43c5f9d2e, 48cac35269e1efdf, 45d6d76a0e8431c1, 8aeed5c49bd91c90, fa102601892d12ba, 115c93b2aec8c2ef, e8bb927474522468, 142a320bcea5ae57]
  tool: 1
---
# 自定义 OAuth {#customising-oauth}

[`BrowserAuth`](oauth.md) 和 [`OAuthApp`](oauth-many-users.md) 会从 MCP 服务器自动发现所需的信息，所以大多数服务器都无需配置。

如果有别的需求，可以修改某个服务器的设置、用户的登录方式，或流程中的任意一步。

## 单个服务器的设置 {#settings-for-one-server}

传入 **`server_settings`**，它是从 MCP 服务器的确切 URL 到对应 `ServerSettings` 的映射：

```python title="client.py" hl_lines="8-9"
--8<-- "docs_src/oauth_customising/tutorial001.py"
```

* `scopes` 会替换 MCP 服务器建议的作用域。刷新令牌能让用户保持登录，如果授权服务器需要 `offline_access` 作用域才签发刷新令牌，就把这个作用域加上。如果 MCP 服务器表示某个请求需要更多作用域，SDK 也会一并请求。
* `authorization_params` 向授权 URL 添加参数，值为 `None` 则移除对应参数。例如，SDK 在请求 `offline_access` 时会发送 `prompt=consent`。如果只有管理员才能同意授权，就用 `{"prompt": None}` 移除它。
* 不在映射中的服务器使用默认设置。

[`ServerSettings`](../api/mcp/client/oauth/index.md#mcp.client.oauth.ServerSettings) 还有更多字段，包括 [预注册的客户端](oauth.md#a-pre-registered-client)。

如果设置存在数据库里，就传入一个异步函数来代替映射。这个函数接收带有 `server_url` 和 `user_id` 的 `AuthContext`，返回 `ServerSettings`，或返回 `None` 表示使用默认设置。SDK 每次请求都会调用它，所以要保证它足够快。

SDK 会信任你返回的设置。如果设置由你的客户自行填写，请查阅 `ServerSettings` 的参考文档，确认哪些字段可以安全地交给他们填写。

## 未声明支持 PKCE 的服务器 {#servers-that-dont-advertise-pkce}

**PKCE** 确保只有发起登录的应用才能完成这次登录。MCP 规范要求客户端拒绝元数据中未列出 PKCE 的授权服务器，所以 SDK 会抛出 `OAuthError`，提示该服务器“does not advertise PKCE with S256”。

有些授权服务器支持 PKCE，却没有列出来。遇到这类服务器，就设置 **`assume_pkce_support`**：

```python title="client.py" hl_lines="5"
--8<-- "docs_src/oauth_customising/tutorial006.py"
```

如果 Microsoft Entra ID 的签发者 URL 以 `/v2.0` 结尾，就需要这项设置。

!!! warning
    只有授权服务器的文档写明支持 `S256` 方式的 PKCE 时，才设置这一项。SDK 始终会发送 PKCE 参数，但无法判断服务器是否忽略了这些参数。

## 使用自己的登录界面 {#your-own-sign-in-interface}

通过 SSH 运行的 CLI 没有浏览器可以打开。要使用自己的登录界面，就给 `OAuthApp` 传入一个 **`authorization_handler`**：

```python title="client.py" hl_lines="9-13 21"
--8<-- "docs_src/oauth_customising/tutorial002.py"
```

请求需要用户授权时，SDK 会调用你的处理函数，而不是抛出 `AuthorizationRequiredError`。处理函数返回后，SDK 会重新发送该请求。

* `auth` 就是传给 `Client` 的那个对象。
* `challenge` 是 MCP 服务器的 `WWW-Authenticate` 头解析后的结果，说明该请求需要什么；它也可能是 `None`。把它传给 `start_authorization()`。
* `finish_authorization()` 接收浏览器重定向后的 URL。3030 端口上没有程序在监听，所以页面会加载失败，用户从地址栏复制这个 URL 即可。
* 只有一个用户时，`user_id` 可以是任意固定名称。要与 `BrowserAuth` 共享令牌，就使用 `"local"` 和同一个存储。

在桌面应用中，处理函数可以先显示一个对话框，再 await SDK 的 `authorize_in_browser(auth, challenge)`。它和 `BrowserAuth` 一样，会在用户自己的浏览器里走完整个流程。有些授权服务器会阻止从应用内嵌的浏览器登录。

## 用 JWT 换取令牌 {#exchanging-a-jwt-for-a-token}

如果平台已经为工作负载提供了签名的 JWT，就可以通过 **JWT bearer 授权方式**（[RFC 7523](https://datatracker.ietf.org/doc/html/rfc7523)）用它换取访问令牌。不需要任何人登录：

```python title="client.py" hl_lines="11-13 17"
--8<-- "docs_src/oauth_customising/tutorial003.py"
```

`grant=jwt_bearer(read_jwt)` 取代了登录。每当需要新的访问令牌，SDK 就会调用 `read_jwt`，并把 JWT 发送给 `issuer`。这里没有用户，所以 `user_id` 可以是任意固定名称。

**[身份断言](identity-assertion.md)** 用的也是这种授权方式。使用时，把 `client` 设为你的 `RegisteredClient`，并让函数返回身份提供方针对 `context.user_id`、`context.issuer` 和 `context.resource` 签发的 JWT（即 ID-JAG）。

## 修改某个步骤 {#changing-a-step}

流程中的每个步骤都对应 **`OAuthSteps`** 的一个方法。重写想要修改的方法，再把实例作为 `steps` 传入：

```python title="client.py" hl_lines="5-8 12"
--8<-- "docs_src/oauth_customising/tutorial004.py"
```

`super().select_scopes()` 返回 SDK 原本会请求的作用域，`discovery` 是 `discover` 步骤的结果。这里重写的方法始终请求 `books:read`，另外允许两个作用域，其余的（如 `billing:admin`）一律排除。如果返回空列表，授权服务器会使用它的默认作用域。

| 方法 | 作用 |
| --- | --- |
| `discover` | 查找授权服务器及其端点。 |
| `select_scopes` | 选择要请求的作用域。 |
| `get_client` | 选择或注册客户端。 |
| `start_authorization` | 构建授权 URL。 |
| `finish_authorization` | 验证回调，并用其中的授权码换取令牌。 |
| `refresh` | 用刷新令牌换取新令牌。 |
| `request_tokens` | 通过无需登录的授权方式获取令牌。 |
| `revoke` | 撤销令牌。 |

所有用户和 MCP 服务器都由同一个实例处理。通过 `ctx.user_id` 和 `ctx.server_url` 可以知道某次调用针对的是哪个用户、哪个服务器。

## 自行调用各个步骤 {#calling-the-steps-yourself}

这些步骤不存储任何数据。如果已经有一套存储和刷新令牌的系统，就跳过 `OAuthApp`，直接调用这些步骤：

```python title="tokens.py" hl_lines="12-15 19 23"
--8<-- "docs_src/oauth_customising/tutorial005.py"
```

`PendingAuthorization` 和 `Tokens` 都是 Pydantic 模型，所以可以用 `model_dump_json()` 保存，用 `model_validate_json()` 加载。剩下的由你负责：

* 向用户展示指向 `pending.url` 的链接，`pending` 本身则留在你的服务器上。它只能用一次，而且只能用于发起它的那个浏览器会话。
* 刷新令牌可能只能用一次，所以从加载令牌到保存好新令牌，要全程持有锁。
* 通过 [`BearerAuth`](oauth.md#a-token-you-already-have) 把 `tokens.access_token` 传给 `Client`。

## 回顾 {#recap}

* `ServerSettings` 用于配置单个 MCP 服务器。把映射或异步函数作为 `server_settings` 传入。
* `authorization_handler` 在请求等待期间，通过你自己的界面让用户登录。
* `grant=jwt_bearer(...)` 用 JWT 换取访问令牌。
* 继承 `OAuthSteps` 来修改某个步骤，或者调用它的方法来自行管理令牌。
