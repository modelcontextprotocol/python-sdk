import asyncio
from typing import Protocol

import httpx2
from pydantic import AnyUrl

from mcp import Client
from mcp.client.auth import AuthorizationCodeResult, OAuthClientProvider, TokenStorage
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.auth import OAuthClientMetadata

SERVER_URL = "https://mcp.example.com/mcp"

waiting: dict[str, asyncio.Future[AuthorizationCodeResult]] = {}


class Chat(Protocol):
    session_id: str
    token_storage: TokenStorage

    async def send(self, message: str) -> None: ...


async def search(chat: Chat, query: str) -> None:
    async def send_link(authorization_url: str) -> None:
        waiting[chat.session_id] = asyncio.Future()
        await chat.send(f"Connect your Bookshop account: {authorization_url}")

    async def wait_for_callback() -> AuthorizationCodeResult:
        try:
            return await asyncio.wait_for(waiting[chat.session_id], timeout=300)
        finally:
            del waiting[chat.session_id]

    auth = OAuthClientProvider(
        server_url=SERVER_URL,
        client_metadata=OAuthClientMetadata(
            client_name="Bookshop Assistant",
            redirect_uris=[AnyUrl("https://app.example.com/oauth/callback")],
        ),
        storage=chat.token_storage,
        redirect_handler=send_link,
        callback_handler=wait_for_callback,
    )
    async with httpx2.AsyncClient(auth=auth) as http_client:
        transport = streamable_http_client(SERVER_URL, http_client=http_client)
        async with Client(transport) as client:
            result = await client.call_tool("search_books", {"query": query})
    await chat.send(f"Found {result.structured_content}")


# Called by your /oauth/callback route.
async def callback(chat: Chat, url: str) -> None:
    params = httpx2.URL(url).params
    result = AuthorizationCodeResult(code=params["code"], state=params["state"], iss=params.get("iss"))
    waiting[chat.session_id].set_result(result)
