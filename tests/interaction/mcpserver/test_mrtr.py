"""Multi round-trip requests against MCPServer: resolvers, prompts and resources, and sealed request state."""

from typing import Annotated, Literal

import anyio
import mcp_types as types
import pytest
from inline_snapshot import snapshot
from mcp_types import (
    INVALID_PARAMS,
    MISSING_REQUIRED_CLIENT_CAPABILITY,
    CallToolResult,
    CreateMessageResult,
    ElicitRequestParams,
    ElicitResult,
    ErrorData,
    GetPromptResult,
    InputRequiredResult,
    ListRootsResult,
    PromptMessage,
    ReadResourceResult,
    SamplingMessage,
    TextContent,
    TextResourceContents,
)
from pydantic import BaseModel, FileUrl

from mcp import MCPError
from mcp.client import Client, ClientRequestContext, InputRequiredRoundsExceededError
from mcp.server.mcpserver import (
    Context,
    Elicit,
    ElicitationResult,
    ListRoots,
    MCPServer,
    RequestStateSecurity,
    Resolve,
    Sample,
)
from mcp.shared.exceptions import NoBackChannelError
from tests._stamp import Unstamp
from tests.interaction._connect import Connect
from tests.interaction._requirements import requirement

pytestmark = pytest.mark.anyio


class Place(BaseModel):
    name: str


PARIS = ElicitResult(action="accept", content={"name": "Paris"})


ROME = ElicitResult(action="accept", content={"name": "Rome"})


WHERE_TO = types.ElicitRequest(
    params=types.ElicitRequestFormParams(message="Where to?", requested_schema=Place.model_json_schema())
)


def ask_origin() -> Elicit[Place]:
    return Elicit("Where from?", Place)


def ask_destination() -> Elicit[Place]:
    return Elicit("Where to?", Place)


async def answer_paris(context: ClientRequestContext, params: ElicitRequestParams) -> ElicitResult:
    return PARIS


@requirement("mcpserver:resolve:elicit")
async def test_resolvers_ask_each_question_once_and_the_tool_receives_the_answers(
    connect: Connect, unstamped: Unstamp
) -> None:
    """The same tool works in both revisions, even when one question depends on another's answer. SDK-defined."""
    asked: list[str] = []
    answers = [PARIS, ROME]
    mcp = MCPServer("travel")

    def ask_next(origin: Annotated[Place, Resolve(ask_origin)]) -> Elicit[Place]:
        return Elicit(f"Where to from {origin.name}?", Place)

    @mcp.tool()
    def book(origin: Annotated[Place, Resolve(ask_origin)], to: Annotated[Place, Resolve(ask_next)]) -> str:
        return f"{origin.name} to {to.name}"

    async def elicit(context: ClientRequestContext, params: ElicitRequestParams) -> ElicitResult:
        asked.append(params.message)
        return answers.pop(0)

    async with connect(mcp, elicitation_callback=elicit) as client:
        result = await client.call_tool("book")

    assert asked == snapshot(["Where from?", "Where to from Paris?"])
    assert unstamped(result) == snapshot(
        CallToolResult(content=[TextContent(text="Paris to Rome")], structured_content={"result": "Paris to Rome"})
    )


@requirement("mcpserver:resolve:elicit")
@pytest.mark.parametrize("action", ["decline", "cancel"])
async def test_an_unanswered_question_fails_the_call_unless_the_tool_takes_the_outcome(
    connect: Connect, unstamped: Unstamp, action: Literal["decline", "cancel"]
) -> None:
    """A tool that needs the value never runs; one annotated `ElicitationResult` sees the action. SDK-defined."""
    mcp = MCPServer("travel")

    @mcp.tool()
    def book(to: Annotated[Place, Resolve(ask_destination)]) -> str:
        raise NotImplementedError

    @mcp.tool()
    def browse(to: Annotated[ElicitationResult[Place], Resolve(ask_destination)]) -> str:
        return to.action

    async def elicit(context: ClientRequestContext, params: ElicitRequestParams) -> ElicitResult:
        return ElicitResult(action=action)

    async with connect(mcp, elicitation_callback=elicit) as client:
        booked = await client.call_tool("book")
        browsed = await client.call_tool("browse")

    error = f"Error executing tool book: Resolver for parameter 'to' could not resolve: elicitation was {action}"
    assert unstamped(booked) == CallToolResult(content=[TextContent(text=error)], is_error=True)
    assert unstamped(browsed) == CallToolResult(
        content=[TextContent(text=action)], structured_content={"result": action}
    )


