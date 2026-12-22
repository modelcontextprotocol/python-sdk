---
translation:
  sections: [250244bd99956dd0, 17baf110c2a74b9f, f32a14a47df5f5d1, 69317aad2e630b7d, 418dff7bf30b8c2a, 181a6bc60dfc8144, 13bd03950c0a212b, 4805db0d6c48fb0b]
  tool: 1
---
# OAuth {#oauth}

受保护的 MCP 服务器在收到 **访问令牌** 之前，会一直返回 `401 Unauthorized`。

给 `Client` 传入 `auth=`，SDK 就会替你处理令牌。具体传什么，取决于你在构建什么：

| 你的情况 | 使用 |
| --- | --- |
| 脚本、CLI 或桌面应用，由人来登录 | [`BrowserAuth`](#signing-in-with-a-browser) |
| 有自己凭据的服务 | [`ClientCredentialsAuth`](#machine-to-machine) |
| 从别处获得的令牌 | [`BearerAuth`](#a-token-you-already-have) |
| 多用户的 Web 应用 | [`OAuthApp`](oauth-many-users.md) |

本页讲的是客户端。要保护自己的服务器，参见 **[授权](../run/authorization.md)**。

## 通过浏览器登录 {#signing-in-with-a-browser}

```python title="client.py" hl_lines="8-9"
--8<-- "docs_src/oauth/tutorial001.py"
```

`"Bookshop Agent"` 是应用的名称，用户在批准该应用时可能会看到。

MCP 服务器返回 `401` 时，`BrowserAuth` 会：

1. 发现为该 MCP 服务器颁发令牌的 **授权服务器**。
2. 向授权服务器注册你的应用。
3. 打开用户的浏览器，并在本地端口上等待用户批准。
4. 获取令牌，然后重新发送请求。

之后，它会按需刷新访问令牌。如果令牌无法再刷新，或者某个请求需要更多 **作用域**（即权限，例如 `books:read`），浏览器会再次打开。如果用户在最近五分钟内已经登录过该 MCP 服务器五次，请求则会改为抛出 `OAuthError`。

!!! tip
    `Client` 只在传入 URL 时才接受 `auth=`。如果 [使用自己的 HTTP 客户端](transports.md#bring-your-own-httpx2asyncclient)，就把同一个对象改传给它：`httpx2.AsyncClient(auth=auth)`。OAuth 请求使用单独的 HTTP 客户端，所以如果需要代理或私有 CA，还要给 `BrowserAuth` 传入 `http_client_factory=lambda: httpx2.AsyncClient(...)`。

### 保持登录状态 {#staying-signed-in}

令牌默认保存在内存中，所以每次运行用户都要登录。要在多次运行之间保留令牌，传入一个 **存储**：

```python title="client.py" hl_lines="8-9 19"
--8<-- "docs_src/oauth/tutorial002.py"
```

* `FileOAuthStore` 会加密令牌，并保存到该目录下的一个文件中。它可以由多个进程共用。
* 每个 MCP 服务器 URL 都有各自的令牌，所以所有服务器用一个 `BrowserAuth` 就够了。
* `for_server()` 返回一个对象，用来管理单个服务器的令牌。它的 `authorize()` 会立即让用户登录。它的 `delete_tokens()` 会删除令牌，并请求授权服务器撤销这些令牌。

要把令牌保存到别处，可以 [编写自己的存储](oauth-many-users.md#writing-a-store)。

### 加密密钥 {#the-encryption-key}

密钥用 `secrets.token_hex(32)` 生成一次即可，不要放在代码里，也不要放在存储目录中。在服务器上或容器中，用 `os.environ[...]` 读取。不要用 `os.environ.get()`，因为 `None` 会关闭加密。

对于 CLI 或桌面应用，在首次运行时生成密钥，并保存到操作系统的钥匙串中。下面的示例使用 [`keyring`](https://pypi.org/project/keyring/) 包，需要单独安装：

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

在没有钥匙串的机器上，`keyring` 会报错，这时改用环境变量。

添加、更换或丢失密钥后，用户需要重新登录。请删除旧文件，因为存储既无法读取也无法撤销其中的令牌。

要以不加密的方式保存令牌，传入 `encryption_key=None`。这样一来，任何人拿到文件副本都能使用这些令牌。

## 获取客户端 ID {#getting-a-client-id}

授权服务器通过 **客户端 ID** 识别你的应用。默认情况下，SDK 会在用户首次登录时通过动态客户端注册（Dynamic Client Registration）申请一个。这种方式无需配置，但并非所有授权服务器都允许，所以还有另外两种方式：发布 [客户端 ID 元数据文档（Client ID Metadata Document）](#a-client-id-metadata-document)，或者 [手动注册](#a-pre-registered-client)。这两种方式都需要知道自己的重定向 URI。

### 重定向 URI {#redirect-uris}

用户批准后，授权服务器会让用户的浏览器带着授权码跳转到你的 **重定向 URI**，SDK 再用授权码换取令牌。SDK 必须知道授权码是哪个授权服务器颁发的，才能保证只把它发给那个服务器（[RFC 9700](https://datatracker.ietf.org/doc/html/rfc9700#section-4.4.2)）。

正因如此，`redirect_uri` 的路径中需要包含占位符 **`{issuer_hash}`**。SDK 会把它替换成 **颁发者** 的哈希值，颁发者就是标识授权服务器的 URL。默认情况下，`BrowserAuth` 在一个空闲端口上使用 `http://127.0.0.1/{issuer_hash}/callback`。

### 客户端 ID 元数据文档 {#a-client-id-metadata-document}

MCP 规范推荐这种方式，并且已弃用动态客户端注册。在某个 HTTPS URL 上发布一份描述应用的 JSON 文档，这个 URL 就是你的客户端 ID：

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

在 `redirect_uris` 中，用 `cimd` 代替 `{issuer_hash}`。所有授权服务器都会重定向到同一个 URI，所以它们都必须添加 `iss` 参数来表明身份（[RFC 9207](https://datatracker.ietf.org/doc/html/rfc9207)）。

把文档的 URL 作为 `client_metadata_url` 传入：

```python title="client.py" hl_lines="8"
--8<-- "docs_src/oauth/tutorial003.py"
```

如果授权服务器同时支持客户端 ID 元数据文档和 `iss` 参数，SDK 就使用这份文档，否则使用动态注册。

### 预注册的客户端 {#a-pre-registered-client}

有些授权服务器要求手动注册应用。注册时，提供已填入哈希值的重定向 URI。**`issuer_hash()`** 会返回这个哈希值：

```python
from mcp.client.oauth import issuer_hash

value = issuer_hash("https://auth.example.com")
print(f"http://127.0.0.1:3030/{value}/callback")
```

然后把拿到的客户端 ID 放进 **`ServerSettings`**，它保存针对单个 MCP 服务器的选项：

```python title="client.py" hl_lines="9-13"
--8<-- "docs_src/oauth/tutorial004.py"
```

* `issuer` 是注册时所用的授权服务器。如果 MCP 服务器用的是另一个，会抛出 `OAuthError`。
* `redirect_uri` 是注册时填写的 URI，其中的哈希值写成 `{issuer_hash}`。`BrowserAuth` 会在这个地址上监听，不再挑选空闲端口。
* 如果还拿到了客户端密钥，就给 `RegisteredClient` 加上 `client_secret=`；如果知道 `token_endpoint_auth_method=` 的值，也一并加上。

### 固定的重定向 URI {#a-fixed-redirect-uri}

如果已注册的 URI 无法修改，或者授权服务器只允许特定路径，就在该 MCP 服务器的 `ServerSettings` 中设置 `redirect_uri` 和 **`allow_fixed_redirect_uri=True`**。启用这个选项后，即使授权服务器不支持 `iss`，SDK 也能使用你的客户端 ID 元数据文档。只对你信任的 MCP 服务器设置它，因为 SDK 可能无法判断授权码是哪个授权服务器颁发的。

## 机器对机器 {#machine-to-machine}

夜间定时任务没有人来登录。它使用 **客户端凭据** 授权模式，有自己的客户端 ID 和客户端密钥：

```python title="client.py" hl_lines="10-16"
--8<-- "docs_src/oauth/tutorial005.py"
```

`issuer` 是发放这些凭据的授权服务器。即使 MCP 服务器列出了别的授权服务器，SDK 仍会从你指定的这个获取访问令牌，并在令牌过期时更换。

如果客户端持有的是私钥而不是客户端密钥，就 [传入 `assertion_provider`](oauth-migration.md#with-a-private-key)。

为每个 MCP 服务器各创建一个 `ClientCredentialsAuth`，并且只列出它需要的 `scopes`。SDK 不会追加 MCP 服务器要求的作用域，因为没有用户来批准。

令牌的 **资源** 是指该令牌适用的 URL。SDK 只为 MCP 服务器的 URL 申请令牌。如果服务器元数据中写的是别的资源，比如它的源（`https://mcp.example.com`），会抛出 `OAuthError`。如果没有其他人在这个源上运行服务器，可以把这个源作为 `resource=` 传入。

## 已有的令牌 {#a-token-you-already-have}

对于 API 密钥或个人访问令牌，使用 `BearerAuth`：

```python title="client.py" hl_lines="8"
--8<-- "docs_src/oauth/tutorial006.py"
```

它会在每个请求中带上 `Authorization: Bearer <token>`；如果服务器拒绝该令牌，就抛出 `AuthorizationRequiredError`。除非传入 `allow_insecure_http=True`，否则 URL 必须使用 HTTPS 或环回地址。

如果令牌会随时间变化，就传入一个返回令牌的异步函数。SDK 会在每次请求前调用这个函数。

## 处理错误 {#handling-errors}

授权失败时会抛出 **`OAuthError`**。无论在 `async with Client(...)` 内部还是外部，用普通的 `except` 都能捕获：

```python title="client.py" hl_lines="10-11"
--8<-- "docs_src/oauth/tutorial007.py"
```

`error.reason` 是表示失败原因的简短名称。如果用户拒绝授权，这段代码会打印 `Could not sign in: access_denied`。[`OAuthError` 参考文档](../api/mcp/client/oauth/index.md#mcp.client.oauth.OAuthError) 列出了代码可以依赖的取值。

`OAuthError` 只会让当前请求失败，所以已连接的 `Client` 仍保持打开。四个子类指明了接下来该怎么做：

| 异常 | 发生了什么 | 该怎么做 |
| --- | --- | --- |
| `AuthorizationRequiredError` | 没有可用的令牌，或者令牌需要更多作用域。 | 请用户授权。`BrowserAuth` 会替你完成这一步。 |
| `AuthorizationFailedError` | 用户拒绝授权，或者登录没有完成。 | 让用户选择是否重新开始。 |
| `OAuthUnavailableError` | 某个服务器或你的存储暂时不可用。 | 稍后重试。已保存的令牌会保留。 |
| `PreRegistrationRequiredError` | SDK 未能获取客户端 ID。 | 向 `error.issuer` [预注册客户端](#a-pre-registered-client)。 |

如果授权在 MCP 服务器接受请求之后才失败，抛出的则是 `ConnectionClosedError` 或 `RuntimeError`。这时工具可能已经运行过，重试可能导致它运行两次。[多轮往返（multi-round-trip）调用](../handlers/multi-round-trip.md) 在第一轮之后仍可能抛出 `OAuthError`，因为每一轮都是新的请求。

使用动态客户端注册时，如果用户再次登录，SDK 通常会复用客户端 ID。它也可能注册新的客户端，比如 MCP 服务器要求某个旧客户端注册时未包含的作用域，或者上一次登录没有完成。使用 2025 年协议版本的 MCP 服务器可能已经把会话绑定到旧的客户端 ID 上。这种情况下，请求会抛出 [`SessionNotFoundError`](../troubleshooting.md#sessionnotfounderror-session-not-found)，必须重新连接。

## MCP 服务器会选择什么 {#what-the-mcp-server-chooses}

用户登录时，MCP 服务器会为自己将收到的令牌选择授权服务器、资源和作用域。每一项你都可以限制：

* **授权服务器**。如果知道 MCP 服务器应该使用哪一个，就在它的 [`ServerSettings`](oauth-customising.md#settings-for-one-server) 中设置 `issuer`。
* **资源**，即令牌在哪里有效。MCP 服务器可以选择自己的源，比如 `https://mcp.example.com`。如果还有其他人在这个源上运行服务器，就把 `resource` 设为该 MCP 服务器的 URL。
* **作用域**。MCP 服务器要求的作用域可以超出其 `ServerSettings` 中的 `scopes`。要设定上限，就 [重写 `select_scopes`](oauth-customising.md#changing-a-step)。

!!! warning
    SDK 依赖授权服务器做到以下几点：把每个令牌限定在其 `resource` 内、精确比对重定向 URI，以及发送 `iss`。否则，MCP 服务器可能会收到对其他 API 也有效的令牌。

## 回顾 {#recap}

* `Client(url, auth=...)` 用于连接受保护的服务器。
* `BrowserAuth` 负责让用户登录。加上 `FileOAuthStore`，就能在多次运行之间保持登录状态。
* 获取客户端 ID 时，SDK 先尝试 `ServerSettings`，再尝试客户端 ID 元数据文档，最后尝试动态客户端注册。
* `ClientCredentialsAuth` 适用于服务，`BearerAuth` 适用于自己管理的令牌。
* 捕获 `OAuthError` 或它的某个子类。

要选择作用域或修改某个步骤，参见 **[自定义 OAuth](oauth-customising.md)**。如果代码是从 `mcp.client.auth` 导入的，参见 **[从 OAuthClientProvider 迁移](oauth-migration.md)**。
