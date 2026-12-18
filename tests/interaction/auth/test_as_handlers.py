"""Error-plane behaviour of the SDK's bundled OAuth authorization-server handlers.

The end-to-end OAuth tests prove the handlers' happy paths; these tests drive the same
mounted authorization server directly with raw httpx2 so the assertions are the HTTP
semantics (status, redirect target, error body, headers) the OAuth RFCs mandate. Almost
every behaviour here is enforced by the SDK's own handlers; where the pinned output
deviates from the RFC, the manifest entry carries the divergence.
"""

import base64
import hashlib
import secrets
from collections.abc import AsyncIterator
from typing import get_args
from urllib.parse import parse_qs, urlsplit

import anyio
import httpx2
import pytest
from inline_snapshot import snapshot

from mcp.server import Server
from mcp.server.auth.provider import AuthorizationParams, ProviderTokenVerifier
from mcp.shared.auth import OAuthClientInformationFull, TokenEndpointAuthMethod
from tests.interaction._connect import mounted_app
from tests.interaction._requirements import requirement
from tests.interaction.auth._harness import (
    REDIRECT_URI,
    InMemoryTokenStorage,
    auth_settings,
    connect_with_oauth,
    oauth_client_metadata,
)
from tests.interaction.auth._provider import InMemoryAuthorizationServerProvider

pytestmark = pytest.mark.anyio


@pytest.fixture
async def as_app() -> AsyncIterator[tuple[httpx2.AsyncClient, InMemoryAuthorizationServerProvider]]:
    """Co-host the SDK's authorization-server routes and yield a raw httpx2 client against them."""
    provider = InMemoryAuthorizationServerProvider()
    settings = auth_settings(revocation_enabled=True)
    async with mounted_app(
        Server("guarded"),
        auth=settings,
        token_verifier=ProviderTokenVerifier(provider),
        auth_server_provider=provider,
    ) as (http, _):
        yield http, provider


def _pkce_pair() -> tuple[str, str]:
    """Generate a (code_verifier, code_challenge) pair the same way the SDK client does."""
    verifier = secrets.token_urlsafe(48)[:64]
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    return verifier, challenge


async def _register_client(
    http: httpx2.AsyncClient, auth_method: TokenEndpointAuthMethod | None = None
) -> OAuthClientInformationFull:
    """Dynamically register a client and return its full credentials."""
    metadata = oauth_client_metadata()
    metadata.token_endpoint_auth_method = auth_method
    response = await http.post("/register", content=metadata.model_dump_json())
    assert response.status_code == 201
    return OAuthClientInformationFull.model_validate_json(response.content)


async def _mint_code(
    http: httpx2.AsyncClient, auth_method: TokenEndpointAuthMethod | None = None
) -> tuple[OAuthClientInformationFull, str, str]:
    """Register a client, complete a valid authorize step, and return (client_info, code, verifier)."""
    client_info = await _register_client(http, auth_method)
    assert client_info.client_id is not None
    verifier, challenge = _pkce_pair()
    response = await http.get(
        "/authorize",
        params={
            "response_type": "code",
            "client_id": client_info.client_id,
            "redirect_uri": REDIRECT_URI,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "state": "s",
        },
        follow_redirects=False,
    )
    assert response.status_code == 302
    redirect = urlsplit(response.headers["location"])
    assert f"{redirect.scheme}://{redirect.netloc}{redirect.path}" == REDIRECT_URI
    code = parse_qs(redirect.query)["code"][0]
    return client_info, code, verifier


def _token_form(client_info: OAuthClientInformationFull, **overrides: str) -> dict[str, str]:
    """Build the form body for an authorization-code token request, with the defaults a real client would send."""
    assert client_info.client_id is not None
    form = {
        "grant_type": "authorization_code",
        "client_id": client_info.client_id,
        "redirect_uri": REDIRECT_URI,
    }
    if client_info.client_secret is not None:
        form["client_secret"] = client_info.client_secret
    form.update(overrides)
    return form


