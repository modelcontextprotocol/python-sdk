"""Tests for the server side of the file transfer extension (`mcp.extensions.files.server`).

"Spec" in a docstring is the extension's draft:
https://github.com/modelcontextprotocol/experimental-ext-file-uploads/blob/de5d3fb/specification/draft/file-uploads.md

No test opens a connection.
"""

import base64
import hashlib
import json
import threading
from collections.abc import AsyncGenerator, Sequence
from contextlib import aclosing
from datetime import datetime
from typing import Annotated, Any

import anyio
import anyio.from_thread
import pytest
from inline_snapshot import snapshot
from mcp_types import (
    INTERNAL_ERROR,
    INVALID_PARAMS,
    MISSING_REQUIRED_CLIENT_CAPABILITY,
    CallToolRequestParams,
    CallToolResult,
    ElicitRequest,
    ElicitRequestFormParams,
    ElicitRequestParams,
    ElicitResult,
    InputRequiredResult,
    InputResponses,
    ListToolsResult,
    PaginatedRequestParams,
    TextContent,
    Tool,
    ToolAnnotations,
)
from pydantic import BaseModel

import mcp.extensions.files.server as files_module
import mcp.extensions.files.types as shared_module
from mcp import Client, MCPError
from mcp.client import ClientRequestContext, advertise
from mcp.extensions.files.server import DownloadTarget, FileDigest, FileInput, FileInputDescriptor, Files, UploadTarget
from mcp.extensions.files.types import InvalidTargetError
from mcp.server import MCPServer, Server, ServerRequestContext, apply_extensions
from mcp.server.mcpserver import Context
from mcp.server.request_state import RequestStateBoundary, RequestStateSecurity

pytestmark = pytest.mark.anyio

EXTENSION_ID = "io.modelcontextprotocol/files"
FULL = advertise(EXTENSION_ID, {"upload": {}, "download": {}})
CONTENT = b"made up for this test"


class MemoryStore:
    """A `FileStore` in memory. A test puts the bytes in itself, so nothing is transferred."""

    def __init__(self) -> None:
        self.files: dict[str, bytes] = {}
        self.created: list[tuple[FileInput, datetime, datetime]] = []
        self.claims: set[str] = set()

    async def create_upload(
        self, file: FileInput, *, expires_at: datetime, keep_until: datetime
    ) -> tuple[str, UploadTarget]:
        key = f"key-{len(self.created)}"
        self.created.append((file, expires_at, keep_until))
        return key, UploadTarget(file_id=file.id, url=f"https://storage.test/{key}", expires_at=expires_at)

    async def size(self, key: str) -> int | None:
        return len(self.files[key]) if key in self.files else None

    async def stream(self, key: str) -> AsyncGenerator[bytes]:
        for start in range(0, len(self.files[key]), 5):
            yield self.files[key][start : start + 5]

    async def claim(self, token: str, *, keep_until: datetime) -> bool:
        is_new = token not in self.claims
        self.claims.add(token)
        return is_new

    async def is_claimed(self, token: str) -> bool:
        return token in self.claims


def describe(content: bytes = CONTENT, **changes: Any) -> dict[str, Any]:
    """The `FileInput` that a client sends for `content`."""
    return {"id": "file-1", "name": "note.txt", "mimeType": "text/plain", "size": len(content), **changes}


def encode(content: bytes) -> str:
    return base64.b64encode(content).decode()


def digest(content: bytes) -> dict[str, str]:
    return FileDigest.from_hash(hashlib.sha256(content).digest()).model_dump()


async def begin(client: Client, name: str, arguments: dict[str, Any]) -> InputRequiredResult:
    """Make the first call, which the server answers with an upload request."""
    result = await client.session.call_tool(name, arguments, allow_input_required=True)
    assert isinstance(result, InputRequiredResult)
    return result


async def finish(client: Client, name: str, arguments: dict[str, Any], state: str | None) -> CallToolResult:
    return await client.session.call_tool(name, arguments, request_state=state)


def text_of(result: CallToolResult) -> str:
    assert isinstance(result.content[0], TextContent)
    return result.content[0].text


def drive(files: Files, **options: Any) -> tuple[MCPServer, list[bytes]]:
    """A server with one tool, and the content of each file that the tool read."""
    mcp = MCPServer("Drive", extensions=[files], **options)
    saved: list[bytes] = []

    @mcp.tool()
    async def save(file: FileInput, folder: float = 0) -> str:
        saved.append(await files.read(file))
        return f"Saved {file.name}"

    return mcp, saved


async def test_a_file_parameter_has_the_keyword_on_its_own_schema() -> None:
    """Spec-mandated: `x-mcp-file` is directly on the argument's object schema, which requires a `FileInput`."""
    mcp = MCPServer("Drive")

    @mcp.tool()
    async def save(file: Annotated[FileInput, FileInputDescriptor(accept=["application/pdf"], max_size=1000)]) -> str:
        raise NotImplementedError

    [tool] = await mcp.list_tools()
    assert tool.input_schema == snapshot(
        {
            "properties": {
                "file": {
                    "properties": {
                        "id": {"maxLength": 128, "minLength": 1, "type": "string"},
                        "name": {"type": "string"},
                        "mimeType": {"type": "string"},
                        "size": {"minimum": 0, "type": "integer"},
                        "digest": {
                            "properties": {"algorithm": {"const": "sha-256"}, "value": {"type": "string"}},
                            "required": ["algorithm", "value"],
                            "type": "object",
                        },
                        "data": {"type": "string"},
                    },
                    "required": ["id", "mimeType", "size"],
                    "type": "object",
                    "x-mcp-file": {"accept": ["application/pdf"], "maxSize": 1000},
                }
            },
            "required": ["file"],
            "type": "object",
        }
    )


async def test_the_descriptor_reaches_files_in_lists_and_optional_parameters() -> None:
    """Spec-mandated: the keyword can appear in array items and in `anyOf` branches."""
    mcp = MCPServer("Drive")
    images = FileInputDescriptor(accept=["image/*"])

    @mcp.tool()
    async def save(pages: Annotated[list[FileInput], images], cover: Annotated[FileInput | None, images] = None) -> str:
        raise NotImplementedError

    [tool] = await mcp.list_tools()
    properties = tool.input_schema["properties"]
    assert properties["pages"]["items"]["x-mcp-file"] == {"accept": ["image/*"]}
    assert properties["cover"]["anyOf"][0]["x-mcp-file"] == {"accept": ["image/*"]}


