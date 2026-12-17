"""The authorization code flow, from `start_authorization` to `finish_authorization`."""

import anyio
import httpx2
import pytest
from inline_snapshot import snapshot
from trio.testing import MockClock

from mcp.client.oauth import (
    AuthorizationFailedError,
    AuthorizationRequiredError,
    AuthorizationResult,
    OAuthApp,
    OAuthError,
    OAuthUnavailableError,
    RegisteredClient,
    ServerSettings,
    StoreKey,
    UserAuth,
    client_credentials,
    issuer_hash,
)
from tests.client.oauth._harness import (
    ALICE,
    AUTHORIZE_URL,
    ISSUER,
    OTHER_ISSUER,
    OTHER_SERVER_URL,
    REDIRECT_URI,
    SERVER_URL,
    TOKEN_URL,
    AuthorizationServer,
    Network,
    Store,
    authorize,
    call_server,
    error_from,
    on_asyncio,
    user_auth,
    visit,
)

pytestmark = pytest.mark.anyio

DATA = {"return_to": "/chat"}


async def get_callback_url(auth: UserAuth) -> str:
    request = await auth.start_authorization(session_id="session", data=DATA)
    return await visit(request.url)


@on_asyncio
async def test_another_process_can_finish_the_authorization_that_a_401_started(store: Store) -> None:
    """SDK-defined: the process that handles the callback needs only the store, the user and the session."""
    auth = OAuthApp("Test app", store=store, redirect_uri=REDIRECT_URI).auth(
        SERVER_URL, user_id="alice", account="work"
    )
    other_process = OAuthApp("Test app", store=store, redirect_uri=REDIRECT_URI)

    with anyio.fail_after(5):
        with pytest.raises(AuthorizationRequiredError) as exc_info:
            await call_server(auth)
        request = await exc_info.value.start_authorization(session_id="session", data=DATA)

        result = await other_process.finish_authorization(
            await visit(request.url), user_id="alice", session_id="session"
        )

        assert result == AuthorizationResult(server_url=SERVER_URL, user_id="alice", account="work", data=DATA)
        assert await call_server(auth) == "access-1"


async def test_the_authorization_request_and_token_request_use_pkce_and_name_the_resource(network: Network) -> None:
    """Spec-mandated: the authorization server issues tokens only if the code verifier matches its challenge."""
    await authorize(user_auth())

    query, form = network.sent(AUTHORIZE_URL)[0].query, network.sent(TOKEN_URL)[0].form
    assert form["code_verifier"] not in query.values()
    del query["state"], query["code_challenge"], form["code_verifier"]  # These are random.
    assert query == snapshot(
        {
            "response_type": "code",
            "client_id": "client-1",
            "redirect_uri": "https://app.example.com/1ce18487e0b9bfefc8259d779bfe9874/callback",
            "scope": "read",
            "code_challenge_method": "S256",
            "resource": "https://mcp.example.com/mcp",
        }
    )
    assert form == snapshot(
        {
            "resource": "https://mcp.example.com/mcp",
            "grant_type": "authorization_code",
            "code": "code-1",
            "redirect_uri": "https://app.example.com/1ce18487e0b9bfefc8259d779bfe9874/callback",
            "client_id": "client-1",
            "client_secret": "secret-1",
        }
    )


async def test_two_authorizations_of_one_user_finish_independently(network: Network) -> None:
    """SDK-defined: each has its own state and code verifier, and the last one to finish provides the tokens."""
    auth = user_auth()
    first, second = await get_callback_url(auth), await get_callback_url(auth)

    await auth.finish_authorization(second, session_id="session")
    await auth.finish_authorization(first, session_id="session")

    assert await auth.get_access_token() == "access-2"
    assert len({request.form["code_verifier"] for request in network.sent(TOKEN_URL)}) == 2


async def test_params_override_authorization_params_and_none_removes_a_parameter() -> None:
    """SDK-defined: the arguments of one call have priority over the settings."""
    auth = user_auth(ServerSettings(authorization_params={"audience": "api", "prompt": "login", "resource": None}))

    request = await auth.start_authorization(session_id="session", params={"prompt": "select_account"})

    query = httpx2.URL(request.url).params
    assert (query["audience"], query["prompt"]) == ("api", "select_account")
    assert "resource" not in query