@requirement("hosting:auth:as:authorize-requires-pkce")
async def test_authorize_without_a_code_challenge_is_rejected_with_invalid_request(
    as_app: tuple[httpx2.AsyncClient, InMemoryAuthorizationServerProvider],
) -> None:
    """An authorize request omitting `code_challenge` is redirected back with `error=invalid_request`.

    PKCE is mandatory: the bundled authorize handler models `code_challenge` as a required field, so
    a code without a stored challenge can never be issued. That makes the PKCE-downgrade attack (a
    token request carrying a verifier for a code minted without a challenge) structurally impossible
    through these handlers, so no separate downgrade-guard test is needed.
    """
    http, _ = as_app
    client_info = await _register_client(http)
    assert client_info.client_id is not None

    response = await http.get(
        "/authorize",
        params={
            "response_type": "code",
            "client_id": client_info.client_id,
            "redirect_uri": REDIRECT_URI,
            "state": "abc",
        },
        follow_redirects=False,
    )

    assert response.status_code == 302
    redirect = urlsplit(response.headers["location"])
    assert f"{redirect.scheme}://{redirect.netloc}{redirect.path}" == REDIRECT_URI
    params = parse_qs(redirect.query)
    assert params["error"] == ["invalid_request"]
    assert params["state"] == ["abc"]
    assert "code_challenge" in params["error_description"][0]


@requirement("hosting:auth:as:authorize-empty-scope")
@pytest.mark.parametrize("registered_scope", [None, "mcp"])
async def test_an_empty_scope_reaches_the_provider_as_if_it_were_omitted(registered_scope: str | None) -> None:
    """A parameter sent without a value is treated as omitted (RFC 6749 §3.1).

    Raw HTTP, because the SDK's own client never sends an empty `scope`.
    """
    requested: list[list[str] | None] = []

    class Provider(InMemoryAuthorizationServerProvider):
        async def authorize(self, client: OAuthClientInformationFull, params: AuthorizationParams) -> str:
            requested.append(params.scopes)
            return await super().authorize(client, params)

    provider = Provider()
    provider.clients["c"] = OAuthClientInformationFull(
        client_id="c", redirect_uris=oauth_client_metadata().redirect_uris, scope=registered_scope
    )
    _, challenge = _pkce_pair()
    query = {"response_type": "code", "client_id": "c", "code_challenge": challenge, "scope": ""}

    async with mounted_app(Server("guarded"), auth=auth_settings(), auth_server_provider=provider) as (http, _):
        response = await http.get("/authorize", params=query, follow_redirects=False)

    assert requested == [None]
    assert parse_qs(urlsplit(response.headers["location"]).query)["code"] == list(provider.codes)


@requirement("hosting:auth:as:provider-sets-scope")
@pytest.mark.parametrize(
    ("saved", "requested", "error"),
    [
        pytest.param("mcp write", "write", None, id="widened"),
        pytest.param("mcp write", "admin", ["invalid_scope"], id="beyond-widened"),
        pytest.param(None, "mcp", ["invalid_scope"], id="cleared"),
    ],
)
async def test_the_scope_a_provider_sets_at_registration_decides_what_the_client_may_request(
    saved: str | None, requested: str, error: list[str] | None
) -> None:
    """SDK-defined: the client registers for `mcp`, and is held to what `register_client` saved instead."""

    class Provider(InMemoryAuthorizationServerProvider):
        async def register_client(self, client_info: OAuthClientInformationFull) -> None:
            assert client_info.scope == "mcp"
            client_info.scope = saved
            await super().register_client(client_info)

    _, challenge = _pkce_pair()

    async with mounted_app(Server("guarded"), auth=auth_settings(), auth_server_provider=Provider()) as (http, _):
        client_id = (await _register_client(http)).client_id
        query = {"response_type": "code", "client_id": client_id, "code_challenge": challenge, "scope": requested}
        response = await http.get("/authorize", params=query, follow_redirects=False)

    assert parse_qs(urlsplit(response.headers["location"]).query).get("error") == error