async def test_a_descriptor_applies_only_to_its_own_parameter() -> None:
    """SDK-defined: pydantic caches the schema of a type, so one parameter's limits could reach another."""
    mcp = MCPServer("Drive")

    @mcp.tool()
    async def save(small: Annotated[FileInput, FileInputDescriptor(max_size=1)], any_size: FileInput) -> str:
        raise NotImplementedError

    [tool] = await mcp.list_tools()
    assert tool.input_schema["properties"]["small"]["x-mcp-file"] == {"maxSize": 1}
    assert tool.input_schema["properties"]["any_size"]["x-mcp-file"] == {}


def test_a_descriptor_on_another_type_is_refused() -> None:
    """SDK-defined: the mistake shows when the tool is registered."""
    mcp = MCPServer("Drive")

    async def save(file: Annotated[str, FileInputDescriptor()]) -> str:
        raise NotImplementedError

    with pytest.raises(TypeError) as exc_info:
        mcp.add_tool(save)
    assert str(exc_info.value) == snapshot("FileInputDescriptor describes a FileInput")


@pytest.mark.parametrize(
    ("files", "settings"),
    [
        (Files(MemoryStore()), {"upload": {}, "maxInlineBytes": 1048576}),
        (Files(MemoryStore(), max_inline_bytes=0), {"upload": {}}),
        (Files(max_inline_bytes=10), {"maxInlineBytes": 10}),
    ],
)
async def test_the_server_advertises_how_it_accepts_files(files: Files, settings: dict[str, Any]) -> None:
    """Spec-mandated settings. An absent `maxInlineBytes` means that files cannot be sent in the call."""
    mcp, _ = drive(files)
    async with Client(mcp) as client:
        assert client.server_capabilities.extensions == {EXTENSION_ID: settings}


def test_a_negative_inline_limit_is_refused() -> None:
    """SDK-defined."""
    with pytest.raises(ValueError) as exc_info:
        Files(max_inline_bytes=-1)
    assert str(exc_info.value) == snapshot("max_inline_bytes cannot be negative")


@pytest.mark.parametrize(
    ("extensions", "names"),
    [
        ([], ["ping"]),
        ([advertise(EXTENSION_ID, {})], ["save", "ping"]),
        ([advertise(EXTENSION_ID, {"upload": {}, "revision": "2"})], ["ping"]),
    ],
)
async def test_tools_that_take_files_are_listed_only_for_clients_with_the_extension(
    extensions: Sequence[Any], names: list[str]
) -> None:
    """Spec-recommended (Backward Compatibility, Capabilities): another client could not fill in the argument."""
    mcp, _ = drive(Files())

    @mcp.tool()
    def ping() -> str:
        raise NotImplementedError

    async with Client(mcp, extensions=extensions) as client:
        result = await client.list_tools()
    assert [tool.name for tool in result.tools] == names
    assert result.cache_scope == "private"


async def test_a_client_with_an_earlier_protocol_version_can_still_send_a_file_in_the_call() -> None:
    """Spec-mandated (Capabilities): the server must not refuse a file in the call for a missing declaration. The
    extension itself starts with 2026-07-28, so the tool is not listed."""
    mcp, saved = drive(Files())
    async with Client(mcp, mode="legacy", extensions=[FULL]) as client:
        assert (await client.list_tools()).tools == []
        result = await client.call_tool("save", {"file": describe(data=encode(CONTENT))})
    assert text_of(result) == "Saved note.txt"
    assert saved == [CONTENT]


async def test_a_list_without_files_keeps_its_cache_scope() -> None:
    """SDK-defined: the list is the same for every client, so nothing about it changes."""
    mcp = MCPServer("Drive", extensions=[Files()])

    @mcp.tool()
    def ping() -> str:
        raise NotImplementedError

    plain = MCPServer("Plain")
    plain.add_tool(ping)
    async with Client(mcp) as client, Client(plain) as other:
        assert (await client.list_tools()).cache_scope == (await other.list_tools()).cache_scope


@pytest.mark.parametrize("extensions", [[], [FULL]])
async def test_a_tool_reads_a_file_sent_in_the_call(extensions: Sequence[Any]) -> None:
    """Spec-mandated: a server does not refuse `data` because the client did not declare the extension."""
    mcp, saved = drive(Files())
    async with Client(mcp, extensions=extensions) as client:
        result = await client.call_tool("save", {"file": describe(data=encode(CONTENT), digest=digest(CONTENT))})
    assert text_of(result) == "Saved note.txt"
    assert saved == [CONTENT]


@pytest.mark.parametrize("changes", [{}, {"data": ""}, {"digest": digest(b"")}])
async def test_an_empty_file_needs_no_transfer(changes: dict[str, Any]) -> None:
    """Spec-mandated: a file of size 0 gets no target. Also without inline transfer."""
    mcp, saved = drive(Files(MemoryStore(), max_inline_bytes=0))
    async with Client(mcp, extensions=[FULL]) as client:
        result = await client.call_tool("save", {"file": describe(b"", **changes)})
    assert not result.is_error
    assert saved == [b""]


