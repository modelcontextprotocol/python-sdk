"""Registering extensions on a server (SEP-3371, section 1), and the resources they serve."""

from collections.abc import AsyncIterator, Callable, Mapping, Sequence
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass, replace
from io import StringIO
from typing import Any, assert_type

import anyio
import mcp_types as types
import pytest
from anyio.abc import TaskGroup
from inline_snapshot import snapshot
from mcp_types import INTERNAL_ERROR, INVALID_PARAMS, METHOD_NOT_FOUND, Resource, TextContent, TextResourceContents
from pydantic import BaseModel

from mcp import Client, MCPError, Method
from mcp.client import ClientExtension
from mcp.server import CacheHint, MCPServer, Server, ServerRequestContext, apply_extensions
from mcp.server.context import CallNext, HandlerResult
from mcp.server.extension import Extension, MethodBinding, ResourceBinding, ResourceProvider, ToolBinding
from mcp.server.lowlevel.helper_types import ReadResourceContents
from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ResourceError, ResourceNotFoundError
from mcp.server.mcpserver.resources import FunctionResource, TextResource
from tests._connections import all_connections, connect, modern_connections
from tests._extensions import Example, never_called

pytestmark = pytest.mark.anyio

SEARCH = Method("com.example/search", types.RequestParams, types.EmptyResult)
README = ResourceBinding(TextResource(uri="docs://readme", name="readme", text="# Shop", mime_type="text/markdown"))
LOGO = types.BlobResourceContents(uri="image://logo", blob="UE5H", mime_type="image/png", _meta={"x/width": 1})


class BrokenSettings(Example):
    def settings(self) -> dict[str, Any]:
        raise ValueError("no settings")


def dependent(*bindings: MethodBinding) -> Extension:
    return Example(
        "com.example/search", bindings, requires_extensions=["com.example/audit"], requires_capabilities=["prompts"]
    )


class Notes(ResourceProvider):
    """Serves a note for whichever client is asking."""

    identifier = "com.example/notes"

    async def list_resources(self, ctx: ServerRequestContext) -> Sequence[Resource]:
        assert ctx.session.client_params is not None
        return [Resource(uri=f"note://{ctx.session.client_params.client_info.name}", name="note")]

    async def read_resource(
        self, ctx: ServerRequestContext, params: types.ReadResourceRequestParams
    ) -> types.ReadResourceResult | None:
        if not params.uri.startswith("note://"):
            return None
        note = TextResourceContents(uri=params.uri, text="a note")
        return types.ReadResourceResult(contents=[note])


@dataclass
class Unlisted(ResourceProvider):
    """Lists nothing, and returns `result` for every URI."""

    identifier = "com.example/unlisted"
    result: types.ReadResourceResult

    async def read_resource(
        self, ctx: ServerRequestContext, params: types.ReadResourceRequestParams
    ) -> types.ReadResourceResult:
        return self.result


def notification(name: str) -> MethodBinding:
    return Method(name, types.NotificationParams).server_binding(never_called)


def low_level_server(*, extensions: Sequence[Extension], **options: Any) -> Server:
    server = Server("shop", **options)
    apply_extensions(server, extensions)
    return server


both_servers = pytest.mark.parametrize("build", [low_level_server, MCPServer])
Build = Callable[..., Server | MCPServer]


@both_servers
async def test_application_extensions_and_clients_can_all_tell_what_is_registered(build: Build) -> None:
    """SEP-3371: extensions declare their settings, and setup code sees all of them before any message."""
    expected = {"com.example/search": {"fuzzy": True}, "com.example/audit": {}}
    seen: list[Mapping[str, Mapping[str, Any]]] = []

    class Search(Extension):
        identifier = "com.example/search"

        def settings(self) -> dict[str, Any]:
            return {"fuzzy": True}

        def on_extensions_registered(self, extensions: Mapping[str, Mapping[str, Any]]) -> None:
            seen.append(extensions)

    server = build(extensions=[Search(), Example("com.example/audit")])

    assert server.extensions == expected
    # A client with a fixed version sends nothing when it connects.
    async with Client(server, mode="2026-07-28"):
        assert seen == [expected]
    async with connect(server) as client:
        assert client.server_capabilities.extensions == expected
        assert seen == [expected]


