"""How the SDK finds an MCP server's authorization server, resource identifier and scopes."""

from dataclasses import replace

import httpx2
import pytest
from inline_snapshot import snapshot

from mcp.client.oauth import (
    AuthorizationServerMetadata,
    Challenge,
    Discovery,
    OAuthError,
    OAuthSteps,
    OAuthUnavailableError,
    RegisteredClient,
    ServerSettings,
    StepContext,
    Tokens,
    UserAuth,
    client_credentials,
)
from tests.client.oauth._harness import (
    CLIENT,
    ISSUER,
    ISSUER_METADATA_URL,
    METADATA,
    OTHER_ISSUER,
    OTHER_SERVER_URL,
    RESOURCE_METADATA_URL,
    SERVER_URL,
    TOKEN_URL,
    AuthorizationServer,
    Network,
    authorize,
    error_from,
    logged_warnings,
    user_auth,
)

pytestmark = pytest.mark.anyio

ORIGIN = "https://mcp.example.com"
ROOT_METADATA_URL = f"{ORIGIN}/.well-known/oauth-protected-resource"
LEGACY_METADATA_URL = f"{ORIGIN}/.well-known/oauth-authorization-server"
CUSTOM_METADATA_URL = f"{ORIGIN}/metadata.json"
RESOURCE_METADATA = {"resource": SERVER_URL, "authorization_servers": [ISSUER]}


async def discover(
    settings: ServerSettings = ServerSettings(), server_url: str = SERVER_URL, challenge: Challenge | None = None
) -> Discovery:
    return await OAuthSteps().discover(StepContext(server_url=server_url, settings=settings, challenge=challenge))


@pytest.fixture
def legacy_server(network: Network) -> None:
    """Make the MCP server respond with a plain 401, and publish no Protected Resource Metadata."""
    network.respond(SERVER_URL, 401)
    network.respond(RESOURCE_METADATA_URL, 404)


async def test_discovery_follows_the_challenge_to_both_metadata_documents(
    network: Network, auth_server: AuthorizationServer
) -> None:
    """Spec-mandated: the challenge names the Protected Resource Metadata, which names the authorization server."""
    assert await user_auth().discover() == Discovery(
        authorization_server=AuthorizationServerMetadata(**auth_server.metadata), resource=SERVER_URL, scopes=("read",)
    )
    assert network.log == snapshot(
        [
            "POST https://mcp.example.com/mcp",
            "GET https://mcp.example.com/.well-known/oauth-protected-resource/mcp",
            "GET https://auth.example.com/.well-known/oauth-authorization-server",
        ]
    )


async def test_the_request_for_a_challenge_is_a_valid_mcp_request_without_a_token(
    auth: UserAuth, network: Network
) -> None:
    """SDK-defined: an MCP server may validate a request before it checks authorization."""
    await auth.discover()

    request = network.sent(SERVER_URL)[-1]
    assert "Authorization" not in request.headers
    async with httpx2.AsyncClient(auth=auth) as http_client:
        response = await http_client.post(SERVER_URL, headers=request.headers, content=request.content)
    assert "supportedVersions" in response.json()["result"]


@pytest.mark.parametrize(
    ("params", "requests"),
    [
        ({"resource_metadata": CUSTOM_METADATA_URL}, [CUSTOM_METADATA_URL]),
        ({"resource_metadata": "http://mcp.example.com/metadata.json"}, [CUSTOM_METADATA_URL]),
        ({"resource_metadata": f"{ORIGIN}/missing"}, [f"{ORIGIN}/missing", RESOURCE_METADATA_URL]),
        ({"resource_metadata": "/metadata.json"}, [RESOURCE_METADATA_URL]),
        ({"error": "insufficient_scope"}, [SERVER_URL, CUSTOM_METADATA_URL]),
    ],
    ids=["valid", "http-behind-a-tls-proxy", "not-found", "relative", "only-in-a-new-challenge"],
)
async def test_the_metadata_url_of_the_challenge_is_preferred_to_the_well_known_urls(
    network: Network, params: dict[str, str], requests: list[str]
) -> None:
    """Spec-mandated for a valid URL. The other cases are SDK-defined."""
    network.respond(SERVER_URL, 401, headers={"WWW-Authenticate": f'Bearer resource_metadata="{CUSTOM_METADATA_URL}"'})
    network.respond(CUSTOM_METADATA_URL, json=RESOURCE_METADATA)

    await discover(challenge=Challenge(server_url=SERVER_URL, params=params))

    assert [request.url for request in network.requests] == [*requests, ISSUER_METADATA_URL]