@pytest.mark.parametrize(
    ("file", "message"),
    [
        (describe(data="not base64!"), snapshot("The file 'note.txt' is not valid base64.")),
        (describe(data=encode(b"shorter")), snapshot("The file 'note.txt' has 7 bytes instead of 21.")),
        (
            describe(data=encode(CONTENT), digest=digest(b"another file")),
            snapshot("The file 'note.txt' does not match its digest."),
        ),
        (describe(b"", digest=digest(b"another file")), snapshot("The file 'note.txt' does not match its digest.")),
        (
            describe(b"x" * 41, data=encode(b"x" * 41)),
            snapshot("This server accepts at most 40 bytes of files in a call."),
        ),
        (describe(data=None), snapshot("A file argument is not valid. Check data.")),
        (describe(b"", data=None), snapshot("A file argument is not valid. Check data.")),
        (describe(size=-1), snapshot("A file argument is not valid. Check size.")),
        (describe(size=1.5), snapshot("A file argument is not valid. Check size.")),
        (describe(size=True), snapshot("A file argument is not valid. Check size.")),
        (describe(id=""), snapshot("A file argument is not valid. Check id.")),
        (describe(id="x" * 129), snapshot("A file argument is not valid. Check id.")),
        (
            describe(digest={"algorithm": "md5", "value": digest(CONTENT)["value"]}),
            snapshot("A file argument is not valid. Check digest."),
        ),
        (
            describe(digest={"algorithm": "sha-256", "value": "x"}),
            snapshot("A file argument is not valid. Check digest."),
        ),
        ({"id": "file-1", "size": "3"}, snapshot("A file argument is not valid. Check mimeType, size.")),
    ],
)
async def test_a_file_that_is_not_as_declared_is_refused_before_the_tool_runs(
    file: dict[str, Any], message: str
) -> None:
    """Spec-mandated (Errors): `isError: true`, without running the tool or asking for an upload."""
    store = MemoryStore()
    mcp, saved = drive(Files(store, max_inline_bytes=40))
    async with Client(mcp, extensions=[FULL]) as client:
        result = await client.call_tool("save", {"file": file})
    assert result.is_error
    assert text_of(result) == message
    assert (saved, store.created) == ([], [])


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        ({"files": [describe(b"x" * 11)]}, snapshot("The file 'note.txt' is larger than 10 bytes.")),
        (
            {"files": [describe(b"a", mimeType="image/png")]},
            snapshot("The file 'note.txt' is not of an accepted type: text/*, .CSV."),
        ),
        ({"files": [describe(b"a"), describe(b"b")]}, snapshot("Two files have the ID 'file-1'.")),
        (
            {"files": [], "signed": describe(b"a", mimeType="TEXT/PLAIN; charset=utf-8")},
            snapshot("The file 'note.txt' needs a digest."),
        ),
        (
            {"files": [], "signed": {"id": "file-1", "mime_type": "text/plain", "size": 1}},
            snapshot("A file argument is not valid. Check mimeType."),
        ),
        (
            {"files": [describe(b"a", id=f"file-{number}") for number in range(1000)], "signed": describe(b"a")},
            snapshot("This server accepts at most 1000 files in a call."),
        ),
        ({"files": json.dumps([{}] * 1001)}, snapshot("This server accepts at most 1000 files in a call.")),
    ],
)
async def test_a_file_that_breaks_the_descriptor_is_refused_before_the_upload(
    arguments: dict[str, Any], message: str
) -> None:
    """Spec-recommended (Initial Call): the server makes every check that does not need the bytes first."""
    store = MemoryStore()
    mcp = MCPServer("Drive", extensions=[Files(store)])

    @mcp.tool()
    async def save(
        files: Annotated[list[FileInput], FileInputDescriptor(accept=["text/*", ".CSV"], max_size=10)],
        signed: Annotated[FileInput | None, FileInputDescriptor(require_digest=True)] = None,
    ) -> str:
        raise NotImplementedError

    async with Client(mcp, extensions=[FULL]) as client:
        result = await client.call_tool("save", arguments)
    assert result.is_error
    assert text_of(result) == message
    assert store.created == []


@pytest.mark.parametrize(
    ("file", "message"),
    [
        (describe(b"a,b", mimeType="text/csv", data=encode(b"a,b")), snapshot("Saved text/csv")),
        (
            describe(b"a,b"),
            snapshot(
                "The file 'note.txt' is larger than 2 bytes. The file 'note.txt' is not of an accepted type: text/csv."
            ),
        ),
    ],
)
async def test_a_file_has_to_fit_one_branch_of_a_union(file: dict[str, Any], message: str) -> None:
    """SDK-defined: the draft does not say what applies if several branches are marked."""
    mcp = MCPServer("Drive", extensions=[Files()])

    @mcp.tool()
    async def save(
        file: Annotated[FileInput, FileInputDescriptor(accept=["text/plain"], max_size=2)]
        | Annotated[FileInput, FileInputDescriptor(accept=["text/csv"])],
    ) -> str:
        return f"Saved {file.mime_type}"

    async with Client(mcp, extensions=[FULL]) as client:
        result = await client.call_tool("save", {"file": file})
    assert text_of(result) == message


@pytest.mark.parametrize(
    ("file", "message"),
    [
        (describe(data=encode(CONTENT)), snapshot("[1] {made up 21")),
        (describe(b"x" * 31), snapshot("The file 'note.txt' is larger than 30 bytes.")),
    ],
)
async def test_a_file_in_a_string_of_json_gets_the_same_checks(file: dict[str, Any], message: str) -> None:
    """SDK-defined: `MCPServer` decodes such a string for a parameter that is not text."""
    files = Files()
    mcp = MCPServer("Drive", extensions=[files])

    @mcp.tool()
    async def save(file: Annotated[FileInput, FileInputDescriptor(max_size=30)], title: str, note: str) -> str:
        return f"{title} {note} {len(await files.read(file))}"

    async with Client(mcp, extensions=[FULL]) as client:
        result = await client.call_tool("save", {"file": json.dumps(file), "title": "[1]", "note": "{made up"})
    assert text_of(result) == message


async def test_a_recursive_schema_does_not_slow_the_server_down() -> None:
    """SDK-defined: the server compares each object with each schema once, although many paths lead there."""
    either = {"anyOf": [{"$ref": "#/$defs/a"}, {"$ref": "#/$defs/b"}]}
    branches = {name: {"type": "object", "properties": {"item": dict(either)}} for name in ("a", "b")}
    server = low_level(Files(), properties={"tree": either}, **branches)
    tree: dict[str, Any] = {}
    for _ in range(20):
        tree = {"item": tree}
    with anyio.fail_after(5):
        async with Client(server, extensions=[FULL]) as client:
            result = await client.call_tool("count", {"file": describe(data=encode(CONTENT)), "tree": tree})
    assert text_of(result) == "21"