async def test_params_cannot_override_a_parameter_that_the_flow_depends_on() -> None:
    """SDK-defined: the error names each parameter."""
    with pytest.raises(OAuthError) as exc_info:
        await user_auth().start_authorization(session_id="session", params={"state": "mine", "code_challenge": None})

    assert exc_info.value.reason == "invalid_settings"
    assert str(exc_info.value) == snapshot("You can't override these authorization parameters: code_challenge, state")


async def test_params_can_remove_the_resource_but_not_set_it() -> None:
    """SDK-defined: the authorization request and the token request have to name the same resource."""
    auth = user_auth()

    request = await auth.start_authorization(session_id="session", params={"resource": None})
    error = await error_from(auth.start_authorization(session_id="session", params={"resource": "api://other"}))

    assert "resource" not in httpx2.URL(request.url).params
    assert error.reason == "invalid_settings"
    assert str(error) == snapshot("Use ServerSettings(resource=...) to change the resource")


@pytest.mark.parametrize(("params", "prompt"), [({}, "consent"), ({"prompt": None}, None)])
async def test_requesting_offline_access_prompts_for_consent_by_default(
    params: dict[str, str | None], prompt: str | None
) -> None:
    """SDK-defined: otherwise an OpenID provider may ignore the scope (OpenID Connect Core, section 11)."""
    auth = user_auth(ServerSettings(scopes=["read", "offline_access"]))

    request = await auth.start_authorization(session_id="session", params=params)

    assert httpx2.URL(request.url).params.get("prompt") == prompt


@pytest.mark.parametrize(
    ("published", "kept"),
    [
        ("?tenant=a%2Fb", "?tenant=a%2Fb&"),
        ("?tenant=a b", "?tenant=a%20b&"),
        ("?tenant=(a);$*", "?tenant=%28a%29%3B%24%2A&"),
        ("?tenant='\"`|<>^", "?tenant=%27%22%60%7C%3C%3E%5E&"),
        ("?scope=admin", "?"),
        ("?tenant=a#/login", "?tenant=a#/login?"),
    ],
)
async def test_the_authorization_url_keeps_the_endpoints_own_parameters(
    auth_server: AuthorizationServer, published: str, kept: str
) -> None:
    """Spec-mandated (RFC 6749, section 3.1): the query stays, without duplicates. The fragment is SDK-defined."""
    auth_server.metadata["authorization_endpoint"] += published

    request = await user_auth().start_authorization(session_id="session")

    assert request.url.startswith(f"{AUTHORIZE_URL}{kept}resource=")


async def test_the_endpoints_own_prompt_replaces_the_default_for_offline_access(
    auth_server: AuthorizationServer,
) -> None:
    """Spec-mandated (RFC 6749, section 3.1): the endpoint's query stays."""
    auth_server.metadata["authorization_endpoint"] += "?prompt=login"
    auth = user_auth(ServerSettings(scopes=["read", "offline_access"]))

    request = await auth.start_authorization(session_id="session")

    assert httpx2.URL(request.url).params.get_list("prompt") == ["login"]


async def test_state_is_the_last_parameter_of_the_authorization_url() -> None:
    """SDK-defined: a truncated URL then can't produce a valid callback."""
    request = await user_auth().start_authorization(session_id="session", params={"prompt": "login"})

    assert request.url.endswith(f"&state={request.state}")


@pytest.mark.parametrize(
    "settings",
    [
        pytest.param(ServerSettings(), id="defaults"),
        pytest.param(ServerSettings(issuer=ISSUER), id="issuer"),
        pytest.param(ServerSettings(client=RegisteredClient(issuer=ISSUER, client_id="my-app")), id="client"),
    ],
)
async def test_the_flow_does_not_start_if_the_server_lists_no_pkce_methods(
    auth_server: AuthorizationServer, settings: ServerSettings
) -> None:
    """Spec-mandated: a client must verify PKCE support before it proceeds."""
    del auth_server.metadata["code_challenge_methods_supported"]

    error = await error_from(user_auth(settings).start_authorization(session_id="session"))

    assert error.reason == "pkce_not_advertised"
    assert str(error) == snapshot(
        "'https://auth.example.com' does not advertise PKCE with S256. "
        "If it supports S256, set ServerSettings(assume_pkce_support=True)"
    )


