"""Tests for the client side of the file transfer extension (`mcp.extensions.files.client`).

"Spec" in a docstring is the extension's draft:
https://github.com/modelcontextprotocol/experimental-ext-file-uploads/blob/de5d3fb/specification/draft/file-uploads.md

No test opens a connection: each transfer goes to a function in this process.
"""

import gzip
import hashlib
import re
import tracemalloc
from collections.abc import AsyncIterator, Callable, Sequence
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import anyio
import httpx2
import pytest
from inline_snapshot import snapshot
from mcp_types import (
    CONNECTION_CLOSED,
    HEADER_MISMATCH,
    INTERNAL_ERROR,
    INVALID_PARAMS,
    REQUEST_TIMEOUT,
    CallToolRequestParams,
    CallToolResult,
    ElicitRequest,
    ElicitRequestFormParams,
    ElicitRequestParams,
    ElicitResult,
    InputRequiredResult,
    ListToolsResult,
    PaginatedRequestParams,
    TextContent,
    Tool,
)

import mcp.extensions.files.client as files_module
from mcp import Client, ConnectionClosedError, MCPError, RequestTimeoutError
from mcp.client import ClientExtension, ClientMiddleware, ClientRequestContext, ClientSession, MCPMessage, SendNext
from mcp.extensions.files.client import DownloadTarget, FilesClient, FilesClientExtension, FileTransferError
from mcp.extensions.files.types import FileDigest, FileInput, FormField, UploadForm, UploadTarget
from mcp.server import Server, ServerRequestContext

pytestmark = pytest.mark.anyio

EXTENSION_ID = "io.modelcontextprotocol/files"
CONTENT = b"made up for this test"


