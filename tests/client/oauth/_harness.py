"""The SDK's own MCP server and authorization server on an in-process network. `conftest.py` starts them."""

import json
import time
from collections import defaultdict
from collections.abc import Awaitable, Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from itertools import chain, count, repeat
from typing import Any, Literal, NoReturn
from urllib.parse import parse_qsl

import anyio
import anyio.lowlevel
import httpx2
import pytest
from mcp_types import TextContent
from pydantic import AnyHttpUrl, AnyUrl
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route, Router
from starlette.types import ASGIApp, Receive, Scope, Send

from mcp import Client
from mcp.client.oauth import (
    AuthContext,
    AuthorizationHandler,
    AuthorizationServerMetadata,
    Challenge,
    InMemoryOAuthStore,
    OAuthApp,
    OAuthError,
    OAuthSteps,
    OAuthStore,
    RegisteredClient,
    ServerSettings,
    StoreKey,
    UserAuth,
    issuer_hash,
)
from mcp.server import MCPServer
from mcp.server.auth.handlers.token import TokenHandler
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.middleware.client_auth import ClientAuthenticator
from mcp.server.auth.provider import (
    AccessToken,
    AuthorizationCode,
    AuthorizationParams,
    OAuthAuthorizationServerProvider,
    ProviderTokenVerifier,
    RefreshToken,
    construct_redirect_uri,
)
from mcp.server.auth.routes import build_metadata, create_auth_routes
from mcp.server.auth.settings import AuthSettings, ClientRegistrationOptions, RevocationOptions
from mcp.shared.auth import OAuthClientInformationFull, OAuthToken
from tests.interaction.transports import StreamingASGITransport

SERVER_URL = "https://mcp.example.com/mcp"
OTHER_SERVER_URL = "https://other.example.com/mcp"
RESOURCE_METADATA_URL = "https://mcp.example.com/.well-known/oauth-protected-resource/mcp"

ISSUER = "https://auth.example.com"
OTHER_ISSUER = "https://login.example.com"
ISSUER_METADATA_URL = f"{ISSUER}/.well-known/oauth-authorization-server"
REGISTER_URL = f"{ISSUER}/register"
AUTHORIZE_URL = f"{ISSUER}/authorize"
TOKEN_URL = f"{ISSUER}/token"
REVOKE_URL = f"{ISSUER}/revoke"

REDIRECT_URI = "https://app.example.com/{issuer_hash}/callback"
CLIENT_METADATA_URL = "https://app.example.com/client.json"
START_TIME = 1_800_000_000

ALICE = AuthContext(server_url=SERVER_URL, user_id="alice")
CLIENT = RegisteredClient(issuer=ISSUER, client_id="my-client", client_secret="my-secret")
METADATA = AuthorizationServerMetadata(issuer=ISSUER, token_endpoint=TOKEN_URL)

on_asyncio = pytest.mark.parametrize("anyio_backend", ["asyncio"])
"""For tests that use sockets or threads, which trio's virtual clock doesn't wait for, or that abandon a streamed
response, which trio warns about. Sleeps and timeouts are real, and only `clock.jump` moves `time.time`."""

Handler = Callable[[httpx2.Request], Awaitable[httpx2.Response]]


@dataclass(frozen=True)
class SentRequest:
    """A copy of a request, because an `httpx2.Auth` changes the original to retry it."""

    method: str
    url: str
    """Without the query."""
    query: dict[str, str]
    headers: httpx2.Headers
    content: bytes

    @property
    def form(self) -> dict[str, str]:
        return dict(parse_qsl(self.content.decode(), keep_blank_values=True))

    @property
    def json(self) -> dict[str, Any]:
        return json.loads(self.content)


@dataclass(frozen=True)
class HeldResponse:
    ready: anyio.Event = field(default_factory=anyio.Event)
    """Set once the server has handled the request."""
    release: anyio.Event = field(default_factory=anyio.Event)
    """Set this to deliver the response."""


