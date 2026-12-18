from mcp.client.auth.extensions.client_credentials import SignedJWTParameters
from mcp.client.oauth import ClientCredentialsAuth


def create_auth(private_key: str) -> ClientCredentialsAuth:
    jwt = SignedJWTParameters(issuer="stock-report", subject="stock-report", signing_key=private_key)
    return ClientCredentialsAuth(
        "https://mcp.example.com/mcp",
        issuer="https://auth.example.com",
        client_id="stock-report",
        assertion_provider=jwt.create_assertion_provider(),
        scopes=["books:read"],
    )
