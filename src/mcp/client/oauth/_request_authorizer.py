"""Chooses the access token for each attempt of one MCP request."""

from collections.abc import Awaitable, Callable
from typing import Literal

from mcp.client.oauth._challenge import Challenge, is_step_up
from mcp.client.oauth._errors import AuthorizationRequiredError, OAuthError, rejection_error, wrap_errors
from mcp.client.oauth._token_manager import TokenManager
from mcp.client.oauth._token_state import TokenState
from mcp.shared._request_clock import waiting_on_a_person

Prompt = Callable[[Challenge | None], Awaitable[object]]
_Action = Literal["reload", "renew", "authorize"]


class RequestAuthorizer:
    """After a rejection, looks for newer stored tokens, then renews the tokens, then asks the user to authorize.

    It does each at most once for a 401 and once for missing scopes, so a request can't loop.
    """

    def __init__(self, manager: TokenManager, prompt: Prompt | None = None) -> None:
        self._manager = manager
        self._prompt = prompt
        self._tried: set[tuple[_Action, bool]] = set()

    async def before_request(self) -> TokenState:
        """Return the state for the first attempt. It has no tokens only if none are stored."""
        state = await self._manager.load()
        try:
            state = await self._manager.renew_if_needed(state)
        except AuthorizationRequiredError as exc:
            return await self._authorize(state, None, exc)
        if state.usable or self._manager.can_renew(state):
            return state
        if state.tokens or state.failure:  # Don't let a user who once authorized continue anonymously.
            return await self._authorize(state, None, state.authorization_required_error())
        return state

    async def after_rejection(self, sent: TokenState, challenge: Challenge) -> TokenState:
        """Return a state with other tokens to try."""
        state = await self._manager.load()
        if state.can_replace(sent, challenge) and self._use_attempt("reload", challenge):
            return state
        try:
            return await self._renew(state, challenge)
        except AuthorizationRequiredError as exc:
            return await self._authorize(state, challenge, exc)

    async def _renew(self, state: TokenState, challenge: Challenge) -> TokenState:
        can_renew = self._manager.can_renew(state, challenge)
        if can_renew and not state.in_rejection_loop() and self._use_attempt("renew", challenge):
            return await self._manager.renew(state, challenge)
        if self._manager.settings.grant:
            raise _still_rejected(challenge)
        if can_renew or (state.tokens and challenge.insufficient_scope):
            raise rejection_error(challenge)
        raise state.authorization_required_error()

    async def _authorize(
        self, state: TokenState, challenge: Challenge | None, error: AuthorizationRequiredError
    ) -> TokenState:
        if self._manager.settings.grant:
            raise error
        if not self._use_attempt("authorize", challenge):
            raise _still_rejected(challenge) from None
        if self._prompt is None:
            state.check_authorization_limit()
            raise error
        with waiting_on_a_person():
            return await self._prompt_once(self._prompt, state, challenge)

    async def _prompt_once(self, prompt: Prompt, old: TokenState, challenge: Challenge | None) -> TokenState:
        """Prompt the user once for all concurrent requests."""
        async with self._manager.prompt_lock.hold(share_errors=OAuthError):
            before = await self._manager.load()
            if before.can_replace(old, challenge):
                return before
            before.check_authorization_limit()
            with wrap_errors("authorization_handler"):
                await prompt(challenge)
            after = await self._manager.load()
            if not after.can_replace(before):
                message = "authorization_handler returned before the authorization finished"
                raise AuthorizationRequiredError(message, reason="authorization_not_finished")
            return after

    def _use_attempt(self, action: _Action, challenge: Challenge | None) -> bool:
        """Record an attempt at `action`, and return whether it is the first."""
        attempt = (action, is_step_up(challenge))
        is_first = attempt not in self._tried
        self._tried.add(attempt)
        return is_first


def _still_rejected(challenge: Challenge | None) -> OAuthError:
    if is_step_up(challenge):
        message = "The authorization server did not grant the scopes that the MCP server requires"
        return OAuthError(message, reason="scope_not_granted", error_code="insufficient_scope")
    return OAuthError("A new access token was rejected or has already expired", reason="new_token_rejected")
