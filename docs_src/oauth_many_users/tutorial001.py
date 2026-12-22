import os

from starlette.applications import Starlette
from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import JSONResponse, RedirectResponse, Response
from starlette.routing import Route

from mcp import Client
from mcp.client.oauth import AuthorizationFailedError, AuthorizationRequiredError, FileOAuthStore, OAuthApp

SERVER_URL = "https://mcp.example.com/mcp"
SESSIONS: dict[str, str] = {}  # Session ID to user ID, filled by your own sign-in.

oauth = OAuthApp(
    "Bookshop Assistant",
    store=FileOAuthStore("~/.bookshop-web", encryption_key=os.environ["BOOKSHOP_STORE_KEY"]),
    redirect_uri="https://app.example.com/oauth/{issuer_hash}/callback",
)


def signed_in(request: Request) -> tuple[str, str]:
    session_id = request.cookies.get("session", "")
    if session_id not in SESSIONS:
        raise HTTPException(401)
    return SESSIONS[session_id], session_id


async def tools(request: Request) -> Response:
    user_id, session_id = signed_in(request)
    auth = oauth.auth(SERVER_URL, user_id=user_id)
    try:
        async with Client(SERVER_URL, auth=auth) as client:
            result = await client.list_tools()
    except AuthorizationRequiredError as error:
        authorization = await error.start_authorization(session_id=session_id, data={"next": "/tools"})
        return JSONResponse({"authorization_url": authorization.url}, 403)
    return JSONResponse([tool.name for tool in result.tools])


async def callback(request: Request) -> Response:
    user_id, session_id = signed_in(request)
    try:
        result = await oauth.finish_authorization(str(request.url), user_id=user_id, session_id=session_id)
    except AuthorizationFailedError as error:
        return JSONResponse({"error": error.reason}, 400)
    return RedirectResponse(result.data["next"], 303)


app = Starlette(routes=[Route("/tools", tools), Route("/oauth/{issuer_hash}/callback", callback)])
