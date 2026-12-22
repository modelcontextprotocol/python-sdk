from starlette.requests import Request


def basic_challenge_headers(request: Request) -> dict[str, str]:
    """Build the challenge a 401 must carry if the client tried Basic authentication (RFC 6749 §5.2)."""
    scheme, _, _ = request.headers.get("Authorization", "").partition(" ")
    return {"WWW-Authenticate": 'Basic realm="mcp"'} if scheme.lower() == "basic" else {}