class Network(httpx2.AsyncBaseTransport):
    """Records each request, and sends it to the newest override for its URL or else to the app for its host."""

    def __init__(self) -> None:
        self.requests: list[SentRequest] = []
        self.servers = StreamingASGITransport(self._route)
        self._apps: dict[str, ASGIApp] = {}
        self._handlers: dict[str, Iterator[Handler]] = defaultdict(lambda: repeat(self.forward))

    def mount(self, url: str, app: ASGIApp) -> None:
        """Serve `app` on the host of `url`. Other hosts respond with 404."""
        self._apps[httpx2.URL(url).host] = app

    def sent(self, url: str) -> list[SentRequest]:
        return [request for request in self.requests if request.url == url]

    @property
    def log(self) -> list[str]:
        return [f"{request.method} {request.url}" for request in self.requests]

    def override(self, url: str, handler: Handler, *, times: int | None = None) -> None:
        """Send the next `times` requests for `url`, or all of them, to `handler`. It may call `forward`."""
        self._handlers[url] = chain(repeat(handler) if times is None else repeat(handler, times), self._handlers[url])

    def respond(
        self,
        url: str,
        status: int = 200,
        *,
        json: object = None,
        content: str | bytes | None = None,
        headers: Mapping[str, str] | None = None,
        times: int | None = None,
    ) -> None:
        """Override `url` with a fixed response."""

        async def handler(request: httpx2.Request) -> httpx2.Response:
            return httpx2.Response(status, json=json, content=content, headers=headers)

        self.override(url, handler, times=times)

    def fail(self, url: str, error: BaseException) -> None:
        """Make the next request for `url` raise `error`."""

        async def handler(request: httpx2.Request) -> httpx2.Response:
            raise error

        self.override(url, handler, times=1)

    def hold(self, url: str) -> HeldResponse:
        """Let the next request for `url` be handled, but keep its response from the client."""
        held = HeldResponse()

        async def handler(request: httpx2.Request) -> httpx2.Response:
            response = await next(self._handlers[url])(request)
            await response.aread()
            held.ready.set()
            await held.release.wait()
            return response

        self.override(url, handler, times=1)
        return held

    async def forward(self, request: httpx2.Request) -> httpx2.Response:
        """Send `request` to the app for its host."""
        return await self.servers.handle_async_request(request)

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        url, query = str(request.url.copy_with(query=None)), dict(request.url.params)
        self.requests.append(SentRequest(request.method, url, query, request.headers.copy(), await request.aread()))
        return await next(self._handlers[url])(request)

    async def _route(self, scope: Scope, receive: Receive, send: Send) -> None:
        host, _port = scope["server"]
        await self._apps.get(host, Response(status_code=404))(scope, receive, send)


