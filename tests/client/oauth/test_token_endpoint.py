"""Client authentication at the token and revocation endpoints, and how the SDK reads their responses."""

import base64
import ssl
from datetime import datetime
from pathlib import Path

import anyio
import httpx2
import pytest
from anyio.abc import SocketAttribute
from anyio.streams.tls import TLSListener
from cryptography import x509
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat
from inline_snapshot import snapshot
from pydantic import JsonValue
from trio.testing import MockClock

from mcp.client.oauth import (
    AuthorizationFailedError,
    AuthorizationServerMetadata,
    Discovery,
    OAuthError,
    OAuthSteps,
    OAuthUnavailableError,
    RegisteredClient,
    ServerSettings,
    StepContext,
    Tokens,
    client_credentials,
)
from tests.client.oauth._harness import (
    CLIENT,
    ISSUER,
    REDIRECT_URI,
    REVOKE_URL,
    SERVER_URL,
    START_TIME,
    TOKEN_URL,
    AuthorizationServer,
    Network,
    Store,
    authorize,
    error_from,
    on_asyncio,
    user_auth,
)

pytestmark = pytest.mark.anyio


PUBLIC = {"client_id": "my-client"}
POST = {"client_id": "my-client", "client_secret": "my-secret"}
BASIC = {"authorization": "Basic " + base64.b64encode(b"my-client:my-secret").decode()}
BASIC_WITH_ID = BASIC | PUBLIC


async def request_tokens(client: RegisteredClient = CLIENT) -> Tokens:
    return await user_auth(ServerSettings(client=client, grant=client_credentials, scopes=["read"])).refresh()


def sent_credentials(network: Network) -> list[dict[str, str]]:
    """Return the header and form fields that authenticated each token request."""
    return [
        {name: value for name, value in {**sent.headers, **sent.form}.items() if name.startswith(("auth", "client_"))}
        for sent in network.sent(TOKEN_URL)
    ]


@pytest.mark.parametrize(
    ("method", "supported", "attempts"),
    [
        ("none", [], [PUBLIC]),
        ("client_secret_post", [], [POST]),
        ("client_secret_basic", ["client_secret_post"], [BASIC, BASIC_WITH_ID]),
        (None, ["client_secret_post"], [POST, BASIC, BASIC_WITH_ID]),
        (None, [], [BASIC, BASIC_WITH_ID, POST]),
    ],
)
async def test_a_rejected_client_tries_each_way_to_authenticate_that_its_method_allows(
    network: Network,
    auth_server: AuthorizationServer,
    method: str | None,
    supported: list[str],
    attempts: list[dict[str, str]],
) -> None:
    """SDK-defined: each request uses only one method, as RFC 6749, section 2.3 requires."""
    auth_server.metadata["token_endpoint_auth_methods_supported"] = supported
    network.respond(TOKEN_URL, 401, json={"error": "invalid_client"})

    with pytest.raises(OAuthError):
        await request_tokens(CLIENT.model_copy(update={"token_endpoint_auth_method": method}))

    assert sent_credentials(network) == attempts


@pytest.mark.parametrize(
    ("error_code", "attempts"), [("unauthorized_client", 3), ("invalid_request", 3), ("invalid_grant", 1)]
)
async def test_another_method_is_tried_only_if_the_error_may_be_about_client_authentication(
    network: Network, error_code: str, attempts: int
) -> None:
    """SDK-defined: if every attempt is rejected, the caller gets the error of the first."""
    network.respond(TOKEN_URL, 401, json={"error": "invalid_client"})
    network.respond(TOKEN_URL, 400, json={"error": error_code}, times=1)

    with pytest.raises(OAuthError) as exc_info:
        await request_tokens()

    assert exc_info.value.error_code == error_code
    assert len(network.sent(TOKEN_URL)) == attempts


@pytest.mark.parametrize(("method", "credentials"), [(None, BASIC), ("client_secret_post", POST)])
async def test_a_refresh_uses_the_method_that_was_accepted_unless_the_settings_name_one(
    network: Network, auth_server: AuthorizationServer, method: str | None, credentials: dict[str, str]
) -> None:
    """SDK-defined: the method is stored with the tokens."""
    client, store = auth_server.pre_register(method="client_secret_basic"), Store()
    await authorize(user_auth(ServerSettings(client=client), store=store))
    network.respond(TOKEN_URL, json={"access_token": "refreshed"})

    client = client.model_copy(update={"token_endpoint_auth_method": method})
    await user_auth(ServerSettings(client=client), store=store).refresh()

    assert sent_credentials(network) == [POST, BASIC, credentials]


