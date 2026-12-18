"""Loads, renews and deletes the tokens of one user and MCP server.

To renew tokens is to replace them without the user: with the refresh token, or with `ServerSettings.grant`.
"""

import secrets
import time
from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable, Sequence
from contextlib import suppress
from dataclasses import dataclass, replace
from functools import cached_property, partial

import anyio

from mcp.client.oauth import _backoff, _clients
from mcp.client.oauth._challenge import Challenge, is_step_up, step_up_scopes
from mcp.client.oauth._concurrency import Retry, TaskLock, TaskLocks, run_to_completion
from mcp.client.oauth._errors import (
    AuthorizationRequiredError,
    OAuthError,
    OAuthUnavailableError,
    convert_error,
    wrap_errors,
)
from mcp.client.oauth._models import AuthContext, AuthStatus, Discovery, RefreshFailure, Tokens
from mcp.client.oauth._records import LockWaiter, Record, StoredLock
from mcp.client.oauth._settings import (
    Grant,
    GrantContext,
    ServerSettings,
    StepContext,
    allows_issuer,
    allows_resource,
    client_credentials,
    settings_digest,
)
from mcp.client.oauth._step_runner import StepRunner
from mcp.client.oauth._stores import OAuthStore, StoreKey
from mcp.client.oauth._telemetry import log_fields, logger
from mcp.client.oauth._token_state import RegistrationInputs, TokenState, storable
from mcp.client.oauth._urls import issuers_match, resource_matches
from mcp.client.oauth._utils import digest, without_none

_DELETE_WAIT_SECONDS = 10
_GRANT_TIMEOUT_SECONDS = 60
_GRANT_TOKENS_TTL_SECONDS = 24 * 60 * 60
_REDISCOVER_AFTER_SECONDS = 5 * 60

_TokenRequest = Callable[[], Awaitable[Tokens]]