@requirement("hosting:auth:as:verifier-mismatch")
@pytest.mark.parametrize("auth_method", ["client_secret_post", "none"])
async def test_a_mismatched_code_verifier_is_rejected_with_invalid_grant(
    as_app: tuple[httpx2.AsyncClient, InMemoryAuthorizationServerProvider],
    auth_method: TokenEndpointAuthMethod,
) -> None:
    """A token exchange whose `code_verifier` does not hash to the stored challenge is rejected."""
    http, _ = as_app
    client_info, code, _ = await _mint_code(http, auth_method)

    response = await http.post("/token", data=_token_form(client_info, code=code, code_verifier="0" * 64))

    assert response.status_code == 400
    assert response.json() == snapshot({"error": "invalid_grant", "error_description": "incorrect code_verifier"})


@requirement("hosting:auth:as:code-single-use")
async def test_reusing_an_authorization_code_is_rejected_with_invalid_grant(
    as_app: tuple[httpx2.AsyncClient, InMemoryAuthorizationServerProvider],
) -> None:
    """An authorization code can be exchanged exactly once; a second exchange is `invalid_grant`.

    The handler does not track used codes itself: it returns `invalid_grant` whenever the provider's
    `load_authorization_code` returns None, and the in-memory provider deletes the code on first
    exchange. The test proves the combination enforces single-use; a provider that did not consume
    codes would not get this guarantee from the handler.
    """
    http, _ = as_app
    client_info, code, verifier = await _mint_code(http)
    form = _token_form(client_info, code=code, code_verifier=verifier)

    first = await http.post("/token", data=form)
    assert first.status_code == 200
    assert first.json()["token_type"] == "Bearer"

    second = await http.post("/token", data=form)
    assert second.status_code == 400
    assert second.json() == snapshot(
        {"error": "invalid_grant", "error_description": "authorization code does not exist"}
    )


@requirement("hosting:auth:as:redirect-uri-binding")
async def test_a_redirect_uri_differing_from_authorize_is_rejected_at_the_token_endpoint(
    as_app: tuple[httpx2.AsyncClient, InMemoryAuthorizationServerProvider],
) -> None:
    """A token exchange whose `redirect_uri` differs from the one used at authorize is rejected.

    This is the security-critical half of redirect-URI binding: a code intercepted via redirect
    substitution cannot be redeemed because the attacker cannot reproduce the original authorize
    redirect URI at the token endpoint. RFC 6749 §5.2 specifies `invalid_grant` for this case;
    the SDK returns `invalid_request` (see the divergence on the requirement). The rejection
    itself is the security property and is correct.
    """
    http, _ = as_app
    client_info, code, verifier = await _mint_code(http)

    response = await http.post(
        "/token",
        data=_token_form(client_info, code=code, code_verifier=verifier, redirect_uri=f"{REDIRECT_URI}/different"),
    )

    assert response.status_code == 400
    assert response.json() == snapshot(
        {
            "error": "invalid_request",
            "error_description": "redirect_uri did not match the one used when creating auth code",
        }
    )


@requirement("hosting:auth:as:token-cache-headers")
async def test_token_responses_carry_cache_control_no_store(
    as_app: tuple[httpx2.AsyncClient, InMemoryAuthorizationServerProvider],
) -> None:
    """Every token-endpoint response (success and error) carries `Cache-Control: no-store`."""
    http, _ = as_app
    client_info, code, verifier = await _mint_code(http)
    form = _token_form(client_info, code=code, code_verifier=verifier)

    success = await http.post("/token", data=form)
    assert success.status_code == 200
    assert success.headers["cache-control"] == "no-store"
    assert success.headers["pragma"] == "no-cache"

    failure = await http.post("/token", data=form)
    assert failure.status_code == 400
    assert failure.headers["cache-control"] == "no-store"
    assert failure.headers["pragma"] == "no-cache"