@pytest.mark.parametrize(
    ("path", "suffixes"), [("/", [""]), ("/v1/mcp", ["/v1/mcp", ""]), ("/v1?team=a", ["/v1?team=a", "/v1", ""])]
)
async def test_the_well_known_resource_urls_are_tried_from_most_to_least_specific(
    network: Network, path: str, suffixes: list[str]
) -> None:
    """Spec-mandated: the path comes before the root. RFC 9728, section 3.1 keeps the query."""
    network.respond(ROOT_METADATA_URL, json={**RESOURCE_METADATA, "resource": ORIGIN})

    await discover(server_url=ORIGIN + path)

    urls = [httpx2.URL(request.url, params=request.query) for request in network.requests if request.method == "GET"]
    assert urls == [*(ROOT_METADATA_URL + suffix for suffix in suffixes), ISSUER_METADATA_URL]


@pytest.mark.parametrize(
    ("path", "well_known_paths"),
    [
        ("", ["/.well-known/oauth-authorization-server", "/.well-known/openid-configuration"]),
        (
            "/tenant/",
            [
                "/.well-known/oauth-authorization-server/tenant",
                "/.well-known/openid-configuration/tenant",
                "/tenant/.well-known/openid-configuration",
            ],
        ),
    ],
)
async def test_discovery_fails_after_trying_each_well_known_url_of_the_issuer_in_order(
    network: Network, path: str, well_known_paths: list[str]
) -> None:
    """Spec-mandated: RFC 8414 comes before OpenID Connect Discovery, and path insertion before path appending."""
    network.respond(RESOURCE_METADATA_URL, json={**RESOURCE_METADATA, "authorization_servers": [OTHER_ISSUER + path]})

    assert (await error_from(discover())).reason == "metadata_not_found"
    assert [request.url.removeprefix(OTHER_ISSUER) for request in network.requests[2:]] == well_known_paths


@pytest.mark.parametrize(
    ("status", "text"), [(200, "<html>"), (200, '{"status": "ok"}'), (404, '{"token_endpoint": "none"}'), (503, "")]
)
async def test_a_well_known_url_that_does_not_return_metadata_is_skipped(
    network: Network, auth_server: AuthorizationServer, status: int, text: str
) -> None:
    """SDK-defined: not every server responds to an unknown path with 404."""
    network.respond(ISSUER_METADATA_URL, status, content=text)
    network.respond(f"{ISSUER}/.well-known/openid-configuration", json=auth_server.metadata)

    assert (await discover()).authorization_server.token_endpoint == TOKEN_URL


@pytest.mark.parametrize("url", [SERVER_URL, RESOURCE_METADATA_URL, ISSUER_METADATA_URL])
async def test_metadata_that_is_unavailable_is_not_treated_as_missing(network: Network, url: str) -> None:
    """SDK-defined: the caller can try again later."""
    network.respond(url, 503)

    with pytest.raises(OAuthUnavailableError) as exc_info:
        await discover()

    assert str(exc_info.value) == snapshot("Discovery failed with HTTP 503")


async def test_invalid_resource_metadata_raises_with_the_names_of_the_fields(network: Network) -> None:
    """Spec-mandated: the document needs a resource and at least one authorization server."""
    network.respond(RESOURCE_METADATA_URL, json={"authorization_servers": []})

    error = await error_from(discover())

    assert error.reason == "invalid_response"
    assert str(error) == snapshot("The server's response has a missing or invalid authorization_servers, resource")


@pytest.mark.parametrize(
    "resource", [f"{SERVER_URL}?team=a", f"{SERVER_URL}/", ORIGIN, "https://MCP.example.com:443/%6Dcp"]
)
async def test_a_resource_that_matches_the_server_url_is_used_unchanged(network: Network, resource: str) -> None:
    """SDK-defined: RFC 9728 requires an identical URL, but many servers publish their origin or an equivalent URL."""
    network.respond(RESOURCE_METADATA_URL, json={**RESOURCE_METADATA, "resource": resource})

    assert (await discover(server_url=f"{SERVER_URL}?team=a")).resource == resource