@requirement("mcpserver:resolve:sample")
async def test_a_sample_resolver_gives_the_tool_the_clients_completion(connect: Connect) -> None:
    """The sampling callback gets the resolver's request and the tool gets its result. SDK-defined."""
    received: list[CreateMessageResult] = []
    messages = [SamplingMessage(role="user", content=TextContent(text="Suggest a city."))]
    completion = CreateMessageResult(role="assistant", content=TextContent(text="Rome"), model="test-model")
    mcp = MCPServer("travel")

    def suggest() -> Sample:
        return Sample(messages, max_tokens=10)

    @mcp.tool()
    def plan(idea: Annotated[CreateMessageResult, Resolve(suggest)]) -> None:
        received.append(idea)

    async def sample(context: ClientRequestContext, params: types.CreateMessageRequestParams) -> CreateMessageResult:
        assert (params.messages, params.max_tokens) == (messages, 10)
        return completion

    async with connect(mcp, sampling_callback=sample) as client:
        await client.call_tool("plan")

    assert received == [completion]


@requirement("mcpserver:resolve:sample")
async def test_a_sample_resolver_with_tools_receives_the_tool_uses(connect: Connect) -> None:
    """Spec-mandated: a client that declared sampling.tools receives the tools and can answer with several uses."""
    weather = types.Tool(name="get_weather", input_schema={"type": "object"})
    question = SamplingMessage(role="user", content=TextContent(text="What is the weather?"))
    choice = types.ToolChoice(mode="required")
    answer = types.CreateMessageResultWithTools(
        role="assistant",
        content=[
            types.ToolUseContent(id=city, name="get_weather", input={"city": city}) for city in ("Paris", "London")
        ],
        model="mock-llm-1",
        stop_reason="toolUse",
    )
    received: list[types.CreateMessageRequestParams] = []
    replies: list[types.CreateMessageResultWithTools] = []
    mcp = MCPServer("sampler")

    def ask() -> Sample:
        return Sample([question], max_tokens=50, tools=[weather], tool_choice=choice)

    @mcp.tool()
    def ask_model(reply: Annotated[types.CreateMessageResultWithTools, Resolve(ask)]) -> None:
        replies.append(reply)

    async def sampling_callback(
        context: ClientRequestContext, params: types.CreateMessageRequestParams
    ) -> types.CreateMessageResultWithTools:
        received.append(params)
        return answer

    capabilities = types.SamplingCapability(tools=types.SamplingToolsCapability())
    async with connect(mcp, sampling_callback=sampling_callback, sampling_capabilities=capabilities) as client:
        await client.call_tool("ask_model", {})

    assert [(params.tools, params.tool_choice) for params in received] == [([weather], choice)]
    assert replies == [answer]


@requirement("mcpserver:resolve:list-roots")
async def test_a_list_roots_resolver_gives_the_tool_the_clients_roots(connect: Connect) -> None:
    """The tool gets what the roots callback returned. SDK-defined."""
    received: list[ListRootsResult] = []
    roots = ListRootsResult(roots=[types.Root(uri=FileUrl("file:///trips"), name="Trips")])
    mcp = MCPServer("travel")

    def workspace() -> ListRoots:
        return ListRoots()

    @mcp.tool()
    def save(folders: Annotated[ListRootsResult, Resolve(workspace)]) -> None:
        received.append(folders)

    async def list_roots(context: ClientRequestContext) -> ListRootsResult:
        return roots

    async with connect(mcp, list_roots_callback=list_roots) as client:
        await client.call_tool("save")

    assert received == [roots]


@requirement("mcpserver:resolve:capability-not-declared")
async def test_a_resolver_does_not_ask_a_client_that_lacks_the_capability(connect: Connect) -> None:
    """The call fails with an error that lists what the client would have to declare. Spec-mandated."""
    mcp = MCPServer("travel")

    @mcp.tool()
    def book(to: Annotated[Place, Resolve(ask_destination)]) -> str:
        raise NotImplementedError

    async with connect(mcp) as client:
        with pytest.raises(MCPError) as exc_info:
            await client.call_tool("book")

    assert exc_info.value.error.code == MISSING_REQUIRED_CLIENT_CAPABILITY
    assert exc_info.value.error.data == snapshot({"requiredCapabilities": {"elicitation": {"form": {}}}})


@requirement("prompts:mrtr:get:basic")
async def test_a_prompt_can_ask_for_input_before_rendering(connect: Connect, unstamped: Unstamp) -> None:
    """`get_prompt` retries with the same arguments, the answer and the state. Spec-mandated."""
    mcp = MCPServer("travel")

    @mcp.prompt()
    def itinerary(days: str, ctx: Context) -> str | InputRequiredResult:
        if ctx.input_responses is None:
            return InputRequiredResult(input_requests={"to": WHERE_TO}, request_state="asked")
        assert (ctx.input_responses, ctx.request_state) == ({"to": PARIS}, "asked")
        return f"Plan {days} days in Paris."

    async with connect(mcp, elicitation_callback=answer_paris) as client:
        result = await client.get_prompt("itinerary", {"days": "3"})

    assert unstamped(result) == snapshot(
        GetPromptResult(
            description="", messages=[PromptMessage(role="user", content=TextContent(text="Plan 3 days in Paris."))]
        )
    )