async def test_a_call_with_too_many_files_does_not_block_the_server(monkeypatch: pytest.MonkeyPatch) -> None:
    """SDK-defined: the server looks for the files in another thread, and stops when there are too many."""
    threads: list[int] = []
    read_descriptor = shared_module._read_descriptor

    def record(schema: Any) -> FileInputDescriptor:
        threads.append(threading.get_ident())
        return read_descriptor(schema)

    monkeypatch.setattr(shared_module, "_read_descriptor", record)
    mcp = MCPServer("Drive", extensions=[Files()])

    @mcp.tool()
    async def save(files: list[FileInput]) -> str:
        raise NotImplementedError

    async with Client(mcp, extensions=[FULL]) as client:
        result = await client.call_tool("save", {"files": [{} for _ in range(100_000)]})
    assert text_of(result) == "This server accepts at most 1000 files in a call."
    assert len(threads) == 1001
    assert threading.get_ident() not in threads


def test_a_string_in_place_of_a_list_is_refused() -> None:
    """SDK-defined: its characters would match nothing."""
    with pytest.raises(TypeError):
        FileInputDescriptor(accept="text/plain")
    with pytest.raises(TypeError):
        Files(download_tools="export")


@pytest.mark.parametrize(
    ("accept", "name", "mime_type", "accepted"),
    [
        ([], None, "text/plain", True),
        (["*/*"], None, "text/plain", True),
        (["text/plain"], None, "Text/Plain; charset=utf-8", True),
        (["text/*"], None, "text/csv", True),
        (["text/*"], None, "textual/csv", False),
        ([".csv"], "REPORT.CSV", "application/octet-stream", True),
        ([".csv"], None, "text/csv", False),
        ([".csv", "image/png"], "a.png", "image/png", True),
    ],
)
def test_accept_lists_media_types_and_extensions(
    accept: list[str], name: str | None, mime_type: str, accepted: bool
) -> None:
    """Spec-mandated: `accept` has media types or extensions that start with a dot. Case does not matter."""
    assert FileInputDescriptor(accept=accept).accepts(name, mime_type) is accepted


async def test_the_server_asks_for_each_file_that_is_not_in_the_call() -> None:
    """Spec-mandated (Upload Request): one target for each non-empty file without `data`, a `requestState` and
    no `inputRequests`. The target expires before the state does."""
    store = MemoryStore()
    mcp = MCPServer("Drive", extensions=[Files(store)])

    @mcp.tool()
    async def save(files: list[FileInput]) -> str:
        raise NotImplementedError

    large, small, empty = describe(), describe(b"a", id="small", data=encode(b"a")), describe(b"", id="empty")
    async with Client(mcp, extensions=[FULL]) as client:
        result = await begin(client, "save", {"files": [large, small, empty]})
    [(file, expires_at, keep_until)] = store.created
    assert file.id == "file-1"
    assert result.input_requests is None
    assert result.request_state is not None
    assert result.meta is not None
    assert result.meta[EXTENSION_ID] == {
        "uploads": [
            {
                "fileId": "file-1",
                "url": "https://storage.test/key-0",
                "method": "PUT",
                "credentials": "omit",
                "expiresAt": expires_at.isoformat().replace("+00:00", "Z"),
            }
        ]
    }
    assert expires_at < keep_until


async def test_the_tool_runs_once_the_upload_is_there() -> None:
    """Spec-mandated (Retry): the server confirms the bytes with the storage. A retry that comes too early
    fails, and does not use up the state."""
    store = MemoryStore()
    mcp, saved = drive(Files(store))
    arguments = {"file": describe(digest=digest(CONTENT))}
    async with Client(mcp, extensions=[FULL]) as client:
        state = (await begin(client, "save", arguments)).request_state
        early = await finish(client, "save", arguments, state)
        store.files["key-0"] = CONTENT
        result = await finish(client, "save", arguments, state)
    assert early.is_error
    assert text_of(early) == snapshot("The file 'note.txt' has not arrived.")
    assert text_of(result) == "Saved note.txt"
    assert saved == [CONTENT]


@pytest.mark.parametrize(
    ("declared", "uploaded", "message"),
    [
        (describe(), CONTENT[:-1], snapshot("The file 'note.txt' has 20 bytes instead of 21.")),
        (describe(digest=digest(CONTENT)), CONTENT.upper(), snapshot("The file 'note.txt' does not match its digest.")),
        (
            describe(mimeType="image/png"),
            CONTENT,
            snapshot("The file 'note.txt' has content that does not match its type."),
        ),
        (describe(name="note.PDF"), CONTENT, snapshot("The file 'note.PDF' has content that does not match its type.")),
    ],
)
async def test_an_upload_that_is_not_as_declared_fails_the_call(
    declared: dict[str, Any], uploaded: bytes, message: str
) -> None:
    """Spec-mandated (Retry, step 3): the server checks size, digest and, if the tool restricts it, type."""
    store = MemoryStore()
    mcp = MCPServer("Drive", extensions=[Files(store)])

    @mcp.tool()
    async def save(file: Annotated[FileInput, FileInputDescriptor(accept=["image/*", "text/*"])]) -> str:
        raise NotImplementedError

    async with Client(mcp, extensions=[FULL]) as client:
        state = (await begin(client, "save", {"file": declared})).request_state
        store.files["key-0"] = uploaded
        result = await finish(client, "save", {"file": declared}, state)
    assert result.is_error
    assert text_of(result) == message