@pytest.mark.parametrize(
    "resource",
    [
        OTHER_SERVER_URL,
        "api://mcp",
        "http://mcp.example.com/mcp",
        "https://user@mcp.example.com/mcp",
        f"{ORIGIN}:8443/mcp",
        f"{ORIGIN}/mc",
        f"{SERVER_URL}/v2",
        f"{SERVER_URL}?team=a",
        f"{SERVER_URL}#tools",
    ],
)
async def test_metadata_for_a_different_resource_is_rejected(network: Network, resource: str) -> None:
    """Spec-mandated (RFC 9728, section 3.3): a client must not use it."""
    network.respond(RESOURCE_METADATA_URL, json={**RESOURCE_METADATA, "resource": resource})

    assert (await error_from(discover())).reason == "resource_mismatch"
    assert (await error_from(discover(ServerSettings(issuer=ISSUER)))).reason == "resource_mismatch"


@pytest.mark.parametrize("resource", [SERVER_URL, f"{SERVER_URL}/v2?team=a", f"{ORIGIN}?team=a&region=eu"])
async def test_metadata_for_part_of_the_path_or_query_is_rejected(network: Network, resource: str) -> None:
    """Spec-mandated (RFC 9728, section 3.3): that URL may identify a different MCP server."""
    network.respond(ROOT_METADATA_URL, json={**RESOURCE_METADATA, "resource": resource})

    assert str(await error_from(discover(server_url=f"{SERVER_URL}/v2?team=a&region=eu"))) == snapshot(
        "The Protected Resource Metadata is for a different resource. "
        "To choose the resource yourself, set resource= in ServerSettings or ClientCredentialsAuth"
    )


@pytest.mark.parametrize("resource", [ORIGIN, SERVER_URL])
async def test_a_grant_uses_a_broader_resource_only_if_the_settings_name_it(network: Network, resource: str) -> None:
    """SDK-defined: unlike the authorization code flow, a grant has no user to approve it."""
    url, settings = f"{SERVER_URL}?team=a", ServerSettings(issuer=ISSUER, grant=client_credentials, scopes=[])
    network.respond(RESOURCE_METADATA_URL, json={**RESOURCE_METADATA, "resource": resource})

    assert (await discover(server_url=url)).resource == resource
    assert (await error_from(discover(settings, url))).reason == "resource_mismatch"
    assert (await discover(replace(settings, resource=resource), url)).resource == resource


@pytest.mark.parametrize("issuer", ["https://äuth.example.com", f"{ISSUER}/é", f"{ISSUER}/a/../b", f"{ISSUER}#a"])
async def test_an_issuer_must_be_ascii_with_no_dot_segments_or_fragment(network: Network, issuer: str) -> None:
    """SDK-defined: a person has to be able to tell issuers apart."""
    network.respond(RESOURCE_METADATA_URL, json={**RESOURCE_METADATA, "authorization_servers": [issuer]})

    assert (await error_from(discover())).reason == "unsafe_url"


async def test_a_supported_scope_with_a_space_is_several_scopes(network: Network) -> None:
    """Spec-mandated (RFC 6749, section 3.3): that is how the authorization server would read it."""
    network.respond(SERVER_URL, 401)
    network.respond(RESOURCE_METADATA_URL, json={**RESOURCE_METADATA, "scopes_supported": ["read write"]})

    assert (await discover()).scopes == ("read", "write")


@pytest.mark.parametrize("metadata_status", [200, 404])
async def test_the_issuer_and_resource_settings_replace_the_resource_metadata(
    network: Network, metadata_status: int
) -> None:
    """SDK-defined: they let an application use a server whose metadata is wrong or missing."""
    metadata = {"resource": OTHER_SERVER_URL, "authorization_servers": [OTHER_ISSUER]}
    network.respond(RESOURCE_METADATA_URL, metadata_status, json=metadata)

    discovery = await discover(ServerSettings(issuer=ISSUER, resource="api://mcp"))

    assert (discovery.authorization_server.issuer, discovery.resource) == (ISSUER, "api://mcp")