@dataclass
class TokenManager(ABC):
    """Manages the tokens during one request or method call, with the settings that applied when it started."""

    context: AuthContext
    runner: StepRunner
    store: OAuthStore
    locks: TaskLocks

    @property
    @abstractmethod
    def _record(self) -> Record[TokenState]: ...

    @abstractmethod
    def can_renew(self, state: TokenState, challenge: Challenge | None = None) -> bool:
        """Whether renewing is possible, and could satisfy `challenge`."""

    @abstractmethod
    async def _prepare_renewal(self, state: TokenState, challenge: Challenge | None) -> _TokenRequest:
        """Do the part of a renewal that needs no lock, and so can be cancelled."""

    @property
    def settings(self) -> ServerSettings:
        return self.runner.ctx.settings

    @property
    def prompt_lock(self) -> TaskLock:
        return self.locks.get("prompt", self.context)

    def runner_for(
        self, state: TokenState, challenge: Challenge | None = None, additional_scopes: Sequence[str] = ()
    ) -> StepRunner:
        ctx = replace(
            self.runner.ctx,
            challenge=challenge,
            tokens=state.tokens,
            failure=state.failure,
            additional_scopes=additional_scopes,
        )
        return replace(self.runner, ctx=ctx)

    async def load(self) -> TokenState:
        return await self._record.get() or self._empty

    async def status(self) -> AuthStatus:
        return (await self.load()).status

    async def renew_if_needed(self, state: TokenState) -> TokenState:
        """Renew an access token that is missing or expires soon, if that is possible."""
        if not (state.needs_renewal and self.can_renew(state)):
            return state
        if state.usable and (state.locked or self._renewal_lock.locked):
            return state
        try:
            return await self.renew(state)
        except OAuthError as exc:
            if state.usable:
                with suppress(OAuthUnavailableError):
                    state = await self.load()  # The tokens may have been deleted in the meantime.
            if not state.usable:
                raise
            logger.warning("Could not renew an access token before it expires: %s", exc, extra=log_fields(self.context))
            return state

    async def renew(self, old: TokenState, challenge: Challenge | None = None, *, force: bool = False) -> TokenState:
        """Replace the tokens in `old`, unless another task or process does so first. `force` ignores the backoff."""
        async with self._renewal_lock.hold(share_errors=OAuthUnavailableError):
            waiter = LockWaiter(self.runner.token_step_seconds)
            while True:
                state = await self.load()
                if state.can_replace(old, challenge):
                    return state
                if state.failure and not force:
                    _backoff.raise_if_too_early(state.failure)
                if not state.locked:
                    request = await self._prepare_renewal(state, challenge)
                    if renewed := await run_to_completion(partial(self._try_renew, request, state, challenge)):
                        return renewed
                await waiter.wait()

    async def save_authorization(
        self, authorization_id: str, tokens: Tokens, registration_inputs: RegistrationInputs | None
    ) -> None:
        def change(old: TokenState | None) -> TokenState:
            if old and old.authorization_id == authorization_id:
                return old
            return self._empty.model_copy(
                update={
                    "tokens": tokens,
                    "authorization_id": authorization_id,
                    "authorization_times": (*(old or self._empty).recent_authorization_times, time.time()),
                    "registration_inputs": registration_inputs,
                }
            )

        await self._record.update_with_retries(change)

    async def suspend_client_reuse(self, state: TokenState) -> None:
        """Don't reuse the stored client again until `save_authorization` stores new tokens."""

        def change(old: TokenState | None) -> TokenState | None:
            if old and old.authorization_id == state.authorization_id:
                return old.model_copy(update={"registration_inputs": None})
            return old

        await self._record.update(change)

    async def confirm_outage(self) -> None:
        """Clear a `refresh_keeps_failing` failure, once a code exchange has shown that the token endpoint is down."""

        def change(old: TokenState | None) -> TokenState | None:
            if old and old.failure and old.failure.reason == "refresh_keeps_failing":
                return old.model_copy(update={"failure": None})
            return old

        await self._record.update(change)

    async def import_tokens(self, tokens: Tokens, *, overwrite: bool) -> bool:
        tokens = _validate_imported(self.runner.ctx, await self.runner.discover(), tokens)
        new = self._empty.model_copy(update={"tokens": tokens, "authorization_id": secrets.token_hex(16)})
        stored = await self._record.update(lambda old: old if old and old.tokens and not overwrite else new)
        return stored is new

    async def delete(self, *, revoke: bool) -> bool:
        """Delete the tokens, and return whether the authorization server revoked them."""
        if not revoke:
            await self._record.delete()
            return False
        await self._wait_for_renewal()  # Revoke the renewed tokens, not the ones that they replace.
        state = await self._record.delete()
        if state is None or state.tokens is None:
            return False
        try:
            revoked = await self.runner_for(state).revoke(state.tokens)
        except OAuthError as exc:
            logger.warning("Deleted tokens but could not revoke them: %s", exc, extra=log_fields(self.context))
            return False
        return revoked and state.lock is None  # A renewal that hasn't finished may get tokens that aren't revoked.

    @cached_property
    def _empty(self) -> TokenState:
        return TokenState(context=self.context, token_params_digest=digest(without_none(self.settings.token_params)))

    @property
    def _renewal_lock(self) -> TaskLock:
        return self.locks.get("renew", self._record.key)

    async def _wait_for_renewal(self) -> None:
        retry = Retry(_DELETE_WAIT_SECONDS)
        while (await self.load()).locked:
            if not await retry.wait():
                return

    async def _try_renew(
        self, request: _TokenRequest, old: TokenState, challenge: Challenge | None
    ) -> TokenState | None:
        """Return the new state, or `None` if another process changed the stored tokens first."""
        lock = await self._record.try_lock(old, self.runner.token_step_seconds, default=self._empty)
        if lock is None:
            return None
        try:
            tokens = await request()
        except OAuthError as exc:
            if await self._save_and_unlock(lock, old, self._after_failure(old, exc, challenge)):
                raise
            return None
        return await self._save_and_unlock(lock, old, old.with_renewed_tokens(tokens, challenge))

    async def _save_and_unlock(self, lock: StoredLock, old: TokenState, new: TokenState) -> TokenState | None:
        """Store `new` and return it, unless the tokens in `old` have been replaced or deleted in the meantime."""

        def change(current: TokenState) -> TokenState:
            return new.model_copy(update={"lock": current.lock}) if current.has_same_tokens(old) else current

        stored = await self._record.unlock(lock, change)
        return stored if stored and stored.has_same_tokens(new) else None

    def _after_failure(self, state: TokenState, error: OAuthError, challenge: Challenge | None) -> TokenState:
        """Return `state` with a backoff, and set `error.retry_after` to match."""
        failure = _backoff.next_failure(state.failure, error)
        error.retry_after = _backoff.retry_after(failure)
        return state.with_failure(failure)


class UserTokenManager(TokenManager):
    """Manages tokens from the authorization code flow."""

    @property
    def _record(self) -> Record[TokenState]:
        return Record(self.store, StoreKey(kind="tokens", context=self.context), TokenState)

    def can_renew(self, state: TokenState, challenge: Challenge | None = None) -> bool:
        return bool(state.tokens and state.tokens.refresh_token) and not is_step_up(challenge)

    async def load(self) -> TokenState:
        state = await super().load()
        if state.tokens is None:
            return state
        same_issuer = allows_issuer(self.settings, state.tokens.authorization_server.issuer)
        same_resource = allows_resource(self.settings, state.tokens.resource)
        if same_issuer and same_resource and state.token_params_digest == self._empty.token_params_digest:
            return state
        # The tokens stay in the store, so they work again if the settings change back.
        failure = RefreshFailure(
            kind="authorization_required",
            message="The stored tokens are for a different issuer, resource or token_params",
            reason="settings_changed",
            first_failed_at=time.time(),
        )
        return self._empty.with_failure(failure)

    async def _prepare_renewal(self, state: TokenState, challenge: Challenge | None) -> _TokenRequest:
        if not (state.tokens and state.tokens.refresh_token):
            raise state.authorization_required_error()
        runner = self.runner_for(state, challenge)
        if state.failure and time.time() >= state.failure.first_failed_at + _REDISCOVER_AFTER_SECONDS:
            with suppress(OAuthError):  # If discovery fails, authorizing again would fail too.
                server = (await runner.discover()).authorization_server
                moved = server.token_endpoint != state.tokens.authorization_server.token_endpoint
                return partial(_refresh_after_long_outage, runner, state.tokens, endpoint_moved=moved)
        return partial(runner.refresh, state.tokens)


