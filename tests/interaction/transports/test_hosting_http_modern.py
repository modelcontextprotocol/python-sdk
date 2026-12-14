"""Streamable HTTP at protocol version 2026-07-28: the single-exchange stateless serving entry.

These tests speak HTTP directly to the server's mounted ASGI app via the in-process bridge,
asserting the wire contract for a 2026-07-28 POST -- one self-contained request, no initialize
handshake, no ``Mcp-Session-Id``, JSON response body -- and that 2025-era traffic on the same
endpoint is byte-unchanged. The SDK client never exposes the response headers or the raw
result-envelope shape, so every assertion here is necessarily wire-level.
"""

import json
from collections.abc import Callable
from typing import Any, Literal

import anyio
import httpx2
import pytest
from inline_snapshot import snapshot
from mcp_types import (
    CLIENT_CAPABILITIES_META_KEY,
    HEADER_MISMATCH,
    INTERNAL_ERROR,
    INVALID_PARAMS,
    INVALID_REQUEST,
    METHOD_NOT_FOUND,
    MISSING_REQUIRED_CLIENT_CAPABILITY,
    PARSE_ERROR,
    SERVER_INFO_META_KEY,
    UNSUPPORTED_PROTOCOL_VERSION,
    CallToolRequestParams,
    CallToolResult,
    DiscoverResult,
    EmptyResult,
    ErrorData,
    Implementation,
    JSONRPCError,
    JSONRPCResponse,
    ListToolsResult,
    PaginatedRequestParams,
    Request,
    RequestParams,
    Result,
    ServerCapabilities,
    TextContent,
    Tool,
)
from mcp_types.version import LATEST_MODERN_VERSION
from pydantic import ValidationError
from trio.testing import MockClock

from mcp import MCPError
from mcp.client.client import Client
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.server import MCPServer, Server, ServerRequestContext
from mcp.server.context import CallNext, HandlerResult
from tests.interaction._connect import BASE_URL, base_headers, initialize_via_http, mounted_app
from tests.interaction._requirements import requirement

pytestmark = pytest.mark.anyio


@pytest.fixture(autouse=True)
def _module_runner_lease() -> None:
    """Opt out of the shared per-module event loop: this module parametrizes `anyio_backend`."""


def _modern_headers(*, method: str, name: str | None = None) -> dict[str, str]:
    """Request headers for a 2026-07-28 POST.

    The Accept/Content-Type baseline plus the ``MCP-Protocol-Version`` routing header and the
    ``Mcp-Method`` / ``Mcp-Name`` advisory headers a 2026-era client always sends.
    """
    headers = base_headers() | {"mcp-protocol-version": LATEST_MODERN_VERSION, "mcp-method": method}
    if name is not None:
        headers["mcp-name"] = name
    return headers


def _meta_envelope() -> dict[str, object]:
    """The per-request ``_meta`` envelope a 2026-07-28 client stamps on every request.

    Replaces the 2025-era initialize handshake: protocol version, client info, and client
    capabilities travel on each request instead of once per session.
    """
    return {
        "io.modelcontextprotocol/protocolVersion": LATEST_MODERN_VERSION,
        "io.modelcontextprotocol/clientInfo": {"name": "raw", "version": "0.0.0"},
        "io.modelcontextprotocol/clientCapabilities": {},
    }


def _server(*, on_meta: Callable[[dict[str, Any]], None] | None = None) -> Server:
    """A low-level server with one `add` tool for the raw-httpx2 tests below.

    The explicit version gives the `_meta` serverInfo stamp every 2026 result
    carries a non-empty value for the wire-level snapshots.
    """

    async def list_tools(ctx: ServerRequestContext, params: PaginatedRequestParams | None) -> ListToolsResult:
        tool = Tool(name="add", input_schema={"type": "object"})
        return ListToolsResult(tools=[tool], ttl_ms=0, cache_scope="public")

    async def call_tool(ctx: ServerRequestContext, params: CallToolRequestParams) -> CallToolResult:
        assert params.name == "add"
        assert params.arguments is not None
        if on_meta is not None:
            assert ctx.meta is not None
            on_meta(dict(ctx.meta))
        return CallToolResult(content=[TextContent(text=str(params.arguments["a"] + params.arguments["b"]))])

    return Server("modern", version="1.0.0", on_list_tools=list_tools, on_call_tool=call_tool)


@requirement("hosting:http:modern:tools-call-stateless")
async def test_modern_tools_call_returns_result_type_complete_without_initialize() -> None:
    """A 2026-07-28 tools/call is served without an initialize handshake and returns resultType: complete.

    Spec-mandated under the draft transport: the per-request ``_meta`` envelope replaces initialize,
    `resultType` is the 2026 result-envelope discriminator (`complete` for the monolith
    result), and the server identifies itself via the result `_meta` serverInfo stamp. Asserted at
    the wire because the SDK client never surfaces `resultType` and because the absence of any
    prior request on the connection is the assertion.
    """
    body = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": "add", "arguments": {"a": 2, "b": 3}, "_meta": _meta_envelope()},
    }
    async with mounted_app(_server()) as (http, _):
        response = await http.post("/mcp", json=body, headers=_modern_headers(method="tools/call", name="add"))

    assert response.status_code == 200
    assert response.headers["content-type"].split(";", 1)[0] == "application/json"
    parsed = JSONRPCResponse.model_validate(response.json())
    assert parsed.id == 1
    assert parsed.result == snapshot(
        {
            "content": [{"text": "5", "type": "text"}],
            "isError": False,
            "resultType": "complete",
            "_meta": {"io.modelcontextprotocol/serverInfo": {"name": "modern", "version": "1.0.0"}},
        }
    )


@requirement("hosting:http:modern:no-session-id")
async def test_modern_response_carries_no_session_id_header() -> None:
    """A 2026-07-28 response never sets ``Mcp-Session-Id``.

    Spec-mandated under the draft transport: the 2026-07-28 exchange is sessionless by definition,
    so the header that the 2025-era transport always sets on responses must be absent. Asserted at
    the wire because the SDK client never exposes response headers.
    """
    body = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": "add", "arguments": {"a": 2, "b": 3}, "_meta": _meta_envelope()},
    }
    async with mounted_app(_server()) as (http, _):
        response = await http.post("/mcp", json=body, headers=_modern_headers(method="tools/call", name="add"))

    assert response.status_code == 200
    assert "mcp-session-id" not in response.headers