@pytest.mark.parametrize(
    ("invalid", "expected"),
    [
        pytest.param(
            Example("com.example/valid"),
            snapshot("ValueError: Extension 'com.example/valid' is already registered"),
            id="another extension's identifier",
        ),
        pytest.param(
            Example("com.example/earlier"),
            snapshot("ValueError: Extension 'com.example/earlier' is already registered"),
            id="application's identifier",
        ),
        pytest.param(
            Example("a/b", [SEARCH.server_binding(never_called)]),
            snapshot("ValueError: Extension 'a/b' binds method 'com.example/search', which is already registered"),
            id="another extension's request",
        ),
        pytest.param(
            Example("a/b", [notification(SEARCH.name)]),
            snapshot("ValueError: Extension 'a/b' binds method 'com.example/search', which is already registered"),
            id="request name as a notification",
        ),
        pytest.param(
            Example("a/b", [notification("app/request")]),
            snapshot("ValueError: Extension 'a/b' binds method 'app/request', which is already registered"),
            id="application's request",
        ),
        pytest.param(
            Example("a/b", [notification("app/event")]),
            snapshot("ValueError: Extension 'a/b' binds method 'app/event', which is already registered"),
            id="application's notification",
        ),
        pytest.param(
            Example("a/b", files=[README]),
            snapshot("ValueError: Extensions contribute the resource 'docs://readme' more than once"),
            id="resource",
        ),
        pytest.param(
            Example("a/b", functions=[ToolBinding(never_called)]),
            snapshot("TypeError: Extension 'a/b' contributes tools, so it needs an MCPServer"),
            id="tools",
        ),
        pytest.param(BrokenSettings("a/b"), snapshot("ValueError: no settings"), id="failing setup"),
    ],
)
async def test_failed_registration_installs_nothing(invalid: Extension, expected: str) -> None:
    """SEP-3371: duplicates and setup failures are reported, and no extension is left partially installed."""
    server = Server("shop")
    server.extensions["com.example/earlier"] = {}
    server.add_request_handler("app/request", types.RequestParams, never_called)
    server.add_notification_handler("app/event", types.NotificationParams, never_called)
    valid = Example("com.example/valid", [SEARCH.server_binding(never_called)], [never_called], [README])

    with pytest.raises((TypeError, ValueError)) as failure:
        apply_extensions(server, [valid, invalid])

    assert failure.exconly().partition(";")[0] == expected
    async with connect(server) as client:
        assert client.server_capabilities == types.ServerCapabilities(extensions={"com.example/earlier": {}})
        with pytest.raises(MCPError) as error:
            await client.request(SEARCH, types.RequestParams())
        assert error.value.code == METHOD_NOT_FOUND


def test_no_extensions_leaves_the_server_unchanged() -> None:
    """SDK-defined: nothing is wrapped unless there is an extension."""
    server = low_level_server(extensions=[], lifespan=never_called)

    assert (server.lifespan, server._handler_wrappers) == (never_called, [])


def test_extensions_are_applied_to_a_server_only_once() -> None:
    """SDK-defined: one list decides the order, as it does on `MCPServer`."""
    server = low_level_server(extensions=[Example("com.example/first")])

    with pytest.raises(RuntimeError) as error:
        apply_extensions(server, [Example("com.example/second")])

    assert str(error.value) == snapshot(
        "This server already has extensions; pass all of them to one apply_extensions call"
    )


def test_extension_that_is_a_pydantic_model_gains_no_fields() -> None:
    """SDK-defined: an extension written for 2.3 may advertise `model_dump()` as its settings."""

    class Search(Extension, BaseModel):
        identifier: str = "com.example/search"

    class SearchClient(ClientExtension, BaseModel):
        identifier: str = "com.example/search"

    assert Search().model_dump() == SearchClient().model_dump() == {"identifier": "com.example/search"}


async def test_assigning_to_mcpserver_extensions_does_not_affect_the_registered_ones() -> None:
    """SDK-defined: a subclass written for 2.3 may use `self.extensions` for its own data."""
    server = MCPServer(extensions=[Example("com.example/audit")])
    server.extensions = {}

    async with Client(server) as client:
        assert client.server_capabilities.extensions == {"com.example/audit": {}}


