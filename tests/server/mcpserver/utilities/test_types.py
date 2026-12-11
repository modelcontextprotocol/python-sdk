"""What a client receives when a tool returns the `Image` and `Audio` helpers."""

from pathlib import Path

import pytest
from inline_snapshot import snapshot
from mcp_types import AudioContent, ImageContent

from mcp import Client
from mcp.server.mcpserver import Audio, Image, MCPServer

pytestmark = pytest.mark.anyio


async def test_a_format_reaches_the_client_as_its_registered_mime_type() -> None:
    """SDK-defined: `format=` is looked up like a file suffix, ignoring case; any other name is the subtype."""
    server = MCPServer("media")

    @server.tool()
    def render() -> list[Image | Audio]:
        return [
            Image(data=b"img", format="jpg"),
            Image(data=b"img", format="JPG"),
            Image(data=b"img", format="svg+xml"),
            Audio(data=b"snd", format="mp3"),
            Audio(data=b"snd", format="M4A"),
            Audio(data=b"snd", format="opus"),
        ]

    async with Client(server) as client:
        result = await client.call_tool("render")

    assert result.content == snapshot(
        [
            ImageContent(data="aW1n", mime_type="image/jpeg"),
            ImageContent(data="aW1n", mime_type="image/jpeg"),
            ImageContent(data="aW1n", mime_type="image/svg+xml"),
            AudioContent(data="c25k", mime_type="audio/mpeg"),
            AudioContent(data="c25k", mime_type="audio/mp4"),
            AudioContent(data="c25k", mime_type="audio/opus"),
        ]
    )


async def test_empty_audio_reaches_the_client_as_an_empty_block() -> None:
    """SDK-defined: zero bytes are a payload, not a missing argument."""
    server = MCPServer("media")

    @server.tool()
    def record() -> Audio:
        return Audio(data=b"")

    async with Client(server) as client:
        result = await client.call_tool("record")

    assert result.content == snapshot([AudioContent(data="", mime_type="audio/wav")])


async def test_audio_ignores_an_empty_source_passed_beside_a_real_one(tmp_path: Path) -> None:
    """SDK-defined: an empty `path` or `data` does not conflict with the other argument."""
    chime = tmp_path / "chime.wav"
    chime.write_bytes(b"snd")
    server = MCPServer("media")

    @server.tool()
    def play() -> list[Audio]:
        return [Audio(path=chime, data=b""), Audio(path="", data=b"snd")]

    async with Client(server) as client:
        result = await client.call_tool("play")

    assert result.content == snapshot(
        [AudioContent(data="c25k", mime_type="audio/wav"), AudioContent(data="c25k", mime_type="audio/wav")]
    )


def test_audio_says_whether_it_got_no_source_or_two() -> None:
    """SDK-defined: these errors are for the tool's author, so they are checked at the constructor."""
    with pytest.raises(ValueError) as neither:
        Audio()
    with pytest.raises(ValueError) as both:
        Audio(path="chime.wav", data=b"snd")

    assert str(neither.value) == snapshot("Either path or data must be provided")
    assert str(both.value) == snapshot("Only one of path or data can be provided")