@pytest.mark.usefixtures("other_auth_server")
async def test_the_first_listed_issuer_is_used_unless_the_client_belongs_to_another(network: Network) -> None:
    """SDK-defined: the specification leaves the choice to the client."""
    network.respond(RESOURCE_METADATA_URL, json={**RESOURCE_METADATA, "authorization_servers": [OTHER_ISSUER, ISSUER]})

    assert (await discover()).authorization_server.issuer == OTHER_ISSUER
    assert (await discover(ServerSettings(client=CLIENT))).authorization_server.issuer == ISSUER


async def test_a_client_whose_issuer_is_not_listed_raises() -> None:
    """Spec-mandated: a client ID is valid only at the authorization server that issued it."""
    client = RegisteredClient(issuer=OTHER_ISSUER, client_id="my-client")

    error = await error_from(discover(ServerSettings(client=client)))

    assert error.reason == "issuer_not_listed"
    assert str(error) == snapshot(
        "The MCP server lists 'https://auth.example.com', not your client's issuer. "
        "To use your client's issuer anyway, set ServerSettings(issuer=...)"
    )


async def test_a_client_with_metadata_needs_no_requests(network: Network) -> None:
    """SDK-defined: the resource is then the canonical form of the MCP server's URL."""
    client = RegisteredClient(issuer=ISSUER, client_id="my-client", metadata=METADATA)

    discovery = await discover(ServerSettings(client=client), "https://user@MCP.example.com:443/mcp?team=a#tools")

    assert discovery == Discovery(authorization_server=METADATA, resource=f"{SERVER_URL}?team=a")
    assert network.requests == []


@pytest.mark.parametrize(
    ("path", "published"), [("", OTHER_ISSUER), ("", f"{ISSUER}:443"), ("/tenant", f"{ISSUER}/tenant/")]
)
async def test_metadata_for_a_different_issuer_is_rejected(network: Network, path: str, published: str) -> None:
    """Spec-mandated: the two issuers must be identical strings."""
    network.respond(ISSUER_METADATA_URL + path, json={"issuer": published, "token_endpoint": TOKEN_URL})

    assert (await error_from(discover(ServerSettings(issuer=ISSUER + path)))).reason == "issuer_mismatch"


@pytest.mark.parametrize(("expected", "published"), [(ISSUER, f"{ISSUER}/"), (f"{ISSUER}/", ISSUER)])
async def test_an_issuer_without_a_path_may_differ_by_a_trailing_slash(
    auth_server: AuthorizationServer, expected: str, published: str
) -> None:
    """SDK-defined: the specification requires identical issuers, but URL libraries add this slash."""
    auth_server.metadata["issuer"] = published

    assert (await discover(ServerSettings(issuer=expected))).authorization_server.issuer == published


async def test_skipping_issuer_validation_logs_a_warning_and_keeps_the_expected_issuer(
    auth_server: AuthorizationServer, caplog: pytest.LogCaptureFixture
) -> None:
    """SDK-defined: the application opts out of a check that the specification requires."""
    auth_server.metadata["issuer"] = OTHER_ISSUER

    discovery = await discover(ServerSettings(skip_issuer_metadata_validation=True))

    assert discovery.authorization_server.issuer == ISSUER
    assert logged_warnings(caplog) == snapshot(
        ["The metadata for 'https://auth.example.com' has a different issuer, 'https://login.example.com'"]
    )


@pytest.mark.parametrize(
    ("status", "header", "scopes"),
    [(401, 'Bearer scope="admin"', ("admin",)), (401, "Bearer", ("read", "write")), (200, "", ("read",))],
    ids=["from-the-challenge", "all-supported", "those-requested-before"],
)
async def test_the_suggested_scopes_depend_on_the_challenge(
    auth: UserAuth, network: Network, status: int, header: str, scopes: tuple[str, ...]
) -> None:
    """Spec-recommended: the challenge comes before `scopes_supported`. The last case is SDK-defined."""
    network.respond(SERVER_URL, status, headers={"WWW-Authenticate": header})
    network.respond(RESOURCE_METADATA_URL, json={**RESOURCE_METADATA, "scopes_supported": ["read", "write"]})

    assert (await auth.discover()).scopes == scopes


