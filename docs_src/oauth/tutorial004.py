from mcp import Client
from mcp.client.oauth import BrowserAuth, RegisteredClient, ServerSettings

SERVER_URL = "https://mcp.example.com/mcp"
REDIRECT_URI = "http://127.0.0.1:3030/{issuer_hash}/callback"


async def main() -> None:
    settings = ServerSettings(
        client=RegisteredClient(issuer="https://auth.example.com", client_id="bookshop-agent"),
        redirect_uri=REDIRECT_URI,
    )
    auth = BrowserAuth("Bookshop Agent", server_settings={SERVER_URL: settings})
    async with Client(SERVER_URL, auth=auth) as client:
        result = await client.list_tools()
        print([tool.name for tool in result.tools])