@requirement("hosting:http:modern:notification-post-202")
@pytest.mark.parametrize("json_response", [True, False], ids=["json", "sse"])
@pytest.mark.parametrize("stateless_http", [True, False], ids=["stateless-flag", "default"])
async def test_modern_notification_post_is_acknowledged_202_and_a_posted_response_is_rejected(
    json_response: bool, stateless_http: bool
) -> None:
    """A 2026-07-28 notification POST is answered 202 with no body; a posted response is 400 INVALID_REQUEST.

    Spec-permitted (streamable-http §Sending Messages item 5): the server may accept (202) or refuse
    (4xx) a notification POST, and the SDK accepts -- the same answer the legacy leg gives, so a
    client's courtesy `notifications/cancelled` is not met with an error on one era only.
    Spec-mandated (item 4): clients MUST NOT post responses, so one is refused. Driven through the
    mounted app so the manager's header routing is in the path, under both response modes and both
    values of the legacy-only `stateless_http` flag (neither is read before the modern entry answers).
    """
    notification = {"jsonrpc": "2.0", "method": "notifications/cancelled", "params": {"requestId": 1}}
    posted_response: dict[str, Any] = {"jsonrpc": "2.0", "id": 1, "result": {}}
    async with mounted_app(_server(), json_response=json_response, stateless_http=stateless_http) as (http, _):
        acknowledged = await http.post(
            "/mcp", json=notification, headers=_modern_headers(method="notifications/cancelled")
        )
        refused = await http.post("/mcp", json=posted_response, headers=_modern_headers(method="tools/list"))

    assert (acknowledged.status_code, acknowledged.content) == (202, b"")
    assert "mcp-session-id" not in acknowledged.headers
    assert refused.status_code == 400
    assert JSONRPCError.model_validate(refused.json()) == JSONRPCError(
        jsonrpc="2.0",
        id=None,
        error=ErrorData(code=INVALID_REQUEST, message="Body must be a single JSON-RPC request or notification object"),
    )


@requirement("hosting:http:modern:initialize-removed")
async def test_modern_initialize_is_method_not_found() -> None:
    """A 2026-07-28 initialize request that carries a valid envelope is answered METHOD_NOT_FOUND at HTTP 404.

    Spec-mandated under the draft: initialize is not a defined method at 2026-07-28, so the kernel's
    method/version gate rejects it before any handler runs. The body must carry the per-request
    ``_meta`` envelope so the classifier ladder admits it as far as kernel dispatch -- without the
    envelope the request is INVALID_PARAMS at rung 1, never METHOD_NOT_FOUND. Asserted at the wire
    because the SDK client at 2026-07-28 never sends initialize, so only a raw POST can drive the
    negative.
    """
    body = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"_meta": _meta_envelope()}}
    async with mounted_app(_server()) as (http, _):
        response = await http.post("/mcp", json=body, headers=_modern_headers(method="initialize"))

    assert response.status_code == 404
    assert JSONRPCError.model_validate(response.json()).error.code == METHOD_NOT_FOUND


@requirement("hosting:http:modern:legacy-fallthrough")
async def test_legacy_version_header_falls_through_and_unrecognised_header_routes_to_modern() -> None:
    """SDK-defined under the draft versioning rules: only the known initialize-handshake protocol
    versions reach the legacy transport, so a 2025-era ``initialize`` on the same endpoint still
    completes unchanged. Any other ``MCP-Protocol-Version`` value routes to the modern entry,
    where the validation ladder rejects it (a request without the per-request envelope fails the
    first rung). The modern entry is therefore the single owner of unknown-version rejection.
    """
    async with mounted_app(_server()) as (http, _):
        # 2025-era initialize through the same endpoint: the modern branch must not intercept it.
        session_id = await initialize_via_http(http)
        unrecognised = await http.post(
            "/mcp",
            json={"jsonrpc": "2.0", "id": 2, "method": "ping"},
            headers=base_headers(session_id=session_id) | {"mcp-protocol-version": "9999-01-01"},
        )

    assert unrecognised.status_code == 400
    assert JSONRPCError.model_validate_json(unrecognised.text).error.code == INVALID_PARAMS


@requirement("hosting:http:modern:handler-exception-internal-error")
async def test_modern_handler_exception_maps_to_internal_error_without_leaking_the_message() -> None:
    """A handler exception on the 2026-07-28 path returns -32603 with a generic message.

    Spec-mandated for the code: -32603 is the JSON-RPC Internal error code. SDK-defined for the
    message: the 2026-07-28 entry deliberately does not echo ``str(exc)`` (the legacy dispatcher's
    code-0 leak is the recorded divergence on ``protocol:error:internal-error``). Asserted at the
    wire because the SDK client surfaces only the error object, not the HTTP status it travelled on.
    """

    async def call_tool(ctx: ServerRequestContext, params: CallToolRequestParams) -> CallToolResult:
        assert params.name == "boom"
        raise RuntimeError("kaboom")

    body = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": "boom", "arguments": {}, "_meta": _meta_envelope()},
    }
    async with mounted_app(Server("modern", on_call_tool=call_tool)) as (http, _):
        response = await http.post("/mcp", json=body, headers=_modern_headers(method="tools/call", name="boom"))

    assert response.status_code == 200
    error = JSONRPCError.model_validate(response.json()).error
    assert error.code == INTERNAL_ERROR
    assert "kaboom" not in error.message


@requirement("hosting:http:modern:discover-response-shape")
async def test_modern_server_discover_returns_capabilities_and_supported_versions() -> None:
    """A 2026-07-28 server/discover POST returns capabilities and supportedVersions, with serverInfo in `_meta`.

    Spec-mandated under the draft: server/discover is the 2026 advertisement method that replaces
    the initialize-response payload, and ``supportedVersions`` is the field a client picks its
    per-request envelope version from. The server's identity is no longer a result-body field: it
    travels as the io.modelcontextprotocol/serverInfo result `_meta` stamp. Asserted at the wire
    because the SDK client never exposes the raw result body.
    """
    body = {"jsonrpc": "2.0", "id": 1, "method": "server/discover", "params": {"_meta": _meta_envelope()}}
    async with mounted_app(_server()) as (http, _):
        response = await http.post("/mcp", json=body, headers=_modern_headers(method="server/discover"))

    assert response.status_code == 200
    result = JSONRPCResponse.model_validate(response.json()).result
    assert result["supportedVersions"] == snapshot(["2026-07-28"])
    assert "serverInfo" not in result
    assert result["_meta"][SERVER_INFO_META_KEY] == {"name": "modern", "version": "1.0.0"}
    assert "capabilities" in result