async def test_assume_pkce_support_authorizes_with_s256_if_the_server_lists_no_pkce_methods(
    auth_server: AuthorizationServer,
) -> None:
    """SDK-defined: some servers support PKCE but don't advertise it."""
    del auth_server.metadata["code_challenge_methods_supported"]
    auth = user_auth(ServerSettings(assume_pkce_support=True))

    request = await auth.start_authorization(session_id="session")
    await auth.finish_authorization(await visit(request.url), session_id="session")

    assert "code_challenge_method=S256" in request.url
    assert await call_server(auth) == "access-1"


@pytest.mark.parametrize("assume_pkce_support", [False, True])
async def test_the_flow_does_not_start_if_the_server_lists_pkce_methods_without_s256(
    auth_server: AuthorizationServer, assume_pkce_support: bool
) -> None:
    """Spec-mandated: a client must use S256. The setting doesn't override the methods that a server lists."""
    auth_server.metadata["code_challenge_methods_supported"] = ["plain"]
    auth = user_auth(ServerSettings(assume_pkce_support=assume_pkce_support))

    error = await error_from(auth.start_authorization(session_id="session"))

    assert error.reason == "pkce_not_advertised"
    assert str(error) == snapshot("'https://auth.example.com' does not advertise PKCE with S256")


async def test_the_flow_does_not_start_without_an_authorization_endpoint(auth_server: AuthorizationServer) -> None:
    """SDK-defined: discovery accepts such a server, because a grant doesn't need that endpoint."""
    del auth_server.metadata["authorization_endpoint"]

    error = await error_from(user_auth().start_authorization(session_id="session"))

    assert error.reason == "no_authorization_endpoint"


@pytest.mark.usefixtures("other_auth_server")
async def test_issuer_hash_gives_each_authorization_server_its_own_redirect_uri(network: Network) -> None:
    """SDK-defined (see RFC 9700, section 4.4.2.2): applications register these URIs, so they must not change."""
    for issuer in (ISSUER, OTHER_ISSUER):
        await authorize(user_auth(ServerSettings(issuer=issuer)))

    assert [request.query["redirect_uri"] for request in network.requests if request.query] == snapshot(
        [
            "https://app.example.com/1ce18487e0b9bfefc8259d779bfe9874/callback",
            "https://app.example.com/4b246bc1a12459de3b1003951d2219e7/callback",
        ]
    )


def test_issuer_hash_ignores_a_trailing_slash() -> None:
    """SDK-defined: an application may omit a trailing slash that the authorization server's metadata has."""
    assert issuer_hash(f"{ISSUER}/") == issuer_hash(ISSUER)


@pytest.mark.parametrize("suffix", ["/tenant", ":8443"])
def test_issuer_hash_differs_for_issuers_on_the_same_host(suffix: str) -> None:
    """SDK-defined: one host can have several authorization servers."""
    assert issuer_hash(ISSUER + suffix) != issuer_hash(ISSUER)


@pytest.mark.parametrize("scheme", ["http", "HTTP"])
async def test_an_http_redirect_uri_needs_allow_insecure_http(scheme: str) -> None:
    """Spec-mandated: a redirect URI must use HTTPS or be on localhost."""
    uri = scheme + "://app.example.com/{issuer_hash}/callback"

    error = await error_from(authorize(user_auth(ServerSettings(redirect_uri=uri))))
    allowed = user_auth(ServerSettings(redirect_uri=uri, allow_insecure_http=True))
    await authorize(allowed)

    assert error.reason == "insecure_server_url"
    assert await allowed.get_access_token() == "access-1"