@requirement("hosting:auth:as:register-error-response")
async def test_registration_with_invalid_metadata_is_rejected_with_400(
    as_app: tuple[httpx2.AsyncClient, InMemoryAuthorizationServerProvider],
) -> None:
    """Invalid client metadata at the registration endpoint returns 400 with an RFC 7591 error body."""
    http, _ = as_app

    malformed = await http.post("/register", json={"redirect_uris": ["not-a-url"]})
    assert malformed.status_code == 400
    assert malformed.json()["error"] == "invalid_client_metadata"

    body = oauth_client_metadata().model_dump(mode="json", exclude_none=True)

    no_auth_code = await http.post("/register", json=body | {"grant_types": ["refresh_token"]})
    assert no_auth_code.status_code == 400
    assert no_auth_code.json() == snapshot(
        {"error": "invalid_client_metadata", "error_description": "grant_types must include 'authorization_code'"}
    )

    bad_scope = await http.post("/register", json=body | {"scope": "forbidden"})
    assert bad_scope.status_code == 400
    bad_scope_body = bad_scope.json()
    assert bad_scope_body["error"] == "invalid_client_metadata"
    # The description embeds a set difference whose ordering is not stable, so assert the prefix.
    assert bad_scope_body["error_description"].startswith("Requested scopes are not valid: ")

    # The server holds no client key to verify a private_key_jwt assertion, so it refuses to
    # confirm a registration whose every token request it would then reject (RFC 7591 §3.2.2).
    unsignable = await http.post("/register", json=body | {"token_endpoint_auth_method": "private_key_jwt"})
    assert unsignable.status_code == 400
    assert unsignable.json() == snapshot(
        {
            "error": "invalid_client_metadata",
            "error_description": "token_endpoint_auth_method 'private_key_jwt' is not supported",
        }
    )


@requirement("hosting:auth:as:register-echo")
@pytest.mark.parametrize("application_type", ["web", "native"])
async def test_registration_response_echoes_the_registered_application_type(
    as_app: tuple[httpx2.AsyncClient, InMemoryAuthorizationServerProvider],
    application_type: str,
) -> None:
    """The 201 body reflects the application_type the client registered (RFC 7591 §3.2.1)."""
    http, _ = as_app
    body = oauth_client_metadata().model_dump(mode="json", exclude_none=True)

    response = await http.post("/register", json=body | {"application_type": application_type})

    assert response.status_code == 201
    echoed = response.json()
    assert echoed["application_type"] == application_type
    # A secret was issued and no expiry is configured, so RFC 7591 §3.2.1 requires the
    # response to carry client_secret_expires_at, with 0 (present, not omitted) for "never".
    assert echoed["client_secret"]
    assert echoed["client_secret_expires_at"] == 0


@requirement("hosting:auth:as:redirect-uri-binding")
async def test_authorize_with_an_unregistered_redirect_uri_is_rejected_directly(
    as_app: tuple[httpx2.AsyncClient, InMemoryAuthorizationServerProvider],
) -> None:
    """An authorize request naming an unregistered `redirect_uri` returns 400 without redirecting to it.

    The security property is that the authorization server never redirects to an unvalidated URI:
    the response is a direct JSON error to the user agent, not a 302 to the attacker's host.
    """
    http, _ = as_app
    client_info = await _register_client(http)
    assert client_info.client_id is not None
    _, challenge = _pkce_pair()

    response = await http.get(
        "/authorize",
        params={
            "response_type": "code",
            "client_id": client_info.client_id,
            "redirect_uri": "http://127.0.0.1:8000/evil",
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        },
        follow_redirects=False,
    )

    assert response.status_code == 400
    assert "location" not in response.headers
    body = response.json()
    assert body["error"] == "invalid_request"
    assert "not registered" in body["error_description"]