async def test_without_a_challenge_or_resource_metadata_discovery_uses_the_stored_tokens(network: Network) -> None:
    """SDK-defined: a user can authorize again with a server that sends a challenge only for some requests."""
    network.respond(SERVER_URL, 200)
    network.respond(RESOURCE_METADATA_URL, 404)
    network.respond(CUSTOM_METADATA_URL, json={**RESOURCE_METADATA, "resource": ORIGIN, "scopes_supported": ["write"]})
    auth = user_auth()
    await authorize(auth, Challenge(server_url=SERVER_URL, params={"resource_metadata": CUSTOM_METADATA_URL}))

    discovery = await auth.discover()

    assert (discovery.authorization_server.issuer, discovery.resource, discovery.scopes) == (ISSUER, ORIGIN, ("write",))


async def test_discovery_does_not_use_stored_tokens_that_have_no_resource() -> None:
    """SDK-defined: they don't show the result of an earlier discovery."""
    tokens = Tokens(access_token="my-token", authorization_server=METADATA)
    ctx = StepContext(server_url="https://www.example.com/mcp", tokens=tokens)

    assert (await error_from(OAuthSteps().discover(ctx))).reason == "metadata_not_found"


async def test_a_challenge_that_names_missing_metadata_raises(auth: UserAuth, network: Network) -> None:
    """SDK-defined: the SDK uses neither the issuer of the stored tokens nor the 2025-03-26 default endpoints."""
    network.respond(RESOURCE_METADATA_URL, 404)

    with pytest.raises(OAuthError) as exc_info:
        await auth.discover()

    assert exc_info.value.reason == "metadata_not_found"
    assert str(exc_info.value) == snapshot("The MCP server's Protected Resource Metadata is missing")


async def test_a_url_with_no_metadata_and_no_challenge_raises() -> None:
    """SDK-defined: the URL is probably wrong, so the SDK doesn't use the 2025-03-26 default endpoints."""
    error = await error_from(discover(server_url="https://www.example.com/mcp"))

    assert error.reason == "metadata_not_found"
    assert str(error) == snapshot(
        "The MCP server publishes no OAuth metadata and did not ask for authorization. Check its URL"
    )


@pytest.mark.usefixtures("legacy_server")
async def test_a_legacy_server_is_its_own_authorization_server(network: Network) -> None:
    """Spec-mandated (2025-03-26): the authorization server metadata is on the MCP server's origin."""
    network.respond(LEGACY_METADATA_URL, json={"issuer": ORIGIN, "token_endpoint": TOKEN_URL})

    server = (await discover()).authorization_server

    assert (server.issuer, server.token_endpoint) == (ORIGIN, TOKEN_URL)


@pytest.mark.usefixtures("legacy_server")
async def test_the_issuer_of_a_legacy_server_must_be_its_origin(network: Network) -> None:
    """Spec-mandated (RFC 8414, section 3.3): the issuer must be the one that the metadata URL was built from."""
    network.respond(LEGACY_METADATA_URL, json={"issuer": ISSUER, "token_endpoint": TOKEN_URL})

    assert (await error_from(discover())).reason == "issuer_mismatch"


@pytest.mark.usefixtures("legacy_server")
async def test_a_legacy_server_without_metadata_has_the_default_endpoints() -> None:
    """Spec-mandated (2025-03-26): they are on the MCP server's origin."""
    assert await discover() == snapshot(
        Discovery(
            authorization_server=AuthorizationServerMetadata(
                issuer="https://mcp.example.com",
                token_endpoint="https://mcp.example.com/token",
                authorization_endpoint="https://mcp.example.com/authorize",
                registration_endpoint="https://mcp.example.com/register",
                code_challenge_methods_supported=("S256",),
            ),
            resource="https://mcp.example.com/mcp",
        )
    )


