from mcp_editing import SAVE, SaveParams, SaveResult

from mcp import Client
from mcp.client import ClientExtension


class Editor:
    def __init__(self, client: Client) -> None:
        self.client = client

    async def save(self, uri: str, text: str) -> SaveResult:
        return await self.client.request(SAVE, SaveParams(uri=uri, text=text))


class EditingClientExtension(ClientExtension):
    identifier = "com.example/editing"

    # client.extension(EditingClientExtension) calls the method named bind.
    def bind(self, client: Client) -> Editor:
        return Editor(client)