async def test_basic_credentials_are_percent_encoded(network: Network) -> None:
    """Spec-mandated (RFC 6749, section 2.3.1): the client ID and secret are encoded before they are joined."""
    network.respond(TOKEN_URL, json={"access_token": "token"})
    client = RegisteredClient(
        issuer=ISSUER, client_id="urn:app", client_secret="a+b/c=", token_endpoint_auth_method="client_secret_basic"
    )

    await request_tokens(client)

    header = network.sent(TOKEN_URL)[0].headers["Authorization"]
    assert base64.b64decode(header.removeprefix("Basic ")) == snapshot(b"urn%3Aapp:a%2Bb%2Fc%3D")


async def test_a_secret_is_not_sent_with_an_unsupported_method(network: Network) -> None:
    """SDK-defined: the SDK doesn't fall back to a method that the application didn't choose."""
    with pytest.raises(OAuthError) as exc_info:
        await request_tokens(CLIENT.model_copy(update={"token_endpoint_auth_method": "client_secret_jwt"}))

    assert exc_info.value.reason == "unsupported_auth_method"
    assert network.sent(TOKEN_URL) == []


async def test_an_exception_from_the_assertion_provider_counts_as_an_outage() -> None:
    """SDK-defined: the provider usually calls a signing service."""
    failure = ConnectionError()

    async def fail(audience: str) -> str:
        raise failure

    with pytest.raises(OAuthUnavailableError) as exc_info:
        await request_tokens(RegisteredClient(issuer=ISSUER, client_id="my-client", assertion_provider=fail))

    assert (exc_info.value.reason, exc_info.value.__cause__) == ("assertion_provider_failed", failure)


async def test_token_params_apply_to_the_code_exchange_and_the_refresh(network: Network) -> None:
    """SDK-defined: `None` removes a parameter."""
    auth = user_auth(ServerSettings(issuer=ISSUER, token_params={"audience": "api", "resource": None}))

    await authorize(auth)
    await auth.refresh()

    sent = [(request.form["audience"], request.form.get("resource")) for request in network.sent(TOKEN_URL)]
    assert sent == [("api", None)] * 2


async def test_token_params_can_remove_the_scope_of_a_grant(network: Network, auth_server: AuthorizationServer) -> None:
    """SDK-defined: some token endpoints reject that parameter."""
    settings = ServerSettings(
        client=auth_server.pre_register(), grant=client_credentials, scopes=["read"], token_params={"scope": None}
    )

    await user_auth(settings).refresh()

    assert "scope" not in network.sent(TOKEN_URL)[0].form


async def test_tokens_have_the_response_and_what_is_needed_to_refresh_them(network: Network, clock: MockClock) -> None:
    """Spec-mandated (RFC 6749, section 5.1) for the fields. The start of the lifetime is SDK-defined."""

    async def respond_slowly(request: httpx2.Request) -> httpx2.Response:
        clock.jump(10)
        body = {"access_token": "a", "refresh_token": "r", "expires_in": 60, "scope": "read write", "id_token": "i"}
        return httpx2.Response(200, json=body)

    network.override(TOKEN_URL, respond_slowly)

    tokens = await request_tokens()

    assert tokens.model_dump(exclude_defaults=True) == snapshot(
        {
            "access_token": "a",
            "refresh_token": "r",
            "issued_at": 1800000000.0,
            "expires_at": 1800000060.0,
            "scopes": ("read", "write"),
            "requested_scopes": ("read",),
            "authorization_server": {
                "issuer": "https://auth.example.com",
                "token_endpoint": "https://auth.example.com/token",
                "revocation_endpoint": "https://auth.example.com/revoke",
                "token_endpoint_auth_methods_supported": ("client_secret_post", "client_secret_basic", "none"),
            },
            "resource": "https://mcp.example.com/mcp",
            "client": {
                "issuer": "https://auth.example.com",
                "client_id": "my-client",
                "token_endpoint_auth_method": "client_secret_post",
            },
            "extra": {"id_token": "i"},
        }
    )


@pytest.mark.parametrize(("scope", "scopes"), [(None, ("read",)), (["write"], ("write",))])
async def test_the_granted_scopes_may_be_omitted_or_a_list(
    network: Network, scope: list[str] | None, scopes: tuple[str, ...]
) -> None:
    """Spec-mandated (RFC 6749, section 5.1): no `scope` means the requested scopes. A list is SDK-defined."""
    network.respond(TOKEN_URL, json={"access_token": "token", "scope": scope})

    assert (await request_tokens()).scopes == scopes