async def test_without_a_challenge_the_default_endpoints_are_used_if_they_issued_the_stored_tokens(
    network: Network,
) -> None:
    """SDK-defined: a user can authorize again with a legacy server that sends a challenge only for some requests."""
    network.mount(SERVER_URL, AuthorizationServer(ORIGIN).app)
    network.respond(SERVER_URL, 200)
    network.respond(LEGACY_METADATA_URL, 404)
    auth = user_auth()
    await authorize(auth, Challenge(server_url=SERVER_URL))

    assert (await auth.discover()).authorization_server.token_endpoint == f"{ORIGIN}/token"


@pytest.mark.parametrize(
    ("server_url", "reason"),
    [
        ("ws://mcp.example.com/mcp", "invalid_url"),
        ("https:///mcp", "invalid_url"),
        ("https://mcp%2Eexample.com/mcp", "invalid_url"),
        (f"{ORIGIN}\\mcp", "invalid_url"),
        (f"{ORIGIN}\\@other.example.com/mcp", "invalid_url"),
        (f"{ORIGIN}:port/mcp", "invalid_url"),
        (f"{ORIGIN}:99999/mcp", "invalid_url"),
        (f"{ORIGIN}/v1\\mcp", "unsafe_url"),
        (f"{ORIGIN}/%2E/mcp", "unsafe_url"),
        ("http://mcp.example.com/mcp", "insecure_server_url"),
            ("http://0.0.0.0/mcp", "insecure_server_url"),
    ],
)
async def test_an_unusable_server_url_raises_before_any_request(network: Network, server_url: str, reason: str) -> None:
    """SDK-defined: the URL has to be valid, unambiguous, and either HTTPS or on a loopback address."""
    assert (await error_from(discover(server_url=server_url))).reason == reason
    assert network.requests == []


async def test_an_http_server_that_the_settings_allow_is_discovered_over_http(network: Network) -> None:
    """SDK-defined: `allow_insecure_http` is for an MCP server on a trusted network."""
    server_url, metadata_url = "http://mcp.internal/mcp", "http://mcp.internal/metadata.json"
    network.respond(server_url, 401, headers={"WWW-Authenticate": f'Bearer resource_metadata="{metadata_url}"'})
    network.respond(metadata_url, json={**RESOURCE_METADATA, "resource": server_url})

    assert (await discover(ServerSettings(allow_insecure_http=True), server_url)).resource == server_url


@pytest.mark.parametrize(
    ("server_url", "token_endpoint"),
    [
        (SERVER_URL, "https://1.2.3.4/token"),
        ("http://localhost:8000/mcp", "http://127.0.0.1:9000/token"),
            ("http://localhost:8000/mcp", "http://[::ffff:127.0.0.1]:9000/token"),
        ("https://10.0.0.1/mcp", "https://192.168.0.1/token"),
    ],
)
async def test_an_endpoint_may_be_public_or_have_the_address_type_of_the_mcp_server(
    auth_server: AuthorizationServer, server_url: str, token_endpoint: str
) -> None:
    """SDK-defined: local development and private networks need no settings for this."""
    auth_server.metadata["token_endpoint"] = token_endpoint

    discovery = await discover(ServerSettings(issuer=ISSUER), server_url)

    assert discovery.authorization_server.token_endpoint == token_endpoint


async def test_a_configured_http_issuer_raises_before_any_request(network: Network) -> None:
    """Spec-mandated: authorization server endpoints must use HTTPS."""
    error = await error_from(discover(ServerSettings(issuer="http://auth.example.com")))

    assert (error.reason, network.requests) == ("insecure_server_url", [])


async def test_any_endpoint_on_the_origin_of_a_configured_issuer_is_accepted(network: Network) -> None:
    """SDK-defined: the application chose this origin and allowed HTTP."""
    issuer = "http://10.0.0.1:8080"
    metadata = {"issuer": issuer, "token_endpoint": f"{issuer}/token"}
    network.respond(f"{issuer}/.well-known/oauth-authorization-server", json=metadata)

    discovery = await discover(ServerSettings(issuer=issuer, allow_insecure_http=True))

    assert discovery.authorization_server.token_endpoint == f"{issuer}/token"


