from mcp import Client
from mcp.client import ClientExtension

from .protocol import EXTENSION_ID, SAVE, SaveParams, SaveResult


class Editor:
    def __init__(self, client: Client) -> None:
        self.client = client

    def is_editable(self, uri: str) -> bool:
        extensions = self.client.server_capabilities.extensions or {}
        return EXTENSION_ID in extensions and uri in extensions[EXTENSION_ID]["uris"]

    async def save(self, uri: str, text: str) -> SaveResult:
        return await self.client.request(SAVE, SaveParams(uri=uri, text=text))


class Editing(ClientExtension):
    identifier = EXTENSION_ID

    def bind(self, client: Client) -> Editor:
        return Editor(client)
