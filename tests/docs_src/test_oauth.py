"""The `mcp.client.oauth` examples in `docs/client/oauth*.md`, run against in-process servers."""

import importlib
import sqlite3
import sys
import time
import webbrowser
from collections.abc import AsyncIterator, Iterator, Mapping
from contextlib import closing
from dataclasses import replace
from functools import partial, partialmethod
from pathlib import Path
from typing import Any, Literal

import anyio
import anyio.from_thread
import anyio.to_thread
import httpx2
import jwt
import pytest
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat
from inline_snapshot import snapshot
from pydantic import AnyUrl

from docs_src.oauth import tutorial001, tutorial002, tutorial003, tutorial004, tutorial005, tutorial006, tutorial007
from docs_src.oauth_clients import tutorial001 as clients001
from docs_src.oauth_customising import tutorial001 as customising001
from docs_src.oauth_customising import tutorial002 as customising002
from docs_src.oauth_customising import tutorial003 as customising003
from docs_src.oauth_customising import tutorial004 as customising004
from docs_src.oauth_customising import tutorial005 as customising005
from docs_src.oauth_customising import tutorial006 as customising006
from docs_src.oauth_many_users import tutorial001 as many_users001
from docs_src.oauth_many_users import tutorial002 as many_users002
from docs_src.oauth_many_users import tutorial003 as many_users003
from docs_src.oauth_many_users import tutorial004 as many_users004
from docs_src.oauth_migration import tutorial001 as migration001
from docs_src.oauth_migration import tutorial002 as migration002
from docs_src.oauth_migration import tutorial003 as migration003
from docs_src.oauth_migration import tutorial004 as migration004
from docs_src.oauth_migration import tutorial005 as migration005
from docs_src.oauth_migration import tutorial006 as migration006
from docs_src.oauth_migration import tutorial007 as migration007
from docs_src.oauth_migration import tutorial008 as migration008
from docs_src.oauth_migration import tutorial009 as migration009
from mcp import Client
from mcp.client.auth import TokenStorage
from mcp.client.oauth import (
    AuthorizationRequiredError,
    BearerAuth,
    OAuthError,
    OAuthStore,
    PendingAuthorization,
    StoreKey,
    Tokens,
    issuer_hash,
)
from mcp.server import MCPServer
from mcp.server.auth.provider import ProviderTokenVerifier
from mcp.server.auth.settings import AuthSettings
from mcp.shared.auth import JWT_BEARER_GRANT_TYPE, OAuthClientInformationFull, OAuthToken
from tests.client.oauth._harness import (
    AUTHORIZE_URL,
    ISSUER,
    OTHER_ISSUER,
    REGISTER_URL,
    SERVER_URL,
    TOKEN_URL,
    AuthorizationServer,
    Network,
    authorize,
    open_url,
    user_auth,
    visit,
)

# See test_index.py for why this is a per-module mark and not a conftest hook.
pytestmark = [pytest.mark.anyio, pytest.mark.filterwarnings("error::mcp.MCPDeprecationWarning")]

DOCS = Path(__file__).parents[2] / "docs"


@pytest.fixture
def auth_server() -> AuthorizationServer:
    return AuthorizationServer()


@pytest.fixture(autouse=True)
async def network(auth_server: AuthorizationServer, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[Network]:
    """Connect every HTTP client, and the user's browser, to a protected Bookshop and its authorization server."""
    settings = {
        "issuer_url": ISSUER,
        "resource_server_url": SERVER_URL,
        "validate_token_resource": True,
        "required_scopes": ["books:read"],
        "scopes_supported": ["books:read", "billing:admin"],
    }
    mcp = MCPServer(
        "Bookshop", auth=AuthSettings.model_validate(settings), token_verifier=ProviderTokenVerifier(auth_server)
    )

    @mcp.tool()
    def search_books(query: str) -> str:
        return f"Books matching {query}"

    network = Network()
    network.mount(ISSUER, auth_server.app)
    network.mount(SERVER_URL, mcp.streamable_http_app(json_response=True, host="mcp.example.com"))
    monkeypatch.setattr(httpx2.AsyncClient, "__init__", partialmethod(httpx2.AsyncClient.__init__, transport=network))
    async with mcp.session_manager.run(), network.servers, anyio.from_thread.BlockingPortal() as portal:
        monkeypatch.setattr(webbrowser, "open", partial(portal.call, open_url))  # The SDK calls this in a thread.
        yield network


@pytest.fixture(autouse=True)
def temporary_stores(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))


