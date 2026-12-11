"""Elicitation capability ads and per-request narrowing on 2026-07-28 connections."""

from collections.abc import Mapping
from typing import Any

import anyio
import anyio.abc
import mcp_types as types
import pytest
from inline_snapshot import snapshot
from mcp_types import (
    CLIENT_CAPABILITIES_META_KEY,
    Implementation,
    InitializeRequest,
    InitializeResult,
    JSONRPCRequest,
    JSONRPCResponse,
    ServerCapabilities,
    client_request_adapter,
)
from mcp_types.version import LATEST_HANDSHAKE_VERSION, LATEST_MODERN_VERSION

from mcp.client import ClientRequestContext
from mcp.client.session import ClientSession
from mcp.shared.dispatcher import CallOptions, OnNotify, OnNotifyIntercept, OnRequest
from mcp.shared.message import SessionMessage


async def _decline_elicitation(  # pragma: no cover
    context: ClientRequestContext, params: types.ElicitRequestParams
) -> types.ElicitResult:
    return types.ElicitResult(action="decline")


async def _empty_roots(context: ClientRequestContext) -> types.ListRootsResult:  # pragma: no cover
    return types.ListRootsResult(roots=[])


async def _advertised_capabilities(**session_kwargs: Any) -> types.ClientCapabilities | None:
    """Run one legacy initialize handshake over memory streams and return the client's ad."""
    client_to_server_send, client_to_server_receive = anyio.create_memory_object_stream[SessionMessage](1)
    server_to_client_send, server_to_client_receive = anyio.create_memory_object_stream[SessionMessage](1)
    received: types.ClientCapabilities | None = None

    async def mock_server() -> None:
        nonlocal received
        jsonrpc_request = (await client_to_server_receive.receive()).message
        assert isinstance(jsonrpc_request, JSONRPCRequest)
        request = client_request_adapter.validate_python(
            jsonrpc_request.model_dump(by_alias=True, mode="json", exclude_none=True)
        )
        assert isinstance(request, InitializeRequest)
        received = request.params.capabilities
        result = InitializeResult(
            protocol_version=LATEST_HANDSHAKE_VERSION,
            capabilities=ServerCapabilities(),
            server_info=Implementation(name="mock-server", version="0.1.0"),
        )
        await server_to_client_send.send(
            SessionMessage(
                JSONRPCResponse(
                    jsonrpc="2.0",
                    id=jsonrpc_request.id,
                    result=result.model_dump(by_alias=True, mode="json", exclude_none=True),
                )
            )
        )
        await client_to_server_receive.receive()

    async with (
        ClientSession(server_to_client_receive, client_to_server_send, **session_kwargs) as session,
        anyio.create_task_group() as tg,
        client_to_server_send,
        client_to_server_receive,
        server_to_client_send,
        server_to_client_receive,
    ):
        tg.start_soon(mock_server)
        with anyio.fail_after(5):
            await session.initialize()

    return received


class _RecordingDispatcher:
    """Answers each request from a script and records its params."""

    def __init__(self, *script: dict[str, Any]) -> None:
        self.calls: list[tuple[str, Mapping[str, Any] | None]] = []
        self._script = list(script)

    async def run(
        self,
        on_request: OnRequest,
        on_notify: OnNotify,
        on_notify_intercept: OnNotifyIntercept | None = None,
        *,
        task_status: anyio.abc.TaskStatus[None] = anyio.TASK_STATUS_IGNORED,
    ) -> None:
        task_status.started()
        await anyio.sleep_forever()

    async def send_raw_request(
        self, method: str, params: Mapping[str, Any] | None, opts: CallOptions | None = None
    ) -> dict[str, Any]:
        self.calls.append((method, params))
        return self._script.pop(0)

    async def notify(self, method: str, params: Mapping[str, Any] | None, opts: CallOptions | None = None) -> None:
        raise NotImplementedError


def _discover_result_dict() -> dict[str, Any]:
    return types.DiscoverResult(
        supported_versions=[LATEST_MODERN_VERSION],
        capabilities=ServerCapabilities(),
    ).model_dump(by_alias=True, mode="json", exclude_none=True)


def _stamped_capabilities(dispatcher: _RecordingDispatcher) -> list[Any]:
    stamped: list[Any] = []
    for method, params in dispatcher.calls:
        if method == "ping":
            assert params is not None
            stamped.append(params["_meta"][CLIENT_CAPABILITIES_META_KEY])
    return stamped


@pytest.mark.anyio
async def test_elicitation_callback_alone_advertises_form_and_url() -> None:
    """SDK-defined: an elicitation callback without explicit modes keeps the historical form+url ad."""
    capabilities = await _advertised_capabilities(elicitation_callback=_decline_elicitation)

    assert capabilities is not None
    assert capabilities.elicitation == types.ElicitationCapability(
        form=types.FormElicitationCapability(), url=types.UrlElicitationCapability()
    )


