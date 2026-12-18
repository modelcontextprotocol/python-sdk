"""Reuses one user's dynamic client registration, because an MCP server may bind their session to its client ID.

If the authorization server has deleted a client, it shows the user an error page and never redirects, so the SDK
receives no error. So if an authorization reuses the client of the stored tokens and doesn't finish, the next one
registers again. A new client that has no tokens yet is reused for 10 minutes.
"""

import time
from collections.abc import Sequence
from dataclasses import replace

from mcp.client.oauth._challenge import step_up_scopes
from mcp.client.oauth._models import Discovery, RegisteredClient
from mcp.client.oauth._records import Record, StoredValue
from mcp.client.oauth._settings import StepContext
from mcp.client.oauth._step_runner import StepRunner
from mcp.client.oauth._stores import StoreKey
from mcp.client.oauth._token_manager import TokenManager
from mcp.client.oauth._token_state import RegistrationInputs, TokenState
from mcp.client.oauth._utils import digest

_TTL_SECONDS = 10 * 60

# New tokens can be refreshed only until their client's secret expires.
_MIN_SECRET_LIFETIME_SECONDS = 7 * 24 * 60 * 60


class _Registration(StoredValue):
    request_digest: str
    client: RegisteredClient


async def get_client(
    manager: TokenManager, runner: StepRunner, discovery: Discovery, scopes: Sequence[str]
) -> tuple[RegisteredClient, RegistrationInputs | None]:
    """Return the client for a new authorization, and the `TokenState.registration_inputs` to store with its tokens."""
    settings = manager.settings
    if settings.client:
        return await runner.get_client(discovery, scopes), None

    server = discovery.authorization_server
    inputs = RegistrationInputs(
        redirect_uri=settings.redirect_uri,
        digest=digest(server.issuer, server.token_endpoint, runner.ctx.client_name, dict(settings.registration_params)),
    )
    request_digest = digest(inputs.model_dump(), sorted(scopes))
    state = await manager.load()
    required = _required_scopes(runner.ctx, state, scopes)
    stored = _client_of_stored_tokens(state, inputs, required)
    reusable = stored or await _recently_registered_client(manager, request_digest)

    client = await replace(runner, ctx=replace(runner.ctx, reusable_client=reusable)).get_client(discovery, scopes)
    if client.kind != "dynamic" or client.assertion_provider:  # A function can't be stored.
        return client, None
    if reusable is None or client.client_id != reusable.client_id:
        registration = _Registration(context=manager.context, request_digest=request_digest, client=client)
        await _record(manager).update(lambda _: registration)
    elif stored:
        await manager.suspend_client_reuse(state)
        # The server may silently drop a scope that this client hasn't had before, so register again next time.
        if not required <= {*_registered_scopes(stored), *state.require_tokens().scopes}:
            return client, None
    return client, inputs


async def clear(manager: TokenManager) -> None:
    await _record(manager).update(lambda _: None)


def _record(manager: TokenManager) -> Record[_Registration]:
    return Record(manager.store, StoreKey(kind="registration", context=manager.context), _Registration, _TTL_SECONDS)


async def _recently_registered_client(manager: TokenManager, request_digest: str) -> RegisteredClient | None:
    cached = await _record(manager).get()
    if cached and cached.request_digest == request_digest and not _secret_expires_within(cached.client, 0):
        return cached.client
    return None


def _required_scopes(ctx: StepContext, state: TokenState, scopes: Sequence[str]) -> set[str]:
    """Omit scopes that only repeat the last request. If the server dropped one, a new client is unlikely to get it."""
    explicit = {*step_up_scopes(ctx.challenge), *ctx.additional_scopes}
    return {scope for scope in scopes if scope in explicit or not state.has_requested([scope])}


def _client_of_stored_tokens(
    state: TokenState, inputs: RegistrationInputs, required_scopes: set[str]
) -> RegisteredClient | None:
    """Return the client, unless the authorization server is likely to reject it."""
    tokens, failure = state.tokens, state.failure
    if not (tokens and tokens.client and state.registration_inputs == inputs):
        return None
    # Not every server returns `invalid_client` for a deleted client. `invalid_grant` is about the refresh token.
    if failure and failure.kind != "unavailable" and failure.error_code != "invalid_grant":
        return None
    if _secret_expires_within(tokens.client, _MIN_SECRET_LIFETIME_SECONDS):
        return None
    registered = _registered_scopes(tokens.client)
    if tokens.scopes and not registered:  # This server grants scopes without listing them in the registration.
        return tokens.client
    return tokens.client if required_scopes <= registered else None


def _registered_scopes(client: RegisteredClient) -> set[str]:
    return set(str(client.extra.get("scope") or "").split())


def _secret_expires_within(client: RegisteredClient, seconds: float) -> bool:
    return client.client_secret_expires_at is not None and time.time() + seconds >= client.client_secret_expires_at
