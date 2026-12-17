"""Conformance client that runs the `auth/*` scenarios with `mcp.client.oauth`.

Only the harness's `all` suite has every `auth/*` scenario, so this script passes the other scenarios to `client.py`.
"""

import os
import sys

import anyio
import httpx2
from client import client_mode, get_conformance_context
from client import main as run_other_scenario

from mcp import Client
from mcp.client.auth.extensions.client_credentials import SignedJWTParameters
from mcp.client.oauth import (
    BrowserAuth,
    ClientCredentialsAuth,
    GrantContext,
    InMemoryOAuthStore,
    OAuthApp,
    OAuthSteps,
    RegisteredClient,
    ServerSettings,
    StepContext,
    jwt_bearer,
)

CLIENT_NAME = "conformance-client"
CLIENT_METADATA_URL = "https://conformance-test.local/client-metadata.json"


async def open_url(url: str) -> None:
    async with httpx2.AsyncClient(follow_redirects=True, timeout=30) as browser:
        await browser.get(url)


async def sign_client_assertion(audience: str) -> str:
    context = get_conformance_context()
    parameters = SignedJWTParameters(
        issuer=context["client_id"],
        subject=context["client_id"],
        signing_key=context["private_key_pem"],
        signing_algorithm=context["signing_algorithm"],
    )
    return await parameters.create_assertion_provider()(audience)


async def get_id_jag(grant: GrantContext) -> str:
    context = get_conformance_context()
    async with httpx2.AsyncClient(timeout=30) as http:
        response = await http.post(
            context["idp_token_endpoint"],
            data={
                "grant_type": "urn:ietf:params:oauth:grant-type:token-exchange",
                "requested_token_type": "urn:ietf:params:oauth:token-type:id-jag",
                "subject_token": context["idp_id_token"],
                "subject_token_type": "urn:ietf:params:oauth:token-type:id_token",
                "audience": grant.issuer,
                "resource": grant.resource,
                "client_id": context["idp_client_id"],
            },
        )
    return response.raise_for_status().json()["access_token"]


async def get_workload_jwt(grant: GrantContext) -> str:
    return get_conformance_context()["valid_jwt"]


async def pre_registered_client(server_url: str) -> RegisteredClient:
    context = get_conformance_context()
    # An application configures the issuer together with the credentials, but the harness doesn't provide it.
    discovery = await OAuthSteps().discover(StepContext(server_url=server_url))
    return RegisteredClient(
        issuer=discovery.authorization_server.issuer,
        client_id=context["client_id"],
        client_secret=context.get("client_secret"),
    )


async def auth_for(scenario: str, server_url: str) -> httpx2.Auth:
    match scenario:
        case "auth/client-credentials-basic" | "auth/client-credentials-jwt":
            client = await pre_registered_client(server_url)
            return ClientCredentialsAuth(
                server_url,
                issuer=client.issuer,
                client_id=client.client_id,
                client_secret=client.client_secret,
                assertion_provider=None if client.client_secret else sign_client_assertion,
                scopes=[],
            )
        case "auth/enterprise-managed-authorization" | "auth/wif-jwt-bearer":
            grant = jwt_bearer(get_workload_jwt if scenario == "auth/wif-jwt-bearer" else get_id_jag)
            settings = ServerSettings(client=await pre_registered_client(server_url), grant=grant, scopes=[])
            app = OAuthApp(CLIENT_NAME, store=InMemoryOAuthStore(), server_settings={server_url: settings})
            return app.auth(server_url, user_id="user")
        case "auth/pre-registration":
            settings = ServerSettings(client=await pre_registered_client(server_url))
            return BrowserAuth(CLIENT_NAME, server_settings={server_url: settings}, open_url=open_url)
        case _:
            return BrowserAuth(CLIENT_NAME, client_metadata_url=CLIENT_METADATA_URL, open_url=open_url)


async def run_auth_scenario(scenario: str, server_url: str) -> None:
    async with Client(server_url, auth=await auth_for(scenario, server_url), mode=client_mode()) as client:
        for tool in (await client.list_tools()).tools:
            await client.call_tool(tool.name, {})


if __name__ == "__main__":
    scenario = os.environ["MCP_CONFORMANCE_SCENARIO"]
    if scenario.startswith("auth/"):
        anyio.run(run_auth_scenario, scenario, sys.argv[1])
    else:
        run_other_scenario()