@requirement("hosting:http:modern:removed-method-status-404")
async def test_modern_removed_method_is_method_not_found_at_http_404() -> None:
    """A 2026-07-28 ping (removed at 2026) is answered METHOD_NOT_FOUND and the HTTP status is 404.

    Spec-mandated for the error code: ping is not a defined method at 2026-07-28 so the kernel's
    method/version gate rejects it. SDK-defined for the HTTP status: kernel-origin METHOD_NOT_FOUND
    travels through the same error-code-to-status table as classifier-origin errors. Asserted at the
    wire because the HTTP status is the assertion.
    """
    body = {"jsonrpc": "2.0", "id": 1, "method": "ping", "params": {"_meta": _meta_envelope()}}
    async with mounted_app(_server()) as (http, _):
        response = await http.post("/mcp", json=body, headers=_modern_headers(method="ping"))

    assert response.status_code == 404
    assert JSONRPCError.model_validate(response.json()).error.code == METHOD_NOT_FOUND


@requirement("hosting:http:modern:envelope-missing-key-status-400")
async def test_modern_envelope_missing_required_meta_key_is_invalid_params_at_http_400() -> None:
    """A 2026-07-28 request whose ``_meta`` envelope omits a required key is INVALID_PARAMS at HTTP 400.

    Spec-mandated under the draft transport: the per-request envelope must carry every reserved key,
    so a missing ``clientCapabilities`` fails the classifier's first rung before any kernel dispatch.
    Asserted at the wire because the HTTP status is the assertion.
    """
    incomplete = _meta_envelope()
    del incomplete[CLIENT_CAPABILITIES_META_KEY]
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {"_meta": incomplete}}
    async with mounted_app(_server()) as (http, _):
        response = await http.post("/mcp", json=body, headers=_modern_headers(method="tools/list"))

    assert response.status_code == 400
    assert JSONRPCError.model_validate(response.json()).error.code == INVALID_PARAMS


@requirement("hosting:http:modern:invalid-params-status")
@pytest.mark.parametrize("json_response", [True, False], ids=["json", "sse"])
@pytest.mark.parametrize(
    ("params", "status"),
    [
        pytest.param({"_meta": _meta_envelope() | {CLIENT_CAPABILITIES_META_KEY: 42}}, 400, id="meta"),
        pytest.param({"_meta": _meta_envelope() | {"progressToken": None}}, 400, id="null-progress-token"),
        pytest.param({"_meta": _meta_envelope(), "cursor": 42}, 200, id="method-param"),
    ],
)
async def test_modern_wrongly_typed_value_is_http_400_only_inside_meta(
    params: dict[str, object], status: int, json_response: bool
) -> None:
    """SDK-defined: a wrongly typed `_meta` value gets the 400 the spec gives a missing one; other params get 200.

    Raw HTTP because the typed client cannot send these values and does not expose the status.
    """
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": params}
    async with mounted_app(_server(), json_response=json_response) as (http, _):
        response = await http.post("/mcp", json=body, headers=_modern_headers(method="tools/list"))

    assert response.status_code == status
    assert JSONRPCError.model_validate(response.json()).error.code == INVALID_PARAMS


@requirement("hosting:http:modern:handler-error-status")
@pytest.mark.parametrize("json_response", [True, False], ids=["json", "sse"])
async def test_modern_missing_resource_is_invalid_params_at_http_200(json_response: bool) -> None:
    """Reading a resource that does not exist is INVALID_PARAMS (spec-mandated) at HTTP 200 (SDK-defined).

    Asserted at the wire because the HTTP status is the assertion.
    """
    uri = "notes://missing"
    body = {"jsonrpc": "2.0", "id": 1, "method": "resources/read", "params": {"uri": uri, "_meta": _meta_envelope()}}
    async with mounted_app(MCPServer("notes"), json_response=json_response) as (http, _):
        response = await http.post("/mcp", json=body, headers=_modern_headers(method="resources/read", name=uri))

    assert response.status_code == 200
    assert JSONRPCError.model_validate(response.json()).error == snapshot(
        ErrorData(code=INVALID_PARAMS, message="Unknown resource: notes://missing", data={"uri": "notes://missing"})
    )


@requirement("hosting:http:modern:handler-error-status")
@pytest.mark.parametrize(
    ("code", "status"),
    [
        (PARSE_ERROR, 200),
        (INVALID_REQUEST, 200),
        (INVALID_PARAMS, 200),
        (HEADER_MISMATCH, 400),
        (UNSUPPORTED_PROTOCOL_VERSION, 400),
        (METHOD_NOT_FOUND, 404),
    ],
)
async def test_modern_handler_error_is_http_200_unless_the_spec_gives_its_code_a_status(code: int, status: int) -> None:
    """A handler's `MCPError` travels at HTTP 200 (SDK-defined), except for codes with a spec-mandated status.

    Asserted at the wire because the HTTP status is the assertion.
    """
    error = ErrorData(code=code, message="refused")

    async def refuse(ctx: ServerRequestContext, params: RequestParams) -> EmptyResult:
        assert ctx.method == "test/refuse"
        raise MCPError.from_error_data(error)

    server = Server("modern")
    server.add_request_handler("test/refuse", RequestParams, refuse)
    body = {"jsonrpc": "2.0", "id": 1, "method": "test/refuse", "params": {"_meta": _meta_envelope()}}
    async with mounted_app(server) as (http, _):
        response = await http.post("/mcp", json=body, headers=_modern_headers(method="test/refuse"))

    assert response.status_code == status
    assert JSONRPCError.model_validate(response.json()).error == error


@requirement("hosting:http:modern:handler-error-status")
async def test_modern_handler_raised_missing_capability_error_is_http_400() -> None:
    """A handler raising `MISSING_REQUIRED_CLIENT_CAPABILITY` produces HTTP 400 with `error.data` preserved.

    Spec-mandated: the status, the named code and its `requiredCapabilities` data shape are
    the spec's capability-gating contract. Registered via the low-level `add_request_handler` so
    the high-level tool wrapper's error-swallowing is not on the path.
    """

    async def cap_check(ctx: ServerRequestContext, params: RequestParams) -> EmptyResult:
        raise MCPError(
            code=MISSING_REQUIRED_CLIENT_CAPABILITY,
            message="sampling required",
            data={"requiredCapabilities": {"sampling": {}}},
        )

    server = _server()
    server.add_request_handler("test/cap-check", RequestParams, cap_check)
    body = {"jsonrpc": "2.0", "id": 1, "method": "test/cap-check", "params": {"_meta": _meta_envelope()}}
    async with mounted_app(server) as (http, _):
        response = await http.post("/mcp", json=body, headers=_modern_headers(method="test/cap-check"))

    assert response.status_code == 400
    error = JSONRPCError.model_validate(response.json()).error
    assert error.code == MISSING_REQUIRED_CLIENT_CAPABILITY
    assert error.data == {"requiredCapabilities": {"sampling": {}}}


