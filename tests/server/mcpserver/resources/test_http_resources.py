import base64
from functools import partial

import httpx2
import pytest
from mcp_types import BlobResourceContents, TextResourceContents
from starlette.responses import Response

from mcp import Client
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.resources import HttpResource

pytestmark = pytest.mark.anyio

URI = "remote://file"
URL = "https://example.com/file"


def serve(monkeypatch: pytest.MonkeyPatch, body: bytes, content_type: str) -> None:
    """Answer in process. `HttpResource` builds its own HTTP client, so there is none to pass in."""
    transport = httpx2.ASGITransport(Response(body, headers={"content-type": content_type}))
    monkeypatch.setattr(httpx2, "AsyncClient", partial(httpx2.AsyncClient, transport=transport))


@pytest.mark.parametrize("content_type", ["image/png", "text/plain; charset=utf-8"])
async def test_binary_response_reaches_the_client_intact_as_a_blob(monkeypatch: pytest.MonkeyPatch, content_type: str):
    """Spec-mandated: binary data is not sent as text, even when the origin labels it as UTF-8."""
    png = b"\x89PNG\r\n\x1a\n"
    serve(monkeypatch, png, content_type)
    mcp = MCPServer(resources=[HttpResource(uri=URI, url=URL, mime_type="image/png")])

    async with Client(mcp) as client:
        result = await client.read_resource(URI)

    blob = base64.b64encode(png).decode()
    assert result.contents == [BlobResourceContents(uri=URI, mime_type="image/png", blob=blob)]


@pytest.mark.parametrize(
    ("mime_type", "content_type", "encoding"),
    [
        ("application/json", "application/octet-stream", "utf-8"),
        ("application/yaml", "application/yaml", "utf-8"),
        ("application/yaml", "application/yaml; charset=iso-8859-1", "iso-8859-1"),
    ],
)
async def test_response_that_decodes_is_served_as_text(
    monkeypatch: pytest.MonkeyPatch, mime_type: str, content_type: str, encoding: str
):
    """SDK-defined: a body that is valid in the response's charset is text, whichever type is declared."""
    text = '{"name": "café"}'
    serve(monkeypatch, text.encode(encoding), content_type)
    mcp = MCPServer(resources=[HttpResource(uri=URI, url=URL, mime_type=mime_type)])

    async with Client(mcp) as client:
        result = await client.read_resource(URI)

    assert result.contents == [TextResourceContents(uri=URI, mime_type=mime_type, text=text)]


async def test_textual_mime_type_is_served_as_text_despite_an_invalid_byte(monkeypatch: pytest.MonkeyPatch):
    """SDK-defined: a stray byte is replaced, rather than turning a whole document into a blob."""
    serve(monkeypatch, b"caf\xe9 menu", "text/html")
    mcp = MCPServer(resources=[HttpResource(uri=URI, url=URL, mime_type="text/html")])

    async with Client(mcp) as client:
        result = await client.read_resource(URI)

    assert result.contents == [TextResourceContents(uri=URI, mime_type="text/html", text="caf\ufffd menu")]