class NativeClient(OAuthClientInformationFull):
    """A registration whose loopback redirect URI matches any port (RFC 8252, section 7.3)."""

    scope: str | None = "books:read billing:admin"

    def validate_redirect_uri(self, redirect_uri: AnyUrl | None) -> AnyUrl:
        assert redirect_uri is not None
        super().validate_redirect_uri(AnyUrl(f"http://{redirect_uri.host}{redirect_uri.path}"))
        return redirect_uri


async def tool_names(auth: httpx2.Auth) -> list[str]:
    async with Client(SERVER_URL, auth=auth) as client:
        result = await client.list_tools()
    return [tool.name for tool in result.tools]


async def test_browser_auth_discovers_registers_authorizes_and_retries(
    network: Network, capsys: pytest.CaptureFixture[str]
) -> None:
    """oauth/tutorial001: the steps happen in the order that the page lists them."""
    with anyio.fail_after(5):
        await tutorial001.main()

    assert capsys.readouterr().out == "['search_books']\n"
    assert network.log == snapshot(
        [
            "POST https://mcp.example.com/mcp",
            "GET https://mcp.example.com/.well-known/oauth-protected-resource/mcp",
            "GET https://auth.example.com/.well-known/oauth-authorization-server",
            "POST https://auth.example.com/register",
            "GET https://auth.example.com/authorize",
            "POST https://auth.example.com/token",
            "POST https://mcp.example.com/mcp",
            "POST https://mcp.example.com/mcp",
        ]
    )


async def test_a_file_store_keeps_the_user_signed_in_until_they_sign_out(
    network: Network, auth_server: AuthorizationServer
) -> None:
    """oauth/tutorial002: each reload is a new run of the program. Signing out also revokes the tokens."""
    with anyio.fail_after(5):
        importlib.reload(tutorial002)
        await tutorial002.main()
        importlib.reload(tutorial002)
        await tutorial002.main()
    assert len(network.sent(AUTHORIZE_URL)) == 1

    await tutorial002.sign_out()

    assert await tutorial002.auth.for_server(SERVER_URL).get_tokens() is None
    assert auth_server.refresh_tokens == {}


class Keyring:
    """Replaces the `keyring` package, which the SDK doesn't depend on."""

    def __init__(self) -> None:
        self.passwords: dict[tuple[str, str], str] = {}

    def get_password(self, service: str, name: str) -> str | None:
        return self.passwords.get((service, name))

    def set_password(self, service: str, name: str, password: str) -> None:
        self.passwords[service, name] = password


async def test_the_keychain_example_uses_the_same_key_on_every_run(monkeypatch: pytest.MonkeyPatch) -> None:
    """oauth.md: the second run can read the first run's tokens."""
    monkeypatch.setitem(sys.modules, "keyring", Keyring())
    page = await anyio.Path(DOCS / "client" / "oauth.md").read_text(encoding="utf-8")
    example = page.split('```python title="store.py"')[1].split("```")[0]

    def run_example() -> OAuthStore:
        variables: dict[str, Any] = {}
        exec(example, variables)
        return variables["store"]

    await authorize(user_auth(store=run_example()))

    assert await tool_names(user_auth(store=run_example())) == ["search_books"]


