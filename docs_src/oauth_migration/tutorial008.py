import os

from mcp.client.oauth import GrantContext, InMemoryOAuthStore, OAuthApp, RegisteredClient, ServerSettings, jwt_bearer

SERVER_URL = "https://mcp.example.com/mcp"
ISSUER = "https://auth.example.com"


async def fetch_id_jag(user_id: str, audience: str, resource: str) -> str:
    raise NotImplementedError  # Your existing request to your identity provider.


async def get_assertion(context: GrantContext) -> str:
    return await fetch_id_jag(context.user_id, context.issuer, context.resource)


def create_oauth_app() -> OAuthApp:
    settings = ServerSettings(
        issuer=ISSUER,
        client=RegisteredClient(
            issuer=ISSUER,
            client_id="purchasing-agent",
            client_secret=os.environ["BOOKSHOP_CLIENT_SECRET"],
        ),
        grant=jwt_bearer(get_assertion),
        resource=SERVER_URL,
        scopes=["books:read"],
    )
    return OAuthApp("Purchasing Agent", store=InMemoryOAuthStore(), server_settings={SERVER_URL: settings})
