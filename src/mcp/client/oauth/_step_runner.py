"""Calls the application's `OAuthSteps` with tracing, and with a timeout for steps that run under a lock."""

from collections.abc import Awaitable, Mapping, Sequence
from dataclasses import dataclass
from typing import TypeVar

import anyio

from mcp.client.oauth import _clients
from mcp.client.oauth._challenge import step_up_scopes
from mcp.client.oauth._errors import OAuthError, OAuthUnavailableError
from mcp.client.oauth._models import Discovery, PendingAuthorization, RegisteredClient, Tokens
from mcp.client.oauth._settings import StepContext
from mcp.client.oauth._steps import OAuthSteps
from mcp.client.oauth._telemetry import traced_step
from mcp.client.oauth._token_state import storable

# The time that a token step has for the application's own code, in addition to `token_timeout`.
_OVERRIDE_SECONDS = 5

_ResultT = TypeVar("_ResultT", PendingAuthorization, Tokens)


@dataclass(frozen=True)
class StepRunner:
    steps: OAuthSteps
    ctx: StepContext

    @property
    def token_step_seconds(self) -> float:
        return self.ctx.settings.token_timeout + _OVERRIDE_SECONDS

    async def discover(self) -> Discovery:
        with traced_step("discover", self.ctx):
            return await self.steps.discover(self.ctx)

    async def select_scopes(self, discovery: Discovery) -> tuple[str, ...]:
        with traced_step("select_scopes", self.ctx):
            scopes = tuple(await self.steps.select_scopes(self.ctx, discovery))
        adds_nothing = self.ctx.tokens and set(scopes) <= set(self.ctx.tokens.requested_scopes)
        excluded = set(step_up_scopes(self.ctx.challenge)) - set(scopes)
        if excluded and adds_nothing:
            message = "scopes= or select_scopes excludes a scope that the MCP server requires"
            raise OAuthError(message, reason="scope_excluded", error_code="insufficient_scope")
        return scopes

    async def get_client(self, discovery: Discovery, scopes: Sequence[str]) -> RegisteredClient:
        with traced_step("get_client", self.ctx):
            return await self.steps.get_client(self.ctx, discovery, scopes)

    async def start_authorization(
        self, discovery: Discovery, client: RegisteredClient, scopes: Sequence[str], params: Mapping[str, str | None]
    ) -> PendingAuthorization:
        with traced_step("start_authorization", self.ctx):
            pending = await self.steps.start_authorization(self.ctx, discovery, client, scopes, **params)
            return self._without_configured_secret(pending)

    async def finish_authorization(self, pending: PendingAuthorization, callback_url: str) -> Tokens:
        with traced_step("finish_authorization", self.ctx):
            return await self._token_step(self.steps.finish_authorization(self.ctx, pending, callback_url))

    async def refresh(self, tokens: Tokens) -> Tokens:
        with traced_step("refresh", self.ctx):
            return await self._token_step(self.steps.refresh(self.ctx, tokens))

    async def request_tokens(
        self, discovery: Discovery, client: RegisteredClient | None, scopes: Sequence[str], params: Mapping[str, str]
    ) -> Tokens:
        with traced_step("request_tokens", self.ctx):
            return await self._token_step(self.steps.request_tokens(self.ctx, discovery, client, scopes, **params))

    async def revoke(self, tokens: Tokens) -> bool:
        with traced_step("revoke", self.ctx):
            return await self.steps.revoke(self.ctx, tokens)

    async def _token_step(self, step: Awaitable[Tokens]) -> Tokens:
        with anyio.move_on_after(self.token_step_seconds):
            try:
                return self._without_configured_secret(storable(await step))
            except OAuthError as exc:  # Some loggers print a traceback's variables, which contain secrets here.
                exc.__traceback__ = None
                raise
        raise OAuthUnavailableError("The token request timed out", reason="timeout")

    def _without_configured_secret(self, result: _ResultT) -> _ResultT:
        """Remove the configured client secret, which an `OAuthSteps` override may have left in `result`."""
        if result.client and result.client.client_secret:
            return result.model_copy(update={"client": _clients.without_credentials(self.ctx, result.client)})
        return result