@pytest.mark.parametrize(
    "elicitation_capabilities",
    [
        pytest.param(types.ElicitationCapability(form=types.FormElicitationCapability()), id="form-only"),
        pytest.param(types.ElicitationCapability(url=types.UrlElicitationCapability()), id="url-only"),
        pytest.param(
            types.ElicitationCapability(form=types.FormElicitationCapability(), url=types.UrlElicitationCapability()),
            id="form-and-url",
        ),
    ],
)
@pytest.mark.anyio
async def test_elicitation_capabilities_advertise_only_the_configured_modes(
    elicitation_capabilities: types.ElicitationCapability,
) -> None:
    """SDK-defined: explicit elicitation modes replace the form+url default verbatim."""
    capabilities = await _advertised_capabilities(
        elicitation_callback=_decline_elicitation, elicitation_capabilities=elicitation_capabilities
    )

    assert capabilities is not None
    assert capabilities.elicitation == elicitation_capabilities


@pytest.mark.anyio
async def test_elicitation_capabilities_without_a_callback_are_not_advertised() -> None:
    """SDK-defined: modes alone declare nothing; the callback is what installs the capability."""
    capabilities = await _advertised_capabilities(
        elicitation_capabilities=types.ElicitationCapability(form=types.FormElicitationCapability())
    )

    assert capabilities is not None
    assert capabilities.elicitation is None


@pytest.mark.anyio
async def test_modern_session_ad_respects_configured_elicitation_modes() -> None:
    """SDK-defined: 2026-07-28 per-request ads use the same configured elicitation modes as initialize."""
    dispatcher = _RecordingDispatcher(_discover_result_dict(), {})
    with anyio.fail_after(5):
        async with ClientSession(
            dispatcher=dispatcher,
            elicitation_callback=_decline_elicitation,
            elicitation_capabilities=types.ElicitationCapability(form=types.FormElicitationCapability()),
        ) as session:
            await session.discover()
            await session.send_ping()

    assert _stamped_capabilities(dispatcher) == [{"elicitation": {"form": {}}}]


@pytest.mark.anyio
async def test_modern_requests_can_narrow_the_session_ad() -> None:
    """SDK-defined: a request ad may drop modes or the whole elicitation capability; the session ad is untouched."""
    dispatcher = _RecordingDispatcher(_discover_result_dict(), {}, {}, {})
    with anyio.fail_after(5):
        async with ClientSession(dispatcher=dispatcher, elicitation_callback=_decline_elicitation) as session:
            await session.discover()
            await session.send_ping(meta={CLIENT_CAPABILITIES_META_KEY: {"elicitation": {"form": {}}}})
            await session.send_ping(meta={CLIENT_CAPABILITIES_META_KEY: {}})
            await session.send_ping()

    assert _stamped_capabilities(dispatcher) == [
        {"elicitation": {"form": {}}},
        {},
        {"elicitation": {"form": {}, "url": {}}},
    ]


@pytest.mark.anyio
async def test_modern_requests_can_restate_a_declared_boolean_sub_capability() -> None:
    """SDK-defined: narrowing may keep a boolean sub-capability the session already declared."""
    dispatcher = _RecordingDispatcher(_discover_result_dict(), {})
    with anyio.fail_after(5):
        async with ClientSession(dispatcher=dispatcher, list_roots_callback=_empty_roots) as session:
            await session.discover()
            await session.send_ping(meta={CLIENT_CAPABILITIES_META_KEY: {"roots": {"listChanged": True}}})

    assert _stamped_capabilities(dispatcher) == [{"roots": {"listChanged": True}}]


@pytest.mark.parametrize(
    "requested",
    [
        pytest.param({"elicitation": {"url": {}}}, id="url-when-form-only"),
        pytest.param({"sampling": {}}, id="sampling-without-callback"),
    ],
)
@pytest.mark.anyio
async def test_modern_requests_cannot_widen_the_session_ad(requested: dict[str, Any]) -> None:
    """SDK-defined: a request ad may remove capabilities but never add ones the client cannot fulfill."""
    dispatcher = _RecordingDispatcher(_discover_result_dict())
    with anyio.fail_after(5):
        async with ClientSession(
            dispatcher=dispatcher,
            elicitation_callback=_decline_elicitation,
            elicitation_capabilities=types.ElicitationCapability(form=types.FormElicitationCapability()),
        ) as session:
            await session.discover()
            with pytest.raises(ValueError) as exc_info:
                await session.send_ping(meta={CLIENT_CAPABILITIES_META_KEY: requested})

    assert str(exc_info.value) == snapshot(
        "'io.modelcontextprotocol/clientCapabilities' in a request's _meta may narrow, but not widen, "
        "the client's configured capabilities"
    )
    assert [method for method, _ in dispatcher.calls] == ["server/discover"]


@pytest.mark.anyio
async def test_modern_requests_reject_a_malformed_capability_ad() -> None:
    """SDK-defined: a request ad must parse as ClientCapabilities before it can narrow."""
    dispatcher = _RecordingDispatcher(_discover_result_dict())
    with anyio.fail_after(5):
        async with ClientSession(dispatcher=dispatcher) as session:
            await session.discover()
            with pytest.raises(ValueError) as exc_info:
                await session.send_ping(meta={CLIENT_CAPABILITIES_META_KEY: "form"})

    assert str(exc_info.value) == snapshot(
        "'io.modelcontextprotocol/clientCapabilities' in a request's _meta is not a valid capability ad"
    )
    assert [method for method, _ in dispatcher.calls] == ["server/discover"]
