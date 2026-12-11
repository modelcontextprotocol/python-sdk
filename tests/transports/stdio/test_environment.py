"""The environment a stdio server starts with, as reported by a real subprocess."""

import os
import sys
from pathlib import Path

import anyio
import pytest

from mcp import Client, StdioServerParameters

pytestmark = pytest.mark.anyio

SERVER = """
import sys
from mcp.server import MCPServer

if sys.platform == "win32":
    # Given two spellings of a name, native programs read the first but `os.environ` keeps the last.
    from win32api import GetEnvironmentVariable as getenv
else:
    from os import getenv

mcp = MCPServer("environment")

@mcp.tool()
def read_variables(names: list[str]) -> dict[str, str | None]:
    return {name: getenv(name) for name in names}

mcp.run()
"""


async def read_server_variables(names: list[str], env: dict[str, str] | None = None) -> dict[str, str | None]:
    server = StdioServerParameters(command=sys.executable, args=["-c", SERVER], env=env)
    with anyio.fail_after(30):  # includes interpreter startup
        async with Client(server) as client:
            result = await client.call_tool("read_variables", {"names": names})
    return result.structured_content


@pytest.mark.skipif(sys.platform != "win32", reason="Windows system variables")
async def test_a_windows_server_inherits_system_locations_but_not_secrets(  # pragma: lax no cover
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """SDK-defined: the allow-list includes the locations that Windows tools such as OpenSSH depend on (#3335)."""
    locations = ["COMSPEC", "PROGRAMDATA", "PROGRAMFILES", "PROGRAMFILES(X86)", "PROGRAMW6432", "WINDIR"]
    monkeypatch.setenv("API_KEY", "secret")

    seen = await read_server_variables([*locations, "API_KEY"])

    assert seen == {name: os.environ[name] for name in locations} | {"API_KEY": None}


@pytest.mark.skipif(sys.platform != "win32", reason="Windows names ignore case")
async def test_a_differently_cased_name_replaces_the_inherited_variable_on_windows(  # pragma: lax no cover
    tmp_path: Path,
) -> None:
    """SDK-defined: `env` wins over an inherited variable however the caller spells its name."""
    env = {"Path": str(tmp_path / "bin"), "ProgramData": str(tmp_path / "data")}

    seen = await read_server_variables(["PATH", "PROGRAMDATA"], env)

    assert seen == {"PATH": env["Path"], "PROGRAMDATA": env["ProgramData"]}


@pytest.mark.skipif(sys.platform != "win32", reason="Windows names ignore case")
async def test_the_last_entry_wins_when_env_spells_a_name_twice_on_windows(  # pragma: lax no cover
    tmp_path: Path,
) -> None:
    """SDK-defined: order decides between two spellings, as it does for a repeated key in a dict."""
    first, last = str(tmp_path / "first"), str(tmp_path / "last")
    env = {"Path": first, "PATH": last, "PROGRAMDATA": first, "ProgramData": last}

    seen = await read_server_variables(["PATH", "PROGRAMDATA"], env)

    assert seen == {"PATH": last, "PROGRAMDATA": last}


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX names are case-sensitive")
async def test_a_differently_cased_name_is_a_separate_variable_on_posix(  # pragma: lax no cover
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """SDK-defined: `env` replaces an inherited variable only when the name matches exactly."""
    monkeypatch.setenv("LOGNAME", "inherited")
    monkeypatch.setenv("USER", "inherited")
    env = {"LOGNAME": "same case", "User": "different case"}

    seen = await read_server_variables(["LOGNAME", "USER", "User"], env)

    assert seen == env | {"USER": os.environ["USER"]}