@requirement("hosting:auth:as:redirect-uri-scheme")
async def test_a_non_loopback_http_redirect_uri_is_accepted_at_registration(
    as_app: tuple[httpx2.AsyncClient, InMemoryAuthorizationServerProvider],
) -> None:
    """A registration carrying a non-HTTPS, non-loopback redirect URI is accepted.

    The spec requires every redirect URI to be either HTTPS or a loopback host; the bundled
    registration handler does not enforce this and registers `http://evil.example/callback`
    successfully. See the divergence on the requirement.
    """
    http, provider = as_app
    body = oauth_client_metadata().model_dump(mode="json", exclude_none=True)
    body["redirect_uris"] = ["http://evil.example/callback"]

    response = await http.post("/register", json=body)

    assert response.status_code == 201
    info = OAuthClientInformationFull.model_validate_json(response.content)
    assert [str(u) for u in (info.redirect_uris or [])] == ["http://evil.example/callback"]
    assert info.client_id in provider.clients


@requirement("hosting:auth:as:basic-header-only")
async def test_a_basic_header_alone_authenticates_code_exchange_refresh_and_revocation(
    as_app: tuple[httpx2.AsyncClient, InMemoryAuthorizationServerProvider],
) -> None:
    """A `client_secret_basic` client needs no credentials in the body (RFC 6749 §2.3.1).

    Raw HTTP, because the SDK's own client repeats `client_id` in the body.
    """
    http, provider = as_app
    client_info, code, verifier = await _mint_code(http, "client_secret_basic")
    assert client_info.client_secret is not None
    http.auth = httpx2.BasicAuth(client_info.client_id, client_info.client_secret)

    form = {"grant_type": "authorization_code", "code": code, "code_verifier": verifier, "redirect_uri": REDIRECT_URI}
    issued = await http.post("/token", data=form)
    assert issued.status_code == 200

    form = {"grant_type": "refresh_token", "refresh_token": issued.json()["refresh_token"]}
    refreshed = await http.post("/token", data=form)
    assert refreshed.status_code == 200
    token = refreshed.json()["access_token"]
    assert token in provider.access_tokens

    revoked = await http.post("/revoke", data={"token": token})
    assert revoked.status_code == 200
    assert token not in provider.access_tokens


@requirement("hosting:auth:as:basic-header-only")
async def test_a_basic_header_with_the_wrong_secret_is_rejected_with_invalid_client(
    as_app: tuple[httpx2.AsyncClient, InMemoryAuthorizationServerProvider],
) -> None:
    """Naming a client in the Basic header does not authenticate it (RFC 6749 §3.2.1)."""
    http, _ = as_app
    client_info, code, verifier = await _mint_code(http, "client_secret_basic")
    form = {"grant_type": "authorization_code", "code": code, "code_verifier": verifier, "redirect_uri": REDIRECT_URI}

    response = await http.post("/token", data=form, auth=httpx2.BasicAuth(client_info.client_id, "wrong"))

    assert response.status_code == 401
    assert response.json() == snapshot({"error": "invalid_client", "error_description": "Invalid client_secret"})


@requirement("hosting:auth:as:basic-challenge")
@pytest.mark.parametrize("path", ["/token", "/revoke"])
@pytest.mark.parametrize("scheme", ["Basic", "basic"])
async def test_failed_basic_authentication_is_answered_with_a_basic_challenge(
    as_app: tuple[httpx2.AsyncClient, InMemoryAuthorizationServerProvider], path: str, scheme: str
) -> None:
    """The 401 names the scheme the client tried (RFC 6749 §5.2), with the realm RFC 7617 §2 requires."""
    http, _ = as_app
    client_info = await _register_client(http, "client_secret_basic")
    credentials = base64.b64encode(f"{client_info.client_id}:wrong".encode()).decode()

    response = await http.post(path, headers={"authorization": f"{scheme} {credentials}"})

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == snapshot('Basic realm="mcp"')