@requirement("resources:mrtr:read:basic")
async def test_a_resource_template_can_ask_for_input_before_reading(connect: Connect, unstamped: Unstamp) -> None:
    """`read_resource` retries with the same URI, the answer and the state. Spec-mandated."""
    mcp = MCPServer("travel")

    @mcp.resource("weather://{day}")
    def weather(day: str, ctx: Context) -> str | InputRequiredResult:
        if ctx.input_responses is None:
            return InputRequiredResult(input_requests={"to": WHERE_TO}, request_state="asked")
        assert (ctx.input_responses, ctx.request_state) == ({"to": PARIS}, "asked")
        return f"Sunny in Paris {day}."

    async with connect(mcp, elicitation_callback=answer_paris) as client:
        result = await client.read_resource("weather://today")

    assert unstamped(result) == snapshot(
        ReadResourceResult(
            contents=[TextResourceContents(uri="weather://today", mime_type="text/plain", text="Sunny in Paris today.")]
        )
    )


@requirement("elicitation:mrtr:url")
async def test_a_tool_can_send_the_user_to_a_url_and_finish_on_the_retry(connect: Connect) -> None:
    """The callback gets the URL, and the retried tool finds out what happened there. Spec-mandated."""
    pay = types.ElicitRequestURLParams(message="Pay for your order.", url="https://example.com/pay")
    visited: list[str] = []
    mcp = MCPServer("shop")

    @mcp.tool()
    def checkout() -> str | InputRequiredResult:
        if pay.url not in visited:
            return InputRequiredResult(input_requests={"payment": types.ElicitRequest(params=pay)})
        return "paid"

    async def open_browser(context: ClientRequestContext, params: ElicitRequestParams) -> ElicitResult:
        assert isinstance(params, types.ElicitRequestURLParams)
        visited.append(params.url)
        return ElicitResult(action="accept")

    async with connect(mcp, elicitation_callback=open_browser) as client:
        result = await client.call_tool("checkout")

    assert visited == [pay.url]
    assert result.content == snapshot([TextContent(text="paid")])


@requirement("mrtr:manual-loop")
async def test_a_caller_can_take_the_question_and_retry_by_hand(connect: Connect) -> None:
    """`allow_input_required` returns the question instead of passing it to the callback. SDK-defined."""
    mcp = MCPServer("travel")

    @mcp.tool()
    def book(to: Annotated[Place, Resolve(ask_destination)]) -> str:
        return f"Booked {to.name}"

    async with connect(mcp, elicitation_callback=answer_paris) as client:
        pending = await client.session.call_tool("book", allow_input_required=True)
        assert isinstance(pending, InputRequiredResult) and pending.input_requests is not None
        [key] = pending.input_requests
        result = await client.call_tool("book", input_responses={key: ROME}, request_state=pending.request_state)

    assert result.content == snapshot([TextContent(text="Booked Rome")])


@requirement("mrtr:input-requests:refused")
async def test_a_callback_error_fails_the_call(connect: Connect) -> None:
    """A retry cannot carry an error, so the callback's error goes to the caller. SDK-defined."""
    refusal = ErrorData(code=-1, message="Nobody is at the keyboard")
    mcp = MCPServer("travel")

    @mcp.tool()
    def book(to: Annotated[Place, Resolve(ask_destination)]) -> str:
        raise NotImplementedError

    async def refuse(context: ClientRequestContext, params: ElicitRequestParams) -> ErrorData:
        return refusal

    async with connect(mcp, elicitation_callback=refuse) as client:
        with pytest.raises(MCPError) as exc_info:
            await client.call_tool("book")

    assert exc_info.value.error == refusal


@requirement("mrtr:rounds-cap")
async def test_the_client_gives_up_on_a_server_that_never_stops_asking(connect: Connect) -> None:
    """The client retries `input_required_max_rounds` times and then raises. SDK-defined."""
    answers: list[types.InputResponses | None] = []
    mcp = MCPServer("travel")

    @mcp.tool()
    def book(ctx: Context) -> str | InputRequiredResult:
        answers.append(ctx.input_responses)
        return InputRequiredResult(input_requests={"to": WHERE_TO})

    async with connect(mcp, elicitation_callback=answer_paris, input_required_max_rounds=2) as client:
        with anyio.fail_after(5), pytest.raises(InputRequiredRoundsExceededError):
            await client.call_tool("book")

    assert answers == [None, {"to": PARIS}, {"to": PARIS}]


