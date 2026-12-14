from typing import Literal

import httpx2
from pydantic import BaseModel, ValidationError

from mcp.client.auth.exceptions import OAuthTokenError
from mcp.shared._httpx_utils import redirect_note


def token_request_headers() -> dict[str, str]:
    """Return the headers every token request starts with, before client authentication is added."""
    return {
        "Content-Type": "application/x-www-form-urlencoded",
        # RFC 6749 section 5.1 specifies JSON, but some servers (GitHub) answer form-encoded unless asked.
        "Accept": "application/json",
    }


class _InvalidRequestBody(BaseModel):
    error: Literal["invalid_request"]


async def retry_without_client_id(request: httpx2.Request, response: httpx2.Response) -> httpx2.Request | None:
    """Return `request` without its `client_id` field if that may be why it was rejected, else None.

    Some servers count the field next to HTTP Basic as a second authentication method, for which RFC 6749
    section 5.2 specifies `invalid_request`. Others require the field, including this SDK's up to 2.3.0.
    """
    if response.status_code != 400 or not request.headers.get("Authorization", "").startswith("Basic "):
        return None
    try:
        _InvalidRequestBody.model_validate_json(await response.aread())
    except ValidationError:
        return None

    content = b"&".join(field for field in request.content.split(b"&") if not field.startswith(b"client_id="))
    if content == request.content:
        return None
    headers = request.headers.copy()
    headers["Content-Length"] = str(len(content))
    return httpx2.Request(request.method, request.url, headers=headers, content=content, extensions=request.extensions)


async def raise_if_retry_failed(first: httpx2.Response, retry: httpx2.Response) -> None:
    """Raise `OAuthTokenError` with both responses, because either may hold the real reason."""
    if retry.is_success:
        return
    await retry.aread()
    raise OAuthTokenError(
        f"Token exchange failed ({first.status_code}): {first.text}; "
        f"retry without client_id in the body failed ({retry.status_code}){redirect_note(retry)}: {retry.text}"
    )