async def test_a_redirect_uri_passed_to_start_authorization_needs_issuer_hash() -> None:
    """SDK-defined: passing `redirect_uri` doesn't imply `allow_fixed_redirect_uri`."""
    with pytest.raises(ValueError) as exc_info:
        await user_auth().start_authorization(session_id="session", redirect_uri="https://app.example.com/callback")

    assert str(exc_info.value) == snapshot(
        "redirect_uri needs {issuer_hash} in its path, as in /{issuer_hash}/callback. If you trust the MCP server, "
        "you can use ServerSettings(redirect_uri=..., allow_fixed_redirect_uri=True)"
    )


async def test_allow_fixed_redirect_uri_authorizes_without_issuer_hash(auth_server: AuthorizationServer) -> None:
    """SDK-defined: an application may be unable to change a URI that it has registered."""
    redirect_uri = "https://app.example.com/callback"
    client = auth_server.pre_register(redirect_uri=redirect_uri)
    auth = user_auth(ServerSettings(client=client, redirect_uri=redirect_uri, allow_fixed_redirect_uri=True))

    await authorize(auth)

    assert await auth.get_access_token() == "access-1"


@pytest.mark.parametrize(
    ("old", "new", "reason"),
    [
        ("state=", "state=x", "unknown_state"),
        ("state=", "unused=", "unknown_state"),
        ("iss=", "unused=", "iss_missing"),
        ("code=", "unused=", "authorization_refused"),
        ("?", "?error=invalid_scope&", "authorization_refused"),
        ("?", "?state=x&", "invalid_callback"),
        ("?", "?code=x&", "invalid_callback"),
        ("?", "?iss=x&", "invalid_callback"),
        ("?", "?a=1?b=2&", "invalid_callback"),
        ("https://", "https://[", "invalid_callback"),
    ],
)
async def test_an_invalid_callback_fails_without_a_token_request(
    network: Network, auth_server: AuthorizationServer, old: str, new: str, reason: str
) -> None:
    """Spec-mandated for `iss`, and spec-recommended for `state`. The other checks are SDK-defined."""
    auth_server.metadata["authorization_response_iss_parameter_supported"] = True
    auth = user_auth()
    callback_url = await get_callback_url(auth)

    with pytest.raises(AuthorizationFailedError) as exc_info:
        await auth.finish_authorization(callback_url.replace(old, new), session_id="session")

    assert exc_info.value.reason == reason
    assert network.sent(TOKEN_URL) == []


async def test_a_callback_with_a_second_question_mark_and_no_iss_fails() -> None:
    """SDK-defined: the SDK can't tell where the query starts."""
    auth = user_auth()
    callback_url = (await get_callback_url(auth)).replace("iss=", "a=1?b=")

    error = await error_from(auth.finish_authorization(callback_url, session_id="session"))

    assert error.reason == "invalid_callback"


@pytest.mark.parametrize(
    "path", ["/{hash}/callback/other", "/other/{hash}/callback", "/{hash}", "/callback", "/cimd/callback", "/"]
)
@pytest.mark.parametrize("iss_name", ["iss", "unused"])
async def test_a_callback_fails_unless_it_has_the_path_of_the_redirect_uri(path: str, iss_name: str) -> None:
    """SDK-defined: with `{issuer_hash}`, the path identifies the authorization server, with or without `iss`."""
    auth = user_auth()
    url = httpx2.URL(await get_callback_url(auth)).copy_with(path=path.format(hash=issuer_hash(ISSUER)))

    with pytest.raises(AuthorizationFailedError) as exc_info:
        await auth.finish_authorization(str(url).replace("iss=", f"{iss_name}="), session_id="session")

    assert exc_info.value.reason == "redirect_uri_mismatch"
    assert str(exc_info.value) == snapshot("The callback's path must be '/1ce18487e0b9bfefc8259d779bfe9874/callback'")


