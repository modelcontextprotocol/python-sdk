from mcp.client.oauth import BrowserAuth, ServerSettings

SERVER_URL = "https://mcp.example.com/mcp"

settings = ServerSettings(assume_pkce_support=True)
auth = BrowserAuth("Bookshop Agent", server_settings={SERVER_URL: settings})
