from mcp import Client
from mcp.client.oauth import BrowserAuth, ServerSettings

SERVER_URL = "https://mcp.example.com/mcp"


async def main() -> None:
    settings = ServerSettings(scopes=["books:read"], authorization_params={"ui_locales": "en-GB"})
    auth = BrowserAuth("Bookshop Agent", server_settings={SERVER_URL: settings})
    async with Client(SERVER_URL, auth=auth) as client:
        result = await client.list_tools()
        print([tool.name for tool in result.tools])
