---
translation:
  sections: [af8b459d2fd1f994, 80e73abaca6e0652, a5315d109c7b363d, e8c66530f48f7b22, 54a6697833fcc1d9, 6788d41d9204b7ed, 7f1509248a4837f4, 6d72268df19466e0]
  tool: 1
---
# 授权 {#authorization}

通过 Streamable HTTP 运行时，你的 MCP 服务器就是一个普通的 Web 服务，保护它的方式也和保护其他 Web 服务一样：用 OAuth 2.1 bearer token。

用 OAuth 的术语说，你的服务器是**资源服务器**。它从不负责任何人的登录，也从不签发 token。它只做一件事：查看每个请求的 `Authorization` 头，判断其中的 token 是否有效。

本页讲的是服务器端。负责发现你的授权服务器并获取 token 的客户端，见 **[OAuth](../client/oauth.md)**。

## 三方角色 {#the-three-parties}

* **授权服务器**负责用户登录并签发访问 token。这部分不用你写，它就是你的身份提供方（Auth0、Keycloak、Entra，或者你自己的）。
* **资源服务器**就是你的 MCP 服务器。它在每个请求上验证 token。
* **客户端**发现你信任的是哪个授权服务器，从那里拿到 token，再以 `Authorization: Bearer <token>` 的形式发回给你。

整个三角关系就是这样。本页所有内容都是中间那一条。

## Token 验证器 {#a-token-verifier}

有效的 token 长什么样，SDK 没有任何预设。这由你来决定，方式是实现 **`TokenVerifier`**：

```python title="server.py" hl_lines="14-16 21-27"
--8<-- "docs_src/authorization/tutorial001.py"
```

* `TokenVerifier` 是一个只有一个异步方法的协议。`verify_token` 接收 `Authorization` 头里的原始 token，有效时返回一个 **`AccessToken`**，无效时返回 `None`。除此之外没有别的要实现。
* 这个例子是在一张表里查找 token，表中每一项都记录了它是为哪个资源签发的。真实的实现会验证 JWT 签名，或者调用授权服务器的 token 自省端点，并在 `AccessToken.resource` 里报告 token 是签发给谁的（它的 `aud`）。那部分代码是你的，SDK 只负责调用它。
* `token_verifier=` 和 `auth=` 永远成对出现。只传其中一个，`MCPServer(...)` 会在处理任何请求之前就抛出 `ValueError`。

`AuthSettings` 是你的资源服务器对外的门面：