@requirement("hosting:auth:as:basic-challenge")
@pytest.mark.parametrize("path", ["/token", "/revoke"])
async def test_a_wrong_secret_in_the_body_gets_no_basic_challenge(
    as_app: tuple[httpx2.AsyncClient, InMemoryAuthorizationServerProvider], path: str
) -> None:
    """SDK-defined: a client that did not try Basic authentication is not invited to."""
    http, _ = as_app
    client_info = await _register_client(http, "client_secret_post")

    response = await http.post(path, data={"client_id": client_info.client_id, "client_secret": "wrong"})

    assert response.status_code == 401
    assert "www-authenticate" not in response.headers


@requirement("hosting:auth:as:grant-type-errors")
@pytest.mark.parametrize(
    "grant",
    [
        pytest.param({"grant_type": "client_credentials"}, id="unknown"),
        pytest.param({"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer", "assertion": "a"}, id="disabled"),
    ],
)
async def test_a_grant_the_server_does_not_support_is_rejected_with_unsupported_grant_type(
    as_app: tuple[httpx2.AsyncClient, InMemoryAuthorizationServerProvider], grant: dict[str, str]
) -> None:
    """The server's lack of support is reported (RFC 6749 §5.2), though the client did not register the grant either."""
    http, _ = as_app
    client_info = await _register_client(http)

    response = await http.post("/token", data=_token_form(client_info, **grant))

    assert response.status_code == 400
    assert response.json() == snapshot(
        {
            "error": "unsupported_grant_type",
            "error_description": "The grant type is not supported by this authorization server",
        }
    )


@requirement("hosting:auth:as:grant-type-errors")
async def test_a_supported_grant_the_client_did_not_register_is_rejected_with_unauthorized_client(
    as_app: tuple[httpx2.AsyncClient, InMemoryAuthorizationServerProvider],
) -> None:
    """A client registered only for `authorization_code` is not authorized to refresh (RFC 6749 §5.2)."""
    http, _ = as_app
    metadata = {"redirect_uris": [REDIRECT_URI], "grant_types": ["authorization_code"]}
    registered = await http.post("/register", json=metadata)
    client_info = OAuthClientInformationFull.model_validate_json(registered.content)

    response = await http.post("/token", data=_token_form(client_info, grant_type="refresh_token", refresh_token="r"))

    assert response.status_code == 400
    assert response.json() == snapshot(
        {"error": "unauthorized_client", "error_description": "Client was not registered with grant type refresh_token"}
    )


@requirement("hosting:auth:as:grant-type-errors")
@pytest.mark.parametrize("grant", [{}, {"grant_type": ""}], ids=["missing", "empty"])
async def test_a_token_request_naming_no_grant_is_rejected_with_invalid_request(
    as_app: tuple[httpx2.AsyncClient, InMemoryAuthorizationServerProvider], grant: dict[str, str]
) -> None:
    """A missing parameter is `invalid_request` (RFC 6749 §5.2), and an empty one counts as missing (§3.2)."""
    http, _ = as_app
    client_info = await _register_client(http, "none")

    response = await http.post("/token", data={"client_id": client_info.client_id, **grant})

    assert response.status_code == 400
    assert response.json()["error"] == "invalid_request"