@pytest.fixture(autouse=True)
def no_connections(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make a test fail if a transfer would leave this process."""

    async def refuse(*args: Any, **kwargs: Any) -> Any:
        raise NotImplementedError("A test tried to open a connection")

    monkeypatch.setattr(httpx2.AsyncHTTPTransport, "handle_async_request", refuse)
    monkeypatch.setattr(anyio, "getaddrinfo", refuse)


class Storage(httpx2.AsyncBaseTransport):
    """Answers every transfer, and records the requests with their bodies."""

    def __init__(self, respond: Callable[[httpx2.Request], httpx2.Response] = lambda _: httpx2.Response(200)) -> None:
        self.respond = respond
        self.requests: list[httpx2.Request] = []

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        await request.aread()
        self.requests.append(request)
        return self.respond(request)


Answer = CallToolResult | InputRequiredResult


def scripted(answer: Callable[[CallToolRequestParams], Answer], **settings: Any) -> Server:
    """A server whose only tool, `save`, answers with `answer`. It does not check anything itself."""

    async def list_tools(ctx: ServerRequestContext, params: PaginatedRequestParams | None) -> ListToolsResult:
        return ListToolsResult(tools=[Tool(name="save", input_schema={"type": "object"})])

    async def call_tool(ctx: ServerRequestContext, params: CallToolRequestParams) -> Answer:
        return answer(params)

    server = Server("Drive", on_list_tools=list_tools, on_call_tool=call_tool)
    server.extensions[EXTENSION_ID] = {"upload": {}, **settings}
    return server


def done(text: str = "Saved") -> CallToolResult:
    return CallToolResult(content=[TextContent(text=text)])


def ask_for(*targets: dict[str, Any], state: str | None = "state-1", **fields: Any) -> InputRequiredResult:
    return InputRequiredResult(request_state=state, _meta={EXTENSION_ID: {"uploads": list(targets)}}, **fields)


def target_for(params: CallToolRequestParams, name: str = "file", **fields: Any) -> dict[str, Any]:
    assert params.arguments is not None
    file_id = params.arguments[name]["id"]
    return {"fileId": file_id, "url": f"https://storage.test/{name}", "credentials": "omit", **fields}


def text_of(result: CallToolResult) -> str:
    assert isinstance(result.content[0], TextContent)
    return result.content[0].text


def arguments_of(params: CallToolRequestParams) -> dict[str, Any]:
    assert params.arguments is not None
    return params.arguments


async def test_a_small_file_is_sent_in_the_call() -> None:
    """Spec-defined (Capabilities): a client can send a file inline if it fits within `maxInlineBytes`."""
    calls: list[CallToolRequestParams] = []

    def save(params: CallToolRequestParams) -> Answer:
        calls.append(params)
        return done()

    storage = Storage()
    server = scripted(save, maxInlineBytes=len(CONTENT))
    async with Client(server, extensions=[FilesClientExtension(transport=storage)]) as client:
        file = await client.extension(FilesClientExtension).attach(CONTENT, name="note.txt")
        result = await client.call_tool("save", {"file": file})
    assert text_of(result) == "Saved"
    assert arguments_of(calls[0]) == {
        "file": {
            "id": file.file.id,
            "name": "note.txt",
            "mimeType": "text/plain",
            "size": 21,
            "digest": {"algorithm": "sha-256", "value": snapshot("DYMsexpo3NuJrGpX4I2dLUWfd1iLki65QdAo9wiqg_s")},
            "data": "bWFkZSB1cCBmb3IgdGhpcyB0ZXN0",
        }
    }
    assert storage.requests == []


async def test_a_large_file_is_uploaded_and_the_call_is_repeated() -> None:
    """Spec-mandated (Transfer, Retry): the request has the target's method and headers, `Content-Length`, and no
    `Content-Type` that the target does not list. The retry has the same arguments and the server's state."""
    calls: list[CallToolRequestParams] = []

    def save(params: CallToolRequestParams) -> Answer:
        calls.append(params)
        if params.request_state is None:
            return ask_for(target_for(params, headers={"X-Ticket": "t"}, _meta={"ignored": 1}, path=None))
        return done()

    storage = Storage(lambda request: httpx2.Response(201))
    async with Client(scripted(save), extensions=[FilesClientExtension(transport=storage)]) as client:
        file = await client.extension(FilesClientExtension).attach(CONTENT, name="note.txt")
        result = await client.call_tool("save", {"file": file, "folder": "a"})
    assert text_of(result) == "Saved"
    [request] = storage.requests
    assert (request.method, str(request.url), request.content) == ("PUT", "https://storage.test/file", CONTENT)
    assert dict(request.headers) == {
        "host": "storage.test",
        "x-ticket": "t",
        "content-length": "21",
        "user-agent": "mcp-python-sdk",
    }
    first, retry = calls
    assert first.arguments == retry.arguments == {"file": file, "folder": "a"}
    assert "data" not in file
    assert (first.request_state, retry.request_state) == (None, "state-1")


async def test_only_the_files_that_do_not_fit_are_uploaded() -> None:
    """Spec-mandated (Capabilities, File Arguments): `maxInlineBytes` limits the total, and an empty file has
    neither `data` nor a target. SDK-defined: the smallest files go in the call."""
    calls: list[CallToolRequestParams] = []

    def save(params: CallToolRequestParams) -> Answer:
        calls.append(params)
        if params.request_state is not None:
            return done()
        files = arguments_of(params)["files"]
        return ask_for(*(target_for(params.model_copy(update={"arguments": {"file": file}})) for file in files[:2]))

    storage = Storage()
    async with Client(scripted(save, maxInlineBytes=3), extensions=[FilesClientExtension(transport=storage)]) as client:
        attach = client.extension(FilesClientExtension).attach
        files = [await attach(content) for content in (b"12345", b"123", b"12", b"1", b"")]
        result = await client.call_tool("save", {"files": files})
    assert text_of(result) == "Saved"
    sent = [file.get("data") for file in arguments_of(calls[0])["files"]]
    assert sent == [None, None, "MTI=", "MQ==", None]
    assert sorted(request.content for request in storage.requests) == [b"123", b"12345"]


async def test_a_path_is_read_when_it_is_sent(tmp_path: Path) -> None:
    """SDK-defined: the name and the media type come from the path."""
    content = CONTENT * 10_000
    path = tmp_path / "made up.pdf"
    path.write_bytes(content)

    def save(params: CallToolRequestParams) -> Answer:
        return ask_for(target_for(params)) if params.request_state is None else done()

    storage = Storage()
    async with Client(scripted(save), extensions=[FilesClientExtension(transport=storage)]) as client:
        file = await client.extension(FilesClientExtension).attach(path)
        result = await client.call_tool("save", {"file": file})
    assert text_of(result) == "Saved"
    assert (file["name"], file["mimeType"], file["size"]) == ("made up.pdf", "application/pdf", len(content))
    assert file.file.digest is not None
    assert storage.requests[0].content == content


@pytest.mark.parametrize(
    ("name", "mime_type"),
    [
        ("note.txt", "text/plain"),
        ("orders.csv.gz", "application/gzip"),
        ("orders.csv.bz2", "application/octet-stream"),
        ("no-extension", "application/octet-stream"),
        (None, "application/octet-stream"),
    ],
)
async def test_the_media_type_is_a_guess_from_the_name(name: str | None, mime_type: str) -> None:
    """SDK-defined. A compressed file is not of the type of its content."""
    async with Client(scripted(never), extensions=[FilesClientExtension()]) as client:
        file = await client.extension(FilesClientExtension).attach(CONTENT, name=name)
    assert (file.get("name"), file["mimeType"]) == (name, mime_type)


async def upload_to(
    files: FilesClientExtension,
    *,
    content: bytes = CONTENT,
    name: str | None = "note.txt",
    mime_type: str | None = None,
    **target: Any,
) -> tuple[CallToolResult, int]:
    """Make a call whose file the server wants at `target`. Return the result, and how often the tool was called."""
    calls: list[CallToolRequestParams] = []

    def save(params: CallToolRequestParams) -> Answer:
        calls.append(params)
        return done() if params.request_state else ask_for({**target_for(params), **target})

    async with Client(scripted(save), extensions=[files]) as client:
        file = await client.extension(FilesClientExtension).attach(content, name=name, mime_type=mime_type)
        return await client.call_tool("save", {"file": file}), len(calls)


def boundary_of(request: httpx2.Request) -> str:
    match = re.fullmatch(r"multipart/form-data; boundary=([0-9a-f]{64})", request.headers["content-type"])
    assert match is not None
    return match[1]


async def test_a_form_target_gets_the_fields_and_then_the_file() -> None:
    """Spec-mandated (Transfer): `multipart/form-data` with the fields in order and the file as the last part."""
    storage = Storage(lambda request: httpx2.Response(204))
    fields = [{"name": "key", "value": "staging/é"}, {"name": "policy", "value": "p"}, {"name": "key", "value": ""}]
    result, calls = await upload_to(
        FilesClientExtension(transport=storage), method="POST", form={"fields": fields, "fileField": "upload"}
    )
    assert (text_of(result), calls) == ("Saved", 2)
    [request] = storage.requests
    assert request.method == "POST"
    assert request.headers["content-length"] == str(len(request.content))
    assert request.content.decode().replace(boundary_of(request), "BOUNDARY").replace("\r\n", "\n") == snapshot("""\
--BOUNDARY
Content-Disposition: form-data; name="key"

staging/é
--BOUNDARY
Content-Disposition: form-data; name="policy"

p
--BOUNDARY
Content-Disposition: form-data; name="key"


--BOUNDARY
Content-Disposition: form-data; name="upload"; filename="note.txt"
Content-Type: text/plain

made up for this test
--BOUNDARY--
""")


async def test_each_form_has_its_own_boundary() -> None:
    """Spec-mandated (Transfer): the boundary is random, so a file cannot end its part early."""
    storage = Storage()
    for _ in range(2):
        await upload_to(
            FilesClientExtension(transport=storage), method="POST", form={"fields": [], "fileField": "file"}
        )
    first, second = storage.requests
    assert boundary_of(first) != boundary_of(second)


@pytest.mark.parametrize(
    ("name", "mime_type", "expected"),
    [
        ("report.pdf", None, 'filename="report.pdf"|application/pdf'),
        (None, None, 'filename="file"|application/octet-stream'),
        ("C:\\fakepath\\a.txt", None, 'filename="a.txt"|text/plain'),
        ("../../a.txt", None, 'filename="a.txt"|text/plain'),
        ("folder/..", None, 'filename="file"|application/octet-stream'),
        ("folder/", None, 'filename="file"|application/octet-stream'),
        ('a"b\r\nc%22.txt', None, 'filename="a%22b%0D%0Ac%22.txt"|text/plain'),
        ("résumé 1.txt", None, 'filename="résumé 1.txt"|text/plain'),
        ("a.txt", "text/plain; charset=utf-8", 'filename="a.txt"|text/plain; charset=utf-8'),
        ("a.txt", "text/plain;", 'filename="a.txt"|text/plain;'),
        ("a.txt", "not a type", 'filename="a.txt"|application/octet-stream'),
        ("a.txt", "text/plain\r\nX-Injected: 1", 'filename="a.txt"|application/octet-stream'),
    ],
)
async def test_the_file_part_has_a_safe_name_and_type(name: str | None, mime_type: str | None, expected: str) -> None:
    """Spec-mandated (Transfer): the rules for `filename` and for the file part's `Content-Type`."""
    storage = Storage()
    form: dict[str, Any] = {"fields": [], "fileField": "file"}
    await upload_to(FilesClientExtension(transport=storage), name=name, mime_type=mime_type, method="POST", form=form)
    head = storage.requests[0].content.partition(b"\r\n\r\n")[0].decode()
    filename, content_type = expected.split("|")
    assert head.split("\r\n")[1:] == [
        f'Content-Disposition: form-data; name="file"; {filename}',
        f"Content-Type: {content_type}",
    ]


@pytest.mark.parametrize(
    ("server_url", "target", "url"),
    [
        ("https://drive.test/mcp", {"path": "/uploads/1"}, "https://drive.test/mcp/uploads/1"),
        ("https://drive.test/mcp/?tenant=a%20b", {"path": "/u"}, "https://drive.test/mcp/u?tenant=a%20b"),
        ("https://drive.test", {"path": "/u"}, "https://drive.test/u"),
        ("https://user:secret@drive.test/mcp#part", {"path": "/u"}, "https://drive.test/mcp/u"),
        ("https://Drive.test:443/mcp", {"path": "/u"}, "https://drive.test/mcp/u"),
        ("http://127.0.0.1:8000/mcp", {"path": "/u"}, "http://127.0.0.1:8000/mcp/u"),
        ("http://localhost:8000/mcp", {"path": "/u"}, "http://localhost:8000/mcp/u"),
        ("https://drive.test/mcp", {"url": "https://DRIVE.test:443/other"}, "https://drive.test/other"),
    ],
)
async def test_a_target_on_the_server_can_ask_for_its_credential(
    server_url: str, target: dict[str, Any], url: str
) -> None:
    """Spec-mandated (Credentials, Resolving `path`): the path is appended to the path of the MCP address, before
    its query. `include` sends the MCP credential, and only to the server's own origin."""
    storage = Storage()

    async def authorization(url: str) -> str:
        assert url == server_url
        return "Bearer made-up"

    files = FilesClientExtension(server_url=server_url, authorization=authorization, transport=storage)
    if "path" in target:
        target = {"url": None, **target}
    result, calls = await upload_to(files, **target, credentials="include")
    assert (text_of(result), calls) == ("Saved", 2)
    assert str(storage.requests[0].url) == url
    assert storage.requests[0].headers["authorization"] == "Bearer made-up"


async def test_a_target_that_omits_the_credential_does_not_get_it() -> None:
    """Spec-mandated (Credentials). The extension also sends no credential if the application has none now."""
    storage = Storage()

    async def authorization(url: str) -> str | None:
        return None

    files = FilesClientExtension(server_url="https://drive.test/mcp", authorization=authorization, transport=storage)
    await upload_to(files, url=None, path="/u", credentials="omit")
    await upload_to(files, url=None, path="/u", credentials="include")
    assert ["authorization" in request.headers for request in storage.requests] == [False, False]


async def test_an_error_from_the_application_is_raised_as_it_is() -> None:
    """SDK-defined: the file is not sent, and the caller sees why its own function failed."""
    storage = Storage()

    async def authorization(url: str) -> str:
        raise LookupError("Nobody is signed in")

    def ask(params: CallToolRequestParams) -> Answer:
        return ask_for(target_for(params, url=None, path="/u", credentials="include"))

    files = FilesClientExtension(server_url="https://drive.test/mcp", authorization=authorization, transport=storage)
    async with Client(scripted(ask), extensions=[files]) as client:
        file = await client.extension(FilesClientExtension).attach(CONTENT)
        with pytest.raises(LookupError):
            await client.call_tool("save", {"file": file})
    assert storage.requests == []


@pytest.mark.parametrize(
    "allowed_origins", ["https://storage.test", ["storage.test"], ["ftp://storage.test"], ["https://"]]
)
def test_an_allowed_origin_needs_a_scheme_and_a_host(allowed_origins: Sequence[str]) -> None:
    """SDK-defined: no target could match another value."""
    with pytest.raises(ValueError):
        FilesClientExtension(allowed_origins=allowed_origins)


FORM: dict[str, Any] = {"fields": [{"name": "key", "value": "a"}], "fileField": "file"}


@pytest.mark.parametrize(
    ("target", "message"),
    [
        # 1. The target has exactly the members of its type.
        ({"path": "/u"}, snapshot("the target needs exactly one of url and path.")),
        ({"url": None}, snapshot("the target needs exactly one of url and path.")),
        ({"credentials": None}, snapshot("the target's credentials is missing.")),
        ({"credentials": "same-origin"}, snapshot("the target's credentials is not valid.")),
        ({"method": "PATCH"}, snapshot("the target's method is not valid.")),
        (
            {"expiresAt": "2026-11-04"},
            snapshot("the target's expiresAt is not valid."),
        ),
        (
            {"expiresAt": "2026-11-04T18:30:00"},
            snapshot("the target's expiresAt is not valid."),
        ),
        ({"headers": {"X-Size": 1}}, snapshot("the target's headers.X-Size is not valid.")),
        ({"checksum": "a"}, snapshot("the target's checksum is not allowed.")),
        (
            {"method": "POST", "form": {**FORM, "fields": [{"name": "a", "value": "b", "type": "c"}]}},
            snapshot("the target's form.fields.0.type is not allowed."),
        ),
        # 2. The URL or path.
        ({"url": "http://storage.test/1"}, snapshot("the URL is not https.")),
        ({"url": "/1"}, snapshot("the URL is not an absolute https URL.")),
        ({"url": "https://user@storage.test/1"}, snapshot("the URL contains user information.")),
        ({"url": "https://[::1/"}, snapshot("the URL is not valid.")),
        ({"url": "https://storage.test:99999/"}, snapshot("the URL is not valid.")),
        ({"url": "https://storage.test\\@other.test/1"}, snapshot("the URL is not an absolute https URL.")),
        ({"url": None, "path": "u"}, snapshot("the path is not valid.")),
        ({"url": None, "path": "/a/../b"}, snapshot("the path is not valid.")),
        ({"url": None, "path": "/a//b"}, snapshot("the path is not valid.")),
        ({"url": None, "path": "/a%2Fb"}, snapshot("the path is not valid.")),
        ({"url": None, "path": "/a?b=c"}, snapshot("the path is not valid.")),
        ({"url": None, "path": "/a\n"}, snapshot("the path is not valid.")),
        # 3. Headers that no target can set.
        ({"headers": {"authorization": "Bearer a"}}, snapshot("the header authorization is not allowed.")),
        ({"headers": {"Cookie": "a=b"}}, snapshot("the header Cookie is not allowed.")),
        ({"headers": {"Host": "other.test"}}, snapshot("the header Host is not allowed.")),
        ({"headers": {"Content-Length": "1"}}, snapshot("the header Content-Length is not allowed.")),
        ({"headers": {"Transfer-Encoding": "chunked"}}, snapshot("the header Transfer-Encoding is not allowed.")),
        ({"headers": {"Sec-Fetch-Site": "none"}}, snapshot("the header Sec-Fetch-Site is not allowed.")),
        ({"headers": {"Proxy-Authorization": "a"}}, snapshot("the header Proxy-Authorization is not allowed.")),
        ({"headers": {"X A": "a"}}, snapshot("a header name or value is not valid.")),
        ({"headers": {"X-A": "a\r\nX-B: b"}}, snapshot("a header name or value is not valid.")),
        ({"headers": {"X-HTTP-Method": "PUT, trace"}}, snapshot("the header X-HTTP-Method is not allowed.")),
        # 4. Headers that a target on the server cannot set.
        (
            {"url": None, "path": "/u", "headers": {"X-Forwarded-Host": "a"}},
            snapshot("the header X-Forwarded-Host is not allowed on this target."),
        ),
        (
            {"url": "https://drive.test/u", "credentials": "include", "headers": {"Forwarded": "a"}},
            snapshot("the header Forwarded is not allowed on this target."),
        ),
        # 5. Forms.
        ({"form": FORM}, snapshot("a form needs the method POST.")),
        (
            {"method": "POST", "form": FORM, "headers": {"content-type": "text/plain"}},
            snapshot("a form target cannot describe the body in its headers."),
        ),
        (
            {"method": "POST", "form": {**FORM, "fileField": ""}},
            snapshot("a form field has a name that is not allowed."),
        ),
        (
            {"method": "POST", "form": {**FORM, "fileField": "key"}},
            snapshot("a form field has the name of the file's field."),
        ),
        (
            {"method": "POST", "form": {**FORM, "fileField": 'a"'}},
            snapshot("a form field has a name that is not allowed."),
        ),
        (
            {"method": "POST", "form": {**FORM, "fields": [{"name": "a\n", "value": "b"}]}},
            snapshot("a form field has a name that is not allowed."),
        ),
        (
            {"method": "POST", "form": {**FORM, "fields": [{"name": "a", "value": "b\r\n"}]}},
            snapshot("a form field has a value that is not allowed."),
        ),
        # The credential goes only to the server.
        (
            {"credentials": "include"},
            snapshot("the target asks for the credential of the MCP server on another origin."),
        ),
        (
            {"url": "https://drive.test:8443/u", "credentials": "include"},
            snapshot("the target asks for the credential of the MCP server on another origin."),
        ),
        # The server offers each file once.
        ({"fileId": "another"}, snapshot("the targets are not for the files of this call.")),
    ],
)
async def test_a_target_that_breaks_a_rule_fails_the_call(target: dict[str, Any], message: str) -> None:
    """Spec-mandated (Targets, Transfer): the client rejects the target, sends nothing and does not retry."""

    async def authorization(url: str) -> str:
        raise NotImplementedError

    storage = Storage()
    files = FilesClientExtension(server_url="https://drive.test/mcp", authorization=authorization, transport=storage)
    result, calls = await upload_to(files, **target)
    assert result.is_error
    assert text_of(result).removeprefix("The tool did not run because an upload failed: ") == message
    assert (storage.requests, calls) == ([], 1)


@pytest.mark.parametrize(
    ("files", "target", "message"),
    [
        (
            FilesClientExtension(),
            {"url": None, "path": "/u"},
            snapshot("the target is on the MCP server, whose URL is not known without server_url."),
        ),
        (
            FilesClientExtension(server_url="https://drive.test/mcp"),
            {"url": "https://drive.test/u", "credentials": "include"},
            snapshot("the target asks for the credential of the MCP server, which is not configured."),
        ),
        (
            FilesClientExtension(server_url="http://drive.test/mcp"),
            {"url": None, "path": "/u"},
            snapshot("the target is on an http server that is not in allowed_origins."),
        ),
        (
            FilesClientExtension(only_allowed_origins=True, allowed_origins=["https://other.test"]),
            {},
            snapshot("the URL's origin is not in allowed_origins."),
        ),
        (
            FilesClientExtension(server_url="https://drive.test/mcp", only_allowed_origins=True),
            {"url": "https://drive.test/u"},
            snapshot("the URL's origin is not in allowed_origins."),
        ),
        (
            FilesClientExtension(allowed_origins=["http://storage.test"]),
            {"url": "http://storage.test/1"},
            snapshot("the URL is not https."),
        ),
    ],
)
async def test_a_target_that_the_application_does_not_allow_fails_the_call(
    files: FilesClientExtension, target: dict[str, Any], message: str
) -> None:
    """Spec-mandated (stdio, Credentials, Resolving `path`, Server-Directed Requests)."""
    result, calls = await upload_to(files, **target)
    assert text_of(result).removeprefix("The tool did not run because an upload failed: ") == message
    assert calls == 1


def respond_with(status: int, **headers: str) -> Callable[[httpx2.Request], httpx2.Response]:
    return lambda request: httpx2.Response(status, headers=headers)


def break_off(request: httpx2.Request) -> httpx2.Response:
    raise httpx2.ReadError(f"Lost the connection to {request.url}")


@pytest.mark.parametrize(
    ("respond", "target", "message"),
    [
        (
            respond_with(403),
            {},
            snapshot("The tool did not run because an upload failed: the target responded with HTTP status 403."),
        ),
        (
            respond_with(401, **{"www-authenticate": "Bearer"}),
            {},
            snapshot("The tool did not run because an upload failed: the target responded with HTTP status 401."),
        ),
        (
            respond_with(302, location="https://other.test/"),
            {},
            snapshot("The tool did not run because an upload failed: the target responded with HTTP status 302."),
        ),
        (
            break_off,
            {},
            snapshot("The tool did not run because an upload failed: the connection to the target failed (ReadError)."),
        ),
        (
            respond_with(200),
            {"expiresAt": "2026-01-01T00:00:00Z"},
            snapshot("The tool did not run because an upload failed: the target has expired."),
        ),
    ],
)
async def test_a_failed_upload_ends_the_call(
    respond: Callable[[httpx2.Request], httpx2.Response], target: dict[str, Any], message: str
) -> None:
    """Spec-mandated (Transfer, Targets): only `2xx` is success. The client does not follow a redirect, look for an
    authorization server, send the file again or send the retry. SDK-defined: the message has no URL."""
    storage = Storage(respond)
    result, calls = await upload_to(FilesClientExtension(transport=storage), **target)
    assert result.is_error
    assert text_of(result) == message
    assert calls == 1
    assert len(storage.requests) == (0 if target else 1)


async def test_no_file_is_sent_if_the_last_target_breaks_a_rule() -> None:
    """Spec-mandated (Targets): the client checks every target before it starts the first upload."""
    storage = Storage()

    def save(params: CallToolRequestParams) -> Answer:
        assert params.request_state is None
        *names, last = arguments_of(params)
        valid = [target_for(params, name) for name in names]
        return ask_for(*valid, target_for(params, last, url="http://storage.test/last"))

    async with Client(scripted(save), extensions=[FilesClientExtension(transport=storage)]) as client:
        arguments = {
            f"file-{number}": await client.extension(FilesClientExtension).attach(CONTENT) for number in range(10)
        }
        result = await client.call_tool("save", arguments)
    assert text_of(result) == snapshot("The tool did not run because an upload failed: the URL is not https.")
    assert storage.requests == []


async def test_a_call_uploads_a_few_files_at_a_time() -> None:
    """SDK-defined: a call with many files opens four connections at once, and not one for each file."""
    running, most, enough = 0, 0, anyio.Event()

    class SlowStorage(httpx2.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
            nonlocal running, most
            running += 1
            most = max(most, running)
            if running == 4:
                enough.set()
            await enough.wait()
            running -= 1
            return httpx2.Response(200)

    def save(params: CallToolRequestParams) -> Answer:
        return done() if params.request_state else ask_for(*(target_for(params, name) for name in arguments_of(params)))

    with anyio.fail_after(5):
        async with Client(scripted(save), extensions=[FilesClientExtension(transport=SlowStorage())]) as client:
            arguments = {
                f"file-{number}": await client.extension(FilesClientExtension).attach(CONTENT) for number in range(10)
            }
            result = await client.call_tool("save", arguments)
    assert text_of(result) == "Saved"
    assert most == 4


async def test_the_first_failed_upload_stops_the_others() -> None:
    """Spec-recommended (Transfer): the client stops the other transfers of the call."""
    started, stopped = anyio.Event(), anyio.Event()

    class SlowStorage(httpx2.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
            if request.url.path == "/broken":
                await started.wait()
                return httpx2.Response(500)
            started.set()
            try:
                await anyio.sleep_forever()
            finally:
                stopped.set()
            raise NotImplementedError

    def save(params: CallToolRequestParams) -> Answer:
        assert params.request_state is None
        return ask_for(target_for(params, "slow"), target_for(params, "broken"))

    with anyio.fail_after(5):
        async with Client(scripted(save), extensions=[FilesClientExtension(transport=SlowStorage())]) as client:
            attach = client.extension(FilesClientExtension).attach
            result = await client.call_tool("save", {"slow": await attach(b"1"), "broken": await attach(b"2")})
    assert text_of(result) == snapshot(
        "The tool did not run because an upload failed: the target responded with HTTP status 500."
    )
    assert stopped.is_set()


def ask_user() -> ElicitRequest:
    schema: dict[str, Any] = {"type": "object", "properties": {}}
    return ElicitRequest(params=ElicitRequestFormParams(message="Sure?", requested_schema=schema))


async def accept(context: ClientRequestContext, params: ElicitRequestParams) -> ElicitResult:
    return ElicitResult(action="accept", content={})


INVALID_REQUESTS: list[Callable[[dict[str, Any]], Answer]] = [
    lambda target: ask_for(),
    lambda target: ask_for(target, target),
    lambda target: ask_for(target, {**target, "fileId": "another"}),
    lambda target: ask_for(target, {}),
    lambda target: ask_for(target, input_requests={"sure": ask_user()}),
    lambda target: ask_for(target, input_requests={}),
    lambda target: InputRequiredResult(request_state="1", _meta={EXTENSION_ID: {"uploads": target}}),
]


@pytest.mark.parametrize("answer", INVALID_REQUESTS)
async def test_an_upload_request_that_is_not_valid_fails_the_call(answer: Callable[[dict[str, Any]], Answer]) -> None:
    """Spec-mandated (Transfer): one target for each file, a `requestState` and no `inputRequests`."""
    storage = Storage()
    calls: list[CallToolRequestParams] = []

    def save(params: CallToolRequestParams) -> Answer:
        calls.append(params)
        return answer(target_for(params))

    async with Client(scripted(save), extensions=[FilesClientExtension(transport=storage)]) as client:
        file = await client.extension(FilesClientExtension).attach(CONTENT)
        result = await client.call_tool("save", {"file": file})
    assert result.is_error
    assert text_of(result).startswith("The tool did not run")
    assert (storage.requests, len(calls)) == ([], 1)


async def test_an_upload_request_without_a_state_fails_the_call() -> None:
    """Spec-mandated (Transfer). The SDK's server cannot send this, so a second extension answers the call."""
    storage = Storage()
    calls: list[str] = []

    class Answering(ClientExtension):
        identifier = "com.example/answering"

        def middleware_layers(self) -> Sequence[ClientMiddleware]:
            return [self.answer]

        async def answer(self, message: MCPMessage[ClientSession], call_next: SendNext) -> dict[str, Any]:
            if message.method != "tools/call":
                return await call_next(message)
            calls.append(message.method)
            target = {
                "fileId": message.params["arguments"]["file"]["id"],
                "url": "https://a.test",
                "credentials": "omit",
            }
            return {"resultType": "input_required", "_meta": {EXTENSION_ID: {"uploads": [target]}}}

    def save(params: CallToolRequestParams) -> Answer:
        raise NotImplementedError

    async with Client(scripted(save), extensions=[FilesClientExtension(transport=storage), Answering()]) as client:
        file = await client.extension(FilesClientExtension).attach(CONTENT)
        result = await client.call_tool("save", {"file": file})
    assert text_of(result) == snapshot("The tool did not run: the server's request for the files is not valid.")
    assert (storage.requests, calls) == ([], ["tools/call"])


async def test_null_input_requests_count_as_absent() -> None:
    """Spec-defined (Transfer): a client can accept `inputRequests: null` in an upload request. The SDK's server leaves
    out a null, so a second extension adds it."""
    storage = Storage()

    class AddNull(ClientExtension):
        identifier = "com.example/add-null"

        def middleware_layers(self) -> Sequence[ClientMiddleware]:
            return [self.add_null]

        async def add_null(self, message: MCPMessage[ClientSession], call_next: SendNext) -> dict[str, Any]:
            result = await call_next(message)
            return {**result, "inputRequests": None} if result.get("resultType") == "input_required" else result

    def save(params: CallToolRequestParams) -> Answer:
        return done() if params.request_state else ask_for(target_for(params))

    async with Client(scripted(save), extensions=[FilesClientExtension(transport=storage), AddNull()]) as client:
        file = await client.extension(FilesClientExtension).attach(CONTENT)
        result = await client.call_tool("save", {"file": file})
    assert text_of(result) == "Saved"
    assert len(storage.requests) == 1


async def test_the_server_can_ask_the_user_before_the_upload() -> None:
    """Spec-defined (Upload Request): the upload request does not have to be the first answer."""
    storage = Storage()
    states: list[str | None] = []

    def save(params: CallToolRequestParams) -> Answer:
        states.append(params.request_state)
        if params.request_state is None:
            return InputRequiredResult(request_state="asked", input_requests={"sure": ask_user()})
        return ask_for(target_for(params)) if params.request_state == "asked" else done()

    extensions = [FilesClientExtension(transport=storage)]
    async with Client(scripted(save), extensions=extensions, elicitation_callback=accept) as client:
        file = await client.extension(FilesClientExtension).attach(CONTENT)
        result = await client.call_tool("save", {"file": file})
    assert text_of(result) == "Saved"
    assert states == [None, "asked", "state-1"]
    assert len(storage.requests) == 1


async def test_the_server_can_ask_the_user_after_the_upload() -> None:
    """Spec-mandated (Retry): the next retry has the new state. It is not a reason to send the file again."""
    storage = Storage()
    states: list[str | None] = []

    def save(params: CallToolRequestParams) -> Answer:
        states.append(params.request_state)
        if params.request_state is None:
            return ask_for(target_for(params))
        if params.request_state == "state-1":
            return InputRequiredResult(request_state="state-2", input_requests={"sure": ask_user()})
        return done()

    extensions = [FilesClientExtension(transport=storage)]
    async with Client(scripted(save), extensions=extensions, elicitation_callback=accept) as client:
        file = await client.extension(FilesClientExtension).attach(CONTENT)
        result = await client.call_tool("save", {"file": file})
    assert text_of(result) == "Saved"
    assert states == [None, "state-1", "state-2"]
    assert len(storage.requests) == 1


FORGETFUL: list[tuple[Callable[[CallToolRequestParams], Answer], str]] = [
    (
        lambda params: ask_for(target_for(params), state="state-2"),
        snapshot("The call was stopped because the server asked for the files twice. The tool may have run."),
    ),
    (
        lambda params: InputRequiredResult(input_requests={"sure": ask_user()}),
        snapshot("The call was stopped because the server lost its state. The tool may have run."),
    ),
]


@pytest.mark.parametrize(("second", "message"), FORGETFUL)
async def test_a_server_that_forgets_the_upload_fails_the_call(
    second: Callable[[CallToolRequestParams], Answer], message: str
) -> None:
    """Spec-mandated (Transfer): the client does not act on a second upload request in the call. SDK-defined: it
    also stops if the server sends no state, because the next retry would look like a new call."""
    storage = Storage()
    states: list[str | None] = []

    def save(params: CallToolRequestParams) -> Answer:
        states.append(params.request_state)
        return ask_for(target_for(params)) if params.request_state is None else second(params)

    extensions = [FilesClientExtension(transport=storage)]
    async with Client(scripted(save), extensions=extensions, elicitation_callback=accept) as client:
        file = await client.extension(FilesClientExtension).attach(CONTENT)
        result = await client.call_tool("save", {"file": file})
    assert result.is_error
    assert text_of(result) == message
    assert states == [None, "state-1"]
    assert len(storage.requests) == 1


@pytest.mark.parametrize("code", [INVALID_PARAMS, INTERNAL_ERROR])
async def test_an_error_after_the_upload_says_that_the_tool_may_have_run(code: int) -> None:
    """Spec-mandated (Repeated Retries): the outcome is unknown, and the client does not send the retry again."""
    states: list[str | None] = []

    def save(params: CallToolRequestParams) -> Answer:
        states.append(params.request_state)
        if params.request_state is None:
            return ask_for(target_for(params))
        raise MCPError(code=code, message="Made up")

    async with Client(scripted(save), extensions=[FilesClientExtension(transport=Storage())]) as client:
        file = await client.extension(FilesClientExtension).attach(CONTENT)
        result = await client.call_tool("save", {"file": file})
    assert result.is_error
    assert text_of(result) == snapshot(
        "The files were uploaded, but the call ended with an error: Made up. "
        "The tool may have run, so check before you call it again."
    )
    assert states == [None, "state-1"]


@pytest.mark.parametrize(
    "error",
    [
        RequestTimeoutError(code=REQUEST_TIMEOUT, message="Made up"),
        ConnectionClosedError(code=CONNECTION_CLOSED, message="Made up"),
    ],
)
async def test_no_answer_after_the_upload_says_that_the_tool_may_have_run(error: MCPError) -> None:
    """Spec-mandated (Repeated Retries): the same holds if no response arrives. A second extension raises what the
    session raises then, so this test does not have to wait."""

    class Losing(ClientExtension):
        identifier = "com.example/losing"

        def middleware_layers(self) -> Sequence[ClientMiddleware]:
            return [self.lose]

        async def lose(self, message: MCPMessage[ClientSession], call_next: SendNext) -> dict[str, Any]:
            if "requestState" in message.params:
                raise error
            return await call_next(message)

    server = scripted(lambda params: ask_for(target_for(params)))
    async with Client(server, extensions=[FilesClientExtension(transport=Storage()), Losing()]) as client:
        file = await client.extension(FilesClientExtension).attach(CONTENT)
        result = await client.call_tool("save", {"file": file})
    assert result.is_error
    assert text_of(result) == snapshot(
        "The files were uploaded, but the call ended with an error: Made up. "
        "The tool may have run, so check before you call it again."
    )


async def test_an_error_before_an_upload_is_raised_as_usual() -> None:
    """SDK-defined: without an upload, the extension changes no error."""

    def save(params: CallToolRequestParams) -> Answer:
        raise MCPError(code=INVALID_PARAMS, message="Made up")

    async with Client(scripted(save), extensions=[FilesClientExtension()]) as client:
        with pytest.raises(MCPError) as exc_info:
            await client.call_tool("save", {"file": await client.extension(FilesClientExtension).attach(CONTENT)})
    assert exc_info.value.message == "Made up"


async def test_a_header_mismatch_after_the_upload_is_retried() -> None:
    """Spec-mandated (Repeated Retries): the client can send the retry again if it knows that the server did not
    process it. `Client` does this once after `HEADER_MISMATCH`, and the file is not uploaded again."""
    storage = Storage()
    states: list[str | None] = []

    def save(params: CallToolRequestParams) -> Answer:
        states.append(params.request_state)
        if params.request_state is None:
            return ask_for(target_for(params))
        if len(states) == 2:
            raise MCPError(code=HEADER_MISMATCH, message="Made up")
        return done()

    async with Client(scripted(save), extensions=[FilesClientExtension(transport=storage)]) as client:
        file = await client.extension(FilesClientExtension).attach(CONTENT)
        result = await client.call_tool("save", {"file": file})
    assert text_of(result) == "Saved"
    assert states == [None, "state-1", "state-1"]
    assert len(storage.requests) == 1


@pytest.mark.parametrize("same_file", [False, True])
async def test_a_server_cannot_get_a_file_twice_by_repeating_a_state(same_file: bool) -> None:
    """Spec-mandated (Upload Request): a second upload request fails the call. That also holds if another call had
    the same `requestState` and has ended."""
    storage = Storage()
    answers = [done()]

    def save(params: CallToolRequestParams) -> Answer:
        return answers.pop() if params.request_state and answers else ask_for(target_for(params), state="same")

    async with Client(scripted(save), extensions=[FilesClientExtension(transport=storage)]) as client:
        calls = [{"file": await client.extension(FilesClientExtension).attach(CONTENT)} for _ in range(2)]
        if same_file:
            calls[1] = calls[0]
        for arguments in calls:
            await client.session.call_tool("save", arguments, allow_input_required=True)
        results = [await client.session.call_tool("save", arguments, request_state="same") for arguments in calls]
    assert [text_of(result) for result in results] == snapshot(
        ["Saved", "The call was stopped because the server asked for the files twice. The tool may have run."]
    )
    assert len(storage.requests) == 2


async def test_a_server_cannot_get_a_file_twice_with_the_state_of_another_call() -> None:
    """Spec-mandated (Upload Request): a second upload request also fails the call if a call without a file had the
    same `requestState` at that time."""
    storage = Storage()

    def save(params: CallToolRequestParams) -> Answer:
        if arguments_of(params):
            return ask_for(target_for(params), state="same")
        return done() if params.request_state else InputRequiredResult(request_state="same")

    async with Client(scripted(save), extensions=[FilesClientExtension(transport=storage)]) as client:
        first, second = [{"file": await client.extension(FilesClientExtension).attach(CONTENT)} for _ in range(2)]
        for arguments in (first, {}, second):
            await client.session.call_tool("save", arguments, allow_input_required=True)
        results = [
            await client.session.call_tool("save", arguments, request_state="same") for arguments in ({}, first, second)
        ]
    stopped = "The call was stopped because the server asked for the files twice. The tool may have run."
    assert [text_of(result) for result in results] == ["Saved", stopped, stopped]
    assert len(storage.requests) == 2


async def test_a_file_can_be_sent_in_several_calls() -> None:
    """SDK-defined: the client forgets an upload once the call has its result, also if the next call gets its state."""
    storage = Storage()

    def save(params: CallToolRequestParams) -> Answer:
        if params.request_state is None:
            return InputRequiredResult(input_requests={"name": ask_user()}, request_state="same")
        return ask_for(target_for(params), state="same") if params.input_responses else done()

    files = FilesClientExtension(transport=storage)
    async with Client(scripted(save), extensions=[files], elicitation_callback=accept) as client:
        file = await client.extension(FilesClientExtension).attach(CONTENT)
        results = [await client.call_tool("save", {"file": file}) for _ in range(2)]
    assert [text_of(result) for result in results] == ["Saved", "Saved"]
    assert len(storage.requests) == 2


@pytest.mark.parametrize(("settings", "uploads"), [({}, 1), ({"upload": None}, 0)])
async def test_the_client_limits_how_much_it_sends_in_a_call(
    settings: dict[str, Any], uploads: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """SDK-defined: the server cannot make it hold a file of any size in memory, if it can upload the file instead."""
    monkeypatch.setattr(files_module, "_MAX_INLINE_BYTES", 10)
    storage = Storage()

    def save(params: CallToolRequestParams) -> Answer:
        return done() if params.request_state or uploads == 0 else ask_for(target_for(params))

    async with Client(
        scripted(save, maxInlineBytes=10**15, **settings), extensions=[FilesClientExtension(transport=storage)]
    ) as client:
        result = await client.call_tool("save", {"file": await client.extension(FilesClientExtension).attach(CONTENT)})
    assert text_of(result) == "Saved"
    assert len(storage.requests) == uploads


async def test_a_call_that_is_forgotten_while_it_runs_still_ends(monkeypatch: pytest.MonkeyPatch) -> None:
    """SDK-defined: the client remembers a limited number of open calls, so another call can push this one out."""
    monkeypatch.setattr(files_module, "_MAX_OPEN_CALLS", 1)
    first_is_running, second_is_done = anyio.Event(), anyio.Event()

    async def save(ctx: ServerRequestContext, params: CallToolRequestParams) -> Answer:
        title = arguments_of(params)["title"]
        if params.request_state is None:
            return ask_for(target_for(params), state=title)
        if title == "first":
            first_is_running.set()
            await second_is_done.wait()
        return done(title)

    async def call(title: str) -> None:
        file = await client.extension(FilesClientExtension).attach(CONTENT)
        assert text_of(await client.call_tool("save", {"file": file, "title": title})) == title

    server = scripted(never)
    server.add_request_handler("tools/call", CallToolRequestParams, save)
    with anyio.fail_after(5):
        async with (
            Client(server, extensions=[FilesClientExtension(transport=Storage())]) as client,
            anyio.create_task_group() as tg,
        ):
            tg.start_soon(call, "first")
            await first_is_running.wait()
            await call("second")
            second_is_done.set()


async def test_a_call_that_was_forgotten_still_ends(monkeypatch: pytest.MonkeyPatch) -> None:
    """SDK-defined: the client remembers a limited number of open calls, so abandoned ones cannot fill the memory.
    Past the limit it can no longer tell that an error came after an upload."""
    monkeypatch.setattr(files_module, "_MAX_OPEN_CALLS", 0)

    def save(params: CallToolRequestParams) -> Answer:
        if params.request_state is None:
            return ask_for(target_for(params))
        raise MCPError(code=INVALID_PARAMS, message="Made up")

    async with Client(scripted(save), extensions=[FilesClientExtension(transport=Storage())]) as client:
        with pytest.raises(MCPError):
            await client.call_tool("save", {"file": await client.extension(FilesClientExtension).attach(CONTENT)})


@pytest.mark.parametrize(
    ("settings", "mode", "message"),
    [
        (
            None,
            "auto",
            snapshot("The extension 'io.modelcontextprotocol/files' was not negotiated (protocol version 2026-07-28)"),
        ),
        (
            {"upload": {}, "revision": "2"},
            "auto",
            snapshot("The extension 'io.modelcontextprotocol/files' was not negotiated (protocol version 2026-07-28)"),
        ),
        (
            {"upload": {}},
            "legacy",
            snapshot("The extension 'io.modelcontextprotocol/files' was not negotiated (protocol version 2025-11-25)"),
        ),
    ],
)
async def test_files_cannot_be_attached_for_a_server_without_the_extension(
    settings: dict[str, Any] | None, mode: Any, message: str
) -> None:
    """Spec-mandated (Capabilities): the client does not use the extension with a server that did not advertise it,
    that advertised a revision it does not know, or that uses an earlier protocol version."""
    server = Server("Drive")
    if settings is not None:
        server.extensions[EXTENSION_ID] = settings
    async with Client(server, mode=mode, extensions=[FilesClientExtension()]) as client:
        with pytest.raises(ValueError) as exc_info:
            await client.extension(FilesClientExtension).attach(CONTENT)
        result = CallToolResult(content=[], _meta={EXTENSION_ID: {"downloads": [{}]}})
        assert client.extension(FilesClientExtension).downloads(result) == []
    assert str(exc_info.value) == message


def never(params: CallToolRequestParams) -> Answer:
    raise NotImplementedError


async def test_a_file_that_the_server_cannot_take_is_not_sent() -> None:
    """Spec-mandated (Capabilities): a server without `upload` gets no file above `maxInlineBytes`."""
    server = Server("Drive")
    server.extensions[EXTENSION_ID] = {"maxInlineBytes": 5}
    async with Client(server, extensions=[FilesClientExtension()]) as client:
        result = await client.call_tool("save", {"file": await client.extension(FilesClientExtension).attach(CONTENT)})
    assert result.is_error
    assert text_of(result) == snapshot("The call was not sent: the server does not accept files of this size.")


async def test_one_attached_file_cannot_be_two_arguments() -> None:
    """Spec-mandated (File Arguments): each `id` is unique within the call."""
    async with Client(scripted(never), extensions=[FilesClientExtension()]) as client:
        file = await client.extension(FilesClientExtension).attach(CONTENT)
        result = await client.call_tool("save", {"file": file, "more": [file]})
    assert result.is_error
    assert text_of(result) == snapshot("The call was not sent: a file is used twice. Attach it once for each argument.")


async def test_a_file_belongs_to_the_connection_that_it_was_attached_for() -> None:
    """SDK-defined: the user approved the file for one server. Another server that learns its ID, or a model that
    copies it into another call, gets nothing."""
    storage = Storage()
    files = FilesClientExtension(transport=storage)

    def ask(params: CallToolRequestParams) -> Answer:
        return ask_for(target_for(params))

    async with Client(scripted(ask), extensions=[files]) as first, Client(scripted(ask), extensions=[files]) as second:
        file = await first.extension(FilesClientExtension).attach(CONTENT)
        for _ in range(2):
            result = await second.call_tool("save", {"file": dict(file)})
            assert text_of(result) == snapshot(
                "The tool did not run because an upload failed: the targets are not for the files of this call."
            )
            second.extension(FilesClientExtension)
    assert storage.requests == []


@pytest.mark.parametrize("change", [b"", CONTENT + b"!", None])
@pytest.mark.parametrize("limit", [0, 100])
async def test_a_file_that_changed_after_it_was_attached_is_not_sent(
    tmp_path: Path, change: bytes | None, limit: int
) -> None:
    """Spec-mandated (Transfer): the client never sends more than the declared bytes. SDK-defined: it also stops if
    there are fewer, or if the file is gone."""
    path = tmp_path / "note.txt"
    path.write_bytes(CONTENT)
    states: list[str | None] = []

    def save(params: CallToolRequestParams) -> Answer:
        states.append(params.request_state)
        return ask_for(target_for(params))

    async with Client(
        scripted(save, maxInlineBytes=limit), extensions=[FilesClientExtension(transport=Storage())]
    ) as client:
        file = await client.extension(FilesClientExtension).attach(path)
        path.unlink()
        if change is not None:
            path.write_bytes(change)
        result = await client.call_tool("save", {"file": file})
    assert result.is_error
    assert states == ([] if limit else [None])


class Network:
    """Stands in for DNS and for `httpx2`'s connections."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, *addresses: str) -> None:
        self.addresses = addresses
        self.unreachable: set[str] = set()
        self.requests: list[httpx2.Request] = []
        monkeypatch.setattr(anyio, "getaddrinfo", self.resolve)
        monkeypatch.setattr(httpx2.AsyncHTTPTransport, "handle_async_request", self.connect)

    async def resolve(self, host: str, port: int, **kwargs: Any) -> list[Any]:
        if not self.addresses:
            raise OSError("Name or service not known")
        return [(None, None, 0, "", (address, port)) for address in self.addresses]

    async def connect(self, request: httpx2.Request) -> httpx2.Response:
        if request.url.host in self.unreachable:
            raise httpx2.ConnectError("No route to host")
        await request.aread()
        self.requests.append(request)
        return httpx2.Response(200, content=CONTENT)


async def test_the_client_connects_to_the_address_that_it_checked(monkeypatch: pytest.MonkeyPatch) -> None:
    """Spec-mandated (Addresses): the client checks the address that it connects to. A second DNS answer cannot
    change it, and TLS still checks the certificate for the host."""
    network = Network(monkeypatch, "2606:2800:21f:cb07:6820:80da:af6b:8b2c", "93.184.215.14")
    network.unreachable.add("2606:2800:21f:cb07:6820:80da:af6b:8b2c")
    result, calls = await upload_to(FilesClientExtension(), url="https://storage.test:8443/a%2Fb?sig=x%2By%3D&z=~")
    assert (text_of(result), calls) == ("Saved", 2)
    [request] = network.requests
    assert str(request.url) == "https://93.184.215.14:8443/a%2Fb?sig=x%2By%3D&z=~"
    assert request.headers["host"] == "storage.test:8443"
    assert request.extensions["sni_hostname"] == "storage.test"
    assert request.content == CONTENT


@pytest.mark.parametrize(
    "addresses",
    [
        ["127.0.0.1"],
        ["10.0.0.1"],
        ["169.254.169.254"],
        ["100.64.0.1"],
        ["192.0.2.1"],
        ["224.0.0.1"],
        ["255.255.255.255"],
        ["0.0.0.0"],
        ["::1"],
        ["fe80::1%eth0"],
        ["fd00::1"],
        ["ff0e::1"],
        ["2001:db8::1"],
        ["2002:7f00:1::"],
        ["::ffff:127.0.0.1"],
        ["64:ff9b::7f00:1"],
        ["93.184.215.14", "10.0.0.1"],
    ],
)
async def test_a_host_with_a_private_address_is_refused(monkeypatch: pytest.MonkeyPatch, addresses: list[str]) -> None:
    """Spec-mandated (Addresses): the client does not connect to an address that is not globally reachable."""
    network = Network(monkeypatch, *addresses)
    result, calls = await upload_to(FilesClientExtension())
    assert text_of(result).partition(": ")[2] == snapshot(
        "the URL's host has no public address, and its origin is not in allowed_origins."
    )
    assert (network.requests, calls) == ([], 1)


async def test_an_ipv4_address_behind_nat64_is_public(monkeypatch: pytest.MonkeyPatch) -> None:
    """SDK-defined: on an IPv6-only network, DNS gives the IPv4 address in this form."""
    network = Network(monkeypatch, "64:ff9b::5db8:d70e")
    result, _ = await upload_to(FilesClientExtension())
    assert text_of(result) == "Saved"
    assert len(network.requests) == 1


@pytest.mark.parametrize(
    ("addresses", "message"),
    [
        ([], snapshot("The tool did not run because an upload failed: the target's host was not found.")),
        (
            ["93.184.215.14"],
            snapshot(
                "The tool did not run because an upload failed: the connection to the target failed (ConnectError)."
            ),
        ),
    ],
)
async def test_a_host_that_cannot_be_reached_fails_the_call(
    monkeypatch: pytest.MonkeyPatch, addresses: list[str], message: str
) -> None:
    """Spec-mandated (Transfer): the client does not send the retry."""
    network = Network(monkeypatch, *addresses)
    network.unreachable.add("93.184.215.14")
    result, calls = await upload_to(FilesClientExtension())
    assert text_of(result) == message
    assert calls == 1


@pytest.mark.parametrize(
    ("files", "target", "url"),
    [
        (
            FilesClientExtension(allowed_origins=["https://storage.internal"]),
            {"url": "https://STORAGE.internal:443/1"},
            None,
        ),
        (FilesClientExtension(allowed_origins=["http://127.0.0.1:9000"]), {"url": "http://127.0.0.1:9000/1"}, None),
        (FilesClientExtension(allowed_origins=["http://localhost:9000"]), {"url": "http://localhost:9000/1"}, None),
        (
            FilesClientExtension(allowed_origins=["http://drive.internal"], server_url="http://drive.internal/mcp"),
            {"url": None, "path": "/u"},
            "http://drive.internal/mcp/u",
        ),
        (
            FilesClientExtension(only_allowed_origins=True, server_url="https://drive.internal/mcp"),
            {"url": None, "path": "/u"},
            "https://drive.internal/mcp/u",
        ),
    ],
)
async def test_the_application_can_allow_a_private_address(
    monkeypatch: pytest.MonkeyPatch, files: FilesClientExtension, target: dict[str, Any], url: str | None
) -> None:
    """Spec-mandated (Targets, Addresses): an operator allowlist permits these, and so does a `path` under an
    `https` MCP address. The client then connects as usual."""
    network = Network(monkeypatch)
    result, _ = await upload_to(files, **target)
    assert text_of(result) == "Saved"
    assert str(network.requests[0].url) == (url or target["url"]).lower().replace(":443", "")


def offer(**changes: Any) -> dict[str, Any]:
    """A `DownloadTarget` for `CONTENT`, as a server sends it."""
    return {"url": "https://storage.test/1", "credentials": "omit", "mimeType": "text/plain", "size": 21, **changes}


@asynccontextmanager
async def offered(storage: Storage, **changes: Any) -> AsyncIterator[tuple[FilesClient, DownloadTarget]]:
    """Call a tool that offers one download."""

    def export(params: CallToolRequestParams) -> Answer:
        return CallToolResult(content=[], _meta={EXTENSION_ID: {"downloads": [offer(**changes)]}})

    async with Client(scripted(export), extensions=[FilesClientExtension(transport=storage)]) as client:
        files = client.extension(FilesClientExtension)
        [target] = files.downloads(await client.call_tool("save"))
        yield files, target


async def fetch(storage: Storage, directory: Path, **changes: Any) -> Path:
    async with offered(storage, **changes) as (files, target):
        return await files.save(target, directory)


def serve(content: bytes = CONTENT, status: int = 200, headers: dict[str, str] | None = None) -> Storage:
    """Storage that answers in small pieces."""

    async def body() -> AsyncIterator[bytes]:
        for start in range(0, len(content), 8):
            yield content[start : start + 8]

    return Storage(lambda request: httpx2.Response(status, headers=headers, content=body()))


async def test_a_download_is_saved_under_its_own_name(tmp_path: Path) -> None:
    """Spec-mandated (Downloads, Targets): a `GET` with the target's headers. The client checks size and digest,
    ignores the target's `_meta`, and gives the file no execute permission."""
    storage = serve()
    digest = {"algorithm": "sha-256", "value": "DYMsexpo3NuJrGpX4I2dLUWfd1iLki65QdAo9wiqg_s"}
    changes: dict[str, Any] = {"name": "note.txt", "digest": digest, "headers": {"X-Ticket": "t"}, "_meta": {"a": 1}}
    path = await fetch(storage, tmp_path, **changes)
    assert path == tmp_path / "note.txt"
    assert path.read_bytes() == CONTENT
    assert path.stat().st_mode & 0o111 == 0
    [request] = storage.requests
    assert (request.method, str(request.url)) == ("GET", "https://storage.test/1")
    assert dict(request.headers) == {
        "host": "storage.test",
        "x-ticket": "t",
        "accept-encoding": "identity",
        "user-agent": "mcp-python-sdk",
    }


async def test_a_download_never_replaces_a_file(tmp_path: Path) -> None:
    """Spec-mandated (Downloads): the client does not overwrite an existing file."""
    paths = [await fetch(serve(), tmp_path, name="note.tar.gz") for _ in range(3)]
    assert [path.name for path in paths] == ["note.tar.gz", "note.tar (1).gz", "note.tar (2).gz"]


@pytest.mark.parametrize(
    ("name", "saved"),
    [
        (None, "file"),
        ("../../etc/passwd", "passwd"),
        ("C:\\Windows\\win.ini", "win.ini"),
        ("/", "file"),
        ("..", "file"),
        (".bashrc", "bashrc"),
        ("...", "file"),
        ("a.txt. . ", "a.txt"),
        ("a\x00b\n\u202etxt.exe", "a_b__txt.exe"),
        ('<a>:"b"|?*.txt', "_a___b____.txt"),
        ("CON", "_CON"),
        ("com1.tar.gz", "_com1.tar.gz"),
        ("résumé 1.pdf", "résumé 1.pdf"),
        ("é" * 200 + ".pdf", "é" * 75 + ".pdf"),
        ("a." + "b" * 300, "a." + "b" * 148),
    ],
)
async def test_the_name_of_a_download_cannot_choose_the_directory(tmp_path: Path, name: str | None, saved: str) -> None:
    """Spec-mandated (Downloads): the client reduces `name` to a safe base name. SDK-defined: the name also works on
    other file systems, is not hidden, and is not a Windows device."""
    path = await fetch(serve(), tmp_path, name=name)
    assert path == tmp_path / saved
    assert path.read_bytes() == CONTENT


GZIP = {"content-encoding": "gzip"}


@pytest.mark.parametrize("parts", [[b"made up " * 100_000], [b"0" * 64 * 1024, b"", CONTENT]])
async def test_a_compressed_download_is_unpacked(tmp_path: Path, parts: list[bytes]) -> None:
    """Spec-mandated (Downloads): `size` and `digest` describe the file without its `Content-Encoding`. A gzip file
    can have several members, one after the other."""
    content = b"".join(parts)
    digest = FileDigest.from_hash(hashlib.sha256(content).digest()).model_dump()
    storage = serve(b"".join(map(gzip.compress, parts)), headers=GZIP)
    path = await fetch(storage, tmp_path, size=len(content), digest=digest)
    assert path.read_bytes() == content


BROKEN: list[tuple[Storage, dict[str, Any], str]] = [
    (serve(CONTENT + b"!"), {}, snapshot("the file is larger than declared")),
    (serve(CONTENT[:-1]), {}, snapshot("the file is smaller than declared")),
    (
        serve(CONTENT.upper()),
        {"digest": {"algorithm": "sha-256", "value": "A" * 43}},
        snapshot("the file does not match its digest"),
    ),
    (serve(status=404), {}, snapshot("the target responded with HTTP status 404")),
    (serve(status=206), {}, snapshot("the target responded with HTTP status 206")),
    (
        serve(status=302, headers={"location": "https://other.test"}),
        {},
        snapshot("the target responded with HTTP status 302"),
    ),
    (
        serve(headers={"content-encoding": "br"}),
        {},
        snapshot("the target used a content encoding that is not supported"),
    ),
    (serve(headers=GZIP), {}, snapshot("the target sent invalid gzip data")),
    (serve(gzip.compress(CONTENT)[:-4], headers=GZIP), {}, snapshot("the target sent incomplete gzip data")),
    (
        serve(gzip.compress(CONTENT) + b"!", headers=GZIP),
        {},
        snapshot("the target sent incomplete gzip data"),
    ),
    (serve(gzip.compress(b"0" * 10_000_000), headers=GZIP), {}, snapshot("the file is larger than declared")),
    (serve(), {"expiresAt": "2026-01-01T00:00:00Z"}, snapshot("the target has expired")),
    (Storage(break_off), {}, snapshot("the connection to the target failed (ReadError)")),
]


@pytest.mark.parametrize(("storage", "changes", "message"), BROKEN)
async def test_a_download_that_fails_a_check_leaves_nothing(
    tmp_path: Path, storage: Storage, changes: dict[str, Any], message: str
) -> None:
    """Spec-mandated (Downloads): the client stops once the decoded bytes exceed `size`, checks the whole file, and
    discards it if a check fails."""
    async with offered(storage, **changes) as (files, target):
        with pytest.raises(FileTransferError) as exc_info:
            await files.save(target, tmp_path)
    assert str(exc_info.value) == message
    assert list(tmp_path.iterdir()) == []


async def test_a_small_response_that_expands_does_not_fill_the_memory(tmp_path: Path) -> None:
    """Spec-mandated (Downloads): the client aborts once the decoded bytes exceed `size`, and not only after it has
    decoded all that it received."""
    expanded = 32 * 1024 * 1024
    compressed = gzip.compress(bytes(expanded))

    async def body() -> AsyncIterator[bytes]:
        yield compressed

    storage = Storage(lambda request: httpx2.Response(200, headers=GZIP, content=body()))
    async with offered(storage) as (files, target):
        tracemalloc.start()
        try:
            with pytest.raises(FileTransferError):
                await files.save(target, tmp_path)
            _, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
    assert peak < expanded / 8


async def test_a_cancelled_download_leaves_nothing(tmp_path: Path) -> None:
    """SDK-defined."""
    started = anyio.Event()

    async def body() -> AsyncIterator[bytes]:
        yield CONTENT[:5]
        started.set()
        await anyio.sleep_forever()

    storage = Storage(lambda request: httpx2.Response(200, content=body()))
    with anyio.fail_after(5):
        async with offered(storage) as (files, target), anyio.create_task_group() as tg:
            tg.start_soon(files.save, target, tmp_path)
            await started.wait()
            assert len(list(tmp_path.iterdir())) == 1
            tg.cancel_scope.cancel()
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize(
    "broken",
    [
        "target",
        offer(url=None),
        offer(size=-1),
        offer(mimeType=None),
        offer(digest={"algorithm": "sha-256", "value": "A" * 43, "salt": "1"}),
        offer(**{"made\nup": 1}),
    ],
)
async def test_a_download_that_breaks_a_rule_is_left_out(broken: Any, caplog: pytest.LogCaptureFixture) -> None:
    """Spec-mandated (Targets): the client rejects a target that does not conform to its type. SDK-defined: the other
    files can still be fetched, because the tool has already run."""
    result = CallToolResult(content=[], _meta={EXTENSION_ID: {"downloads": [broken, offer()]}})
    async with Client(scripted(never), extensions=[FilesClientExtension()]) as client:
        [target] = client.extension(FilesClientExtension).downloads(result)
    assert target.url == "https://storage.test/1"
    [record] = [record for record in caplog.records if record.name == files_module.__name__]
    assert record.getMessage().startswith("Ignored a download that the server offered: ")
    assert "\n" not in record.getMessage()


@pytest.mark.parametrize("meta", [None, {}, {EXTENSION_ID: {}}, {EXTENSION_ID: "a"}, {EXTENSION_ID: {"downloads": {}}}])
async def test_most_results_have_no_downloads(meta: dict[str, Any] | None) -> None:
    """SDK-defined."""
    async with Client(scripted(never), extensions=[FilesClientExtension()]) as client:
        assert client.extension(FilesClientExtension).downloads(CallToolResult(content=[], _meta=meta)) == []


def test_secrets_are_not_in_the_text_of_a_target() -> None:
    """Spec-mandated (Security Implications): logs and error reports have no target URL, header or form field."""
    form = UploadForm(fields=[FormField(name="policy", value="secret")], file_field="file")
    upload = UploadTarget(file_id="1", url="https://a.test/secret", headers={"X-A": "secret"}, method="POST", form=form)
    download = DownloadTarget(path="/secret", mime_type="text/plain", size=1)
    file = FileInput(id="1", mime_type="text/plain", size=1, data="secret")
    assert "secret" not in f"{upload!r} {download!r} {file!r} {upload} {download} {file}"