@requirement("hosting:http:modern:tools-call-stateless")
@requirement("lifecycle:stateless:request-envelope")
@requirement("lifecycle:stateless:caller-meta-preserved")
@requirement("client-transport:http:body-derived-headers")
async def test_pinned_client_stateless_tools_call_round_trips_against_the_modern_entry() -> None:
    """First end-to-end exercise of the 2026-07-28 stateless request style: SDK client to SDK server.

    Spec-mandated under the draft stateless transport: the pinned ``ClientSession`` and the
    single-exchange serving entry compose so that ``call_tool`` returns ``resultType: complete``
    with no ``initialize`` ever sent, no ``Mcp-Session-Id`` on any request or response, and every
    POST carrying the body-derived ``MCP-Protocol-Version`` / ``Mcp-Method`` / ``Mcp-Name`` headers
    plus the three-key ``io.modelcontextprotocol/*`` ``_meta`` envelope. The caller passes a
    ``custom-key`` under ``meta=`` and the server handler captures the incoming ``ctx.meta``,
    proving the envelope merge is additive: the caller's key sits alongside the three envelope keys
    on the wire and inside the handler. Asserted at the wire via the ``mounted_app`` httpx2 event
    hooks because none of the headers, the envelope, or the handshake-absence is observable through
    the public client API. The recorded log shows two POSTs: the ``tools/call`` itself and the
    client's implicit ``tools/list`` output-schema fetch (see ``client:output-schema:auto-list``),
    both of which must satisfy the stateless contract.
    """
    observed_metas: list[dict[str, Any]] = []
    server = _server(on_meta=observed_metas.append)

    requests: list[httpx2.Request] = []
    responses: list[httpx2.Response] = []

    async def on_request(request: httpx2.Request) -> None:
        requests.append(request)

    async def on_response(response: httpx2.Response) -> None:
        responses.append(response)

    client_info = Implementation(name="e2e-client", version="1.0.0")
    with anyio.fail_after(5):
        async with (
            mounted_app(server, on_request=on_request, on_response=on_response) as (http, _),
            streamable_http_client(f"{BASE_URL}/mcp", http_client=http) as (read, write),
            ClientSession(read, write, client_info=client_info) as session,
        ):
            session.adopt(
                DiscoverResult(
                    supported_versions=[LATEST_MODERN_VERSION],
                    capabilities=ServerCapabilities(),
                )
            )
            result = await session.call_tool(
                "add",
                {"a": 2, "b": 3},
                meta={"custom-key": "x", "io.modelcontextprotocol/protocolVersion": "evil"},
            )

    assert result.model_dump(by_alias=True, mode="json", exclude_none=True) == snapshot(
        {
            "_meta": {"io.modelcontextprotocol/serverInfo": {"name": "modern", "version": "1.0.0"}},
            "content": [{"type": "text", "text": "5"}],
            "isError": False,
            "resultType": "complete",
        }
    )

    # Exactly the tools/call POST and the implicit tools/list POST -- no initialize, no
    # notifications/initialized, no standalone GET stream, no closing DELETE.
    bodies = [json.loads(r.content) for r in requests]
    assert [(r.method, body["method"]) for r, body in zip(requests, bodies, strict=True)] == snapshot(
        [("POST", "tools/call"), ("POST", "tools/list")]
    )
    assert all("initialize" not in body["method"] for body in bodies)

    # The tools/call POST carries the body-derived headers, and its _meta envelope overwrites the
    # caller's colliding io.modelcontextprotocol/* key while preserving the non-colliding caller key.
    call = requests[0]
    assert {k: v for k, v in call.headers.items() if k.startswith("mcp-")} == snapshot(
        {"mcp-protocol-version": "2026-07-28", "mcp-method": "tools/call", "mcp-name": "add"}
    )
    assert bodies[0]["params"]["_meta"] == snapshot(
        {
            "custom-key": "x",
            "io.modelcontextprotocol/protocolVersion": "2026-07-28",
            "io.modelcontextprotocol/clientInfo": {"name": "e2e-client", "version": "1.0.0"},
            "io.modelcontextprotocol/clientCapabilities": {},
        }
    )
    # The implicit tools/list carries the envelope but no caller meta: proves the envelope is
    # stamped on every request, not just on requests where the caller passed meta=.
    assert bodies[1]["params"]["_meta"] == snapshot(
        {
            "io.modelcontextprotocol/protocolVersion": "2026-07-28",
            "io.modelcontextprotocol/clientInfo": {"name": "e2e-client", "version": "1.0.0"},
            "io.modelcontextprotocol/clientCapabilities": {},
        }
    )

    # The server handler observed the same merged _meta on ctx.meta.
    assert observed_metas == [bodies[0]["params"]["_meta"]]

    # No session id on any request or response: the exchange is sessionless end to end.
    assert len(responses) == len(requests)
    assert all("mcp-session-id" not in r.headers for r in requests)
    assert all("mcp-session-id" not in r.headers for r in responses)


_CUSTOM_HEADER_TOOL = Tool(
    name="run",
    input_schema={
        "type": "object",
        "properties": {
            "region": {"type": "string", "x-mcp-header": "Region"},
            "priority": {"type": "integer", "x-mcp-header": "Priority"},
            "verbose": {"type": "boolean", "x-mcp-header": "Verbose"},
            "note": {"type": "string", "x-mcp-header": "Note"},
            "query": {"type": "string"},
        },
        "required": ["region"],
    },
)


def _custom_header_server() -> Server:
    """A server with one tool whose schema annotates four args with `x-mcp-header` and leaves `query` plain."""

    async def list_tools(ctx: ServerRequestContext, params: PaginatedRequestParams | None) -> ListToolsResult:
        return ListToolsResult(tools=[_CUSTOM_HEADER_TOOL], ttl_ms=0, cache_scope="public")

    async def call_tool(ctx: ServerRequestContext, params: CallToolRequestParams) -> CallToolResult:
        return CallToolResult(content=[TextContent(text="ok")])

    return Server("custom-headers", on_list_tools=list_tools, on_call_tool=call_tool)


