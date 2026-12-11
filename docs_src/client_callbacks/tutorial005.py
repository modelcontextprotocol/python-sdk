from mcp import Client
from mcp.client import ClientRequestContext
from mcp.types import ElicitationCapability, ElicitRequestParams, ElicitResult, FormElicitationCapability

FORM_ONLY = ElicitationCapability(form=FormElicitationCapability())


async def handle_elicitation(
    context: ClientRequestContext,
    params: ElicitRequestParams,
) -> ElicitResult:
    return ElicitResult(action="accept", content={"name": "Ada Lovelace"})


async def main() -> None:
    async with Client(
        "http://127.0.0.1:8000/mcp",
        mode="legacy",
        elicitation_callback=handle_elicitation,
        elicitation_capabilities=FORM_ONLY,
    ) as client:
        result = await client.call_tool("issue_card")
        print(result.content)