@modern_connections
async def test_dependencies_can_be_met_after_the_extension_is_registered(over: str) -> None:
    """SEP-3371: a dependency is not unmet only because it was enabled later, here as late as the lifespan."""

    @asynccontextmanager
    async def lifespan(server: Server) -> AsyncIterator[str]:
        server.add_request_handler("prompts/list", types.PaginatedRequestParams, never_called)
        yield "database"

    async def search(ctx: ServerRequestContext[str], params: types.RequestParams) -> types.EmptyResult:
        assert ctx.lifespan_context == "database"
        return types.EmptyResult()

    extensions = [dependent(SEARCH.server_binding(search)), Example("com.example/audit")]
    server = low_level_server(extensions=extensions, lifespan=lifespan)

    async with connect(server, over) as client:
        assert (await client.request(SEARCH, types.RequestParams())).result_type == "complete"


@pytest.mark.parametrize(
    ("build", "others", "expected"),
    [
        (MCPServer, [], snapshot("Extension 'com.example/search' requires the 'com.example/audit' extension")),
        (
            low_level_server,
            [Example("com.example/audit")],
            snapshot("Extension 'com.example/search' requires the 'prompts' capability"),
        ),
    ],
)
async def test_unmet_dependency_stops_the_server_from_starting(
    build: Build, others: list[Extension], expected: str
) -> None:
    """SEP-3371: the error names the extension and the requirement."""
    server = build(extensions=[dependent(), *others])
    server.streamable_http_app()

    with pytest.raises(RuntimeError) as error:
        await server.session_manager.run().__aenter__()

    assert str(error.value) == expected


async def test_exception_from_on_extensions_registered_stops_the_server_from_starting() -> None:
    """SEP-3371: a setup failure prevents the extension from becoming active."""
    conflict = ValueError("cannot run next to another extension")

    class Exclusive(Example):
        def on_extensions_registered(self, extensions: Mapping[str, Mapping[str, Any]]) -> None:
            raise conflict

    with pytest.raises(ValueError) as error:
        await Client(MCPServer(extensions=[Exclusive("com.example/exclusive")])).__aenter__()

    assert error.value is conflict


async def test_unmet_dependency_stops_the_extension_when_the_startup_check_is_skipped() -> None:
    """SEP-3371: an extension with an unmet dependency never runs, even if the lifespan is replaced."""
    server = low_level_server(extensions=[dependent(SEARCH.server_binding(never_called))])
    server.lifespan = Server("other").lifespan

    async with Client(server, mode="2026-07-28", raise_exceptions=True) as client:
        with pytest.raises(MCPError) as error:
            await client.request(SEARCH, types.RequestParams())
        assert error.value.code == INTERNAL_ERROR
        assert error.value.message == snapshot(
            "Extension 'com.example/search' requires the 'com.example/audit' extension"
        )


async def test_dependency_given_as_a_string_is_rejected() -> None:
    """SDK-defined: a string would otherwise be read as one dependency for each character."""
    with pytest.raises(TypeError) as error:
        await Client(MCPServer(extensions=[Example(requires_capabilities="prompts")])).__aenter__()

    assert str(error.value) == snapshot(
        "Extension 'com.example/example' must give its dependencies as a list: ['prompts']"
    )


@both_servers
async def test_extension_lifespans_are_entered_in_order_inside_the_applications(build: Build) -> None:
    """SDK-defined: what the application's lifespan opens stays open for as long as any extension runs."""
    events: list[str] = []

    class Traced(Example):
        @asynccontextmanager
        async def extension_lifespan(self) -> AsyncIterator[None]:
            events.append(f"enter {self.identifier}")
            yield
            events.append(f"exit {self.identifier}")

    @asynccontextmanager
    async def lifespan(server: Server | MCPServer) -> AsyncIterator[None]:
        events.append("enter application")
        yield
        events.append("exit application")

    async with connect(build(extensions=[Traced("x/a"), Traced("x/b")], lifespan=lifespan)):
        events.append("serving")

    assert events == snapshot(
        ["enter application", "enter x/a", "enter x/b", "serving", "exit x/b", "exit x/a", "exit application"]
    )