@pytest.mark.parametrize("field", ["authorization_endpoint", "token_endpoint"])
@pytest.mark.parametrize(
    ("server_url", "endpoint"),
    [
        (SERVER_URL, "http://auth.example.com"),
        (SERVER_URL, "https://user@auth.example.com"),
        (SERVER_URL, "https://auth.localhost."),
        (SERVER_URL, "https://[::1]"),
        (SERVER_URL, "https://10.1"),
        ("https://10.0.0.1/mcp", "http://10.0.0.2"),
        ("https://10.0.0.1/mcp", "https://169.254.0.1"),
            ("https://10.0.0.1/mcp", "https://[::ffff:169.254.169.254]"),
            ("https://10.0.0.1/mcp", "https://[::ffff:127.0.0.1]"),
            ("https://10.0.0.1/mcp", "https://0.0.0.0"),
            ("https://10.0.0.1/mcp", "https://[::]"),
            ("https://10.0.0.1/mcp", "https://[::ffff:0.0.0.0]"),
            ("https://0.0.0.0/mcp", "https://0.0.0.0/token"),
    ],
)
async def test_an_endpoint_with_http_or_credentials_or_another_address_type_is_refused(
    auth_server: AuthorizationServer, field: str, server_url: str, endpoint: str
) -> None:
    """Spec-mandated: endpoints use HTTPS. The other rules are SDK-defined."""
    auth_server.metadata[field] = endpoint

    assert (await error_from(discover(ServerSettings(issuer=ISSUER), server_url))).reason == "unsafe_url"


async def test_a_refused_metadata_url_is_not_requested(network: Network) -> None:
    """SDK-defined: the rules for endpoints also apply to the URL in a challenge."""
    network.respond(SERVER_URL, 401, headers={"WWW-Authenticate": 'Bearer resource_metadata="http://cdn.example.com/"'})

    assert str(await error_from(discover())) == snapshot("Refusing http://cdn.example.com because it is not HTTPS")
    assert network.requests[-1].url == SERVER_URL


async def test_a_metadata_request_does_not_follow_a_redirect_to_another_origin(network: Network) -> None:
    """SDK-defined: the SDK has checked only the first URL."""
    network.respond(ISSUER_METADATA_URL, 302, headers={"Location": OTHER_SERVER_URL})

    assert (await error_from(discover())).reason == "metadata_not_found"
    assert network.sent(OTHER_SERVER_URL) == []


async def test_a_network_error_names_only_the_origin_of_the_mcp_server(network: Network) -> None:
    """SDK-defined: the rest of its URL may contain a secret."""
    network.fail(SERVER_URL, httpx2.ConnectError("Failed"))

    assert str(await error_from(discover())) == snapshot("A request to https://mcp.example.com failed")


async def test_a_refused_issuer_is_not_requested(network: Network) -> None:
    """SDK-defined: the rules for endpoints also apply to the issuer in the Protected Resource Metadata."""
    network.respond(RESOURCE_METADATA_URL, json={**RESOURCE_METADATA, "authorization_servers": ["https://localhost"]})

    assert str(await error_from(discover())) == snapshot("Refusing the private address https://localhost")
    assert network.requests[-1].url == RESOURCE_METADATA_URL


async def test_a_refused_optional_endpoint_is_ignored_with_a_warning(
    auth_server: AuthorizationServer, caplog: pytest.LogCaptureFixture
) -> None:
    """SDK-defined: authorization can succeed without registration or revocation."""
    auth_server.metadata |= {"registration_endpoint": "/register", "revocation_endpoint": "http://localhost/revoke"}

    server = (await discover()).authorization_server

    assert (server.registration_endpoint, server.revocation_endpoint) == (None, None)
    assert logged_warnings(caplog) == snapshot(
        [
            "Ignoring an optional OAuth endpoint: Expected an http or https URL",
            "Ignoring an optional OAuth endpoint: Refusing the private address http://localhost",
        ]
    )


@pytest.mark.usefixtures("legacy_server")
async def test_without_resource_metadata_a_client_from_another_origin_needs_the_issuer_setting() -> None:
    """SDK-defined: only `issuer` selects an authorization server that the MCP server doesn't list."""
    error = await error_from(discover(ServerSettings(client=CLIENT)))
    assert error.reason == "issuer_not_listed"

    discovery = await discover(ServerSettings(client=CLIENT, issuer=ISSUER))
    assert discovery.authorization_server.issuer == ISSUER