@pytest.mark.parametrize(
    ("supported", "client_id"), [(True, "https://app.example.com/client.json"), (False, "client-1")]
)
async def test_the_metadata_document_is_the_client_id_only_where_it_is_supported(
    network: Network, auth_server: AuthorizationServer, supported: bool, client_id: str
) -> None:
    """oauth/tutorial003, with the JSON document that the page shows."""
    page = (DOCS / "client/oauth.md").read_text(encoding="utf-8")
    document = NativeClient.model_validate_json(page.partition('client.json"\n')[2].partition("```")[0])
    auth_server.clients[document.client_id] = document
    auth_server.metadata["client_id_metadata_document_supported"] = supported
    auth_server.metadata["authorization_response_iss_parameter_supported"] = True
    auth_server.metadata["token_endpoint_auth_methods_supported"] = ["none"]

    with anyio.fail_after(5):
        await tutorial003.main()

    assert [request.form["client_id"] for request in network.sent(TOKEN_URL)] == [client_id]


async def test_a_pre_registered_client_signs_in_at_its_redirect_uri_without_registering(
    network: Network, auth_server: AuthorizationServer, monkeypatch: pytest.MonkeyPatch
) -> None:
    """oauth/tutorial004, on port 0 because the example's fixed port may be in use."""
    monkeypatch.setattr(tutorial004, "REDIRECT_URI", "http://127.0.0.1:0/{issuer_hash}/registered")
    auth_server.clients["bookshop-agent"] = NativeClient(
        client_id="bookshop-agent",
        redirect_uris=[AnyUrl(f"http://127.0.0.1/{issuer_hash(ISSUER)}/registered")],
        token_endpoint_auth_method="none",
    )

    with anyio.fail_after(5):
        await tutorial004.main()

    assert network.sent(REGISTER_URL) == []
    assert [request.form["client_id"] for request in network.sent(TOKEN_URL)] == ["bookshop-agent"]


async def test_client_credentials_get_a_token_without_a_browser(
    network: Network, auth_server: AuthorizationServer, monkeypatch: pytest.MonkeyPatch
) -> None:
    """oauth/tutorial005: one token request is the whole flow."""
    secret = auth_server.pre_register("stock-report").client_secret
    assert secret is not None
    monkeypatch.setenv("BOOKSHOP_CLIENT_SECRET", secret)

    await tutorial005.main()

    assert network.sent(AUTHORIZE_URL) == []
    assert [request.form["grant_type"] for request in network.sent(TOKEN_URL)] == ["client_credentials"]


async def test_bearer_auth_sends_the_token_and_raises_once_it_is_rejected(
    network: Network, auth_server: AuthorizationServer, monkeypatch: pytest.MonkeyPatch
) -> None:
    """oauth/tutorial006: the token is on every request."""
    token = auth_server.issue_tokens(scopes=["books:read"]).access_token
    monkeypatch.setenv("BOOKSHOP_TOKEN", token)

    await tutorial006.main()
    assert {request.headers["Authorization"] for request in network.requests} == {f"Bearer {token}"}

    auth_server.access_tokens.clear()
    with pytest.raises(AuthorizationRequiredError):
        await tutorial006.main()


async def test_a_plain_except_catches_a_declined_sign_in(
    auth_server: AuthorizationServer, capsys: pytest.CaptureFixture[str]
) -> None:
    """oauth/tutorial007: the output that the page quotes."""
    auth_server.user_consents = False

    with anyio.fail_after(5):
        await tutorial007.main()

    assert capsys.readouterr().out == snapshot("Could not sign in: access_denied\n")


@pytest.fixture
async def browser(network: Network) -> AsyncIterator[httpx2.AsyncClient]:
    """Alice's browser, signed in to the example web application."""
    importlib.reload(many_users001)
    many_users001.SESSIONS.update({"alice-laptop": "alice", "alice-phone": "alice", "bob-1": "bob"})
    network.mount("https://app.example.com", many_users001.app)
    async with httpx2.AsyncClient(base_url="https://app.example.com", cookies={"session": "alice-laptop"}) as browser:
        yield browser