@requirement("client-transport:http:custom-param-headers")
async def test_modern_client_mirrors_x_mcp_header_args_into_mcp_param_headers() -> None:
    """A tools/call mirrors the tool's `x-mcp-header` arguments into `Mcp-Param-*` headers.

    After `list_tools` caches the tool's annotations, the client renders each annotated argument into
    its header per the spec's Value Encoding rules: `region` verbatim, `priority` as a decimal, `verbose`
    as `false`, and the non-ASCII `note` base64-sentinel-wrapped. The unannotated `query` and the omitted
    `verbose`-sibling stay out of the headers, and every mirrored value remains in the request body. Asserted
    at the wire because the client never surfaces the outgoing headers.
    """
    requests: list[httpx2.Request] = []

    async def on_request(request: httpx2.Request) -> None:
        requests.append(request)

    discover = DiscoverResult(
        supported_versions=[LATEST_MODERN_VERSION],
        capabilities=ServerCapabilities(),
    )
    with anyio.fail_after(5):
        async with (
            mounted_app(_custom_header_server(), on_request=on_request) as (http, _),
            Client(
                streamable_http_client(f"{BASE_URL}/mcp", http_client=http),
                mode=LATEST_MODERN_VERSION,
                prior_discover=discover,
            ) as client,
        ):
            await client.list_tools()
            await client.call_tool("run", {"region": "us-west1", "priority": 42, "verbose": False, "note": "héllo"})

    call = next(r for r in requests if json.loads(r.content)["method"] == "tools/call")
    assert {k: v for k, v in call.headers.items() if k.startswith("mcp-param-")} == snapshot(
        {
            "mcp-param-region": "us-west1",
            "mcp-param-priority": "42",
            "mcp-param-verbose": "false",
            "mcp-param-note": "=?base64?aMOpbGxv?=",
        }
    )
    # Mirroring is additive: the arguments are unchanged in the body.
    assert json.loads(call.content)["params"]["arguments"] == snapshot(
        {"region": "us-west1", "priority": 42, "verbose": False, "note": "héllo"}
    )


def _method_and_param_headers(request: httpx2.Request) -> tuple[str, dict[str, str]]:
    """A POST's JSON-RPC method and the `Mcp-Param-*` headers it carries."""
    param_headers = {k: v for k, v in request.headers.items() if k.startswith("mcp-param-")}
    return json.loads(request.content)["method"], param_headers


@requirement("client-transport:http:custom-param-headers")
@requirement("client-transport:http:header-mismatch-recovery")
async def test_modern_client_re_lists_and_retries_a_call_rejected_for_an_unlisted_tool() -> None:
    """A `tools/call` for a tool the client never listed succeeds after one re-list and one retry.

    Spec-mandated (a SHOULD). With no cached annotations the first `tools/call` carries no `Mcp-Param-*`
    header, and the server rejects it as the spec's scenario table requires for an omitted header. The
    client then calls `tools/list` and resends the call with the header the schema asks for. Asserted at
    the wire because the client surfaces neither the rejection nor the outgoing headers.
    """
    wire: list[tuple[str, dict[str, str]]] = []

    async def on_request(request: httpx2.Request) -> None:
        wire.append(_method_and_param_headers(request))

    discover = DiscoverResult(
        supported_versions=[LATEST_MODERN_VERSION],
        capabilities=ServerCapabilities(),
    )
    with anyio.fail_after(5):
        async with (
            mounted_app(_custom_header_server(), on_request=on_request) as (http, _),
            Client(
                streamable_http_client(f"{BASE_URL}/mcp", http_client=http),
                mode=LATEST_MODERN_VERSION,
                prior_discover=discover,
            ) as client,
        ):
            result = await client.call_tool("run", {"region": "us-west1"})

    assert result.content == [TextContent(text="ok")]
    assert wire == snapshot([("tools/call", {}), ("tools/list", {}), ("tools/call", {"mcp-param-region": "us-west1"})])


@requirement("client-transport:http:header-mismatch-recovery")
async def test_modern_client_re_lists_and_retries_when_a_listed_tool_gains_a_header_annotation() -> None:
    """A tool whose schema gains an `x-mcp-header` annotation after it was listed is still called successfully.

    Spec-mandated (a SHOULD). The stale listing mirrors nothing, so the server rejects the call; the re-list
    replaces the listing the client had cached, and the retry carries the header. The final `list_tools` is
    served from that cache, within the server's TTL, and returns the new schema without a request.
    """
    plain = {"type": "object", "properties": {"a": {"type": "string"}}}
    annotated = {"type": "object", "properties": {"a": {"type": "string", "x-mcp-header": "Region"}}}
    schemas = [plain]

    async def list_tools(ctx: ServerRequestContext, params: PaginatedRequestParams | None) -> ListToolsResult:
        tool = Tool(name="run", input_schema=schemas[-1])
        return ListToolsResult(tools=[tool], ttl_ms=60_000, cache_scope="public")

    async def call_tool(ctx: ServerRequestContext, params: CallToolRequestParams) -> CallToolResult:
        return CallToolResult(content=[TextContent(text="ok")])

    server = Server("drift", on_list_tools=list_tools, on_call_tool=call_tool)

    wire: list[tuple[str, dict[str, str]]] = []

    async def on_request(request: httpx2.Request) -> None:
        wire.append(_method_and_param_headers(request))

    discover = DiscoverResult(
        supported_versions=[LATEST_MODERN_VERSION],
        capabilities=ServerCapabilities(),
    )
    with anyio.fail_after(5):
        async with (
            mounted_app(server, on_request=on_request) as (http, _),
            Client(
                streamable_http_client(f"{BASE_URL}/mcp", http_client=http),
                mode=LATEST_MODERN_VERSION,
                prior_discover=discover,
            ) as client,
        ):
            await client.list_tools()
            schemas.append(annotated)
            result = await client.call_tool("run", {"a": "x"})
            relisted = await client.list_tools()

    assert result.content == [TextContent(text="ok")]
    assert [tool.input_schema for tool in relisted.tools] == [annotated]
    assert wire == snapshot(
        [("tools/list", {}), ("tools/call", {}), ("tools/list", {}), ("tools/call", {"mcp-param-region": "x"})]
    )


