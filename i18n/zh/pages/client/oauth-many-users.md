---
translation:
  sections: [0eaf37e097c20322, a6f7c72e30945644, ff99fab46ad6ec90, 6fd69059c55b635a, d48f63011585c294, a49f73607ba7d060]
  tool: 1
---
# 多用户 OAuth {#oauth-for-many-users}

Web 应用会代表许多用户连接 MCP 服务器，每个用户都有自己的令牌。

**`OAuthApp`** 负责获取、存储和刷新这些令牌。创建一个实例，就能用于所有用户和所有 MCP 服务器。

如果是只有一个用户的脚本或 CLI，请参阅 **[OAuth](oauth.md)**。

## Web 应用 {#a-web-application}

应用需要两个路由。在这个示例中，`tools` 调用 MCP 服务器；如果用户需要先授权，则返回一个链接。授权之后，用户的浏览器会回到 `callback`。

示例使用的是 Starlette，但 `OAuthApp` 不依赖任何 Web 框架。把 `signed_in` 换成应用自己的会话机制。

```python title="app.py" hl_lines="15-19 31 35-37 44"
--8<-- "docs_src/oauth_many_users/tutorial001.py"
```

1. `oauth.auth()` 返回一个 **`UserAuth`**，它负责把一个用户的访问令牌发送给一个 MCP 服务器。要为每个用户单独创建 `Client`。
2. 如果用户没有可用的令牌，或者需要更多权限范围，请求会抛出 `AuthorizationRequiredError`。
3. `error.start_authorization()` 返回一个带有 `url` 的对象，用户在这个地址为你的应用授权。该 URL 只能使用一次，30 分钟后过期。把它显示为链接，或者让前端打开它。**不要在响应中重定向到这个 URL。** URL 由 MCP 服务器决定，这样做会让你的路由成为 [开放重定向](https://datatracker.ietf.org/doc/html/rfc9700#section-4.11.1)。
4. 授权服务器让浏览器跳转到你的 `redirect_uri`，其中的 [`{issuer_hash}`](oauth.md#redirect-uris) 已经填好。`finish_authorization()` 在这里获取并存储令牌。

`data` 是一个可选的字典，用来存放你自己的 JSON 值，之后可以通过 `result.data` 取回。示例用它记住要返回哪个页面。

用户登录期间，不需要有任何请求或任务保持运行。待完成的授权保存在 **存储** 中，所以共享该存储的任何进程都能处理回调。要为所有进程配置同一个 [加密密钥](oauth.md#the-encryption-key)。

!!! warning
    `user_id` 和 `session_id` 要从你自己的会话中获取，绝不要从 URL 中获取。SDK 用它们检查完成授权的浏览器是否就是发起授权的那一个。

`OAuthApp` 接受的 `client_metadata_url` 和 `server_settings` 与 `BrowserAuth` 相同。参见 [获取客户端 ID](oauth.md#getting-a-client-id)；其他异常见 [处理错误](oauth.md#handling-errors)。

## 连接与断开 {#connecting-and-disconnecting}

设置页面通常会为每个 MCP 服务器提供一个按钮。`oauth.auth()` 返回的 `UserAuth` 提供了显示状态、连接和断开连接的方法：

```python title="settings.py" hl_lines="7 12 17"
--8<-- "docs_src/oauth_many_users/tutorial002.py"
```

* `status()` 只读取存储，所以要等到刷新失败，才能知道令牌已被撤销。`"expired"` 表示令牌无法刷新，用户必须重新授权。
* `start_authorization()` 直接发起授权流程，不必等请求失败。把它给出的 URL 返回给页面，不要重定向。浏览器会回到同一个回调路由。
* `delete_tokens()` 删除令牌，并请求授权服务器撤销它们。

请求需要更多权限范围时，MCP 服务器会在 **质询** 中列出这些范围，而 SDK 不会存储质询。如果想稍后通过“重新连接”按钮申请这些权限范围，就把 `AuthorizationRequiredError` 的 `challenge`（一个 Pydantic 模型）保存在你的服务器上，再调用 `auth.start_authorization(challenge, session_id=...)`。

如果用户在同一个 MCP 服务器上有多个账号，就给每个账号加一个标签：`oauth.auth(url, user_id=user_id, account="work")`。每个账号都有自己的令牌。

## 编写存储 {#writing-a-store}

`FileOAuthStore` 适用于同一台机器上的进程。如果有多台机器，就把令牌保存在数据库里。

**`OAuthStore`** 是存放字符串的键值存储。编写一个类，实现下面两个异步方法，再通过 `store=` 传入它的实例：

* `get(key)` 返回最新的值；如果值不存在或已过期，则返回 `None`。不要从缓存或副本读取。
* `compare_and_set(key, expected, value, ttl)` 仅在 `get` 会返回 `expected` 的情况下写入 `value`，并返回是否已写入。`value` 为 `None` 时删除该键。`ttl` 是距离过期的秒数，永不过期则为 `None`。

这个示例以 `str(key)` 为键，把值保存在一张 SQL 表中。`fetch_value` 函数需要你来提供：它用你的数据库访问库执行一条语句并提交，然后返回结果中的单个值或 `None`：

```python title="store.py" hl_lines="27 30"
--8<-- "docs_src/oauth_many_users/tutorial003.py"
```

比较和写入必须是一个 **原子操作**，这样同一时刻才只有一个进程刷新某个用户的令牌。只有该行在读取之后没有变化，示例才会写入。

值里包含令牌，而 SDK 把它们传给存储时并未加密，所以示例会加密这些值。加密密钥用 `Fernet.generate_key()` 生成一次，然后让所有进程都使用这个密钥。同一个值加密两次会得到不同的结果，所以要拿解密后的值与 `expected` 比较。

每隔一段时间删除一次过期的行。

## 不受信任的服务器 {#servers-you-dont-trust}

如果用户可以添加自己的 MCP 服务器，你的应用请求哪些 URL 就由这些服务器决定。要让这些请求经过一个会拦截私有地址的 **出口代理**：

```python title="app.py" hl_lines="16 22"
--8<-- "docs_src/oauth_many_users/tutorial004.py"
```

两个 HTTP 客户端都要设置代理：`OAuthApp` 用其中一个发送 OAuth 请求，传输用另一个发送 MCP 请求。

代理不会限制服务器可以索取哪些令牌。关于这一点，参见 [MCP 服务器决定的内容](oauth.md#what-the-mcp-server-chooses)。

## 回顾 {#recap}

* 创建一个 `OAuthApp`，再针对每个用户和 MCP 服务器调用 `oauth.auth(url, user_id=...)`。
* 捕获 `AuthorizationRequiredError`，把 `start_authorization()` 给出的 URL 作为链接显示给用户。
* 在重定向 URI 处调用 `finish_authorization()`，传入的用户和会话要取自你自己的登录系统。
* `status()` 用来查看用户是否已连接，`delete_tokens()` 用来断开其连接。
* 存储需要两个方法：`get` 和具备原子性的 `compare_and_set`。
* 如果用户会添加自己的服务器，就使用出口代理。

如果设置因服务器或客户而异，参见 **[自定义 OAuth](oauth-customising.md)**。