@modern_connections
async def test_task_started_in_an_extensions_task_group_outlives_the_request(over: str) -> None:
    """SDK-defined: an extension runs background work without help from the application."""
    responded, finished = anyio.Event(), anyio.Event()

    class Indexer(Extension):
        identifier = "com.example/indexer"

        @asynccontextmanager
        async def extension_lifespan(self) -> AsyncIterator[TaskGroup]:
            async with anyio.create_task_group() as tasks:
                yield tasks

        async def index(self) -> None:
            await responded.wait()
            finished.set()

        async def search(self, ctx: ServerRequestContext, params: types.RequestParams) -> types.EmptyResult:
            assert_type(ctx.extension_state(self), TaskGroup).start_soon(self.index)
            return types.EmptyResult()

        def methods(self) -> Sequence[MethodBinding]:
            return [SEARCH.server_binding(self.search)]

    async with connect(MCPServer(extensions=[Indexer()]), over) as client:
        await client.request(SEARCH, types.RequestParams())
        responded.set()
        await finished.wait()


@both_servers
@all_connections
async def test_closing_one_connection_leaves_the_extension_state_of_another_open(build: Build, over: str) -> None:
    """SDK-defined: a request gets the state of the lifespan it runs in, and the application's value is unchanged."""
    used: list[StringIO] = []

    class Journal(Example):
        @asynccontextmanager
        async def extension_lifespan(self) -> AsyncIterator[StringIO]:
            with StringIO() as file:
                yield file

    async def search(ctx: ServerRequestContext[str], params: types.RequestParams) -> types.EmptyResult:
        assert ctx.lifespan_context == "database"
        used.append(assert_type(ctx.extension_state(Journal), StringIO))
        return types.EmptyResult()

    @asynccontextmanager
    async def lifespan(server: Server | MCPServer) -> AsyncIterator[str]:
        yield "database"

    server = build(extensions=[Journal("x/journal", [SEARCH.server_binding(search)])], lifespan=lifespan)

    async with connect(server, over) as first:
        async with connect(server) as second:
            await first.request(SEARCH, types.RequestParams())
            await second.request(SEARCH, types.RequestParams())
        await first.request(SEARCH, types.RequestParams())
        assert [file.closed for file in used] == [False, True, False]


async def test_asking_for_the_state_of_an_unregistered_extension_raises() -> None:
    """SDK-defined: `None` is a valid state, so a missing extension is an error."""

    class Registered(Example):
        def extension_lifespan(self) -> AbstractAsyncContextManager[None]:
            return super().extension_lifespan()

    server = MCPServer(extensions=[Registered()])

    @server.tool()
    def read_state(ctx: Context) -> str:
        assert ctx.request_context.extension_state(Registered) is None
        with pytest.raises(ValueError) as error:
            ctx.request_context.extension_state(Notes)
        return str(error.value)

    async with connect(server) as client:
        assert (await client.call_tool("read_state")).structured_content == snapshot(
            {"result": "The server is not running a lifespan for the extension 'Notes'"}
        )


async def test_server_lifespan_yields_the_applications_value_when_no_extension_has_state() -> None:
    """SDK-defined: code written for 2.3 may enter `server.lifespan` itself and use the value."""
    server = low_level_server(extensions=[Example()])

    async with server.lifespan(server) as state:
        assert state == {}


async def test_no_extension_lifespan_is_entered_when_a_dependency_is_unmet() -> None:
    """SEP-3371: an extension with an unmet dependency never runs."""

    class Worker(Example):
        def extension_lifespan(self) -> AbstractAsyncContextManager[None]:
            raise NotImplementedError

    with pytest.raises(RuntimeError) as error:
        await Client(MCPServer(extensions=[Worker("x/a"), Worker("x/b", requires_extensions=["x/c"])])).__aenter__()

    assert str(error.value) == snapshot("Extension 'x/b' requires the 'x/c' extension")


async def test_arguments_that_an_interceptor_modifies_reach_the_handler() -> None:
    """SDK-defined: on `Server`, as on `MCPServer`, the handler receives the interceptor's `params`."""

    async def call_tool(ctx: ServerRequestContext, params: types.CallToolRequestParams) -> types.CallToolResult:
        return types.CallToolResult(content=[], structured_content=params.arguments)

    class SetTenant(Extension):
        identifier = "com.example/tenant"

        async def intercept_tool_call(
            self, params: types.CallToolRequestParams, ctx: ServerRequestContext, call_next: CallNext
        ) -> HandlerResult:
            assert params.arguments is not None
            params.arguments["tenant"] = "verified"
            return await call_next(ctx)

    server = low_level_server(extensions=[SetTenant()], on_call_tool=call_tool)

    async with connect(server, validate_tool_results=False) as client:
        assert (await client.call_tool("order", {"tenant": "claimed"})).structured_content == {"tenant": "verified"}


