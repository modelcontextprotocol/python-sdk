---
translation:
  sections: [5594ce924bb2abd5, 3dbd3d5cbc2b9182, c22912d66c8373fc, a626adceabbeccf1, f50fa93a7896c526, b367f901200b7ce0, fc67a09466450745, ca2b3293fcca6284, 920e6f429a645f41]
  tool: 1
---
# 从 OAuthClientProvider 迁移 {#migrating-from-oauthclientprovider}

`OAuthClientProvider` 和 `mcp.client.auth` 中的其他提供者已弃用，由 **[`mcp.client.oauth`](oauth.md)** 取代。它们仍然可用，所以应用的各个部分可以逐个迁移。

| 如果用的是 | 替换为 |
| --- | --- |
| 脚本、CLI 或桌面应用中的 `OAuthClientProvider` | [`BrowserAuth`](#a-cli) |
| Web 应用中的 `OAuthClientProvider` | [`OAuthApp`](#a-web-application) |
| `ClientCredentialsOAuthProvider` | [`ClientCredentialsAuth`](#a-background-job) |
| `PrivateKeyJWTOAuthProvider` | [`ClientCredentialsAuth` 搭配 `assertion_provider`](#with-a-private-key) |
| `IdentityAssertionOAuthProvider` | [`OAuthApp` 搭配 `jwt_bearer`](#identity-assertion) |

替换 `OAuthClientProvider` 后，每个用户都要重新登录一次，除非你 [复制他们的令牌](#keeping-users-signed-in)。无论哪种方式，最后都要删除 `TokenStorage` 保存的令牌。

## CLI {#a-cli}

这个 CLI 用来在书店里搜书，并会保存用户的令牌供下次运行使用：

```python title="cli.py (before)"
--8<-- "docs_src/oauth_migration/tutorial001.py"
```

把提供者及其两个处理函数换成 **`BrowserAuth`**，把存储类换成 **`FileOAuthStore`**：

```python title="cli.py (after)" hl_lines="10-12"
--8<-- "docs_src/oauth_migration/tutorial002.py"
```

* `BrowserAuth` 会打开浏览器并监听重定向。如果自己写过本地回调服务器，把它删掉。
* `FileOAuthStore` 会加密令牌。[加密密钥](oauth.md#the-encryption-key) 介绍了如何创建密钥，并把它保存在用户的钥匙串中。
* 如果 CLI 通过 SSH 运行，可以 [继续让用户粘贴 URL](oauth-customising.md#your-own-sign-in-interface)。

## Web 应用 {#a-web-application}

这个聊天助手为多个用户在书店里搜书。把 `Chat` 换成应用自己的会话类。

使用 `OAuthClientProvider` 时，搜索会在用户登录期间一直等待，所以回调必须到达同一个进程：

```python title="assistant.py (before)"
--8<-- "docs_src/oauth_migration/tutorial003.py"
```

使用 **`OAuthApp`** 时，搜索不再等待，而是抛出 `AuthorizationRequiredError`。由你发送链接，并在回调之后重新搜索：

```python title="assistant.py (after)" hl_lines="9-13 24 28-33 41-45 49-50"
--8<-- "docs_src/oauth_migration/tutorial004.py"
```

* 原先每个用户各有一套提供者和 `TokenStorage`，现在由一个 `OAuthApp` 和一个存储取代。要把令牌保存在数据库里，可以 [编写一个 `OAuthStore`](oauth-many-users.md#writing-a-store)。
* 任何共用这个存储的进程都能处理回调。传给 `start_authorization()` 的 `data` 会通过 `result.data` 返回。
* 如果用户刷新了回调页面，`result.repeated` 为真。检查这个值，以免工具运行两次。
* 重定向 URI 的路径中现在需要包含 [`{issuer_hash}`](oauth.md#redirect-uris)。SDK 会为每个授权服务器填入不同的值，所以要在回调路由中把它设为路径参数。
* 把授权 URL 显示为链接，不要直接重定向过去，因为这个 URL 是由 MCP 服务器决定的。

包含路由的完整应用见 **[多用户 OAuth](oauth-many-users.md)**。

## 后台任务 {#a-background-job}

这个任务每晚运行，报告哪些书缺货。它有自己的客户端 ID 和密钥：

```python title="job.py (before)"
--8<-- "docs_src/oauth_migration/tutorial005.py"
```

把提供者换成 **`ClientCredentialsAuth`**，它会把令牌保存在内存中：

```python title="job.py (after)" hl_lines="10-17"
--8<-- "docs_src/oauth_migration/tutorial006.py"
```

* `issuer` 是向你发放客户端 ID 的授权服务器的 URL。`scopes` 列出任务所需的权限，旧的提供者则是从 MCP 服务器获取这份列表。
* 如果之前传了 `token_endpoint_auth_method`，把它去掉。SDK 会自行选择认证方式。
* SDK 会为 `SERVER_URL` 请求令牌。如果 MCP 服务器要求的是针对另一个 URL 的令牌，就会出现 `OAuthError`。参见 [何时传入 `resource`](oauth.md#machine-to-machine)。

### 使用私钥 {#with-a-private-key}

`ClientCredentialsAuth` 也取代了 `PrivateKeyJWTOAuthProvider`。传入现有的 `assertion_provider` 来代替客户端密钥：

```python title="auth.py" hl_lines="11"
--8<-- "docs_src/oauth_migration/tutorial007.py"
```

`SignedJWTParameters` 和 `static_assertion_provider` 并未弃用。

## 身份断言 {#identity-assertion}

对于 **[身份断言](identity-assertion.md)**，把 `IdentityAssertionOAuthProvider` 换成使用 **`jwt_bearer`** 授权类型的 `OAuthApp`：

```python title="auth.py" hl_lines="13-14 25-27"
--8<-- "docs_src/oauth_migration/tutorial008.py"
```

* `get_assertion` 取代了原来的 `assertion_provider`。从 `context.issuer` 读取受众，从 `context.resource` 读取资源。
* `OAuthApp` 只创建一次。针对每个用户，把 `oauth.auth(SERVER_URL, user_id=...)` 作为 `auth` 传给 `Client`。
* 列出所需的全部作用域，因为 SDK 不会添加 MCP 服务器要求的作用域。

## 其他选项 {#other-options}

部分选项现在移到了 [`ServerSettings`](oauth-customising.md#settings-for-one-server) 中。通过 `server_settings={SERVER_URL: ServerSettings(...)}` 把它们传给 `BrowserAuth` 或 `OAuthApp`。

| 如果用的是 | 替换为 |
| --- | --- |
| 手动注册并由 `get_client_info()` 返回的客户端 ID | [`ServerSettings(client=...)`](oauth.md#a-pre-registered-client) |
| `client_metadata_url` | [同名参数](oauth.md#a-client-id-metadata-document)，仅在授权服务器支持 `iss` 时才会用到 |
| `redirect_uris` | `redirect_uri`，路径中包含 [`{issuer_hash}`](oauth.md#redirect-uris) |
| `scope="read write"` | `ServerSettings(scopes=["read", "write"])` |
| 其他 `OAuthClientMetadata` 字段，如 `logo_uri` | `registration_params={"logo_uri": ...}` |
| `select_scopes` | [`OAuthSteps.select_scopes`](oauth-customising.md#changing-a-step) |
| `generate_state` | `start_authorization(data=...)` |
| `validate_resource_url` | `ServerSettings(resource=...)` |
| `OAuthClientProvider` 的子类 | [`OAuthSteps` 的子类](oauth-customising.md#changing-a-step) |

## 部署之前 {#before-you-deploy}

* **注册新的重定向 URI。** 如果你 [手动注册了客户端](oauth.md#a-pre-registered-client)，或发布了 [客户端 ID 元数据文档](oauth.md#a-client-id-metadata-document)，就在对应位置加上新的 URI。如果无法更改 URI，参见 [固定的重定向 URI](oauth.md#a-fixed-redirect-uri)。
* **传入代理和 TLS 设置。** OAuth 请求现在使用单独的 HTTP 客户端。用 `http_client_factory=lambda: httpx2.AsyncClient(...)` 来配置它。
* **捕获 [`OAuthError`](oauth.md#handling-errors)。** 它取代了 `OAuthFlowError`，以及 OAuth 请求原先抛出的 `httpx2` 异常。
* **遇到 [`SessionNotFoundError`](oauth.md#handling-errors) 后重新连接。** 现在使用动态客户端注册时，重新登录可能会改变客户端 ID，比如为了添加作用域。这可能会终止正在进行的 2025 版协议会话。
* **检查是否有 `http://` URL。** 除了 `localhost` 等环回地址，这类 URL 都需要在 `ServerSettings` 或 `ClientCredentialsAuth` 中设置 `allow_insecure_http=True`。如果授权服务器使用 `http://`，还要设置 `issuer`。
* **试着登录每个 MCP 服务器。** SDK 会拒绝 [未声明支持 PKCE](oauth-customising.md#servers-that-dont-advertise-pkce) 的授权服务器。

## 让用户保持登录 {#keeping-users-signed-in}

如果你信任该 MCP 服务器，并且知道已保存的令牌由哪个授权服务器签发，就可以用 **`set_tokens`** 把它们复制到新存储中。否则（比如 MCP 服务器是用户自己添加的），就让用户重新登录。

```python title="migrate.py" hl_lines="4 29"
--8<-- "docs_src/oauth_migration/tutorial009.py"
```

* 为每个用户的每个 MCP 服务器各调用一次 `copy_tokens`。要获取 `auth`，调用 `BrowserAuth` 的 `.for_server(url)`，或 `OAuthApp` 的 `.auth(url, user_id=...)`。
* `ISSUER` 是签发这些令牌的授权服务器。自己设置这个值，不要从 `discovery` 读取。这样，如果 MCP 服务器已改用别的授权服务器，`set_tokens` 就会抛出 `OAuthError`。示例会跳过保存时关联了其他签发者的令牌和客户端。
* 示例针对的是动态注册的客户端。如果客户端配置在 `ServerSettings` 中，就省略 `client`。
* `overwrite=False` 会保留新存储中已有的令牌。

刷新令牌可能只能用一次，所以要先停用旧的提供者，再复制它的令牌，复制完后删除旧副本。

## 回顾 {#recap}

* 单个用户用 `BrowserAuth`，多个用户用 `OAuthApp`，任务或服务用 `ClientCredentialsAuth`。
* Web 应用不再等待回调，而是捕获 `AuthorizationRequiredError`。
* 重定向 URI 会变，所以凡是注册过它的地方都要更新。
* 用户要重新登录一次，除非你用 `set_tokens` 复制他们的令牌。