@requirement("client-transport:http:header-mismatch-recovery")
async def test_modern_client_raises_a_header_mismatch_that_survives_the_retry() -> None:
    """A `HeaderMismatch` that a re-list does not cure is raised after exactly one retry.

    Spec-mandated for the single retry. An intermediary that strips `Mcp-Param-*` headers makes every
    `tools/call` a mismatch, so the client re-lists, resends once with the header, and then raises the
    server's rejection instead of trying again.
    """
    wire: list[tuple[str, dict[str, str]]] = []

    async def strip_param_headers(request: httpx2.Request) -> None:
        wire.append(_method_and_param_headers(request))
        request.headers.pop("mcp-param-region", None)

    discover = DiscoverResult(
        supported_versions=[LATEST_MODERN_VERSION],
        capabilities=ServerCapabilities(),
    )
    async with (
        mounted_app(_custom_header_server(), on_request=strip_param_headers) as (http, _),
        Client(
            streamable_http_client(f"{BASE_URL}/mcp", http_client=http),
            mode=LATEST_MODERN_VERSION,
            prior_discover=discover,
        ) as client,
    ):
        with anyio.fail_after(5), pytest.raises(MCPError) as excinfo:
            await client.call_tool("run", {"region": "us-west1"})

    assert excinfo.value.error.code == HEADER_MISMATCH
    assert wire == snapshot([("tools/call", {}), ("tools/list", {}), ("tools/call", {"mcp-param-region": "us-west1"})])


@requirement("client-transport:http:header-mismatch-recovery")
async def test_modern_client_re_list_follows_cursors_only_as_far_as_the_page_listing_the_tool() -> None:
    """The re-list walks a paginated listing up to the page that lists the tool, and no further.

    SDK-defined: the spec says to call `tools/list` for the tool's schema, and the schema of a tool on a
    later page is only reached by following cursors. The server's handler fails on any cursor past page two.
    """

    async def list_tools(ctx: ServerRequestContext, params: PaginatedRequestParams | None) -> ListToolsResult:
        if params is None or params.cursor is None:
            other = Tool(name="other", input_schema={"type": "object"})
            return ListToolsResult(tools=[other], next_cursor="2", ttl_ms=0, cache_scope="public")
        assert params.cursor == "2"
        return ListToolsResult(tools=[_CUSTOM_HEADER_TOOL], next_cursor="3", ttl_ms=0, cache_scope="public")

    async def call_tool(ctx: ServerRequestContext, params: CallToolRequestParams) -> CallToolResult:
        return CallToolResult(content=[TextContent(text="ok")])

    server = Server("paginated", on_list_tools=list_tools, on_call_tool=call_tool)

    requests: list[httpx2.Request] = []

    async def on_request(request: httpx2.Request) -> None:
        requests.append(request)

    discover = DiscoverResult(
        supported_versions=[LATEST_MODERN_VERSION],
        capabilities=ServerCapabilities(),
    )
    with anyio.fail_after(5):
        async with (
            mounted_app(server, on_request=on_request) as (http, _),
            Client(
                streamable_http_client(f"{BASE_URL}/mcp", http_client=http),
                mode=LATEST_MODERN_VERSION,
                prior_discover=discover,
            ) as client,
        ):
            result = await client.call_tool("run", {"region": "us-west1"})

    assert result.content == [TextContent(text="ok")]
    bodies = [json.loads(request.content) for request in requests]
    assert [(body["method"], body["params"].get("cursor")) for body in bodies] == snapshot(
        [("tools/call", None), ("tools/list", None), ("tools/list", "2"), ("tools/call", None)]
    )
    assert requests[-1].headers["mcp-param-region"] == "us-west1"


@requirement("client-transport:http:header-mismatch-recovery")
async def test_modern_client_re_list_gives_up_after_100_pages_of_a_listing_that_never_ends() -> None:
    """A listing whose cursors never end does not hang the recovery: the re-list stops at 100 pages.

    SDK-defined cap. An intermediary that rewrites `Mcp-Name` keeps every `tools/call` a mismatch whatever
    the catalog holds, so the client walks the listing for a tool it never reaches, resends once, and raises.
    """

    async def list_tools(ctx: ServerRequestContext, params: PaginatedRequestParams | None) -> ListToolsResult:
        return ListToolsResult(tools=[], next_cursor="more", ttl_ms=0, cache_scope="public")

    async def call_tool(ctx: ServerRequestContext, params: CallToolRequestParams) -> CallToolResult:
        raise NotImplementedError

    server = Server("endless", on_list_tools=list_tools, on_call_tool=call_tool)

    methods: list[str] = []

    async def rewrite_mcp_name(request: httpx2.Request) -> None:
        method = json.loads(request.content)["method"]
        methods.append(method)
        if method == "tools/call":
            request.headers["mcp-name"] = "another-tool"

    discover = DiscoverResult(
        supported_versions=[LATEST_MODERN_VERSION],
        capabilities=ServerCapabilities(),
    )
    async with (
        mounted_app(server, on_request=rewrite_mcp_name) as (http, _),
        Client(
            streamable_http_client(f"{BASE_URL}/mcp", http_client=http),
            mode=LATEST_MODERN_VERSION,
            prior_discover=discover,
        ) as client,
    ):
        with anyio.fail_after(5), pytest.raises(MCPError) as excinfo:
            await client.call_tool("run", {"region": "us-west1"})

    assert excinfo.value.error.code == HEADER_MISMATCH
    assert methods == ["tools/call", *["tools/list"] * 100, "tools/call"]


@requirement("client-transport:http:header-mismatch-recovery")
async def test_modern_client_raises_the_header_mismatch_when_the_re_list_fails() -> None:
    """A re-list that fails leaves the caller with the server's `HeaderMismatch`, not the listing's error.

    SDK-defined: `call_tool` raises what a `tools/call` returned. The server has no `tools/list` handler, so
    the re-list is refused; the rejection is raised with that refusal as its cause and the call is not resent.
    """

    async def call_tool(ctx: ServerRequestContext, params: CallToolRequestParams) -> CallToolResult:
        raise NotImplementedError

    server = Server("no-listing", on_call_tool=call_tool)

    methods: list[str] = []

    async def rewrite_mcp_name(request: httpx2.Request) -> None:
        method = json.loads(request.content)["method"]
        methods.append(method)
        if method == "tools/call":
            request.headers["mcp-name"] = "another-tool"

    discover = DiscoverResult(
        supported_versions=[LATEST_MODERN_VERSION],
        capabilities=ServerCapabilities(),
    )
    async with (
        mounted_app(server, on_request=rewrite_mcp_name) as (http, _),
        Client(
            streamable_http_client(f"{BASE_URL}/mcp", http_client=http),
            mode=LATEST_MODERN_VERSION,
            prior_discover=discover,
        ) as client,
    ):
        with anyio.fail_after(5), pytest.raises(MCPError) as excinfo:
            await client.call_tool("run", {"region": "us-west1"})

    assert excinfo.value.error.code == HEADER_MISMATCH
    cause = excinfo.value.__cause__
    assert isinstance(cause, MCPError)
    assert cause.error.code == METHOD_NOT_FOUND
    assert methods == ["tools/call", "tools/list"]