@pytest.mark.parametrize("method", ["size", "stream"])
async def test_an_upload_that_cannot_be_read_fails_the_call(
    method: str, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """Spec-mandated (Errors): the server cannot confirm the bytes. The client can repeat the retry."""
    store = MemoryStore()
    mcp, saved = drive(Files(store))
    arguments = {"file": describe()}

    def fail(key: str) -> Any:
        raise OSError("The storage is down")

    async with Client(mcp, extensions=[FULL]) as client:
        state = (await begin(client, "save", arguments)).request_state
        store.files["key-0"] = CONTENT
        with monkeypatch.context() as patch:
            patch.setattr(store, method, fail)
            failed = await finish(client, "save", arguments, state)
        assert saved == []
        await finish(client, "save", arguments, state)
    assert failed.is_error
    assert text_of(failed) == snapshot("The file 'note.txt' could not be read after the upload.")
    assert "The storage is down" in caplog.text
    assert saved == [CONTENT]


async def test_a_tool_runs_once_for_one_upload() -> None:
    """Spec-mandated (Repeated Retries): each `requestState` is accepted once. A used one is refused before
    anything else is checked, also when the bytes are gone."""
    store = MemoryStore()
    mcp, saved = drive(Files(store))
    arguments = {"file": describe()}
    async with Client(mcp, extensions=[FULL]) as client:
        state = (await begin(client, "save", arguments)).request_state
        store.files["key-0"] = CONTENT
        await finish(client, "save", arguments, state)
        store.files.clear()
        with pytest.raises(MCPError) as exc_info:
            await finish(client, "save", arguments, state)
    assert exc_info.value.code == INVALID_PARAMS
    assert saved == [CONTENT]


async def test_two_retries_at_the_same_time_run_the_tool_once() -> None:
    """Spec-mandated (Retry, step 4): if another retry uses the state first, this one is refused like one that
    comes later."""
    store = MemoryStore()
    mcp, saved = drive(Files(store))
    arguments = {"file": describe()}

    async def claim_first(token: str, *, keep_until: datetime) -> bool:
        return False

    async with Client(mcp, extensions=[FULL]) as client:
        state = (await begin(client, "save", arguments)).request_state
        store.files["key-0"] = CONTENT
        store.claim = claim_first
        with pytest.raises(MCPError) as exc_info:
            await finish(client, "save", arguments, state)
    assert exc_info.value.code == INVALID_PARAMS
    assert saved == []


@pytest.mark.parametrize("annotations", [ToolAnnotations(idempotent_hint=True), ToolAnnotations(read_only_hint=True)])
async def test_a_tool_that_is_safe_to_repeat_runs_again(annotations: ToolAnnotations) -> None:
    """Spec-mandated (Repeated Retries): such a tool has no further requirements. The SDK reads its annotations."""
    store = MemoryStore()
    files = Files(store)
    mcp = MCPServer("Drive", extensions=[files])

    @mcp.tool(annotations=annotations)
    async def count(file: FileInput) -> int:
        return len(await files.read(file))

    arguments = {"file": describe()}
    async with Client(mcp, extensions=[FULL]) as client:
        state = (await begin(client, "count", arguments)).request_state
        store.files["key-0"] = CONTENT
        results = [await finish(client, "count", arguments, state) for _ in range(2)]
    assert [text_of(result) for result in results] == ["21", "21"]
    assert store.claims == set()


async def test_a_retry_with_other_arguments_is_refused() -> None:
    """Spec-mandated (Retry, step 2): the state is bound to the arguments."""
    store = MemoryStore()
    mcp, saved = drive(Files(store))
    async with Client(mcp, extensions=[FULL]) as client:
        state = (await begin(client, "save", {"file": describe(), "folder": 1})).request_state
        store.files["key-0"] = CONTENT
        with pytest.raises(MCPError) as exc_info:
            await finish(client, "save", {"file": describe(), "folder": 2}, state)
    assert exc_info.value.code == INVALID_PARAMS
    assert saved == []


async def test_a_retry_can_spell_a_number_in_another_way() -> None:
    """Spec-mandated (Retry, step 2): `1` and `1.0` are the same JSON number."""
    store = MemoryStore()
    mcp, saved = drive(Files(store))
    async with Client(mcp, extensions=[FULL]) as client:
        state = (await begin(client, "save", {"file": describe(), "folder": 1})).request_state
        store.files["key-0"] = CONTENT
        await finish(client, "save", {"folder": 1.0, "file": describe(size=21.0)}, state)
    assert saved == [CONTENT]


class Clock:
    """Stands in for the `time` module in `mcp.extensions.files.server`."""

    def __init__(self, now: float) -> None:
        self.now = now

    def time(self) -> float:
        return self.now


async def test_uploads_expire_together_with_every_later_state(monkeypatch: pytest.MonkeyPatch) -> None:
    """Spec-mandated (Staging): the bytes stay until the latest `requestState` expires. Every state of the call
    therefore ends at the time that the store got, also if its own lifetime is longer."""
    clock = Clock(1_000_000.0)
    monkeypatch.setattr(files_module, "time", clock)
    store = MemoryStore()
    mcp, saved = drive(Files(store), request_state_security=RequestStateSecurity.ephemeral(ttl=100))
    arguments = {"file": describe()}
    async with Client(mcp, extensions=[FULL]) as client:
        state = (await begin(client, "save", arguments)).request_state
        store.files["key-0"] = CONTENT
        clock.now += 100
        with pytest.raises(MCPError) as exc_info:
            await finish(client, "save", arguments, state)
    [(_, expires_at, keep_until)] = store.created
    assert (expires_at.timestamp(), keep_until.timestamp()) == (1_000_050, 1_000_100)
    assert exc_info.value.code == INVALID_PARAMS
    assert saved == []


async def test_a_state_that_expires_during_the_checks_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    """Spec-mandated (Repeated Retries): after that time the store may have forgotten that the state was used."""
    clock = Clock(1_000_000.0)
    monkeypatch.setattr(files_module, "time", clock)
    store = MemoryStore()
    mcp, saved = drive(Files(store), request_state_security=RequestStateSecurity.ephemeral(ttl=100))
    arguments = {"file": describe()}

    async def slow_size(key: str) -> int:
        clock.now += 100
        return len(CONTENT)

    async with Client(mcp, extensions=[FULL]) as client:
        state = (await begin(client, "save", arguments)).request_state
        store.files["key-0"] = CONTENT
        store.size = slow_size
        with pytest.raises(MCPError) as exc_info:
            await finish(client, "save", arguments, state)
    assert exc_info.value.code == INVALID_PARAMS
    assert saved == []


@pytest.mark.parametrize("extensions", [[], [advertise(EXTENSION_ID, {"download": {}})]])
async def test_a_client_that_cannot_upload_gets_the_missing_capability(extensions: Sequence[Any]) -> None:
    """Spec-mandated (Errors): `-32021`, which names the capability."""
    store = MemoryStore()
    mcp, _ = drive(Files(store))
    async with Client(mcp, extensions=extensions) as client:
        with pytest.raises(MCPError) as exc_info:
            await client.call_tool("save", {"file": describe()})
    assert exc_info.value.code == MISSING_REQUIRED_CLIENT_CAPABILITY
    assert exc_info.value.data == {"requiredCapabilities": {"extensions": {EXTENSION_ID: {"upload": {}}}}}
    assert store.created == []


@pytest.mark.parametrize(("files", "mode"), [(Files(), "auto"), (Files(MemoryStore()), "legacy")])
async def test_a_large_file_is_refused_if_the_server_cannot_ask_for_an_upload(files: Files, mode: Any) -> None:
    """Spec-mandated (Errors): no way to accept a file is an error result. Upload requests exist since 2026-07-28."""
    mcp, saved = drive(files)
    async with Client(mcp, mode=mode, extensions=[FULL]) as client:
        result = await client.call_tool("save", {"file": describe()})
    assert result.is_error
    assert text_of(result) == snapshot("The server cannot ask for an upload here, so each file has to be in the call.")
    assert saved == []


async def test_the_application_can_refuse_a_call_before_the_upload() -> None:
    """Spec-recommended (Initial Call): checks such as a quota come before the upload. They run once for a call."""
    store = MemoryStore()
    checked: list[Any] = []

    async def check(ctx: ServerRequestContext[Any, Any], params: CallToolRequestParams) -> str | None:
        assert params.arguments is not None
        checked.append(params.arguments["folder"])
        return "This folder is read-only." if params.arguments["folder"] == 1 else None

    mcp, _ = drive(Files(store, check=check))
    arguments = {"file": describe(), "folder": 2}
    async with Client(mcp, extensions=[FULL]) as client:
        refused = await client.call_tool("save", {"file": describe(), "folder": 1})
        state = (await begin(client, "save", arguments)).request_state
        store.files["key-0"] = CONTENT
        await finish(client, "save", arguments, state)
    assert refused.is_error
    assert text_of(refused) == "This folder is read-only."
    assert checked == [1, 2]


def ask(message: str) -> ElicitRequest:
    schema: dict[str, Any] = {"type": "object", "properties": {}}
    return ElicitRequest(params=ElicitRequestFormParams(message=message, requested_schema=schema))


async def test_a_tool_can_ask_the_user_after_the_upload() -> None:
    """Spec-mandated (Upload Request, Retry): a later `requestState` keeps the record of the upload, so the server
    doesn't ask for the file again. Each state is accepted once, and the tool sees only its own state."""
    store = MemoryStore()
    files = Files(store)
    mcp = MCPServer("Drive", extensions=[files])
    seen: list[Any] = []

    @mcp.tool()
    async def save(file: FileInput, ctx: Context) -> str | InputRequiredResult:
        seen.append((ctx.request_state, len(await files.read(file))))
        if ctx.request_state is None:
            return InputRequiredResult(input_requests={"sure": ask("Sure?")}, request_state="asked")
        return "Saved"

    arguments = {"file": describe()}
    answers: InputResponses = {"sure": ElicitResult(action="accept", content={})}
    async with Client(mcp, extensions=[FULL]) as client:
        call = client.session.call_tool
        first = await begin(client, "save", arguments)
        store.files["key-0"] = CONTENT
        second = await call("save", arguments, request_state=first.request_state, allow_input_required=True)
        assert isinstance(second, InputRequiredResult)
        state = second.request_state
        result = await call("save", arguments, request_state=state, input_responses=answers)
        with pytest.raises(MCPError) as exc_info:
            await call("save", arguments, request_state=state, input_responses=answers)
    assert second.meta is None or EXTENSION_ID not in second.meta
    assert text_of(result) == "Saved"
    assert seen == [(None, 21), ("asked", 21)]
    assert exc_info.value.code == INVALID_PARAMS
    assert len(store.created) == 1


async def test_answers_that_came_with_the_first_call_reach_the_tool() -> None:
    """Spec-mandated (Upload Request): the retry doesn't repeat `inputResponses`, so the server keeps them."""
    store = MemoryStore()
    mcp = MCPServer("Drive", extensions=[Files(store)])
    answers: InputResponses = {"sure": ElicitResult(action="accept", content={"sure": "yes"})}
    seen: list[Any] = []

    @mcp.tool()
    async def save(file: FileInput, ctx: Context) -> str:
        seen.append(ctx.input_responses)
        return "Saved"

    arguments = {"file": describe()}
    async with Client(mcp, extensions=[FULL]) as client:
        call = client.session.call_tool
        first = await call("save", arguments, input_responses=answers, allow_input_required=True)
        assert isinstance(first, InputRequiredResult)
        store.files["key-0"] = CONTENT
        await finish(client, "save", arguments, first.request_state)
    assert seen == [answers]


async def test_a_tool_with_a_file_in_the_call_can_ask_the_user(monkeypatch: pytest.MonkeyPatch) -> None:
    """SDK-defined: without an upload, the tool's own `requestState` still reaches it unchanged. The application's
    check runs once, and only the state's own lifetime limits how long the user can take."""
    clock = Clock(1_000_000.0)
    monkeypatch.setattr(files_module, "time", clock)
    checked: list[str] = []

    async def check(ctx: ServerRequestContext, params: CallToolRequestParams) -> None:
        checked.append(params.name)

    files = Files(check=check)
    mcp = MCPServer("Drive", extensions=[files])

    @mcp.tool()
    async def save(file: FileInput, ctx: Context) -> str | InputRequiredResult:
        if ctx.request_state is None:
            return InputRequiredResult(input_requests={"sure": ask("Sure?")}, request_state="asked")
        return f"{ctx.request_state} {len(await files.read(file))}"

    async def accept(context: ClientRequestContext, params: ElicitRequestParams) -> ElicitResult:
        clock.now += 3600
        return ElicitResult(action="accept", content={})

    async with Client(mcp, extensions=[FULL], elicitation_callback=accept) as client:
        result = await client.call_tool("save", {"file": describe(data=encode(CONTENT))})
    assert text_of(result) == "asked 21"
    assert checked == ["save"]


async def test_files_are_found_wherever_the_schema_allows_them() -> None:
    """Spec-mandated: `x-mcp-file` marks a file at any depth. In a union, another object is not a file."""

    class Attachment(BaseModel):
        file: FileInput
        replies: "list[Attachment]" = []

    class Link(BaseModel):
        id: int

    files = Files()
    mcp = MCPServer("Drive", extensions=[files])

    @mcp.tool()
    async def send(
        attachment: Attachment,
        named: dict[str, FileInput],
        pair: tuple[FileInput, int],
        cover: FileInput | Link | None = None,
    ) -> list[int]:
        found = [attachment.file, attachment.replies[0].file, *named.values(), pair[0]]
        return [len(await files.read(file)) for file in found]

    def inline(size: int) -> dict[str, Any]:
        return describe(b"x" * size, id=f"file-{size}", data=encode(b"x" * size))

    arguments = {
        "attachment": {"file": inline(1), "replies": [{"file": inline(2)}]},
        "named": {"a": inline(3)},
        "pair": [inline(4), 0],
        "cover": {"id": 5},
    }
    async with Client(mcp, extensions=[FULL]) as client:
        result = await client.call_tool("send", arguments)
    assert result.structured_content == {"result": [1, 2, 3, 4]}


async def test_a_list_in_place_of_a_file_is_refused_like_any_other_wrong_argument() -> None:
    """SDK-defined: only an object can be a file, so `Files` leaves this to `MCPServer`."""
    mcp, saved = drive(Files())
    async with Client(mcp, extensions=[FULL]) as client:
        result = await client.call_tool("save", {"file": [describe(data=encode(CONTENT))]})
    assert result.is_error
    assert saved == []


async def test_a_tool_in_a_worker_thread_reads_a_file() -> None:
    """SDK-defined: `MCPServer` runs a tool that is a plain function there."""
    files = Files()
    mcp = MCPServer("Drive", extensions=[files])

    @mcp.tool()
    def count(file: FileInput) -> int:
        return len(anyio.from_thread.run(files.read, file))

    async with Client(mcp, extensions=[FULL]) as client:
        result = await client.call_tool("count", {"file": describe(data=encode(CONTENT))})
    assert result.structured_content == {"result": len(CONTENT)}


async def test_a_tool_returns_a_download() -> None:
    """Spec-mandated (Downloads): the targets are in `_meta`, next to a result that describes them."""
    files = Files(download_tools=["export"])
    mcp = MCPServer("Drive", extensions=[files])
    target = DownloadTarget(url="https://storage.test/1", name="made up.csv", mime_type="text/csv", size=3)

    @mcp.tool()
    async def export() -> str:
        assert files.can_download
        files.add_download(target)
        return "Exported made up.csv."

    async with Client(mcp, extensions=[FULL]) as client:
        result = await client.call_tool("export")
    assert text_of(result) == "Exported made up.csv."
    assert result.meta is not None
    assert result.meta[EXTENSION_ID] == snapshot(
        {
            "downloads": [
                {
                    "url": "https://storage.test/1",
                    "credentials": "omit",
                    "name": "made up.csv",
                    "mimeType": "text/csv",
                    "size": 3,
                }
            ]
        }
    )


async def test_a_tool_that_only_returns_a_download_needs_a_client_that_accepts_it() -> None:
    """Spec-mandated (Errors): `-32021`, before the tool runs."""
    mcp = MCPServer("Drive", extensions=[Files(download_tools=["export"])])

    @mcp.tool()
    async def export() -> str:
        raise NotImplementedError

    async with Client(mcp, extensions=[advertise(EXTENSION_ID, {"upload": {}})]) as client:
        with pytest.raises(MCPError) as exc_info:
            await client.call_tool("export")
    assert exc_info.value.code == MISSING_REQUIRED_CLIENT_CAPABILITY
    assert exc_info.value.data == {"requiredCapabilities": {"extensions": {EXTENSION_ID: {"download": {}}}}}


async def test_a_tool_can_see_that_the_client_does_not_accept_downloads() -> None:
    """Spec-mandated (Downloads): a target goes only to a client that declared `download`. SDK-defined: adding
    one for another client is an error."""
    files = Files()
    mcp = MCPServer("Drive", extensions=[files])

    @mcp.tool()
    async def export(careful: bool) -> str:
        if careful and not files.can_download:
            return "a,b"
        files.add_download(DownloadTarget(url="https://storage.test/1", mime_type="text/csv", size=3))
        raise NotImplementedError

    async with Client(mcp) as client:
        result = await client.call_tool("export", {"careful": True})
        with pytest.raises(MCPError) as exc_info:
            await client.call_tool("export", {"careful": False})
    assert text_of(result) == "a,b"
    assert exc_info.value.code == MISSING_REQUIRED_CLIENT_CAPABILITY


async def test_a_failed_tool_returns_no_download() -> None:
    """SDK-defined."""
    files = Files()
    mcp = MCPServer("Drive", extensions=[files])

    @mcp.tool()
    async def export() -> str:
        files.add_download(DownloadTarget(url="https://storage.test/1", mime_type="text/csv", size=3))
        raise ValueError("Too late")

    async with Client(mcp, extensions=[FULL]) as client:
        result = await client.call_tool("export")
    assert result.is_error
    assert result.meta is None or EXTENSION_ID not in result.meta


@pytest.mark.parametrize(
    ("target", "message"),
    [
        (
            DownloadTarget(path="/files/1", mime_type="text/csv", size=3),
            snapshot("Without HTTP, a target needs a url and credentials='omit'. Pass base_url to LocalFileStore."),
        ),
        (
            DownloadTarget(url="https://a.test", credentials="include", mime_type="text/csv", size=3),
            snapshot("Without HTTP, a target needs a url and credentials='omit'. Pass base_url to LocalFileStore."),
        ),
        (
            DownloadTarget(url="http://a.test", headers={"Cookie": "a"}, mime_type="text/csv", size=3),
            snapshot("the header Cookie is not allowed"),
        ),
    ],
)
async def test_a_target_that_clients_would_reject_is_an_error_on_the_server(
    target: DownloadTarget, message: str
) -> None:
    """Spec-mandated (stdio, Targets): without HTTP, a target needs a `url` and `credentials: "omit"`."""
    files = Files()
    mcp = MCPServer("Drive", extensions=[files])

    @mcp.tool()
    async def export() -> str:
        with pytest.raises((RuntimeError, InvalidTargetError)) as exc_info:
            files.add_download(target)
        return str(exc_info.value)

    async with Client(mcp, extensions=[FULL]) as client:
        result = await client.call_tool("export")
    assert text_of(result) == message


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"file_id": "another"}, snapshot("the target's file_id is not the ID of the file")),
        ({"url": "http://storage.test/1"}, snapshot("the URL is not https")),
    ],
)
async def test_an_upload_target_that_clients_would_reject_is_an_error_on_the_server(
    changes: dict[str, Any], message: str, caplog: pytest.LogCaptureFixture
) -> None:
    """Spec-mandated (Upload Request, Targets): each `fileId` matches a file, and a `url` uses https."""
    store = MemoryStore()
    mcp, _ = drive(Files(store))

    async def create_upload(file: FileInput, **kwargs: Any) -> tuple[str, UploadTarget]:
        return "key", UploadTarget.model_validate({"file_id": file.id, "url": "https://storage.test/1", **changes})

    store.create_upload = create_upload
    async with Client(mcp, extensions=[FULL]) as client:
        with pytest.raises(MCPError) as exc_info:
            await client.call_tool("save", {"file": describe()})
    assert exc_info.value.code == INTERNAL_ERROR
    assert caplog.records[-1].exc_info is not None
    assert str(caplog.records[-1].exc_info[1]) == message


