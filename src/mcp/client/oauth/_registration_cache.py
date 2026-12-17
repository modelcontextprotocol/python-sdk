"""Lets one user's unfinished authorizations share a dynamic client registration.

A registration is reused only briefly. If the authorization server has deleted a client, it shows the user an error
page and never redirects, so the SDK can't detect that the registration has stopped working.
"""

import time
from collections.abc import Sequence

from mcp.client.oauth._models import Discovery, RegisteredClient
from mcp.client.oauth._records import Record, StoredValue
from mcp.client.oauth._step_runner import StepRunner
from mcp.client.oauth._stores import StoreKey
from mcp.client.oauth._token_manager import TokenManager
from mcp.client.oauth._utils import digest

_TTL_SECONDS = 10 * 60


class _Registration(StoredValue):
    request_digest: str
    client: RegisteredClient


async def get_client(
    manager: TokenManager, runner: StepRunner, discovery: Discovery, scopes: Sequence[str]
) -> RegisteredClient:
    settings = manager.settings
    if settings.client:
        return await runner.get_client(discovery, scopes)

    server = discovery.authorization_server
    request_digest = digest(
        server.issuer,
        server.token_endpoint,
        settings.client_registration,
        settings.redirect_uri,
        dict(settings.registration_params),
        sorted(scopes),
    )
    cached = await _record(manager).get()
    if cached and cached.request_digest == request_digest and not _secret_expired(cached.client):
        return cached.client

    client = await runner.get_client(discovery, scopes)
    if client.kind == "dynamic" and not client.assertion_provider:  # A function can't be stored.
        registration = _Registration(context=manager.context, request_digest=request_digest, client=client)
        await _record(manager).update(lambda _: registration)
    return client


async def clear(manager: TokenManager) -> None:
    await _record(manager).update(lambda _: None)


def _record(manager: TokenManager) -> Record[_Registration]:
    return Record(manager.store, StoreKey(kind="registration", context=manager.context), _Registration, _TTL_SECONDS)


def _secret_expired(client: RegisteredClient) -> bool:
    return client.client_secret_expires_at is not None and time.time() >= client.client_secret_expires_at