@dataclass
class GrantTokenManager(TokenManager):
    """Manages tokens from `ServerSettings.grant`. The SDK can request them again, so the store only caches them."""

    grant: Grant

    @property
    def _record(self) -> Record[TokenState]:
        is_client_credentials = self.grant is client_credentials  # Other functions have no stable identity to hash.
        settings_id = digest(settings_digest(self.settings), self.settings.client_registration, is_client_credentials)
        key = StoreKey(kind="grant_tokens", context=self.context, id=settings_id)
        return Record(self.store, key, TokenState, _GRANT_TOKENS_TTL_SECONDS)

    def can_renew(self, state: TokenState, challenge: Challenge | None = None) -> bool:
        return not (is_step_up(challenge) and state.has_requested(step_up_scopes(challenge)))

    async def status(self) -> AuthStatus:
        status = await super().status()
        return replace(status, state="authorized") if status.state == "expired" else status

    async def _prepare_renewal(self, state: TokenState, challenge: Challenge | None) -> _TokenRequest:
        try:
            with anyio.move_on_after(_GRANT_TIMEOUT_SECONDS):
                return await self._call_grant(self.runner_for(state, challenge))
            raise OAuthUnavailableError("Discovery or the grant function timed out", reason="timeout")
        except OAuthError as exc:
            new = self._after_failure(state, exc, challenge)
            with suppress(OAuthUnavailableError):
                await self._record.update(lambda current: new if (current or self._empty) == state else current)
            raise

    async def _call_grant(self, runner: StepRunner) -> _TokenRequest:
        discovery = await runner.discover()
        scopes = await runner.select_scopes(discovery)
        client = _clients.configured_client(runner.ctx, discovery.authorization_server.issuer)
        context = GrantContext(
            **vars(self.context),
            issuer=discovery.authorization_server.issuer,
            resource=discovery.resource,
            scopes=scopes,
            client_id=client.client_id if client else None,
        )
        with wrap_errors("Your grant function"):
            params = await self.grant(context)
        return partial(runner.request_tokens, discovery, client, scopes, params)

    def _after_failure(self, state: TokenState, error: OAuthError, challenge: Challenge | None) -> TokenState:
        """Skip the backoff if it would delay a token request that could succeed."""
        if isinstance(error, AuthorizationRequiredError):  # The grant should work as soon as the user has signed in.
            return state
        if is_step_up(challenge) and not isinstance(error, OAuthUnavailableError):  # Other scopes may still be granted.
            return state
        return super()._after_failure(state, error, challenge)


async def _refresh_after_long_outage(runner: StepRunner, tokens: Tokens, *, endpoint_moved: bool) -> Tokens:
    """Try to refresh again. If that fails and waiting longer is unlikely to help, require authorization."""
    try:
        return await runner.refresh(tokens)
    except OAuthUnavailableError as exc:
        if not (endpoint_moved or _may_be_refusal(exc)):
            raise
        error = convert_error(exc, AuthorizationRequiredError, f"Refreshing keeps failing, so authorize again. {exc}")
        error.reason = "refresh_keeps_failing"
        raise error from exc


def _may_be_refusal(error: OAuthUnavailableError) -> bool:
    """Some servers refuse a refresh token with one of these statuses, instead of `invalid_grant`."""
    if error.reason != "server_unavailable" or error.response is None:
        return False
    return error.response.status_code in (403, 404, 500)


def _validate_imported(ctx: StepContext, discovery: Discovery, tokens: Tokens) -> Tokens:
    server = discovery.authorization_server
    if not issuers_match(server.issuer, tokens.authorization_server.issuer):
        raise OAuthError("These tokens are from a different issuer", reason="issuer_mismatch")
    resource = tokens.resource
    is_for_server = not resource or resource == discovery.resource or resource_matches(resource, ctx.server_url)
    if not (is_for_server and allows_resource(ctx.settings, resource)):
        raise OAuthError("These tokens are for a different resource", reason="resource_mismatch")
    client = tokens.client or ctx.settings.client
    _clients.check_issuer(ctx, server, client)
    if client and ctx.settings.client and client.client_id == ctx.settings.client.client_id:
        client = ctx.settings.client  # Don't store the configured secret, even if the imported `kind` differs.
    fields = {
        "authorization_server": server,
        "client": _clients.without_credentials(ctx, client) if client else None,
        "requested_scopes": tokens.requested_scopes or tokens.scopes,
    }
    return storable(tokens.model_copy(update=fields))