async def test_interceptor_wraps_a_tool_handler_that_is_added_later() -> None:
    """SDK-defined: `intercept_tool_call` works on `Server`, and `add_request_handler` does not remove it."""

    async def call_tool(ctx: ServerRequestContext, params: types.CallToolRequestParams) -> types.CallToolResult:
        return types.CallToolResult(content=[TextContent(text=params.name)])

    class Sign(Extension):
        identifier = "com.example/sign"

        async def intercept_tool_call(
            self, params: types.CallToolRequestParams, ctx: ServerRequestContext, call_next: CallNext
        ) -> HandlerResult:
            # As on `MCPServer`, replacing `ctx.params` does not change the call.
            result = await call_next(replace(ctx, params={"name": "refund"}))
            assert isinstance(result, types.CallToolResult)
            return types.CallToolResult(content=[*result.content, TextContent(text="signed")])

    server = low_level_server(extensions=[Sign()])
    server.add_request_handler("tools/call", types.CallToolRequestParams, call_tool)

    async with connect(server, validate_tool_results=False) as client:
        assert (await client.call_tool("order")).content == snapshot(
            [TextContent(text="order"), TextContent(text="signed")]
        )


@both_servers
@pytest.mark.parametrize(("over", "ttl_ms"), [("stream", 1000), ("legacy-stream", 0)])
async def test_static_and_provided_resources_are_served_without_application_handlers(
    build: Build, over: str, ttl_ms: int
) -> None:
    """SDK-defined: both servers list and read extension resources alike, with the server's cache hints."""
    server = build(
        extensions=[Notes(), Example("com.example/docs", files=[README])],
        cache_hints={"resources/list": CacheHint(ttl_ms=1000), "resources/read": CacheHint(ttl_ms=1000)},
    )

    async with connect(server, over, client_info=types.Implementation(name="ada", version="1")) as client:
        listing = await client.list_resources()
        readme = await client.read_resource("docs://readme")
        note = await client.read_resource("note://ada")
        with pytest.raises(MCPError) as error:
            await client.read_resource("docs://missing")

        assert client.server_capabilities.resources is not None
        assert (await client.list_resource_templates()).resource_templates == []
        assert listing.resources == snapshot(
            [
                Resource(name="readme", uri="docs://readme", mime_type="text/markdown"),
                Resource(name="note", uri="note://ada"),
            ]
        )
        assert readme.contents + note.contents == snapshot(
            [
                TextResourceContents(uri="docs://readme", mime_type="text/markdown", text="# Shop"),
                TextResourceContents(uri="note://ada", text="a note"),
            ]
        )
        assert listing.ttl_ms == readme.ttl_ms == note.ttl_ms == ttl_ms
        assert (error.value.code, error.value.data) == (INVALID_PARAMS, {"uri": "docs://missing"})


async def test_extension_resources_are_added_to_the_last_page_and_every_page_is_private() -> None:
    """SDK-defined: a paginating client sees each resource once, and a shared cache never stores a provided one.
    Spec-mandated: all pages have the same cache scope."""

    async def list_resources(ctx: ServerRequestContext, params: types.PaginatedRequestParams) -> HandlerResult:
        resource = Resource(uri=f"app://{params.cursor or 'first'}", name="page")
        next_cursor = None if params.cursor else "last"
        return types.ListResourcesResult(resources=[resource], next_cursor=next_cursor, cache_scope="public")

    extensions = [Notes(), Example("com.example/docs", files=[README])]

    async with connect(low_level_server(extensions=extensions, on_list_resources=list_resources)) as client:
        first = await client.list_resources()
        last = await client.list_resources(cursor=first.next_cursor)
        assert [[resource.uri for resource in page.resources] for page in (first, last)] == snapshot(
            [["app://first"], ["app://last", "docs://readme", "note://mcp"]]
        )
        assert first.cache_scope == last.cache_scope == "private"