async def test_a_target_on_the_same_machine_can_use_http() -> None:
    """SDK-defined: a client accepts it if the application allows its origin, for example during development."""
    files = Files()
    mcp = MCPServer("Drive", extensions=[files])

    @mcp.tool()
    async def export() -> str:
        files.add_download(DownloadTarget(url="http://127.0.0.1:9000/1", mime_type="text/csv", size=3))
        return "Exported"

    async with Client(mcp, extensions=[FULL]) as client:
        assert text_of(await client.call_tool("export")) == "Exported"


async def test_a_tool_can_stop_reading_early() -> None:
    """SDK-defined: closing the generator also closes the store's."""
    closed: list[str] = []

    class Store(MemoryStore):
        async def stream(self, key: str) -> AsyncGenerator[bytes]:
            async with aclosing(super().stream(key)) as chunks:
                try:
                    async for chunk in chunks:
                        yield chunk
                finally:
                    closed.append(key)

    store = Store()
    files = Files(store)
    mcp = MCPServer("Drive", extensions=[files])

    @mcp.tool()
    async def preview(file: FileInput) -> str:
        assert closed == ["key-0"]
        async with aclosing(files.stream(file)) as chunks:
            first = await anext(chunks)
        assert closed == ["key-0", "key-0"]
        return first.decode()

    async with Client(mcp, extensions=[FULL]) as client:
        state = (await begin(client, "preview", {"file": describe()})).request_state
        store.files["key-0"] = CONTENT
        result = await finish(client, "preview", {"file": describe()}, state)
    assert text_of(result) == "made "


