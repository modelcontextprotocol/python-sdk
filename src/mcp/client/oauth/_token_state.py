"""The stored state of one user's tokens, and the rules for when they may be replaced. Nothing here does I/O."""

import time
from collections.abc import Sequence
from typing import Self

from mcp.client.oauth._challenge import Challenge, step_up_scopes
from mcp.client.oauth._errors import AuthorizationRequiredError, OAuthError
from mcp.client.oauth._models import Model, RefreshFailure, StoredTokens, Tokens
from mcp.client.oauth._records import StoredValue, serialize

# If the MCP server keeps rejecting new access tokens, the SDK renews them `_MAX_REJECTIONS` times. It then stops
# until the latest one is `_REJECTION_INTERVAL_SECONDS` old.
_MAX_REJECTIONS = 3
_REJECTION_INTERVAL_SECONDS = 60

# If the user has authorized this many times within this time, asking again is unlikely to help.
_MAX_AUTHORIZATIONS = 5
_AUTHORIZATION_LOOP_SECONDS = 5 * 60

# Leaves room for the other fields of the stored value.
_MAX_TOKENS_BYTES = 48_000

# The registered types other than Bearer (RFC 6749, section 11.1). Some servers use their own name for Bearer tokens.
_NON_BEARER_TOKEN_TYPES = ("dpop", "n_a", "pop")


class RegistrationInputs(Model):
    """The settings and authorization server that a dynamic client was registered for."""

    redirect_uri: str | None  # Not in the digest, because `authorize_in_browser` needs its port.
    digest: str  # Of the issuer, token endpoint, `client_name` and `registration_params`.


class TokenState(StoredTokens, StoredValue):
    authorization_id: str = ""  # The same for all tokens that were refreshed from one authorization.
    authorization_times: tuple[float, ...] = ()
    token_params_digest: str = ""
    rejections: int = 0
    registration_inputs: RegistrationInputs | None = None  # `None` if `tokens.client` must not be reused.

    @property
    def usable(self) -> bool:
        return self.tokens is not None and not self.tokens.expired

    @property
    def needs_renewal(self) -> bool:
        return self.tokens is None or self.tokens.expires_soon

    @property
    def recently_issued(self) -> bool:
        return self.tokens is not None and time.time() < self.tokens.issued_at + _REJECTION_INTERVAL_SECONDS

    @property
    def recent_authorization_times(self) -> list[float]:
        latest = self.authorization_times[-_MAX_AUTHORIZATIONS:]
        return [at for at in latest if time.time() < at + _AUTHORIZATION_LOOP_SECONDS]

    def require_tokens(self) -> Tokens:
        if self.tokens is None:
            raise self.authorization_required_error()
        return self.tokens

    def has_requested(self, scopes: Sequence[str]) -> bool:
        return self.tokens is not None and set(scopes) <= set(self.tokens.requested_scopes)

    def has_same_tokens(self, other: Self) -> bool:
        return self.authorization_id == other.authorization_id and self.tokens == other.tokens

    def can_replace(self, old: Self, challenge: Challenge | None = None) -> bool:
        """Whether these tokens are worth trying after those in `old` expired, or were rejected with `challenge`."""
        return self.usable and not self.has_same_tokens(old) and self.has_requested(step_up_scopes(challenge))

    def check_authorization_limit(self) -> None:
        times = self.recent_authorization_times
        if len(times) == _MAX_AUTHORIZATIONS:
            raise OAuthError(
                "The MCP server keeps asking the user to authorize",
                reason="too_many_authorizations",
                retry_after=times[0] + _AUTHORIZATION_LOOP_SECONDS - time.time(),
            )

    def in_rejection_loop(self) -> bool:
        return self.recently_issued and self.rejections >= _MAX_REJECTIONS

    def with_renewed_tokens(self, tokens: Tokens, challenge: Challenge | None) -> Self:
        was_rejected = challenge is not None and not challenge.insufficient_scope
        rejections = self.rejections + 1 if was_rejected and self.recently_issued else 0
        return self.model_copy(update={"tokens": tokens, "failure": None, "rejections": rejections})

    def with_failure(self, failure: RefreshFailure) -> Self:
        return self.model_copy(update={"failure": failure})

    def authorization_required_error(self) -> AuthorizationRequiredError:
        """Return the error for tokens that are missing or have no refresh token."""
        if self.failure:
            return AuthorizationRequiredError(self.failure.message, reason=self.failure.reason)
        return AuthorizationRequiredError(reason="no_refresh_token" if self.tokens else "no_tokens")


def storable(tokens: Tokens) -> Tokens:
    """Return `tokens` as they will be read back from the store."""
    if tokens.token_type.lower() in _NON_BEARER_TOKEN_TYPES:
        raise OAuthError("The token response does not contain a Bearer token", reason="unsupported_token_type")
    return Tokens.model_validate_json(serialize(tokens, _MAX_TOKENS_BYTES))