@pytest.mark.parametrize("params", [{"iss": f"{ISSUER}/"}, {"iss": ""}, {"iss": "other", "error": "access_denied"}])
@pytest.mark.parametrize("advertised", [True, False])
async def test_a_callback_fails_unless_its_iss_is_exactly_the_issuer(
    network: Network, auth_server: AuthorizationServer, advertised: bool, params: dict[str, str]
) -> None:
    """Spec-mandated: this applies even if `iss` is not advertised, and the callback's `error` is ignored."""
    auth_server.metadata["authorization_response_iss_parameter_supported"] = advertised
    auth = user_auth()
    callback_url = httpx2.URL(await get_callback_url(auth)).copy_merge_params(params)

    with pytest.raises(AuthorizationFailedError) as exc_info:
        await auth.finish_authorization(str(callback_url), session_id="session")

    assert (exc_info.value.reason, exc_info.value.error_code) == ("iss_mismatch", None)
    assert network.sent(TOKEN_URL) == []


@pytest.mark.parametrize(
    ("old", "new"),
    [
        pytest.param("iss=", "unused=", id="no-iss-and-not-advertised"),
        pytest.param("https://app.example.com", "http://localhost:8000", id="behind-a-proxy"),
        pytest.param("/callback", "/%63allback/", id="equivalent-path"),
        pytest.param("?", "?next=%2Fa%3Fb&", id="encoded-question-mark"),
        pytest.param("?", "?code=code-1&scope=read&scope=write&", id="repeated-parameters"),
    ],
)
async def test_a_callback_with_an_insignificant_difference_is_accepted(old: str, new: str) -> None:
    """Spec-mandated for `iss`. The other cases are SDK-defined."""
    auth = user_auth()
    callback_url = await get_callback_url(auth)

    await auth.finish_authorization(callback_url.replace(old, new), session_id="session")

    assert await auth.get_access_token() == "access-1"


async def test_the_error_for_a_refused_authorization_has_its_context_and_data(auth_server: AuthorizationServer) -> None:
    """SDK-defined: the application can send the user back to where they started."""
    auth_server.user_consents = False
    auth = user_auth()
    callback_url = await get_callback_url(auth) + "&error_description=Not+now"

    with pytest.raises(AuthorizationFailedError) as exc_info:
        await auth.finish_authorization(callback_url, session_id="session")

    error = exc_info.value
    assert (error.reason, error.error_code, error.description) == ("access_denied", "access_denied", "Not now")
    assert str(error) == snapshot("The authorization request failed: 'access_denied'")
    assert (error.context, error.data) == (ALICE, DATA)


@pytest.mark.parametrize(("minutes", "reason", "data"), [(31, "expired", DATA), (61, "unknown_state", None)])
async def test_an_authorization_expires_after_30_minutes_and_leaves_the_store_after_60(
    clock: MockClock, minutes: int, reason: str, data: dict[str, str] | None
) -> None:
    """SDK-defined: in between, the error still has `data`."""
    auth = user_auth()
    callback_url = await get_callback_url(auth)
    clock.jump(minutes * 60)

    with pytest.raises(AuthorizationFailedError) as exc_info:
        await auth.finish_authorization(callback_url, session_id="session")

    assert (exc_info.value.reason, exc_info.value.data) == (reason, data)


@pytest.mark.parametrize(
    ("user_id", "session_id", "reason"), [("bob", "session", "wrong_user"), ("alice", "other-session", "wrong_session")]
)
async def test_only_the_user_and_session_that_started_an_authorization_can_finish_it(
    user_id: str, session_id: str, reason: str
) -> None:
    """SDK-defined: any other caller gets no `data`, and doesn't end the flow."""
    app = OAuthApp("Test app", store=Store(), redirect_uri=REDIRECT_URI)
    callback_url = await get_callback_url(app.auth(SERVER_URL, user_id="alice"))

    with pytest.raises(AuthorizationFailedError) as exc_info:
        await app.finish_authorization(callback_url, user_id=user_id, session_id=session_id)

    assert (exc_info.value.reason, exc_info.value.data) == (reason, None)
    assert not (await app.finish_authorization(callback_url, user_id="alice", session_id="session")).repeated


