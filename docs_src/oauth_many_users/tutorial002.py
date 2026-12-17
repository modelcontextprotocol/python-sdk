from mcp.client.oauth import UserAuth

BUTTON_LABELS = {"not_authorized": "Connect", "authorized": "Disconnect", "expired": "Reconnect"}


async def button_label(auth: UserAuth) -> str:
    status = await auth.status()
    return BUTTON_LABELS[status.state]


async def connect(auth: UserAuth, session_id: str) -> str:
    authorization = await auth.start_authorization(session_id=session_id, data={"next": "/settings"})
    return authorization.url


async def disconnect(auth: UserAuth) -> None:
    await auth.delete_tokens()
