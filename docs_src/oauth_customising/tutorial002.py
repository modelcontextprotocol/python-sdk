from anyio import to_thread

from mcp import Client
from mcp.client.oauth import Challenge, InMemoryOAuthStore, OAuthApp, UserAuth

SERVER_URL = "https://mcp.example.com/mcp"


async def authorize_in_terminal(auth: UserAuth, challenge: Challenge | None) -> None:
    authorization = await auth.start_authorization(challenge)
    prompt = f"Open {authorization.url} and paste the URL you are redirected to: "
    callback_url = await to_thread.run_sync(input, prompt)
    await auth.finish_authorization(callback_url.strip())


async def main() -> None:
    oauth = OAuthApp(
        "Bookshop Agent",
        store=InMemoryOAuthStore(),
        redirect_uri="http://127.0.0.1:3030/{issuer_hash}/callback",
        authorization_handler=authorize_in_terminal,
    )
    auth = oauth.auth(SERVER_URL, user_id="local")
    async with Client(SERVER_URL, auth=auth) as client:
        result = await client.list_tools()
        print([tool.name for tool in result.tools])