@pytest.mark.parametrize(
    ("expires_in", "expires_at"),
    [("60", START_TIME + 60), (None, None), (0, None), (-1, None), ("never", None), ("Infinity", None)],
)
async def test_an_access_token_expires_only_if_expires_in_is_a_positive_finite_number(
    network: Network, expires_in: JsonValue, expires_at: int | None
) -> None:
    """SDK-defined: the number may be in a string, and any other value leaves the token usable."""
    network.respond(TOKEN_URL, json={"access_token": "token", "expires_in": expires_in})

    assert (await request_tokens()).expires_at == expires_at


@pytest.mark.parametrize(
    ("status", "body", "error_type", "reason"),
    [
        (401, '{"error": "invalid_client"}', AuthorizationFailedError, "client_rejected"),
        (400, '{"error": "unauthorized_client"}', AuthorizationFailedError, "client_rejected"),
        (403, '{"error": "invalid_grant"}', AuthorizationFailedError, "token_request_refused"),
        (400, "<html>", AuthorizationFailedError, "token_request_refused"),
        (200, '{"token_type": "Bearer"}', AuthorizationFailedError, "invalid_response"),
        (200, "<html>", OAuthUnavailableError, "server_unavailable"),
        (403, "<html>", OAuthUnavailableError, "server_unavailable"),
        (404, '{"error": "Not Found"}', OAuthUnavailableError, "server_unavailable"),
    ],
)
async def test_a_response_without_tokens_is_a_refusal_unless_it_seems_to_come_from_a_proxy(
    network: Network, status: int, body: str, error_type: type[OAuthError], reason: str
) -> None:
    """SDK-defined: this calls the step directly, because `OAuthApp` ends the flow after either kind of error."""
    steps, ctx = OAuthSteps(), StepContext(server_url=SERVER_URL, settings=ServerSettings(redirect_uri=REDIRECT_URI))
    pending = await steps.start_authorization(ctx, await steps.discover(ctx), CLIENT, [])
    network.respond(TOKEN_URL, status, content=body)

    with pytest.raises(OAuthError) as exc_info:
        await steps.finish_authorization(ctx, pending, f"{pending.redirect_uri}?code=code&state={pending.state}")

    assert (exc_info.type, exc_info.value.reason) == (error_type, reason)


@pytest.mark.parametrize(("hint", "token"), [("refresh_token", "refresh-1"), ("access_token", "access-1")])
async def test_revocation_sends_the_refresh_token_if_there_is_one_with_the_clients_credentials(
    network: Network, auth_server: AuthorizationServer, hint: str, token: str
) -> None:
    """SDK-defined: revoking a refresh token should also revoke its access tokens (RFC 7009, section 2.1)."""
    auth_server.issues_refresh_tokens = hint == "refresh_token"
    auth = user_auth(ServerSettings(client=auth_server.pre_register()))
    await authorize(auth)

    assert await auth.delete_tokens()

    assert [request.form for request in network.sent(REVOKE_URL)] == [{"token": token, "token_type_hint": hint, **POST}]


@on_asyncio
async def test_a_token_request_is_not_sent_if_the_certificate_is_not_trusted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec-mandated (RFC 6749, section 10.9). This uses a socket, because the in-process network has no TLS."""
    monkeypatch.undo()
    monkeypatch.setenv("no_proxy", "*")
    key, name = ec.generate_private_key(ec.SECP256R1()), x509.Name.from_rfc4514_string("CN=127.0.0.1")
    builder = x509.CertificateBuilder(name, name, key.public_key(), 1, datetime(2020, 1, 1), datetime(2049, 1, 1))
    certificate = builder.sign(key, SHA256()).public_bytes(Encoding.PEM)
    pem = tmp_path / "server.pem"
    pem.write_bytes(key.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption()) + certificate)
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.load_cert_chain(pem)

    async with await anyio.create_tcp_listener(local_host="127.0.0.1") as listener, anyio.create_task_group() as tg:
        tg.start_soon(TLSListener(listener, tls).serve, anyio.aclose_forcefully)
        issuer = f"https://127.0.0.1:{listener.extra(SocketAttribute.local_port)}"
        server = AuthorizationServerMetadata(issuer=issuer, token_endpoint=f"{issuer}/token")
        ctx, discovery = StepContext(server_url=SERVER_URL), Discovery(authorization_server=server, resource=SERVER_URL)

        with anyio.fail_after(5):
            error = await error_from(OAuthSteps().request_tokens(ctx, discovery, None, []))

        assert isinstance(error.__cause__, httpx2.ConnectError)  # After a handshake, it would be a read or write error.
        tg.cancel_scope.cancel()