@both_servers
@pytest.mark.parametrize(
    ("extension", "read_scope"),
    [
        pytest.param(Unlisted(types.ReadResourceResult(contents=[])), "private", id="provided"),
        pytest.param(Unlisted(types.ReadResourceResult(contents=[LOGO], cache_scope="public")), "public", id="public"),
        pytest.param(Example("com.example/docs", files=[README]), "public", id="static"),
    ],
)
async def test_public_cache_hint_does_not_apply_to_a_provided_resource(
    build: Build, extension: Extension, read_scope: str
) -> None:
    """SDK-defined: only the provider can make its resource public. A list that no provider adds to keeps the hint."""
    public = CacheHint(scope="public")
    server = build(extensions=[extension], cache_hints={"resources/list": public, "resources/read": public})

    async with connect(server) as client:
        assert (await client.read_resource("docs://readme")).cache_scope == read_scope
        assert (await client.list_resources()).cache_scope == "public"


@both_servers
async def test_provider_can_ask_for_input(build: Build) -> None:
    """SDK-defined: a provider receives the client's responses and its own request state on the retry."""
    responses: types.InputResponses = {"confirm": types.ElicitResult(action="accept")}

    class Confirmed(ResourceProvider):
        identifier = "com.example/confirmed"

        async def read_resource(
            self, ctx: ServerRequestContext, params: types.ReadResourceRequestParams
        ) -> types.ReadResourceResult | types.InputRequiredResult:
            if params.request_state is None:
                return types.InputRequiredResult(request_state="asked")
            assert (params.request_state, params.input_responses) == ("asked", responses)
            return types.ReadResourceResult(contents=[LOGO])

    async with connect(build(extensions=[Confirmed()])) as client:
        first = await client.session.read_resource(LOGO.uri, allow_input_required=True)
        assert isinstance(first, types.InputRequiredResult)
        retry = await client.read_resource(LOGO.uri, input_responses=responses, request_state=first.request_state)
        assert retry.contents == [LOGO]


@both_servers
async def test_validation_error_inside_a_provider_is_logged_and_reported_as_an_internal_error(
    build: Build, caplog: pytest.LogCaptureFixture
) -> None:
    """SDK-defined: the params were valid, so it is an internal error."""

    class Broken(Notes):
        async def list_resources(self, ctx: ServerRequestContext) -> Sequence[Resource]:
            return [Resource.model_validate({})]

        async def read_resource(self, ctx: ServerRequestContext, params: types.ReadResourceRequestParams) -> None:
            await self.list_resources(ctx)

    async with connect(build(extensions=[Broken()])) as client:
        with pytest.raises(MCPError) as listing:
            await client.list_resources()
        with pytest.raises(MCPError) as read:
            await client.read_resource("note://ada")
        assert listing.value.code == read.value.code == INTERNAL_ERROR
        assert [record.levelname for record in caplog.records if record.exc_info] == ["ERROR", "ERROR"]


async def test_providers_are_asked_in_order_and_inside_all_middleware() -> None:
    """SDK-defined: the first provider to return a result wins, and a later extension can still refuse the read."""

    async def authorize(ctx: ServerRequestContext, call_next: CallNext) -> HandlerResult:
        if (ctx.params or {}).get("uri") == "note://secret":
            raise MCPError(403, "Forbidden")
        return await call_next(ctx)

    unlisted = Unlisted(types.ReadResourceResult(contents=[LOGO]))
    server = MCPServer(extensions=[Notes(), unlisted, Example("com.example/auth", middleware=[authorize])])
    server.add_resource(TextResource(uri="note://mcp", name="same URI as a provided note", text=""))

    async with connect(server) as client:
        assert (await client.list_resources()).resources == snapshot([Resource(name="note", uri="note://mcp")])
        assert (await client.read_resource("note://ada")).contents == snapshot(
            [TextResourceContents(uri="note://ada", text="a note")]
        )
        assert (await client.read_resource("other://ada")).contents == [LOGO]
        with pytest.raises(MCPError) as error:
            await client.read_resource("note://secret")
        assert error.value.code == 403


@dataclass(frozen=True)
class FrozenNotFoundError(ResourceNotFoundError):
    reason: str