@pytest.mark.parametrize(
    ("server_url", "session_id", "reason"),
    [(OTHER_SERVER_URL, "session", "wrong_server"), (SERVER_URL, None, "wrong_session")],
)
async def test_a_user_auth_cannot_finish_the_authorization_of_another_server_or_session(
    server_url: str, session_id: str | None, reason: str
) -> None:
    """SDK-defined: omitting `session_id` doesn't skip its check."""
    app = OAuthApp("Test app", store=Store(), redirect_uri=REDIRECT_URI)
    callback_url = await get_callback_url(app.auth(SERVER_URL, user_id="alice"))

    with pytest.raises(AuthorizationFailedError) as exc_info:
        await app.auth(server_url, user_id="alice").finish_authorization(callback_url, session_id=session_id)

    assert exc_info.value.reason == reason


@pytest.mark.parametrize(
    ("user_id", "session_id", "reason"), [("bob", "session", "wrong_user"), ("alice", "other-session", "wrong_session")]
)
async def test_only_the_same_user_and_session_can_repeat_a_callback(user_id: str, session_id: str, reason: str) -> None:
    """SDK-defined: a repeated callback returns `data` too."""
    app = OAuthApp("Test app", store=Store(), redirect_uri=REDIRECT_URI)
    url = await get_callback_url(app.auth(SERVER_URL, user_id="alice"))
    await app.finish_authorization(url, user_id="alice", session_id="session")

    assert (await error_from(app.finish_authorization(url, user_id=user_id, session_id=session_id))).reason == reason


async def test_oauth_app_rejects_an_empty_id() -> None:
    """SDK-defined: an empty ID would make different users, accounts or sessions look the same."""
    app = OAuthApp("Test app", store=Store())

    with pytest.raises(ValueError):
        app.auth(SERVER_URL, user_id="")
    with pytest.raises(ValueError):
        app.auth(SERVER_URL, user_id="alice", account="")
    with pytest.raises(ValueError):
        await app.finish_authorization(REDIRECT_URI, user_id="", session_id="session")
    with pytest.raises(ValueError):
        await app.finish_authorization(REDIRECT_URI, user_id="alice", session_id="")


@pytest.mark.parametrize(
    "changed",
    [
        ServerSettings(issuer=ISSUER, scopes=["write"]),
        ServerSettings(issuer=ISSUER, grant=client_credentials, scopes=[]),
    ],
)
async def test_a_callback_fails_if_the_settings_changed_after_the_flow_started(
    store: Store, changed: ServerSettings
) -> None:
    """SDK-defined: the tokens would not be the ones that the settings now ask for."""
    callback_url = await get_callback_url(user_auth(ServerSettings(issuer=ISSUER, scopes=[]), store=store))

    with pytest.raises(AuthorizationFailedError) as exc_info:
        await user_auth(changed, store=store).finish_authorization(callback_url, session_id="session")

    assert exc_info.value.reason == "settings_changed"


async def test_a_repeated_callback_returns_the_result_without_a_token_request(store: Store, network: Network) -> None:
    """SDK-defined: reloading the page doesn't reuse the code, even after the tokens and settings have changed."""
    auth = user_auth(store=store)
    callback_url = await get_callback_url(auth)
    await auth.finish_authorization(callback_url, session_id="session")
    await auth.delete_tokens(revoke=False)

    other_process = user_auth(ServerSettings(scopes=["write"]), store=store)
    result = await other_process.finish_authorization(callback_url, session_id="session")

    assert result == AuthorizationResult(server_url=SERVER_URL, user_id="alice", data=DATA, repeated=True)
    assert len(network.sent(TOKEN_URL)) == 1


@pytest.mark.parametrize(
    ("status", "error_code", "reason"),
    [(400, "invalid_grant", "token_request_refused"), (503, "temporarily_unavailable", "server_unavailable")],
)
async def test_a_failed_token_request_ends_the_flow_and_keeps_the_earlier_tokens(
    auth: UserAuth, network: Network, status: int, error_code: str, reason: str
) -> None:
    """SDK-defined: the code may have been used, so a repeated callback gets the same error, even after an outage."""
    callback_url = await get_callback_url(auth)
    network.respond(TOKEN_URL, status, json={"error": error_code}, times=1)

    for _ in range(2):
        with pytest.raises(AuthorizationFailedError) as exc_info:
            await auth.finish_authorization(callback_url, session_id="session")
        assert (exc_info.value.reason, exc_info.value.error_code) == (reason, error_code)

    assert await auth.get_access_token() == "access-1"


