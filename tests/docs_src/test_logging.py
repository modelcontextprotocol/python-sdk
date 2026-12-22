"""`docs/handlers/logging.md`: every claim the page makes, proved against the real SDK."""

import logging
from collections.abc import Awaitable, Callable

import pytest
import uvicorn
from inline_snapshot import snapshot
from mcp_types import CallToolResult, TextContent
from rich.highlighter import NullHighlighter
from rich.logging import RichHandler
from uvicorn.config import LOGGING_CONFIG

from docs_src.logging import tutorial001
from mcp import Client
from mcp.server import MCPServer
from tests.docs_src._helpers import strip_server_info

# See test_index.py for why this is a per-module mark and not a conftest hook.
pytestmark = [pytest.mark.anyio, pytest.mark.filterwarnings("error::mcp.MCPDeprecationWarning")]


async def test_the_tool_logs_through_the_standard_library(caplog: pytest.LogCaptureFixture) -> None:
    """tutorial001: `logger.info(...)` inside a tool emits an ordinary stdlib record named after the module."""
    caplog.set_level(logging.INFO)
    async with Client(tutorial001.mcp) as client:
        await client.call_tool("search_books", {"query": "dune"})
    (record,) = list(filter(lambda r: r.name == tutorial001.logger.name, caplog.records))
    assert record.levelname == "INFO"
    assert record.getMessage() == "Searching for 'dune'"


async def test_the_log_line_never_reaches_the_client() -> None:
    """tutorial001: the result is only the return value. Log output is invisible to the model."""
    async with Client(tutorial001.mcp) as client:
        result = await client.call_tool("search_books", {"query": "dune"})
        result = strip_server_info(result, tutorial001.mcp)
        assert result == snapshot(
            CallToolResult(
                content=[TextContent(type="text", text="Found 3 books matching 'dune'.")],
                structured_content={"result": "Found 3 books matching 'dune'."},
            )
        )


def test_log_level_configures_the_root_logger() -> None:
    """`MCPServer(log_level=...)` calls `logging.basicConfig()` when nothing has configured logging yet."""
    root = logging.getLogger()
    handlers, level = root.handlers[:], root.level
    root.handlers = []
    try:
        MCPServer("Bookshop", log_level="DEBUG")
        assert root.level == logging.DEBUG
        assert len(root.handlers) == 1
    finally:
        root.handlers, root.level = handlers, level


def test_default_rich_handler_disables_regex_highlighting() -> None:
    """SDK-defined: the default `RichHandler` disables regex and keyword highlighting."""
    root = logging.getLogger()
    handlers, level = root.handlers[:], root.level
    root.handlers = []
    try:
        MCPServer("Bookshop")
        assert len(root.handlers) == 1
        handler = root.handlers[0]
        assert isinstance(handler, RichHandler)
        assert isinstance(handler.highlighter, NullHighlighter)
        assert handler.keywords == []
        assert handler.rich_tracebacks is False
    finally:
        root.handlers, root.level = handlers, level


def test_default_formatter_truncates_messages_at_4096_characters() -> None:
    """SDK-defined: the default root formatter truncates individual log messages at 4,096 characters."""
    root = logging.getLogger()
    handlers, level = root.handlers[:], root.level
    root.handlers = []
    try:
        MCPServer("Bookshop")
        assert len(root.handlers) == 1
        record = logging.LogRecord("test", logging.INFO, "", 0, "x" * 10_000, (), None)
        assert len(root.handlers[0].format(record)) == 4096
    finally:
        root.handlers, root.level = handlers, level


def test_an_existing_logging_configuration_wins() -> None:
    """`logging.basicConfig()` is a no-op once a handler is installed, so your own setup is not overridden."""
    root = logging.getLogger()
    handlers, level = root.handlers[:], root.level
    root.handlers, root.level = [logging.NullHandler()], logging.WARNING
    try:
        MCPServer("Bookshop", log_level="DEBUG")
        assert root.level == logging.WARNING
        assert len(root.handlers) == 1
    finally:
        root.handlers, root.level = handlers, level


def test_log_level_none_lets_you_configure_logging_after_creating_the_server(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """SDK-defined: `log_level=None` installs no root handler, so a later `logging.basicConfig()` takes effect."""
    root = logging.getLogger()
    handlers = root.handlers[:]
    root.handlers = []
    try:
        MCPServer("Bookshop", log_level=None)
        logging.basicConfig(format="%(name)s | %(message)s")
        logging.getLogger("bookshop").warning("Low on stock")
    finally:
        root.handlers = handlers
    assert capsys.readouterr().err == "bookshop | Low on stock\n"


def test_settings_still_hold_a_level_name_with_log_level_none() -> None:
    """SDK-defined: existing code such as `settings.log_level.lower()` works on a server that opted out."""
    assert MCPServer("Bookshop", log_level=None).settings.log_level == "INFO"


@pytest.mark.parametrize("run", [MCPServer.run_streamable_http_async, MCPServer.run_sse_async])
async def test_log_level_none_sends_uvicorn_lines_to_your_handlers(
    run: Callable[[MCPServer], Awaitable[None]], caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    """SDK-defined: with `log_level=None`, uvicorn's loggers follow your handlers and your level."""

    async def serve(self: uvicorn.Server) -> None:
        logging.getLogger("uvicorn.error").debug("Serving")

    monkeypatch.setattr(uvicorn.Server, "serve", serve)
    caplog.set_level(logging.DEBUG)

    await run(MCPServer("Bookshop", log_level=None))

    assert ("uvicorn.error", logging.DEBUG, "Serving") in caplog.record_tuples


@pytest.mark.parametrize("run", [MCPServer.run_streamable_http_async, MCPServer.run_sse_async])
async def test_a_log_level_applies_uvicorns_own_logging_setup_at_that_level(
    run: Callable[[MCPServer], Awaitable[None]], monkeypatch: pytest.MonkeyPatch
) -> None:
    """SDK-defined: unless you opt out, uvicorn gets its default logging configuration and the server's level."""
    configs: list[uvicorn.Config] = []

    def configure_logging(self: uvicorn.Config) -> None:
        configs.append(self)

    async def serve(self: uvicorn.Server) -> None:
        pass

    # Recorded rather than applied: uvicorn's `dictConfig()` would close every handler in the test process.
    monkeypatch.setattr(uvicorn.Config, "configure_logging", configure_logging)
    monkeypatch.setattr(uvicorn.Server, "serve", serve)

    await run(MCPServer("Bookshop", log_level="WARNING"))

    assert [(config.log_config, config.log_level) for config in configs] == [(LOGGING_CONFIG, "warning")]