async def test_only_the_files_of_the_running_call_can_be_read() -> None:
    """SDK-defined: `Files` never returns bytes that it has not checked."""
    files = Files()
    mcp = MCPServer("Drive", extensions=[files])
    stranger = FileInput(id="stranger", mime_type="text/plain", size=1)

    @mcp.tool()
    async def save() -> str:
        with pytest.raises(RuntimeError) as exc_info:
            await files.read(stranger)
        return str(exc_info.value)

    async with Client(mcp) as client:
        result = await client.call_tool("save")
    assert text_of(result) == snapshot(
        "The file 'stranger' is not an argument of this tool call, or tools/list does not mark it as a file"
    )
    with pytest.raises(RuntimeError) as exc_info:
        await files.read(stranger)
    assert str(exc_info.value) == snapshot(
        "Files can be used only while a tool runs, on a server that has this extension"
    )


def low_level(files: Files, *, properties: dict[str, Any] | None = None, **definitions: Any) -> Server:
    """A low-level server whose only tool, `count`, is on the second page of its list."""
    file = {"type": "object", "x-mcp-file": {"maxSize": "unlimited", "accept": "text/plain"}}
    other = {"$ref": "https://schemas.test/other"}
    schema = {
        "type": "object",
        "properties": {"file": {"$ref": "#/$defs/file"}, "other": other, **(properties or {})},
        "$defs": {"file": file, **definitions},
    }

    async def list_tools(ctx: ServerRequestContext, params: PaginatedRequestParams | None) -> ListToolsResult:
        if params is None or params.cursor is None:
            return ListToolsResult(tools=[], next_cursor="2")
        return ListToolsResult(tools=[Tool(name="count", input_schema=schema)])

    async def call_tool(ctx: ServerRequestContext, params: CallToolRequestParams) -> CallToolResult:
        assert params.arguments is not None
        content = await files.read(FileInput.model_validate(params.arguments["file"]))
        return CallToolResult(content=[TextContent(text=str(len(content)))])

    server = Server("Drive", on_list_tools=list_tools, on_call_tool=call_tool)
    apply_extensions(server, [files])
    return server


