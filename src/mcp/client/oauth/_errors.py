"""The exceptions that `mcp.client.oauth` raises."""

from collections.abc import Generator, Mapping
from contextlib import contextmanager
from typing import TYPE_CHECKING, Any, TypeVar

import httpx2

from mcp.client.oauth._challenge import Challenge
from mcp.client.oauth._models import AuthContext, AuthorizationRequest
from mcp.shared._per_request_error import PerRequestError

if TYPE_CHECKING:
    from mcp.client.oauth._user_auth import UserAuth


class OAuthError(PerRequestError):
    """Authorization failed. Only the current MCP request fails, and an open `Client` stays open.

    Attributes:
        reason: A short name for the cause. On an `AuthorizationFailedError`, you can rely on `"access_denied"` (the
            user declined or was denied access), and `"wrong_user"` and `"wrong_session"` (a different user or browser
            session started the authorization). On an `AuthorizationRequiredError`, you can rely on
            `"insufficient_scope"` (the token needs more scopes). Other values are for debugging, and may change.
        error_code: The OAuth `error` value that the server sent.
        description: The `error_description` that the server sent. It is untrusted text.
        response: The server's response, without its request.
        retry_after: The number of seconds until a retry could succeed, if known.
        context: The MCP server, user and account, if an `OAuthApp` raised the error.
    """

    context: AuthContext | None = None
    _default_message = "Authorization failed"

    def __init__(
        self,
        message: str | None = None,
        *,
        reason: str = "other",
        error_code: str | None = None,
        description: str | None = None,
        response: httpx2.Response | None = None,
        retry_after: float | None = None,
    ) -> None:
        super().__init__(message or self._default_message)
        self.reason = reason
        self.error_code = error_code
        self.description = description
        self.response = response
        self.retry_after = retry_after


class OAuthUnavailableError(OAuthError):
    """A server or your store is temporarily unavailable. The SDK keeps the stored tokens, so try again later."""

    _default_message = "Authorization is temporarily unavailable"


class AuthorizationRequiredError(OAuthError):
    """The user has to authorize your application, or grant it more scopes.

    Attributes:
        challenge: The MCP server's challenge, or `None` if the SDK raised before it sent the request.
        auth: The `UserAuth` that raised the error, if there was one. It is not pickled.
    """

    challenge: Challenge | None = None
    auth: "UserAuth | None" = None
    _default_message = "The MCP server requires authorization"

    async def start_authorization(
        self, *, session_id: str, data: Mapping[str, Any] | None = None
    ) -> AuthorizationRequest:
        """Call `UserAuth.start_authorization` with this error's user, MCP server and challenge."""
        if self.auth is None:
            raise RuntimeError("This error has no UserAuth. Pass its challenge to UserAuth.start_authorization")
        return await self.auth.start_authorization(self.challenge, session_id=session_id, data=data)

    def __reduce__(self) -> tuple[Any, ...]:
        return type(self), self.args, {**vars(self), "auth": None}


class AuthorizationFailedError(OAuthError):
    """The authorization code flow failed. Any tokens that were already stored are unchanged.

    Attributes:
        data: The `data` passed to `start_authorization`, if the callback came from the same user and session.
    """

    data: Mapping[str, Any] | None = None


class PreRegistrationRequiredError(OAuthError):
    """The authorization server doesn't allow Dynamic Client Registration, so you have to set `ServerSettings.client`.

    Attributes:
        issuer: The authorization server to register your application with.
        redirect_uri: The redirect URI to register.
    """

    issuer: str = ""
    redirect_uri: str = ""


_ErrorT = TypeVar("_ErrorT", bound=OAuthError)


def convert_error(error: OAuthError, error_type: type[_ErrorT], message: str | None = None) -> _ErrorT:
    return error_type(
        message or str(error),
        reason=error.reason,
        error_code=error.error_code,
        description=error.description,
        response=error.response,
        retry_after=error.retry_after,
    )


def copy_error(error: OAuthError) -> OAuthError:
    """Copy `error` without its traceback, which would grow with each task that raised the same object."""
    copy = type(error).__new__(type(error), *error.args)  # A subclass's `__init__` may take other arguments.
    vars(copy).update(vars(error))
    copy.__cause__ = error.__cause__
    return copy


def rejection_error(challenge: Challenge) -> AuthorizationRequiredError:
    if challenge.insufficient_scope:
        return AuthorizationRequiredError("The MCP server requires more scopes", reason="insufficient_scope")
    return AuthorizationRequiredError("The MCP server rejected the access token", reason="token_rejected")


def short_message(error: OAuthError) -> str:
    """Return the message of `error`, truncated to fit in a stored value."""
    return str(error)[:500]


@contextmanager
def wrap_errors(
    name: str, error_type: type[OAuthError] = OAuthError, reason: str = "application_error"
) -> Generator[None]:
    """Wrap exceptions from the application's code in an `OAuthError`, because any other type closes the transport."""
    try:
        yield
    except OAuthError:
        raise
    except Exception as exc:
        raise error_type(f"{name} failed with {type(exc).__name__}", reason=reason) from exc