async def test_a_concurrent_callback_in_another_process_waits_for_the_first(store: Store, network: Network) -> None:
    """Spec-mandated (RFC 6749, section 4.1.2): a client must not use an authorization code more than once."""
    callback_url = await get_callback_url(user_auth(store=store))
    token_response = network.hold(TOKEN_URL)
    results: list[AuthorizationResult] = []

    async def finish() -> None:
        results.append(await user_auth(store=store).finish_authorization(callback_url, session_id="session"))

    with anyio.fail_after(5):
        async with anyio.create_task_group() as tg:
            tg.start_soon(finish)
            await token_response.ready.wait()
            tg.start_soon(finish)
            await anyio.wait_all_tasks_blocked()
            assert results == []
            token_response.release.set()

    assert [result.repeated for result in results] == [False, True]
    assert len(network.sent(TOKEN_URL)) == 1


async def test_a_callback_that_is_cancelled_during_the_token_request_still_stores_the_tokens(network: Network) -> None:
    """SDK-defined: a web framework may cancel the handler when the user closes the page."""
    auth = user_auth()
    callback_url = await get_callback_url(auth)
    scope = anyio.CancelScope()

    async def cancel(request: httpx2.Request) -> httpx2.Response:
        scope.cancel()
        return await network.forward(request)

    network.override(TOKEN_URL, cancel)
    with scope:
        await auth.finish_authorization(callback_url, session_id="session")

    assert scope.cancelled_caught
    assert await auth.get_access_token() == "access-1"


async def test_a_process_that_exits_during_the_token_request_ends_the_flow(store: Store, network: Network) -> None:
    """SDK-defined: a repeated callback neither reports success nor sends the code again."""
    callback_url = await get_callback_url(user_auth(store=store))

    network.fail(TOKEN_URL, SystemExit())
    with pytest.raises(BaseExceptionGroup):
        await user_auth(store=store).finish_authorization(callback_url, session_id="session")

    with pytest.raises(AuthorizationFailedError) as exc_info:
        await user_auth(store=store).finish_authorization(callback_url, session_id="session")
    assert exc_info.value.reason == "interrupted"


async def test_a_callback_can_be_retried_if_the_store_refuses_writes_before_the_token_request() -> None:
    """SDK-defined: the SDK doesn't use the authorization code while it couldn't store the tokens."""

    class ReadOnlyStore(Store):
        read_only = False

        async def compare_and_set(
            self, key: StoreKey, expected: str | None, value: str | None, ttl: int | None
        ) -> bool:
            if self.read_only:
                raise ConnectionError
            return await super().compare_and_set(key, expected, value, ttl)

    store = ReadOnlyStore()
    auth = user_auth(store=store)
    callback_url = await get_callback_url(auth)

    store.read_only = True
    with pytest.raises(OAuthUnavailableError):
        await auth.finish_authorization(callback_url, session_id="session")

    store.read_only = False
    await auth.finish_authorization(callback_url, session_id="session")
    assert await auth.get_access_token() == "access-1"


async def test_a_callback_succeeds_if_the_store_fails_just_after_it_stores_the_tokens() -> None:
    """SDK-defined: the stored tokens are enough for a repeated callback to see that the flow has finished."""

    class FailingStore(Store):
        async def compare_and_set(
            self, key: StoreKey, expected: str | None, value: str | None, ttl: int | None
        ) -> bool:
            stored = await super().compare_and_set(key, expected, value, ttl)
            self.available = key.kind != "tokens"
            return stored

    store = FailingStore()
    auth = user_auth(store=store)
    callback_url = await get_callback_url(auth)

    first = await auth.finish_authorization(callback_url, session_id="session")
    store.available = True
    second = await auth.finish_authorization(callback_url, session_id="session")

    assert (first.repeated, second.repeated) == (False, True)