@requirement("mrtr:push-api:loud-fail-2026")
async def test_a_tool_can_fall_back_when_it_cannot_elicit_mid_call(connect: Connect) -> None:
    """A server sends no requests of its own (spec-mandated), so `ctx.elicit` raises (SDK-defined)."""
    mcp = MCPServer("travel")

    @mcp.tool()
    async def book(ctx: Context) -> str:
        try:
            return (await ctx.elicit("Where to?", Place)).action
        except NoBackChannelError:
            return "could not ask"

    async with connect(mcp, elicitation_callback=answer_paris) as client:
        result = await client.call_tool("book")

    assert result.content == snapshot([TextContent(text="could not ask")])


PAID = CallToolResult(content=[TextContent(text="paid 100")], structured_content={"result": "paid 100"})


def shop(security: RequestStateSecurity | None = None) -> MCPServer:
    """A server whose `buy` tool keeps the price in its request state and charges it on the retry."""
    mcp = MCPServer("shop", request_state_security=security)

    @mcp.tool()
    def buy(item: str, ctx: Context) -> str | InputRequiredResult:
        if ctx.request_state is None:
            return InputRequiredResult(request_state="100")
        return f"paid {ctx.request_state}"

    return mcp


async def start_buying_a_lamp(client: Client) -> str:
    """Make the first attempt at `buy` and return the request state as the client sees it."""
    result = await client.session.call_tool("buy", {"item": "lamp"}, allow_input_required=True)
    assert isinstance(result, InputRequiredResult) and result.request_state is not None
    return result.request_state


@requirement("mrtr:request-state:protected")
async def test_request_state_that_is_forged_or_from_another_call_is_rejected(
    connect: Connect, unstamped: Unstamp
) -> None:
    """With no configuration, only the state the server issued for this call reaches the tool. SDK-defined."""
    async with connect(shop()) as client:
        state = await start_buying_a_lamp(client)
        with pytest.raises(MCPError) as exc_info:
            await client.call_tool("buy", {"item": "lamp"}, request_state="1")
        assert exc_info.value.error.code == INVALID_PARAMS
        with pytest.raises(MCPError) as exc_info:
            await client.call_tool("buy", {"item": "piano"}, request_state=state)
        assert exc_info.value.error.code == INVALID_PARAMS
        result = await client.call_tool("buy", {"item": "lamp"}, request_state=state)

    assert unstamped(result) == PAID


@requirement("mrtr:request-state:protected")
async def test_request_state_is_rejected_once_it_expires(connect: Connect) -> None:
    """Genuine state presented after its lifetime is refused. Spec-recommended."""
    # A nanosecond is lost when added to a float timestamp, so the state expires as it is issued.
    async with connect(shop(RequestStateSecurity.ephemeral(ttl=1e-9))) as client:
        state = await start_buying_a_lamp(client)
        with pytest.raises(MCPError) as exc_info:
            await client.call_tool("buy", {"item": "lamp"}, request_state=state)

    assert exc_info.value.error.code == INVALID_PARAMS


@requirement("mrtr:request-state:shared-key")
async def test_another_server_with_the_same_key_completes_the_retry(connect: Connect, unstamped: Unstamp) -> None:
    """Any server that holds the key can finish the call, even after rotating to a new one. SDK-defined."""
    key, new_key = b"k" * 32, b"n" * 32
    async with connect(shop(RequestStateSecurity(keys=[key]))) as client:
        state = await start_buying_a_lamp(client)
    async with connect(shop(RequestStateSecurity(keys=[new_key, key]))) as client:
        result = await client.call_tool("buy", {"item": "lamp"}, request_state=state)
    async with connect(shop(RequestStateSecurity(keys=[new_key]))) as client:
        with pytest.raises(MCPError) as exc_info:
            await client.call_tool("buy", {"item": "lamp"}, request_state=state)

    assert unstamped(result) == PAID
    assert exc_info.value.error.code == INVALID_PARAMS


@requirement("mrtr:request-state:protected")
async def test_request_state_is_rejected_from_another_user(connect: Connect) -> None:
    """State belongs to the user it was issued to, as named by `bind_principal`. Spec-recommended."""
    user = "alice"
    async with connect(shop(RequestStateSecurity(keys=[b"k" * 32], bind_principal=lambda ctx: user))) as client:
        state = await start_buying_a_lamp(client)
        user = "bob"
        with pytest.raises(MCPError) as exc_info:
            await client.call_tool("buy", {"item": "lamp"}, request_state=state)

    assert exc_info.value.error.code == INVALID_PARAMS


@requirement("mrtr:tools-call:basic")
async def test_a_tool_that_returns_only_state_is_called_again_with_it(connect: Connect, unstamped: Unstamp) -> None:
    """With no question to answer, the client retries by itself. Spec-permitted."""
    async with connect(shop()) as client:
        result = await client.call_tool("buy", {"item": "lamp"})

    assert unstamped(result) == PAID
