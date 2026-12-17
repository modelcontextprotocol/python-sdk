from mcp.client.oauth import OAuthSteps, PendingAuthorization, ServerSettings, StepContext, Tokens

steps = OAuthSteps()
ctx = StepContext(
    server_url="https://mcp.example.com/mcp",
    client_name="Bookshop Assistant",
    settings=ServerSettings(redirect_uri="https://app.example.com/oauth/{issuer_hash}/callback"),
)


async def start() -> PendingAuthorization:
    discovery = await steps.discover(ctx)
    scopes = await steps.select_scopes(ctx, discovery)
    client = await steps.get_client(ctx, discovery, scopes)
    return await steps.start_authorization(ctx, discovery, client, scopes)


async def finish(pending: PendingAuthorization, callback_url: str) -> Tokens:
    return await steps.finish_authorization(ctx, pending, callback_url)


async def refresh_if_needed(tokens: Tokens) -> Tokens:
    return await steps.refresh(ctx, tokens) if tokens.expires_soon else tokens