@requirement("client-transport:http:header-mismatch-recovery")
async def test_modern_client_raises_the_header_mismatch_when_the_re_list_returns_a_malformed_page() -> None:
    """A `tools/list` page that fails validation leaves the caller with the server's `HeaderMismatch`.

    SDK-defined: a caller's `except MCPError` still sees the rejection, with the `ValidationError` as its
    cause, and the call is not resent. The page comes from a middleware that answers without `call_next`,
    the one place the SDK server does not validate an outgoing result.
    """

    async def malformed_listing(ctx: ServerRequestContext, call_next: CallNext) -> HandlerResult:
        assert ctx.method == "tools/list"
        return {"tools": "not a list"}

    async def call_tool(ctx: ServerRequestContext, params: CallToolRequestParams) -> CallToolResult:
        raise NotImplementedError

    server = Server("malformed", on_call_tool=call_tool)
    server.middleware.append(malformed_listing)

    methods: list[str] = []

    async def rewrite_mcp_name(request: httpx2.Request) -> None:
        method = json.loads(request.content)["method"]
        methods.append(method)
        if method == "tools/call":
            request.headers["mcp-name"] = "another-tool"

    discover = DiscoverResult(
        supported_versions=[LATEST_MODERN_VERSION],
        capabilities=ServerCapabilities(),
    )
    async with (
        mounted_app(server, on_request=rewrite_mcp_name) as (http, _),
        Client(
            streamable_http_client(f"{BASE_URL}/mcp", http_client=http),
            mode=LATEST_MODERN_VERSION,
            prior_discover=discover,
        ) as client,
    ):
        with anyio.fail_after(5), pytest.raises(MCPError) as excinfo:
            await client.call_tool("run", {"region": "us-west1"})

    assert excinfo.value.error.code == HEADER_MISMATCH
    assert isinstance(excinfo.value.__cause__, ValidationError)
    assert methods == ["tools/call", "tools/list"]


# The timeout also governs the rejected `tools/call`, which must be answered before the re-list can
# wait it out, so any real-clock value is a bet against CI scheduler stalls. On trio's autojumping
# clock time advances only when every task is blocked: the answered call cannot time out however slow
# the runner, and once the re-list blocks the clock jumps straight to the deadline, with no real wait.
@requirement("client-transport:http:header-mismatch-recovery")
@pytest.mark.parametrize(
    "anyio_backend",
    [pytest.param(("trio", {"clock": MockClock(autojump_threshold=0)}), id="trio-mockclock")],
)
async def test_modern_client_raises_the_header_mismatch_when_the_re_list_outlasts_the_read_timeout() -> None:
    """The caller's `read_timeout_seconds` bounds the re-list, which otherwise has no timeout of its own.

    SDK-defined: the server rejects the call and then never answers `tools/list`. When the timeout elapses
    the rejection is raised with the `TimeoutError` as its cause, and the call is not resent.
    """

    async def list_tools(ctx: ServerRequestContext, params: PaginatedRequestParams | None) -> ListToolsResult:
        await anyio.Event().wait()  # blocks until the abandoned request's disconnect interrupts it
        raise NotImplementedError  # unreachable

    async def call_tool(ctx: ServerRequestContext, params: CallToolRequestParams) -> CallToolResult:
        raise NotImplementedError

    server = Server("stalled", on_list_tools=list_tools, on_call_tool=call_tool)

    methods: list[str] = []

    async def rewrite_mcp_name(request: httpx2.Request) -> None:
        method = json.loads(request.content)["method"]
        methods.append(method)
        if method == "tools/call":
            request.headers["mcp-name"] = "another-tool"

    discover = DiscoverResult(
        supported_versions=[LATEST_MODERN_VERSION],
        capabilities=ServerCapabilities(),
    )
    async with (
        mounted_app(server, on_request=rewrite_mcp_name) as (http, _),
        Client(
            streamable_http_client(f"{BASE_URL}/mcp", http_client=http),
            mode=LATEST_MODERN_VERSION,
            prior_discover=discover,
        ) as client,
    ):
        with anyio.fail_after(5), pytest.raises(MCPError) as excinfo:
            await client.call_tool("run", {"region": "us-west1"}, read_timeout_seconds=0.05)

    assert excinfo.value.error.code == HEADER_MISMATCH
    assert isinstance(excinfo.value.__cause__, TimeoutError)
    assert methods == ["tools/call", "tools/list"]


@requirement("client-transport:http:header-mismatch-recovery")
@pytest.mark.parametrize(
    "anyio_backend",
    [pytest.param(("trio", {"clock": MockClock(autojump_threshold=0)}), id="trio-mockclock")],
)
async def test_modern_client_bounds_the_whole_re_list_by_the_client_default_read_timeout() -> None:
    """With no per-call timeout, `Client(read_timeout_seconds=...)` bounds the re-list as a whole, not page by page.

    SDK-defined: every page of a listing whose cursors never end arrives well inside the one-second default,
    so no single request times out. The third page is still pending when the second elapses: the rejection
    is raised with the `TimeoutError` as its cause, and the call is not resent.
    """

    async def list_tools(ctx: ServerRequestContext, params: PaginatedRequestParams | None) -> ListToolsResult:
        await anyio.sleep(0.4)  # virtual time: the clock jumps, so the pages cost no real wait
        return ListToolsResult(tools=[], next_cursor="more", ttl_ms=0, cache_scope="public")

    async def call_tool(ctx: ServerRequestContext, params: CallToolRequestParams) -> CallToolResult:
        raise NotImplementedError

    server = Server("endless", on_list_tools=list_tools, on_call_tool=call_tool)

    methods: list[str] = []

    async def rewrite_mcp_name(request: httpx2.Request) -> None:
        method = json.loads(request.content)["method"]
        methods.append(method)
        if method == "tools/call":
            request.headers["mcp-name"] = "another-tool"

    discover = DiscoverResult(
        supported_versions=[LATEST_MODERN_VERSION],
        capabilities=ServerCapabilities(),
    )
    async with (
        mounted_app(server, on_request=rewrite_mcp_name) as (http, _),
        Client(
            streamable_http_client(f"{BASE_URL}/mcp", http_client=http),
            mode=LATEST_MODERN_VERSION,
            prior_discover=discover,
            read_timeout_seconds=1,
        ) as client,
    ):
        with anyio.fail_after(5), pytest.raises(MCPError) as excinfo:
            await client.call_tool("run", {"region": "us-west1"})

    assert excinfo.value.error.code == HEADER_MISMATCH
    assert isinstance(excinfo.value.__cause__, TimeoutError)
    assert methods == ["tools/call", "tools/list", "tools/list", "tools/list"]