async def test_the_web_application_has_each_user_authorize_separately(browser: httpx2.AsyncClient) -> None:
    """oauth_many_users/tutorial001: Alice ends up where she started, and Bob still has to authorize."""
    response = await browser.get("/tools")
    assert response.status_code == 403

    response = await browser.get(response.json()["authorization_url"], follow_redirects=True)
    assert [step.url.path for step in [*response.history, response]] == snapshot(
        ["/authorize", "/oauth/1ce18487e0b9bfefc8259d779bfe9874/callback", "/tools"]
    )
    assert response.json() == ["search_books"]

    browser.cookies["session"] = "bob-1"
    response = await browser.get("/tools")
    assert response.json()["authorization_url"].startswith(AUTHORIZE_URL)


async def test_only_the_session_that_started_an_authorization_can_finish_it(browser: httpx2.AsyncClient) -> None:
    """oauth_many_users/tutorial001: the check that the page's warning describes."""
    callback_url = await visit((await browser.get("/tools")).json()["authorization_url"])

    browser.cookies["session"] = "alice-phone"
    response = await browser.get(callback_url)

    assert (response.status_code, response.json()) == snapshot((400, {"error": "wrong_session"}))


async def test_the_button_label_follows_the_stored_tokens(
    browser: httpx2.AsyncClient, auth_server: AuthorizationServer
) -> None:
    """oauth_many_users/tutorial002: `status` reports revoked tokens only after a request has used them."""
    auth = many_users001.oauth.auth(SERVER_URL, user_id="alice")
    response = await browser.get(await visit(await many_users002.connect(auth, "alice-laptop")))
    assert response.headers["Location"] == "/settings"

    auth_server.access_tokens.clear()
    auth_server.refresh_tokens.clear()
    assert await many_users002.button_label(auth) == "Disconnect"

    await browser.get("/tools")
    assert await many_users002.button_label(auth) == "Reconnect"

    await many_users002.disconnect(auth)
    assert await many_users002.button_label(auth) == "Connect"


@pytest.fixture
def sql_store() -> Iterator[many_users003.SQLStore]:
    with closing(sqlite3.connect(":memory:", isolation_level=None, check_same_thread=False)) as db:

        async def fetch_value(statement: str, params: Mapping[str, object]) -> str | None:
            rows = await anyio.to_thread.run_sync(lambda: db.execute(statement, params).fetchall())
            return rows[0][0] if rows else None

        db.execute(many_users003.SCHEMA)
        yield many_users003.SQLStore(fetch_value, Fernet(Fernet.generate_key()))


async def test_the_sql_store_writes_only_if_it_has_the_expected_value(sql_store: OAuthStore) -> None:
    """oauth_many_users/tutorial003: inserting, updating and deleting are each conditional."""
    key = StoreKey(kind="pending_authorization", id="1")
    assert await sql_store.compare_and_set(key, None, "first", None)

    assert not await sql_store.compare_and_set(key, None, "second", None)
    assert not await sql_store.compare_and_set(key, "other", "second", None)
    assert not await sql_store.compare_and_set(key, "other", None, None)
    assert await sql_store.get(key) == "first"

    assert await sql_store.compare_and_set(key, "first", "second", None)
    assert await sql_store.compare_and_set(key, "second", None, None)
    assert await sql_store.get(key) is None