class AuthorizationServer(OAuthAuthorizationServerProvider[AuthorizationCode, RefreshToken, AccessToken]):
    """The SDK's authorization server routes. A test may change any public attribute at any time.

    Values are numbered in the order they are issued: `client-1` with `secret-1`, `code-1`, and `access-1` with
    `refresh-1`. Each authorization code and refresh token works once.
    """

    def __init__(self, issuer: str = ISSUER) -> None:
        self.issuer = issuer
        self.user_consents = True
        self.expires_in: int | None = 3600
        self.issues_refresh_tokens = True
        self.clients: dict[str, OAuthClientInformationFull] = {}
        self.codes: dict[str, AuthorizationCode] = {}
        self.access_tokens: dict[str, AccessToken] = {}
        self.refresh_tokens: dict[str, RefreshToken] = {}
        self._client_numbers, self._code_numbers, self._token_numbers = count(1), count(1), count(1)

        options = AnyHttpUrl(issuer), None, ClientRegistrationOptions(enabled=True), RevocationOptions(enabled=True)
        self.metadata: dict[str, Any] = build_metadata(*options).model_dump(mode="json", exclude_none=True)
        self.metadata["issuer"] = issuer  # `AnyHttpUrl` added a trailing slash.
        self.app = Router(
            [
                Route("/.well-known/oauth-authorization-server", self._metadata_endpoint),
                Route("/token", self._token_endpoint, methods=["POST"]),
                *create_auth_routes(self, *options),
            ]
        )

    def pre_register(
        self,
        client_id: str = "my-client",
        method: Literal["client_secret_post", "client_secret_basic", "none"] = "client_secret_post",
        *,
        redirect_uri: str = REDIRECT_URI,
    ) -> RegisteredClient:
        """Add a client. Use `"none"` for `private_key_jwt` too, because the SDK's routes don't verify assertions."""
        secret = None if method == "none" else "my-secret"
        value = "cimd" if client_id == CLIENT_METADATA_URL else issuer_hash(self.issuer)
        self.clients[client_id] = OAuthClientInformationFull(
            client_id=client_id,
            client_secret=secret,
            token_endpoint_auth_method=method,
            redirect_uris=[AnyUrl(redirect_uri.format(issuer_hash=value))],
            scope="read write admin offline_access",
        )
        return RegisteredClient(issuer=self.issuer, client_id=client_id, client_secret=secret)

    def issue_tokens(
        self, client_id: str = "my-client", scopes: Sequence[str] = ("read",), resource: str | None = SERVER_URL
    ) -> OAuthToken:
        number = next(self._token_numbers)
        access, refresh = f"access-{number}", f"refresh-{number}"
        expires_at = self.expires_in and int(time.time()) + self.expires_in
        self.access_tokens[access] = AccessToken(
            token=access, client_id=client_id, scopes=list(scopes), resource=resource, expires_at=expires_at
        )
        self.refresh_tokens[refresh] = RefreshToken(
            token=refresh, client_id=client_id, scopes=list(scopes), resource=resource
        )
        return OAuthToken(
            access_token=access,
            refresh_token=refresh if self.issues_refresh_tokens else None,
            expires_in=self.expires_in,
            scope=" ".join(scopes),
        )

    async def _metadata_endpoint(self, request: Request) -> Response:
        return JSONResponse(self.metadata)

    async def _token_endpoint(self, request: Request) -> Response:
        """Accept the grant types that the SDK's handler doesn't support, once it has authenticated the client."""
        response = await TokenHandler(self, ClientAuthenticator(self)).handle(request)
        if b"unsupported_grant_type" not in bytes(response.body):
            return response
        form = {name: str(value) for name, value in (await request.form()).items()}
        tokens = self.issue_tokens(scopes=form.get("scope", "").split(), resource=form.get("resource"))
        return JSONResponse(tokens.model_dump(exclude={"refresh_token"}, exclude_none=True))

    async def get_client(self, client_id: str) -> OAuthClientInformationFull | None:
        return self.clients.get(client_id)

    async def register_client(self, client_info: OAuthClientInformationFull) -> None:
        number = next(self._client_numbers)
        client_info.client_id = f"client-{number}"
        client_info.client_secret = client_info.client_secret and f"secret-{number}"
        self.clients[client_info.client_id] = client_info

    async def authorize(self, client: OAuthClientInformationFull, params: AuthorizationParams) -> str:
        callback_url = construct_redirect_uri(str(params.redirect_uri), state=params.state, iss=self.issuer)
        if not self.user_consents:
            return construct_redirect_uri(callback_url, error="access_denied")
        code = f"code-{next(self._code_numbers)}"
        self.codes[code] = AuthorizationCode(
            code=code,
            client_id=client.client_id,
            scopes=params.scopes or [],
            expires_at=time.time() + 600,
            code_challenge=params.code_challenge,
            redirect_uri=params.redirect_uri,
            redirect_uri_provided_explicitly=params.redirect_uri_provided_explicitly,
            resource=params.resource,
        )
        return construct_redirect_uri(callback_url, code=code)

    async def load_authorization_code(
        self, client: OAuthClientInformationFull, authorization_code: str
    ) -> AuthorizationCode | None:
        return self.codes.pop(authorization_code, None)

    async def exchange_authorization_code(
        self, client: OAuthClientInformationFull, authorization_code: AuthorizationCode
    ) -> OAuthToken:
        return self.issue_tokens(client.client_id, authorization_code.scopes, authorization_code.resource)

    async def load_refresh_token(self, client: OAuthClientInformationFull, refresh_token: str) -> RefreshToken | None:
        return self.refresh_tokens.get(refresh_token)

    async def exchange_refresh_token(
        self, client: OAuthClientInformationFull, refresh_token: RefreshToken, scopes: list[str]
    ) -> OAuthToken:
        del self.refresh_tokens[refresh_token.token]
        return self.issue_tokens(client.client_id, scopes, refresh_token.resource)

    async def load_access_token(self, token: str) -> AccessToken | None:
        return self.access_tokens.get(token)

    async def revoke_token(self, token: AccessToken | RefreshToken) -> None:
        self.access_tokens.pop(token.token, None)
        self.refresh_tokens.pop(token.token, None)


