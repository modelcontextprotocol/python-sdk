"""Runs each test on a virtual clock, with every `httpx2.AsyncClient` connected to the in-process servers."""

import random
import time
from collections.abc import AsyncIterator
from functools import partialmethod

import httpx2
import pytest
from trio.testing import MockClock

from mcp.client.oauth import UserAuth
from tests.client.oauth._harness import (
    ISSUER,
    OTHER_ISSUER,
    OTHER_SERVER_URL,
    SERVER_URL,
    START_TIME,
    AuthorizationServer,
    Network,
    ResourceServer,
    Store,
    authorize,
    user_auth,
)


@pytest.fixture(autouse=True)
def _module_runner_lease() -> None:
    """Opt out of the shared per-module event loop, because each test has its own clock."""


@pytest.fixture(autouse=True)
def clock(monkeypatch: pytest.MonkeyPatch) -> MockClock:
    """Jumps to the next deadline when every task is blocked. `time.time` follows it, and delays have no jitter."""
    clock = MockClock(autojump_threshold=0)
    monkeypatch.setattr(time, "time", lambda: START_TIME + clock.current_time())
    monkeypatch.setattr(random, "uniform", max)
    return clock


@pytest.fixture
def anyio_backend(clock: MockClock) -> tuple[str, dict[str, MockClock]]:
    return "trio", {"clock": clock}


@pytest.fixture
def auth_server() -> AuthorizationServer:
    return AuthorizationServer()


@pytest.fixture
def mcp_server(auth_server: AuthorizationServer) -> ResourceServer:
    return ResourceServer(auth_server, SERVER_URL)


@pytest.fixture(autouse=True)
async def network(
    anyio_backend: object,  # Lets this async fixture run for sync tests too.
    monkeypatch: pytest.MonkeyPatch,
    auth_server: AuthorizationServer,
    mcp_server: ResourceServer,
) -> AsyncIterator[Network]:
    network, other_server = Network(), ResourceServer(auth_server, OTHER_SERVER_URL)
    network.mount(ISSUER, auth_server.app)
    network.mount(SERVER_URL, mcp_server.app)
    network.mount(OTHER_SERVER_URL, other_server.app)
    monkeypatch.setattr(httpx2.AsyncClient, "__init__", partialmethod(httpx2.AsyncClient.__init__, transport=network))
    async with mcp_server.mcp.session_manager.run(), other_server.mcp.session_manager.run(), network.servers:
        yield network


@pytest.fixture
def other_auth_server(network: Network) -> AuthorizationServer:
    server = AuthorizationServer(OTHER_ISSUER)
    network.mount(OTHER_ISSUER, server.app)
    return server


@pytest.fixture
def store() -> Store:
    return Store()


@pytest.fixture
async def auth(store: Store, network: Network) -> UserAuth:
    """A user who has `access-1` in `store`. The requests that authorized them are not in `network.requests`."""
    auth = user_auth(store=store)
    await authorize(auth)
    network.requests.clear()
    return auth