* `issuer_url`：签发你的 token 的授权服务器。
* `resource_server_url`：这个 MCP 端点的公开 URL。它标识 token 针对的是**哪一个**资源，SDK 也据此构建 [Protected Resource Metadata](#discovery) 的 URL。
* `required_scopes`：每个 token 都必须携带其中全部 scope。
* `validate_token_resource`：拒绝任何 `AccessToken.resource` 不等于 `resource_server_url` 的 token。设置了 `resource_server_url` 却不设置它，会发出警告（`MCPDeprecationWarning`），行为等同于 `False`；3.0 起资源服务器的默认值会变成 `True`。
  * 如果你的授权服务器把 token 绑定到客户端请求的 `resource`（MCP 客户端总是会发送它），就打开它。让 `resource_server_url` 与客户端连接的 URL 完全一致。
  * 如果你的授权服务器使用自己的受众标识符（Auth0 的 API 标识符、Entra 的应用 ID），就保持关闭，改为在验证器里检查 `aud`，对不属于本服务器的 token 返回 `None`。
  * 如果 `aud` 是列表，把其中等于 `resource_server_url` 的那一项放进 `resource`。

!!! tip "提示"
    SDK 仓库中的 `examples/servers/simple-auth/` 有一个 `IntrospectionTokenVerifier`，它会调用真实授权服务器的 [RFC 7662](https://datatracker.ietf.org/doc/html/rfc7662) 端点。大多数生产环境的验证器都是这个样子。

## 通过 HTTP 能得到什么 {#what-you-get-over-http}

授权信息存在于 HTTP 头中，所以它只存在于 HTTP 传输方式上。在你部署用的那一种上运行它：`mcp.run(transport="streamable-http")` 会把它放在 `http://127.0.0.1:8000/mcp`，其余内容详见 **[运行你的服务器](index.md)**。现在这个应用有两个路由：

```text
/mcp
/.well-known/oauth-protected-resource/mcp
```

你注册了一个工具。第二个路由是 SDK 的。

### 发现 {#discovery}

对那个 well-known 路径发 `GET` 请求，会得到 **[RFC 9728](https://datatracker.ietf.org/doc/html/rfc9728) Protected Resource Metadata**，直接由你的 `AuthSettings` 构建而来：

```json
{
  "resource": "http://127.0.0.1:8000/mcp",
  "authorization_servers": ["https://auth.example.com/"],
  "scopes_supported": ["notes:read"],
  "bearer_methods_supported": ["header"]
}
```

一个从没听说过你服务器的客户端就是靠这份文档找到入口的：它读取 `authorization_servers`，然后去那里获取 token。这些一行都不是你写的。

!!! check "检查"
    不带 token 调用 `/mcp`，服务器会拒绝这个请求：

    ```text
    HTTP/1.1 401 Unauthorized
    WWW-Authenticate: Bearer resource_metadata="http://127.0.0.1:8000/.well-known/oauth-protected-resource/mcp"

    {"error": "invalid_token", "error_description": "Authentication required"}
    ```

    什么都没有被解析，也没有工具运行。而 `WWW-Authenticate` 里那个 `resource_metadata` 指针，正是让发现过程自动完成的关键：401 -> 元数据文档 -> 授权服务器 -> token -> 重试。

    如果验证器对某个 token 返回 `None`，请求同样会得到 401，响应头里还会带上 `error="invalid_token"`。token 有效但缺少 `notes:read` 时会得到 403，其中的 `scope="notes:read"` 告诉客户端该请求什么。

!!! warning "警告"
    这些都保护不了 `stdio`。管道没有 `Authorization` 头，所以在那里永远不会询问 `token_verifier`。`stdio` 服务器的安全边界是启动它的那个进程。测试中使用的内存内 `Client(mcp)` 也一样：它直接连接到服务器对象，跳过了 HTTP 层，授权也包括在内。

## 调用者的身份 {#the-callers-identity}

在任何处理函数内部，**`get_access_token()`** 就是你的验证器为当前请求返回的那个 `AccessToken`：

```python title="server.py" hl_lines="4 35-38"
--8<-- "docs_src/authorization/tutorial002.py"
```

* 它在工具、资源和提示词中都能用，而且不需要传递任何东西：认证中间件按请求把它存在一个上下文变量里。
* 你拿回的是**你的验证器构建的同一个对象**：`client_id`、`scopes`、`subject`、`expires_at`，以及你附加的任何额外 `claims`。这就是按工具制定规则的切入点：读取 scope，然后拒绝。
* 在经过认证的 HTTP 请求之外，它返回 `None`。在内存内和通过 `stdio` 时，它永远是 `None`。

带上 `Authorization: Bearer alice-token` 调用 `whoami`，模型会读到：

```text
alice (scopes: notes:read)
```

## 可选的 scope {#optional-scopes}

客户端登录时，会请求 Protected Resource Metadata 中列出的 scope。默认情况下，它们就是你的 `required_scopes`。

想公布某个 scope，又不要求每个请求都带上它，就设置 **`scopes_supported`**：

```python title="server.py" hl_lines="30-31 40-42"
--8<-- "docs_src/authorization/tutorial003.py"
```

现在客户端会同时请求这两个 scope，而服务器仍然接受只带 `notes:read` 的 token。SDK 只检查 `required_scopes`，所以 `notes:write` 由 `add_note` 自己检查。

SDK 会把 `scopes_supported` 写进 Protected Resource Metadata，也会以 `scope="notes:read notes:write"` 的形式写进 401 或 403 响应的 `WWW-Authenticate` 头。

SDK 不会把 `required_scopes` 加进你的列表，所以客户端必须请求哪些 scope 才能拿到服务器接受的 token，就要把哪些列进去。列表还要保持简短：客户端会请求其中的**每一个** scope。

!!! tip "提示"
    同一个 scope 在两个列表里可以有不同的名称。使用 Microsoft Entra 时，客户端请求的是 `api://<app-id>/read`，拿到的 token 里 scope 却是 `read`。把长名称放进 `scopes_supported`，短名称放进 `required_scopes`。

## SDK 不做的那一半 {#the-half-the-sdk-doesnt-do}

SDK 给你的是资源服务器这一半：验证、公布、拒绝。它不提供登录页、同意授权页，也不提供 token。

想看三方如何协作，可以运行 SDK 仓库里的 `examples/servers/simple-auth/`（一个小型授权服务器，加上一个配置与本页完全相同的资源服务器），再把 `examples/clients/simple-auth-client/` 指向它，走一遍完整的发现与获取 token 的流程。

!!! info "信息"
    还有第二个构造函数参数 `auth_server_provider=`，它会在你的 MCP 服务器内部嵌入一个完整的授权服务器。它早于 MCP 授权规范所围绕的 AS/RS 分离。新的服务器不应该去用它。

    在这个内嵌的服务器上，用 `token_endpoint_auth_method="none"` 注册的客户端是**公共客户端**，不会得到密钥。没有指定认证方式的客户端会得到 `client_secret_post`，以及一个必须发送的密钥。

    如果已经在用 `auth_server_provider=`，公布新的 scope 时，要把它加到 provider 已存储的每个客户端的 `scope` 字段里，否则这些客户端登录会失败，报 `invalid_scope` 错误。如果设置了 `ClientRegistrationOptions.valid_scopes`，那里也要加上，否则注册会失败。

授权服务器也可以接受企业身份提供方签名的断言，代替用户点击同意授权页，SDK 对这个交换的两端都提供支持。这种授权方式以及出示它的客户端，见 **[身份断言](../client/identity-assertion.md)**。

## 回顾 {#recap}

* 通过 Streamable HTTP 运行时，你的服务器是 OAuth 2.1 **资源服务器**：它验证 token，从不签发 token。
* `TokenVerifier` 是全部的集成接口：一个异步方法，传入 token，返回 `AccessToken | None`。
* `token_verifier=` 和 `auth=AuthSettings(issuer_url=..., resource_server_url=..., required_scopes=[...])` 永远成对出现。
* SDK 在 `/.well-known/oauth-protected-resource/...` 发布 [RFC 9728](https://datatracker.ietf.org/doc/html/rfc9728) Protected Resource Metadata，并对未认证的请求回应 401，其 `WWW-Authenticate` 头指向该文档。整个发现过程就是这样。
* 在任何处理函数里，`get_access_token()` 就是调用者是谁。
* 授权是 HTTP 层面的事。`stdio` 和内存内测试客户端永远看不到它。

客户端那一半（发现你的授权服务器并替你获取 token）见 **[OAuth](../client/oauth.md)**。而一个**断言**身份、而不是向用户索要身份的客户端，见 **[身份断言](../client/identity-assertion.md)**。