class ResourceServer:
    """An `MCPServer` that accepts the access tokens that `auth_server` issued for `url` with the `read` scope."""

    def __init__(self, auth_server: AuthorizationServer, url: str) -> None:
        self._settings = AuthSettings.model_validate(
            {
                "issuer_url": auth_server.issuer,
                "resource_server_url": url,
                "validate_token_resource": True,
                "required_scopes": ["read"],
            }
        )
        self.mcp = MCPServer("test", auth=self._settings, token_verifier=ProviderTokenVerifier(auth_server))

        @self.mcp.tool(structured_output=False)
        async def echo_token() -> str:
            access_token = get_access_token()
            assert access_token is not None
            return access_token.token

        self.app = self.mcp.streamable_http_app(json_response=True, host=httpx2.URL(url).host)
        # Older versions of Starlette build their 404 in a thread, which the virtual clock doesn't wait for.
        self.app.router.default = Response(status_code=404)

    def require_scope(self, scope: str) -> None:
        """Respond with 403 `insufficient_scope` to tokens without `scope`. The metadata still lists only `read`."""
        assert self._settings.required_scopes is not None
        self._settings.required_scopes.append(scope)


class Store(InMemoryOAuthStore):
    """An in-memory store that lets other tasks run during each call, and that a test can make unavailable."""

    available = True

    async def get(self, key: StoreKey) -> str | None:
        await self._connect()
        return await super().get(key)

    async def compare_and_set(self, key: StoreKey, expected: str | None, value: str | None, ttl: int | None) -> bool:
        await self._connect()
        return await super().compare_and_set(key, expected, value, ttl)

    async def _connect(self) -> None:
        await anyio.lowlevel.checkpoint()
        if not self.available:
            raise ConnectionError


def user_auth(
    settings: ServerSettings | None = None,
    *,
    store: OAuthStore | None = None,
    handler: AuthorizationHandler | None = None,
    steps: OAuthSteps | None = None,
) -> UserAuth:
    """Return alice's auth for `SERVER_URL` from a new `OAuthApp`. Two calls with one store act as two processes."""
    app = OAuthApp(
        "Test app",
        store=store or Store(),
        redirect_uri=REDIRECT_URI,
        authorization_handler=handler,
        server_settings=settings and {SERVER_URL: settings},
        steps=steps,
    )
    return app.auth(SERVER_URL, user_id="alice")


async def visit(authorization_url: str) -> str:
    """Act as the user's browser, and return the callback URL that the authorization server redirects it to."""
    async with httpx2.AsyncClient() as browser:
        response = await browser.get(authorization_url)
    assert response.is_redirect, response.text
    return response.headers["Location"]


async def authorize(auth: UserAuth, challenge: Challenge | None = None) -> None:
    """Run the whole authorization code flow. This also works as an `authorization_handler`."""
    request = await auth.start_authorization(challenge, session_id="session")
    await auth.finish_authorization(await visit(request.url), session_id="session")


async def get_authorization_url(start_url: str) -> str:
    """Return the URL that the loopback listener redirects the browser to. This needs `on_asyncio`."""
    async with httpx2.AsyncClient(transport=httpx2.AsyncHTTPTransport()) as browser:
        response = await browser.get(start_url)
    assert response.is_redirect
    return response.headers["Location"]


async def open_url(start_url: str) -> None:
    """Act as the user's browser, and follow the redirects back to the loopback listener. This needs `on_asyncio`."""
    callback = httpx2.URL(await visit(await get_authorization_url(start_url)))
    assert callback.port is not None
    async with await anyio.connect_tcp(callback.host, callback.port) as stream:
        await stream.send(b"GET %b HTTP/1.0\r\n\r\n" % callback.raw_path)


async def echo_token(client: Client) -> str:
    """Call a tool, and return the access token that the MCP server accepted."""
    [content] = (await client.call_tool("echo_token")).content
    assert isinstance(content, TextContent)
    return content.text


async def call_server(auth: httpx2.Auth, url: str = SERVER_URL) -> str:
    """Run `echo_token` on a new `Client`."""
    async with Client(url, auth=auth) as client:
        return await echo_token(client)


async def error_from(call: Awaitable[object]) -> OAuthError:
    with pytest.raises(OAuthError) as exc_info:
        await call
    return exc_info.value


def logged_warnings(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [record.message for record in caplog.records if record.levelname == "WARNING"]


def step_up(scope: str) -> Challenge:
    return Challenge(server_url=SERVER_URL, params={"error": "insufficient_scope", "scope": scope})


async def sign(audience: str) -> str:
    """Act as an `assertion_provider`."""
    return f"jwt-for-{audience}"


async def never_called(*args: object) -> NoReturn:
    raise NotImplementedError
