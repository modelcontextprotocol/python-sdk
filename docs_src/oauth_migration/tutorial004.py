import os
from typing import Protocol

from mcp import Client
from mcp.client.oauth import AuthorizationFailedError, AuthorizationRequiredError, FileOAuthStore, OAuthApp

SERVER_URL = "https://mcp.example.com/mcp"

oauth = OAuthApp(
    "Bookshop Assistant",
    store=FileOAuthStore("~/.bookshop-web", encryption_key=os.environ["BOOKSHOP_STORE_KEY"]),
    redirect_uri="https://app.example.com/oauth/{issuer_hash}/callback",
)


class Chat(Protocol):
    session_id: str
    user_id: str

    async def send(self, message: str) -> None: ...


async def search(chat: Chat, query: str) -> None:
    auth = oauth.auth(SERVER_URL, user_id=chat.user_id)
    try:
        async with Client(SERVER_URL, auth=auth) as client:
            result = await client.call_tool("search_books", {"query": query})
    except AuthorizationRequiredError as error:
        authorization = await error.start_authorization(
            session_id=chat.session_id,
            data={"query": query},
        )
        await chat.send(f"Connect your Bookshop account: {authorization.url}")
    else:
        await chat.send(f"Found {result.structured_content}")


# Called by your /oauth/{issuer_hash}/callback route.
async def callback(chat: Chat, url: str) -> None:
    try:
        result = await oauth.finish_authorization(
            url,
            user_id=chat.user_id,
            session_id=chat.session_id,
        )
    except AuthorizationFailedError:
        await chat.send("Your Bookshop account wasn't connected.")
        return
    if not result.repeated:
        await search(chat, result.data["query"])
