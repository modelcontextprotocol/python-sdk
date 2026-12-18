"""Starts and finishes an authorization code flow. The flow is in the store, so any process can finish it."""

from collections.abc import AsyncGenerator, Mapping, Sequence
from contextlib import asynccontextmanager, suppress
from functools import partial
from typing import Any

from pydantic import JsonValue

from mcp.client.oauth import _registration_cache
from mcp.client.oauth._authorization_endpoint import AUTHORIZATION_LIFETIME_SECONDS, callback_params
from mcp.client.oauth._challenge import Challenge
from mcp.client.oauth._concurrency import run_to_completion
from mcp.client.oauth._config import AppConfig
from mcp.client.oauth._errors import (
    AuthorizationFailedError,
    OAuthError,
    OAuthUnavailableError,
    convert_error,
    short_message,
)
from mcp.client.oauth._models import AuthContext, AuthorizationRequest, AuthorizationResult, Model, PendingAuthorization
from mcp.client.oauth._records import SAVE_TIMEOUT_SECONDS, LockWaiter, Record, StoredLock, StoredValue
from mcp.client.oauth._settings import settings_digest
from mcp.client.oauth._stores import OAuthStore, StoreKey
from mcp.client.oauth._token_manager import TokenManager
from mcp.client.oauth._token_state import RegistrationInputs
from mcp.client.oauth._utils import digest

# Keep the flow after its authorization request expires, so that the error for a late callback still has `data`.
_FLOW_TTL_SECONDS = 2 * AUTHORIZATION_LIFETIME_SECONDS


class _Failure(Model):
    message: str
    reason: str
    error_code: str | None


class _Flow(StoredValue):
    session_digest: str
    settings_digest: str
    data: dict[str, JsonValue]
    pending: PendingAuthorization | None  # `None` once the flow has finished.
    failure: _Failure | None = None
    registration_inputs: RegistrationInputs | None = None


async def start(
    manager: TokenManager,
    challenge: Challenge | None,
    *,
    session_id: str | None,
    data: Mapping[str, Any],
    additional_scopes: Sequence[str],
    params: Mapping[str, str | None],
) -> AuthorizationRequest:
    stored = await manager.load()
    runner = manager.runner_for(stored, challenge, additional_scopes)
    discovery = await runner.discover()
    scopes = await runner.select_scopes(discovery)
    client, registration_inputs = await _registration_cache.get_client(manager, runner, stored, discovery, scopes)
    pending = await runner.start_authorization(discovery, client, scopes, params)
    flow = _Flow(
        context=manager.context,
        session_digest=digest(pending.state, session_id),
        settings_digest=settings_digest(manager.settings),
        data=dict(data),
        pending=pending,
        registration_inputs=registration_inputs,
    )
    await _record(manager.store, pending.state).update(lambda _: flow)
    return AuthorizationRequest(url=pending.url, state=pending.state)


async def finish(
    config: AppConfig, callback_url: str, *, user_id: str, session_id: str | None, context: AuthContext | None = None
) -> AuthorizationResult:
    state = callback_params(callback_url).get("state", "")
    record = _record(config.store, state)
    flow = await _load(record)
    if flow.context.user_id != user_id:
        raise AuthorizationFailedError("A different user started this authorization", reason="wrong_user")
    if flow.session_digest != digest(state, session_id):
        raise AuthorizationFailedError("A different browser session started this authorization", reason="wrong_session")
    if context and context != flow.context:
        raise AuthorizationFailedError("This authorization is for a different server or account", reason="wrong_server")

    try:
        manager = config.manager(flow.context, await config.settings(flow.context))
        await _registration_cache.clear(manager)
        exchanged = await _exchange_once(manager, record, flow, callback_url)
    except OAuthError as exc:
        exc.context = flow.context
        if isinstance(exc, AuthorizationFailedError):
            exc.data = flow.data
        raise
    return AuthorizationResult(**vars(flow.context), data=flow.data, repeated=not exchanged)


async def _exchange_once(manager: TokenManager, record: Record[_Flow], flow: _Flow, callback_url: str) -> bool:
    """Exchange the authorization code, or wait while another callback does. Return whether this call did."""
    if flow.pending and (manager.settings.grant or flow.settings_digest != settings_digest(manager.settings)):
        raise AuthorizationFailedError("ServerSettings changed during this authorization", reason="settings_changed")

    runner = manager.runner_for(await manager.load())
    authorization_id = record.key.id
    work_seconds = runner.token_step_seconds + SAVE_TIMEOUT_SECONDS

    async def try_exchange(flow: _Flow, pending: PendingAuthorization) -> bool:
        lock = await record.try_lock(flow, work_seconds)
        if lock is None:
            return False
        async with _store_outcome(record, lock):
            try:
                tokens = await runner.finish_authorization(pending, callback_url)
            except OAuthUnavailableError:
                await manager.confirm_outage()
                raise
            await manager.save_authorization(authorization_id, tokens, flow.registration_inputs)
        return True

    waiter = LockWaiter(work_seconds)
    while flow.pending:
        stored = await manager.load()
        if stored.authorization_id == authorization_id:  # Another callback has already stored the tokens.
            return False
        if await run_to_completion(partial(try_exchange, flow, flow.pending)):
            return True
        await waiter.wait()
        flow = await _load(record)
    if failure := flow.failure:
        raise AuthorizationFailedError(failure.message, reason=failure.reason, error_code=failure.error_code)
    return False


@asynccontextmanager
async def _store_outcome(record: Record[_Flow], lock: StoredLock) -> AsyncGenerator[None]:
    """Finish and unlock the flow on exit, even after an outage, because the authorization code may have been used."""
    failure = _Failure(message="The token request was interrupted", reason="interrupted", error_code=None)
    try:
        yield
        failure = None
    except OAuthError as exc:
        failure = _Failure(message=short_message(exc), reason=exc.reason, error_code=exc.error_code)
        if isinstance(exc, AuthorizationFailedError):
            raise
        raise convert_error(exc, AuthorizationFailedError) from exc
    finally:
        with suppress(OAuthUnavailableError):  # Only a repeated callback needs the stored outcome.
            await record.unlock(lock, lambda flow: flow.model_copy(update={"pending": None, "failure": failure}))


def _record(store: OAuthStore, state: str) -> Record[_Flow]:
    return Record(store, StoreKey(kind="pending_authorization", id=digest(state)), _Flow, _FLOW_TTL_SECONDS)


async def _load(record: Record[_Flow]) -> _Flow:
    if flow := await record.get():
        return flow
    raise AuthorizationFailedError("This authorization request is unknown or expired", reason="unknown_state")
