"""The `mcp` command, driven through its command line."""

import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from mcp import MCPDeprecationWarning
from mcp.cli.claude import mcp_requirement
from mcp.cli.cli import app

INSPECTOR = ["@modelcontextprotocol/inspector", "uv", "run", "--with", mcp_requirement()]

DATACLASS_SERVER = """\
from __future__ import annotations
from dataclasses import dataclass
from mcp.server import MCPServer

mcp = MCPServer("Bookshop")

@dataclass
class Book:
    title: str

@mcp.tool()
def find_book(title: str) -> Book:
    return Book(title)
"""

NESTED_MODEL_SERVER = """\
from __future__ import annotations
from pydantic import BaseModel
from mcp.server import MCPServer

mcp = MCPServer("Bookshop")

class Author(BaseModel):
    name: str

class Book(BaseModel):
    author: Author

@mcp.tool()
def add_book(book: Book) -> str:
    return book.author.name
"""


@pytest.fixture(autouse=True)
def isolated_process(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Run in an empty directory, and undo what the CLI changes on `sys`."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "path", sys.path.copy())
    monkeypatch.setattr(sys, "excepthook", sys.excepthook)
    yield
    sys.modules.pop("server_module", None)


@pytest.fixture
def npx_calls(monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    """Record the arguments of each `npx` call instead of running it. On Windows the first is a version probe."""
    calls: list[list[str]] = []

    def run(command: list[str], **kwargs: Any) -> subprocess.CompletedProcess[bytes]:
        calls.append(command[1:])
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(subprocess, "run", run)
    return calls


def run_mcp(*args: str) -> int | str | None:
    """Run `mcp <args>` and return its exit code."""
    with pytest.raises(SystemExit) as exc_info:
        app(list(args))
    return exc_info.value.code


@pytest.mark.parametrize("option", ["--with", "--with-editable"])
def test_dev_gets_past_a_missing_import_only_when_given_a_package_to_install(
    option: str, npx_calls: list[list[str]]
) -> None:
    """SDK-defined: the package only has to exist in the environment `mcp dev` builds for the server."""
    Path("server.py").write_text("import bookshop_catalog", encoding="utf-8")
    package = Path("bookshop-catalog").resolve()
    package.mkdir()

    with pytest.raises(ModuleNotFoundError) as exc_info:
        run_mcp("dev", "server.py")
    assert exc_info.value.name == "bookshop_catalog"
    assert npx_calls == []

    assert run_mcp("dev", "server.py", option, str(package)) == 0
    assert npx_calls[-1] == [*INSPECTOR, option, str(package), "mcp", "run", "server.py"]


@pytest.mark.parametrize(
    ("file", "suffix", "source"),
    [
        pytest.param("server.txt", "", "", id="not-python"),
        pytest.param("server.py", "", "from mcp.server import Server; mcp = Server('Bookshop')", id="low-level"),
        pytest.param("server.py", ":bookshop", "", id="missing-object"),
        pytest.param("server.py", ":bookshop", "bookshop = 1", id="wrong-type"),
    ],
)
def test_dev_rejects_a_file_with_no_usable_server_even_when_given_a_package(
    file: str, suffix: str, source: str, npx_calls: list[list[str]]
) -> None:
    """SDK-defined: `--with` excuses a failed import, but the other checks still run before the Inspector starts."""
    Path(file).write_text(source, encoding="utf-8")

    assert run_mcp("dev", file + suffix, "--with", "pandas") == 1
    assert npx_calls == []


@pytest.mark.parametrize("file_spec", ["server.py", "server.py:mcp"])
def test_dev_installs_the_dependencies_a_server_declares(file_spec: str, npx_calls: list[list[str]]) -> None:
    """SDK-defined: `MCPServer(dependencies=...)` is deprecated, but keeps working until 3.0."""
    source = "from mcp.server import MCPServer; mcp = MCPServer('Bookshop', dependencies=['pandas'])"
    Path("server.py").write_text(source, encoding="utf-8")

    with pytest.warns(MCPDeprecationWarning):
        assert run_mcp("dev", file_spec) == 0
    assert npx_calls[-1] == [*INSPECTOR, "--with", "pandas", "mcp", "run", file_spec]


@pytest.mark.parametrize(
    "source",
    [
        pytest.param(DATACLASS_SERVER, id="dataclass"),
        pytest.param(NESTED_MODEL_SERVER, id="nested-pydantic-model"),
    ],
)
def test_dev_loads_a_server_that_postpones_annotations(source: str, npx_calls: list[list[str]]) -> None:
    """SDK-defined: string annotations on dataclasses and nested Pydantic models resolve as in a normal import."""
    Path("server.py").write_text(source, encoding="utf-8")

    assert run_mcp("dev", "server.py") == 0
    assert npx_calls[-1] == [*INSPECTOR, "mcp", "run", "server.py"]