@requirement("hosting:auth:as:revoke-public-client")
@pytest.mark.parametrize(
    ("auth_method", "status", "body", "still_valid"),
    [
        pytest.param("none", 200, "", False, id="public"),
        pytest.param(
            "client_secret_post",
            401,
            snapshot('{"error":"unauthorized_client","error_description":"Client secret is required"}'),
            True,
            id="confidential",
        ),
    ],
)
async def test_only_a_public_client_can_revoke_its_token_without_a_secret(
    as_app: tuple[httpx2.AsyncClient, InMemoryAuthorizationServerProvider],
    auth_method: TokenEndpointAuthMethod,
    status: int,
    body: str,
    still_valid: bool,
) -> None:
    """Revocation checks credentials only for a confidential client (RFC 7009 §2.1).

    A real `Client` logs in; the revocation is raw HTTP because the SDK's client has no call for it.
    """
    http, provider = as_app
    client_info = await _register_client(http, auth_method)
    storage = InMemoryTokenStorage(client_info=client_info)
    with anyio.fail_after(5):
        async with connect_with_oauth(Server("guarded"), provider=provider, storage=storage):
            assert storage.tokens is not None
            token = storage.tokens.access_token

    response = await http.post("/revoke", data={"client_id": client_info.client_id, "token": token})

    assert response.status_code == status
    assert response.text == body
    assert (token in provider.access_tokens) is still_valid


@requirement("hosting:auth:as:advertised-auth-methods")
async def test_metadata_advertises_exactly_the_auth_methods_a_client_can_register_with(
    as_app: tuple[httpx2.AsyncClient, InMemoryAuthorizationServerProvider],
) -> None:
    """The token and revocation metadata list the methods the server supports (RFC 8414 §2).

    Raw HTTP, because the SDK's own client never consults these lists.
    """
    http, _ = as_app
    body = oauth_client_metadata().model_dump(mode="json", exclude_none=True)
    accepted: set[str] = set()
    for method in get_args(TokenEndpointAuthMethod):
        response = await http.post("/register", json=body | {"token_endpoint_auth_method": method})
        if response.status_code == 201:
            accepted.add(method)

    metadata = (await http.get("/.well-known/oauth-authorization-server")).json()

    assert set(metadata["token_endpoint_auth_methods_supported"]) == accepted
    assert set(metadata["revocation_endpoint_auth_methods_supported"]) == accepted


@requirement("hosting:auth:as:register-default-auth-method")
async def test_registration_without_an_auth_method_gets_client_secret_post_and_a_secret(
    as_app: tuple[httpx2.AsyncClient, InMemoryAuthorizationServerProvider],
) -> None:
    """Omitting the method registers a confidential client. SDK-defined: RFC 7591 §2 defaults to Basic."""
    http, _ = as_app

    response = await http.post("/register", json={"redirect_uris": [REDIRECT_URI]})

    assert response.status_code == 201
    assert response.json()["token_endpoint_auth_method"] == "client_secret_post"
    assert response.json()["client_secret"]


@requirement("hosting:auth:as:register-scope-normalization")
async def test_registration_normalizes_padded_and_repeated_scopes() -> None:
    """SDK-defined: `/register` deduplicates and single-spaces `scope` while preserving token order."""
    provider = InMemoryAuthorizationServerProvider()
    settings = auth_settings(valid_scopes=["mcp", "read", "write"])

    async with mounted_app(Server("guarded"), auth=settings, auth_server_provider=provider) as (http, _):
        response = await http.post(
            "/register", json={"redirect_uris": [REDIRECT_URI], "scope": "  write   read  write  "}
        )

    assert response.status_code == 201
    body = response.json()
    assert body["scope"] == "write read"
    stored = await provider.get_client(body["client_id"])
    assert stored is not None
    assert stored.scope == "write read"


@requirement("hosting:auth:as:register-scope-normalization")
async def test_registration_treats_whitespace_only_scope_as_omitted(
    as_app: tuple[httpx2.AsyncClient, InMemoryAuthorizationServerProvider],
) -> None:
    """SDK-defined: a whitespace-only `scope` at `/register` falls back to `default_scopes`."""
    http, _ = as_app

    response = await http.post("/register", json={"redirect_uris": [REDIRECT_URI], "scope": "   "})

    assert response.status_code == 201
    assert response.json()["scope"] == "mcp"