@requirement("client-transport:http:header-mismatch-recovery")
async def test_legacy_client_raises_a_header_mismatch_error_without_re_listing_or_retrying() -> None:
    """On a pre-2026 connection a `-32020` error from a tool call is raised as it arrives.

    SDK-defined: the recovery belongs to the 2026-07-28 header contract. A legacy server never validates
    `Mcp-Param-*` headers, so the code can only come from the tool's own handler, which a resend would run twice.
    """

    async def call_tool(ctx: ServerRequestContext, params: CallToolRequestParams) -> CallToolResult:
        raise MCPError(code=HEADER_MISMATCH, message="raised by the tool")

    server = Server("legacy", on_call_tool=call_tool)

    posted: list[str] = []

    async def on_request(request: httpx2.Request) -> None:
        if request.method == "POST":
            posted.append(json.loads(request.content)["method"])

    async with (
        mounted_app(server, on_request=on_request) as (http, _),
        Client(streamable_http_client(f"{BASE_URL}/mcp", http_client=http), mode="legacy") as client,
    ):
        with anyio.fail_after(5), pytest.raises(MCPError) as excinfo:
            await client.call_tool("run", {"region": "us-west1"})

    assert excinfo.value.error.code == HEADER_MISMATCH
    assert posted == snapshot(["initialize", "notifications/initialized", "tools/call"])


@requirement("client-transport:http:custom-param-headers")
async def test_modern_client_stops_mirroring_after_a_re_list_drops_the_tool() -> None:
    """A re-list that drops a previously valid tool stops mirroring its `x-mcp-header` args.

    The tool is first listed with a valid annotation (so a call mirrors `Mcp-Param-Region`), then re-listed
    with an invalid annotation -- the modern client drops it and evicts the cached map, so a later `tools/call`
    by name carries no `Mcp-Param-*` header. Asserted at the wire, where the eviction is observable.
    """
    schema = {"type": "object", "properties": {"a": {"type": "string", "x-mcp-header": "Region"}}}
    bad_schema = {"type": "object", "properties": {"a": {"type": "string", "x-mcp-header": "bad name"}}}
    valid = Tool(name="run", input_schema=schema)
    invalid = Tool(name="run", input_schema=bad_schema)
    # First listing valid, every later one invalid; the count is not pinned because the server also
    # reads its own catalog on each tools/call.
    listings: list[None] = []

    async def list_tools(ctx: ServerRequestContext, params: PaginatedRequestParams | None) -> ListToolsResult:
        listings.append(None)
        return ListToolsResult(tools=[valid if len(listings) == 1 else invalid], ttl_ms=0, cache_scope="public")

    async def call_tool(ctx: ServerRequestContext, params: CallToolRequestParams) -> CallToolResult:
        return CallToolResult(content=[TextContent(text="ok")])

    server = Server("evict", on_list_tools=list_tools, on_call_tool=call_tool)

    tool_calls: list[httpx2.Request] = []

    async def on_request(request: httpx2.Request) -> None:
        if json.loads(request.content)["method"] == "tools/call":
            tool_calls.append(request)

    discover = DiscoverResult(
        supported_versions=[LATEST_MODERN_VERSION],
        capabilities=ServerCapabilities(),
    )
    with anyio.fail_after(5):
        async with (
            mounted_app(server, on_request=on_request) as (http, _),
            Client(
                streamable_http_client(f"{BASE_URL}/mcp", http_client=http),
                mode=LATEST_MODERN_VERSION,
                prior_discover=discover,
            ) as client,
        ):
            assert [t.name for t in (await client.list_tools()).tools] == ["run"]
            await client.call_tool("run", {"a": "x"})

            assert [t.name for t in (await client.list_tools()).tools] == []
            await client.call_tool("run", {"a": "x"})

    before, after = tool_calls
    assert before.headers.get("mcp-param-region") == "x"
    assert not any(k.startswith("mcp-param-") for k in after.headers)


class _JobParams(RequestParams):
    job_id: str


class _JobStatusRequest(Request[_JobParams, Literal["com.example/jobs.status"]]):
    method: Literal["com.example/jobs.status"] = "com.example/jobs.status"
    name_param = "jobId"


class _JobStatusResult(Result):
    status: str


@requirement("client-transport:http:vendor-name-param-header")
async def test_vendor_request_with_name_param_carries_mcp_name_on_the_wire() -> None:
    """`send_request` mirrors an unregistered vendor request's `name_param` value into the
    `Mcp-Name` header while the body keeps the params key unchanged."""

    async def job_status(ctx: ServerRequestContext, params: _JobParams) -> _JobStatusResult:
        assert params.job_id == "job-7"
        return _JobStatusResult(status="running")

    server = _server()
    server.add_request_handler("com.example/jobs.status", _JobParams, job_status)

    requests: list[httpx2.Request] = []

    async def on_request(request: httpx2.Request) -> None:
        requests.append(request)

    discover = DiscoverResult(
        supported_versions=[LATEST_MODERN_VERSION],
        capabilities=ServerCapabilities(),
    )
    with anyio.fail_after(5):
        async with (
            mounted_app(server, on_request=on_request) as (http, _),
            Client(
                streamable_http_client(f"{BASE_URL}/mcp", http_client=http),
                mode=LATEST_MODERN_VERSION,
                prior_discover=discover,
            ) as client,
        ):
            request = _JobStatusRequest(params=_JobParams(job_id="job-7"))
            result = await client.session.send_request(request, _JobStatusResult)

    assert result.status == "running"
    [wire_request] = requests
    assert wire_request.headers["mcp-name"] == "job-7"
    assert json.loads(wire_request.content)["params"]["jobId"] == "job-7"