@pytest.mark.parametrize(("expected", "value"), [(None, "mine"), ("first", "mine"), ("first", None)])
async def test_the_sql_store_does_not_write_if_the_row_changed_after_it_was_read(
    sql_store: many_users003.SQLStore, expected: str | None, value: str | None
) -> None:
    """oauth_many_users/tutorial003: another process writes between the two statements."""
    key = StoreKey(kind="pending_authorization", id="1")
    if expected:
        await sql_store.compare_and_set(key, None, expected, None)

    async def fetch_value(statement: str, params: Mapping[str, object]) -> str | None:
        if statement != many_users003.SELECT:
            await sql_store.compare_and_set(key, expected, "theirs", None)
        return await sql_store.fetch_value(statement, params)

    assert not await replace(sql_store, fetch_value=fetch_value).compare_and_set(key, expected, value, None)
    assert await sql_store.get(key) == "theirs"


async def test_the_sql_store_encrypts_its_values(sql_store: many_users003.SQLStore) -> None:
    """oauth_many_users/tutorial003: the database receives only the encrypted value."""
    await sql_store.compare_and_set(StoreKey(kind="pending_authorization", id="1"), None, "my token", None)

    stored = await sql_store.fetch_value("SELECT value FROM oauth", {})

    assert stored is not None
    assert sql_store.fernet.decrypt(stored) == b"my token"


