from mcp.client.auth import TokenStorage
from mcp.client.oauth import RegisteredClient, Tokens, UserAuth


async def copy_tokens(storage: TokenStorage, auth: UserAuth) -> None:
    token, info = await storage.get_tokens(), await storage.get_client_info()
    if not (token and info and info.issuer):
        return
    if (token.bound_issuer, token.bound_client_id) != (info.issuer, info.client_id):
        return

    discovery = await auth.discover()
    tokens = Tokens(
        access_token=token.access_token,
        refresh_token=token.refresh_token,
        scopes=tuple((token.scope or "").split()),
        authorization_server=discovery.authorization_server,
        resource=discovery.resource,
        client=RegisteredClient(
            kind="dynamic",
            issuer=info.issuer,
            client_id=info.client_id,
            client_secret=info.client_secret,
            token_endpoint_auth_method=info.token_endpoint_auth_method,
        ),
    )
    await auth.set_tokens(tokens, overwrite=False)
