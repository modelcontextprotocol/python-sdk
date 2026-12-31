"""Decides when to try again after renewing tokens has failed."""

import random
import time
from typing import Literal

from mcp.client.oauth._errors import AuthorizationRequiredError, OAuthError, OAuthUnavailableError, short_message
from mcp.client.oauth._models import RefreshFailure

_BACKOFF_SECONDS = (5, 10, 20, 40, 60)

_ERROR_TYPES = {
    "unavailable": OAuthUnavailableError,
    "authorization_required": AuthorizationRequiredError,
    "error": OAuthError,
}


def next_failure(previous: RefreshFailure | None, error: OAuthError) -> RefreshFailure:
    if previous and previous.retry_at is None:
        return previous
    now = time.time()
    count = previous.count + 1 if previous else 1
    delay = _retry_delay(error, count)
    return RefreshFailure(
        kind=_kind(error),
        message=short_message(error),
        reason=error.reason,
        error_code=error.error_code,
        count=count,
        first_failed_at=previous.first_failed_at if previous and previous.error_code == error.error_code else now,
        retry_at=None if delay is None else now + delay,
    )


def raise_if_too_early(failure: RefreshFailure) -> None:
    if failure.retry_at is None or time.time() < failure.retry_at:
        raise _ERROR_TYPES[failure.kind](
            failure.message, reason=failure.reason, error_code=failure.error_code, retry_after=retry_after(failure)
        )


def retry_after(failure: RefreshFailure) -> float | None:
    return None if failure.retry_at is None else max(failure.retry_at - time.time(), 0)


def _retry_delay(error: OAuthError, count: int) -> float | None:
    if isinstance(error, AuthorizationRequiredError) and error.error_code == "invalid_grant":
        return None
    if error.retry_after is not None and error.response is None:  # The application chose this delay.
        return error.retry_after
    backoff = _BACKOFF_SECONDS[max(0, min(count, len(_BACKOFF_SECONDS)) - 1)] * random.uniform(0.8, 1)
    return max(backoff, error.retry_after or 0)


def _kind(error: OAuthError) -> Literal["unavailable", "authorization_required", "error"]:
    if isinstance(error, OAuthUnavailableError):
        return "unavailable"
    if isinstance(error, AuthorizationRequiredError):
        return "authorization_required"
    return "error"
