from mcp import Client
from mcp.client.oauth import BrowserAuth, Discovery, OAuthSteps, StepContext


class BookScopesOnly(OAuthSteps):
    async def select_scopes(self, ctx: StepContext, discovery: Discovery) -> list[str]:
        scopes = await super().select_scopes(ctx, discovery)
        return ["books:read"] + [scope for scope in scopes if scope in ("books:write", "offline_access")]


async def main() -> None:
    auth = BrowserAuth("Bookshop Agent", steps=BookScopesOnly())
    async with Client("https://mcp.example.com/mcp", auth=auth) as client:
        result = await client.list_tools()
        print([tool.name for tool in result.tools])
