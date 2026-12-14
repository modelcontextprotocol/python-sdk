import secrets
from collections.abc import Awaitable, Callable

from pydantic import AnyUrl

from mcp.client.auth import AuthorizationCodeResult, OAuthClientProvider, TokenStorage
from mcp.shared.auth import OAuthClientMetadata


def provider_for(
    shop_id: str,
    server_url: str,
    storage: TokenStorage,
    redirect_handler: Callable[[str], Awaitable[None]],
    callback_handler: Callable[[], Awaitable[AuthorizationCodeResult]],
) -> OAuthClientProvider:
    async def shop_state() -> str:
        return f"{shop_id}.{secrets.token_urlsafe(32)}"

    return OAuthClientProvider(
        server_url=server_url,
        client_metadata=OAuthClientMetadata(
            client_name="Bookshop Agent",
            redirect_uris=[AnyUrl("http://localhost:3030/callback")],
        ),
        storage=storage,
        redirect_handler=redirect_handler,
        callback_handler=callback_handler,
        generate_state=shop_state,
    )