async def test_a_low_level_server_receives_files() -> None:
    """SDK-defined: the schema comes from the server's `tools/list` handler."""
    store = MemoryStore()
    server = low_level(Files(store))
    server.middleware.append(RequestStateBoundary(RequestStateSecurity.ephemeral(), default_audience="Drive"))
    arguments = {"file": describe(), "other": {"id": 1}}
    async with Client(server, extensions=[FULL]) as client:
        state = (await begin(client, "count", arguments)).request_state
        store.files["key-0"] = CONTENT
        result = await finish(client, "count", arguments, state)
    assert text_of(result) == "21"


async def test_a_size_limit_can_be_any_json_number() -> None:
    """SDK-defined: `2e1` is 20."""
    server = low_level(Files(), file={"type": "object", "x-mcp-file": {"maxSize": 2e1}})
    async with Client(server, extensions=[FULL]) as client:
        result = await client.call_tool("count", {"file": describe(data=encode(CONTENT))})
    assert text_of(result) == snapshot("The file 'note.txt' is larger than 20 bytes.")


async def test_a_low_level_server_without_protected_states_asks_for_no_upload() -> None:
    """Spec-mandated (Upload Request): the server protects `requestState`. SDK-defined: a low-level server that
    does not do this still gets files in the call, and no state from the client is taken for the SDK's own."""
    server = low_level(Files(MemoryStore()))
    inline = {"file": describe(data=encode(CONTENT))}
    async with Client(server, extensions=[FULL]) as client:
        result = await finish(client, "count", inline, '{"io.modelcontextprotocol/files":{"expires_at":0}}')
        with pytest.raises(MCPError) as exc_info:
            await client.call_tool("count", {"file": describe()})
    assert text_of(result) == "21"
    assert exc_info.value.code == INTERNAL_ERROR