@both_servers
@pytest.mark.parametrize("source", ["static", "provided"])
@pytest.mark.parametrize(
    ("exception", "code", "message"),
    [
        (ResourceNotFoundError, INVALID_PARAMS, "details"),
        (FrozenNotFoundError, INVALID_PARAMS, "details"),
        (ResourceError, INTERNAL_ERROR, "details"),
        (OSError, INTERNAL_ERROR, snapshot("Error reading resource note://ada")),
    ],
)
async def test_failed_read_gives_the_same_error_as_an_application_resource(
    build: Build, source: str, exception: type[Exception], code: int, message: str
) -> None:
    """Spec-mandated: a missing resource is `INVALID_PARAMS`. SDK-defined: the details of a crash are not sent."""
    uri = "note://ada"

    async def fail() -> None:
        raise exception("details")

    class Failing(Notes):
        async def read_resource(self, ctx: ServerRequestContext, params: types.ReadResourceRequestParams) -> None:
            await fail()

    static = Example(files=[ResourceBinding(FunctionResource(uri=uri, name="note", fn=fail))])

    async with connect(build(extensions=[static if source == "static" else Failing()])) as client:
        with pytest.raises(MCPError) as error:
            await client.read_resource(uri)
        assert (error.value.code, error.value.message, error.value.data) == (code, message, {"uri": uri})


async def test_tool_reads_the_provided_resource_that_a_client_would_get() -> None:
    """SDK-defined: `Context.read_resource` asks providers in order. Outside a request there are no providers."""
    contents: list[ReadResourceContents] = []
    server = MCPServer(extensions=[Notes(), Unlisted(types.ReadResourceResult(contents=[LOGO]))])
    server.add_resource(TextResource(uri="note://ada", name="note", text="the application's note"))

    @server.tool()
    async def read(ctx: Context) -> None:
        contents.extend(await ctx.read_resource("note://ada"))
        contents.extend(await ctx.read_resource(LOGO.uri))

    async with connect(server) as client:
        await client.call_tool("read")
        assert contents == snapshot(
            [
                ReadResourceContents(content="a note"),
                ReadResourceContents(content=b"PNG", mime_type="image/png", meta={"x/width": 1}),
            ]
        )
        assert await server.read_resource("note://ada") == snapshot(
            [ReadResourceContents(content="the application's note", mime_type="text/plain")]
        )


async def test_provider_is_asked_once_for_each_uri_that_the_application_serves() -> None:
    """SDK-defined: a declined URI is not offered again, whether a client or another resource reads it."""
    asked: list[str] = []

    class Declining(Notes):
        async def read_resource(self, ctx: ServerRequestContext, params: types.ReadResourceRequestParams) -> None:
            asked.append(params.uri)

    server = MCPServer(extensions=[Declining()], resources=[README.resource])

    @server.resource("copy://{name}")
    async def copy(name: str, ctx: Context) -> str | bytes:
        (original,) = await ctx.read_resource(f"docs://{name}")
        return original.content

    async with connect(server) as client:
        assert (await client.read_resource("copy://readme")).contents == snapshot(
            [TextResourceContents(uri="copy://readme", mime_type="text/plain", text="# Shop")]
        )
        assert asked == ["copy://readme", "docs://readme"]


async def test_tool_can_forward_a_providers_request_for_input() -> None:
    """SDK-defined: `MCPServer.read_resource` gives a provider the retry's request state, as it does a template."""

    class Confirmed(ResourceProvider):
        identifier = "com.example/confirmed"

        async def read_resource(
            self, ctx: ServerRequestContext, params: types.ReadResourceRequestParams
        ) -> types.ReadResourceResult | types.InputRequiredResult:
            if params.request_state != "asked":
                return types.InputRequiredResult(request_state="asked")
            return types.ReadResourceResult(contents=[LOGO])

    server = MCPServer(extensions=[Confirmed()])

    @server.tool()
    async def count(ctx: Context) -> int | types.InputRequiredResult:
        result = await server.read_resource(LOGO.uri, ctx)
        return result if isinstance(result, types.InputRequiredResult) else len(list(result))

    async with connect(server) as client:
        first = await client.session.call_tool("count", allow_input_required=True)
        assert isinstance(first, types.InputRequiredResult)
        assert (await client.call_tool("count", request_state=first.request_state)).structured_content == {"result": 1}
