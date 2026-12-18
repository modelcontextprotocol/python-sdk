import httpx2
from anyio import Path
from pydantic import AnyUrl

from mcp import Client
from mcp.client.auth import AuthorizationCodeResult, OAuthClientProvider
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.auth import OAuthClientInformationFull, OAuthClientMetadata, OAuthToken

SERVER_URL = "https://mcp.example.com/mcp"


class FileTokenStorage:
    def __init__(self, directory: Path) -> None:
        self.tokens = directory / "tokens.json"
        self.client = directory / "client.json"

    async def get_tokens(self) -> OAuthToken | None:
        if await self.tokens.exists():
            return OAuthToken.model_validate_json(await self.tokens.read_bytes())

    async def set_tokens(self, tokens: OAuthToken) -> None:
        await self.tokens.write_text(tokens.model_dump_json(), encoding="utf-8")

    async def get_client_info(self) -> OAuthClientInformationFull | None:
        if await self.client.exists():
            return OAuthClientInformationFull.model_validate_json(await self.client.read_bytes())

    async def set_client_info(self, client_info: OAuthClientInformationFull) -> None:
        await self.client.write_text(client_info.model_dump_json(), encoding="utf-8")


async def show_link(authorization_url: str) -> None:
    print(f"Sign in at {authorization_url}")


async def read_callback() -> AuthorizationCodeResult:
    params = httpx2.URL(input("Paste the URL you were redirected to: ")).params
    return AuthorizationCodeResult(code=params["code"], state=params["state"], iss=params.get("iss"))


async def search(query: str) -> None:
    directory = await Path("~/.bookshop").expanduser()
    await directory.mkdir(mode=0o700, exist_ok=True)
    auth = OAuthClientProvider(
        server_url=SERVER_URL,
        client_metadata=OAuthClientMetadata(
            client_name="Bookshop CLI",
            redirect_uris=[AnyUrl("http://localhost:3030/callback")],
        ),
        storage=FileTokenStorage(directory),
        redirect_handler=show_link,
        callback_handler=read_callback,
    )
    async with httpx2.AsyncClient(auth=auth) as http_client:
        transport = streamable_http_client(SERVER_URL, http_client=http_client)
        async with Client(transport) as client:
            result = await client.call_tool("search_books", {"query": query})
    print(result.structured_content)