async def test_the_sql_store_treats_an_expired_value_as_missing(
    sql_store: OAuthStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """oauth_many_users/tutorial003: both methods honour `ttl`."""
    key = StoreKey(kind="pending_authorization", id="1")
    monkeypatch.setattr(time, "time", lambda: 0)
    assert await sql_store.compare_and_set(key, None, "first", 60)
    assert await sql_store.get(key) == "first"

    monkeypatch.setattr(time, "time", lambda: 60)

    assert await sql_store.get(key) is None
    assert not await sql_store.compare_and_set(key, "first", "second", None)
    assert await sql_store.compare_and_set(key, None, "second", None)


async def test_another_app_with_the_same_store_can_finish_an_authorization(sql_store: OAuthStore) -> None:
    """oauth_many_users/tutorial003: any process that shares the store can handle the callback."""
    first, second = user_auth(store=sql_store), user_auth(store=sql_store)

    authorization = await first.start_authorization(session_id="session")
    await second.finish_authorization(await visit(authorization.url), session_id="session")

    assert await tool_names(first) == ["search_books"]


async def test_a_user_added_server_is_reached_through_the_proxy(
    network: Network, monkeypatch: pytest.MonkeyPatch
) -> None:
    """oauth_many_users/tutorial004: only the browser's request doesn't use the proxy."""

    class LabelledClient(httpx2.AsyncClient):
        def __init__(self, *, proxy: str = "", **kwargs: Any) -> None:
            super().__init__(headers={"User-Agent": proxy}, **kwargs)

    monkeypatch.setattr(httpx2, "AsyncClient", LabelledClient)
    importlib.reload(many_users004)

    await authorize(many_users004.oauth.auth(SERVER_URL, user_id="alice"))
    assert await many_users004.tool_names(SERVER_URL, "alice") == ["search_books"]

    [direct] = [request for request in network.requests if request.headers["User-Agent"] != many_users004.PROXY]
    assert direct.url == AUTHORIZE_URL


async def test_server_settings_replace_the_scopes_and_add_a_parameter(network: Network) -> None:
    """oauth_customising/tutorial001: the server also suggests `billing:admin`."""
    with anyio.fail_after(5):
        await customising001.main()

    [request] = network.sent(AUTHORIZE_URL)
    assert (request.query["scope"], request.query["ui_locales"]) == ("books:read", "en-GB")


async def test_the_user_signs_in_at_a_server_that_does_not_advertise_pkce(auth_server: AuthorizationServer) -> None:
    """oauth_customising/tutorial006: the setting is the only change that the application needs."""
    del auth_server.metadata["code_challenge_methods_supported"]
    importlib.reload(customising006)

    with anyio.fail_after(5):
        assert await tool_names(customising006.auth) == ["search_books"]


async def test_the_request_succeeds_after_the_handler_reads_the_pasted_url(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """oauth_customising/tutorial002: the SDK calls the handler instead of raising."""

    def paste_callback_url(prompt: str) -> str:
        return anyio.from_thread.run(visit, prompt.split()[1]) + " "  # Pasting can add a space.

    monkeypatch.setattr("builtins.input", paste_callback_url)

    await customising002.main()

    assert capsys.readouterr().out == "['search_books']\n"


async def test_the_workload_jwt_is_exchanged_for_an_access_token(
    network: Network, auth_server: AuthorizationServer, monkeypatch: pytest.MonkeyPatch
) -> None:
    """oauth_customising/tutorial003. The response is scripted because the SDK's token endpoint requires a client."""
    Path("jwt").write_text("signed-jwt\n", encoding="utf-8")
    monkeypatch.setenv("WORKLOAD_JWT_FILE", "jwt")
    network.respond(TOKEN_URL, json=auth_server.issue_tokens(scopes=["books:read"]).model_dump())

    await customising003.main()

    [request] = network.sent(TOKEN_URL)
    assert request.form == snapshot(
        {
            "resource": "https://mcp.example.com/mcp",
            "scope": "books:read",
            "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
            "assertion": "signed-jwt",
        }
    )


@pytest.mark.parametrize(
    ("suggested", "requested"),
    [("books:read billing:admin", "books:read"), ("billing:admin offline_access", "books:read offline_access")],
)
async def test_an_overridden_step_removes_a_suggested_scope(network: Network, suggested: str, requested: str) -> None:
    """oauth_customising/tutorial004: the client always requests `books:read`, and never `billing:admin`."""
    network.respond(SERVER_URL, 401, headers={"WWW-Authenticate": f'Bearer scope="{suggested}"'}, times=1)

    with anyio.fail_after(5):
        await customising004.main()

    assert [request.query["scope"] for request in network.sent(AUTHORIZE_URL)] == [requested]


async def test_the_steps_authorize_and_refresh_with_values_saved_as_json(monkeypatch: pytest.MonkeyPatch) -> None:
    """oauth_customising/tutorial005: the steps need no store, and `BearerAuth` sends the result."""
    pending = await customising005.start()
    pending = PendingAuthorization.model_validate_json(pending.model_dump_json())
    tokens = await customising005.finish(pending, await visit(pending.url))
    tokens = Tokens.model_validate_json(tokens.model_dump_json())
    assert await customising005.refresh_if_needed(tokens) is tokens

    monkeypatch.setattr(time, "time", lambda: tokens.expires_at)
    refreshed = await customising005.refresh_if_needed(tokens)

    assert refreshed.access_token != tokens.access_token
    assert await tool_names(BearerAuth(refreshed.access_token)) == ["search_books"]


@pytest.fixture
def cli_user(monkeypatch: pytest.MonkeyPatch) -> None:
    """Act as the user of the old CLI, who opens the link and pastes the URL that it redirects to."""
    callback_urls: list[str] = []

    async def open_link(authorization_url: str) -> None:
        callback_urls.append(await visit(authorization_url))

    def paste(prompt: str) -> str:
        return callback_urls.pop()

    monkeypatch.setattr(migration001, "show_link", open_link)
    monkeypatch.setattr("builtins.input", paste)


@pytest.mark.usefixtures("cli_user")
async def test_the_migrated_cli_prints_the_same_result_after_one_more_sign_in(
    network: Network, capsys: pytest.CaptureFixture[str]
) -> None:
    """oauth_migration/tutorial001 and tutorial002: each version signs in on its first run only."""
    sign_ins: list[int] = []

    with anyio.fail_after(5):
        for cli in (migration001, migration001, migration002, migration002):
            await cli.search("Dune")
            sign_ins.append(len(network.sent(AUTHORIZE_URL)))

    assert sign_ins == [1, 1, 2, 2]
    assert capsys.readouterr().out.splitlines() == ["{'result': 'Books matching Dune'}"] * 4


class Chat:
    """Alice's browser session with the example assistant."""

    def __init__(self) -> None:
        self.user_id, self.session_id = "alice", "alice-laptop"
        self.token_storage: TokenStorage = clients001.InMemoryTokenStorage()
        self.messages: list[str] = []
        self._has_message = anyio.Event()

    async def send(self, message: str) -> None:
        self.messages.append(message)
        self._has_message.set()

    async def open_link(self) -> str:
        """Open the link in the first message, and return the callback URL."""
        with anyio.fail_after(5):
            await self._has_message.wait()
        return await visit(self.messages[0].split()[-1])


async def test_the_old_assistant_finishes_its_waiting_search_after_the_callback() -> None:
    """oauth_migration/tutorial003: the search has to run in another task while the user signs in."""
    chat = Chat()

    with anyio.fail_after(5):
        async with anyio.create_task_group() as task_group:
            task_group.start_soon(migration003.search, chat, "Dune")
            await migration003.callback(chat, await chat.open_link())

    assert chat.messages[1:] == snapshot(["Found {'result': 'Books matching Dune'}"])


@pytest.mark.parametrize(
    ("consents", "reply"),
    [(True, "Found {'result': 'Books matching Dune'}"), (False, "Your Bookshop account wasn't connected.")],
)
async def test_the_migrated_assistant_handles_the_callback_in_another_process(
    auth_server: AuthorizationServer, consents: bool, reply: str
) -> None:
    """oauth_migration/tutorial004: each reload is another process, and the query comes back in `data`."""
    auth_server.user_consents = consents
    chat = Chat()

    importlib.reload(migration004)
    await migration004.search(chat, "Dune")
    importlib.reload(migration004)
    await migration004.callback(chat, await chat.open_link())

    assert chat.messages[1:] == [reply]


async def test_reloading_the_callback_page_does_not_run_the_search_again() -> None:
    """oauth_migration/tutorial004: the second result is `repeated`."""
    importlib.reload(migration004)
    chat = Chat()
    await migration004.search(chat, "Dune")
    callback_url = await chat.open_link()

    await migration004.callback(chat, callback_url)
    await migration004.callback(chat, callback_url)

    assert chat.messages[1:] == snapshot(["Found {'result': 'Books matching Dune'}"])


async def test_the_old_job_requests_the_scopes_that_the_mcp_server_suggests(
    network: Network, auth_server: AuthorizationServer, monkeypatch: pytest.MonkeyPatch
) -> None:
    """oauth_migration/tutorial005: the job lists no scopes."""
    auth_server.pre_register("stock-report", "client_secret_basic")
    monkeypatch.setenv("BOOKSHOP_CLIENT_SECRET", "my-secret")

    await migration005.report_stock(clients001.InMemoryTokenStorage())

    assert [request.form["scope"] for request in network.sent(TOKEN_URL)] == ["books:read billing:admin"]


@pytest.mark.parametrize("method", ["client_secret_basic", "client_secret_post"])
async def test_the_migrated_job_gets_only_its_own_scopes_with_either_authentication_method(
    auth_server: AuthorizationServer,
    monkeypatch: pytest.MonkeyPatch,
    method: Literal["client_secret_basic", "client_secret_post"],
) -> None:
    """oauth_migration/tutorial006: the job doesn't set `token_endpoint_auth_method`."""
    auth_server.pre_register("stock-report", method)
    monkeypatch.setenv("BOOKSHOP_CLIENT_SECRET", "my-secret")

    await migration006.report_stock()

    assert [token.scopes for token in auth_server.access_tokens.values()] == [["books:read"]]


async def test_the_existing_assertion_provider_signs_a_jwt_for_the_issuer(
    network: Network, auth_server: AuthorizationServer
) -> None:
    """oauth_migration/tutorial007: `SignedJWTParameters` works with `ClientCredentialsAuth`."""
    auth_server.pre_register("stock-report", "none")
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption()).decode()

    assert await tool_names(migration007.create_auth(pem)) == ["search_books"]

    [request] = network.sent(TOKEN_URL)
    claims = jwt.decode(request.form["client_assertion"], key.public_key(), ["RS256"], audience=ISSUER)
    assert claims["sub"] == "stock-report"


async def test_each_user_exchanges_their_own_id_jag(
    network: Network, auth_server: AuthorizationServer, monkeypatch: pytest.MonkeyPatch
) -> None:
    """oauth_migration/tutorial008: the context has the audience and resource that the provider passed."""

    async def fetch_id_jag(user_id: str, audience: str, resource: str) -> str:
        assert (audience, resource) == (ISSUER, SERVER_URL)
        return f"id-jag-for-{user_id}"

    auth_server.pre_register("purchasing-agent")
    auth_server.clients["purchasing-agent"].grant_types.append(JWT_BEARER_GRANT_TYPE)
    monkeypatch.setenv("BOOKSHOP_CLIENT_SECRET", "my-secret")
    monkeypatch.setattr(migration008, "fetch_id_jag", fetch_id_jag)
    oauth = migration008.create_oauth_app()

    for user_id in ("alice", "bob"):
        assert await tool_names(oauth.auth(SERVER_URL, user_id=user_id)) == ["search_books"]
        assert network.sent(TOKEN_URL)[-1].form["assertion"] == f"id-jag-for-{user_id}"


@pytest.mark.usefixtures("cli_user")
async def test_tokens_copied_from_the_provider_are_refreshed_without_another_sign_in(
    network: Network, auth_server: AuthorizationServer, tmp_path: Path
) -> None:
    """oauth_migration/tutorial009, with the files that the old CLI saved."""
    await migration001.search("Dune")
    auth = user_auth()

    await migration009.copy_tokens(migration001.FileTokenStorage(anyio.Path(tmp_path, ".bookshop")), auth)
    auth_server.access_tokens.clear()

    assert await tool_names(auth) == ["search_books"]
    assert [request.form["grant_type"] for request in network.sent(TOKEN_URL)] == snapshot(
        ["authorization_code", "refresh_token"]
    )


@pytest.mark.parametrize(
    ("token_issuer", "client_issuer", "copied"),
    [(None, None, True), (ISSUER, f"{ISSUER}/", True), (None, OTHER_ISSUER, False), (OTHER_ISSUER, ISSUER, False)],
)
async def test_tokens_are_copied_unless_they_or_their_client_were_saved_with_another_issuer(
    token_issuer: str | None, client_issuer: str | None, copied: bool
) -> None:
    """oauth_migration/tutorial009: older versions of the provider saved no issuer."""
    storage, auth = clients001.InMemoryTokenStorage(), user_auth()
    await storage.set_tokens(OAuthToken(access_token="token", bound_issuer=token_issuer))
    await storage.set_client_info(OAuthClientInformationFull(client_id="bookshop-agent", issuer=client_issuer))

    await migration009.copy_tokens(storage, auth)

    assert (await auth.get_tokens() is not None) == copied


async def test_copying_tokens_raises_if_the_mcp_server_now_uses_another_issuer(monkeypatch: pytest.MonkeyPatch) -> None:
    """oauth_migration/tutorial009: the tokens are not stored, so the new issuer never receives them."""
    monkeypatch.setattr(migration009, "ISSUER", OTHER_ISSUER)
    storage, auth = clients001.InMemoryTokenStorage(), user_auth()
    await storage.set_tokens(OAuthToken(access_token="token"))
    await storage.set_client_info(OAuthClientInformationFull(client_id="bookshop-agent"))

    with pytest.raises(OAuthError) as exc_info:
        await migration009.copy_tokens(storage, auth)

    assert exc_info.value.reason == "client_issuer_mismatch"
    assert await auth.get_tokens() is None
