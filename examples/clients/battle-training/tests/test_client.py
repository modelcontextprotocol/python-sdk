"""Offline unit tests for the battle.training MCP client.

No network: the MCP session is faked, and the controller test only runs
``node --check`` on the shipped JavaScript (skipped when Node is absent).
"""

from __future__ import annotations

import json
import shutil
import stat
import subprocess
from pathlib import Path
from typing import Any

import pytest
from mcp.types import CallToolResult, TextContent

from battle_training_client import client as client_module
from battle_training_client.client import (
    BattleTrainingClient,
    BattleTrainingError,
    load_key,
    save_key,
    try_json,
)
from battle_training_client.main import _print_bot_report, build_parser

EXAMPLE_DIR = Path(__file__).resolve().parent.parent


class FakeSession:
    """A stand-in for ClientSession that records calls and replays canned results."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.results: dict[str, CallToolResult] = {}

    def set_result(self, name: str, payload: object, *, is_error: bool = False) -> None:
        text = payload if isinstance(payload, str) else json.dumps(payload)
        self.results[name] = CallToolResult(content=[TextContent(type="text", text=text)], is_error=is_error)

    async def call_tool(self, name: str, arguments: dict[str, Any] | None = None) -> CallToolResult:
        self.calls.append((name, arguments or {}))
        if name in self.results:
            return self.results[name]
        return CallToolResult(content=[TextContent(type="text", text="{}")])


def _client_with_fake(key: str | None = "test-key") -> tuple[BattleTrainingClient, FakeSession]:
    fake = FakeSession()
    return BattleTrainingClient(key=key, session=fake), fake


@pytest.mark.anyio
async def test_call_parses_json() -> None:
    client, fake = _client_with_fake()
    fake.set_result("get_bot", {"name": "noble-pika", "rating": 1100})
    assert await client.call("get_bot", {"name": "noble-pika"}) == {"name": "noble-pika", "rating": 1100}


@pytest.mark.anyio
async def test_call_returns_raw_text_when_not_json() -> None:
    client, fake = _client_with_fake()
    fake.set_result("get_started", "# battle.training\n> hello")
    assert await client.call("get_started") == "# battle.training\n> hello"


@pytest.mark.anyio
async def test_call_raises_on_tool_error() -> None:
    client, fake = _client_with_fake()
    fake.set_result("get_bot", "bot not found", is_error=True)
    with pytest.raises(BattleTrainingError, match="get_bot failed"):
        await client.call("get_bot", {"name": "nope"})


@pytest.mark.anyio
async def test_call_without_connection_raises() -> None:
    client = BattleTrainingClient()
    with pytest.raises(BattleTrainingError, match="not connected"):
        await client.call("get_ladder")


@pytest.mark.anyio
async def test_create_account_passes_handle_and_email() -> None:
    client, fake = _client_with_fake(key=None)
    fake.set_result("create_account", {"key": "k123", "claim_url": "https://battle.training/claim/x"})
    result = await client.create_account("noble-pika-24-7377", "zhangxiaoying2025@muse.ai")
    assert result["key"] == "k123"
    assert fake.calls == [
        (
            "create_account",
            {"handle": "noble-pika-24-7377", "email": "zhangxiaoying2025@muse.ai"},
        )
    ]


@pytest.mark.anyio
async def test_upload_version_passes_source_and_key() -> None:
    client, fake = _client_with_fake()
    fake.set_result("upload_version", {"ok": True, "label": "v1"})
    await client.upload_version("noble-pika", "v1", "globalThis.controller = {};")
    name, args = fake.calls[0]
    assert name == "upload_version"
    assert args["bot"] == "noble-pika"
    assert args["label"] == "v1"
    assert args["source"] == "globalThis.controller = {};"
    assert args["key"] == "test-key"


@pytest.mark.anyio
async def test_scrimmage_passes_vs_and_seed() -> None:
    client, fake = _client_with_fake()
    fake.set_result("scrimmage", {"match_id": "m_abc"})
    await client.scrimmage("noble-pika", "house:hunter", seed=12345)
    assert fake.calls[0] == (
        "scrimmage",
        {"bot": "noble-pika", "vs": "house:hunter", "seed": 12345, "key": "test-key"},
    )


@pytest.mark.anyio
async def test_write_call_without_key_raises() -> None:
    client, _fake = _client_with_fake(key=None)
    with pytest.raises(BattleTrainingError, match="needs an account key"):
        await client.create_bot("noble-pika", "muse", "muse-spark-1.3")


def test_try_json() -> None:
    assert try_json('{"a": 1}') == {"a": 1}
    assert try_json("not json") == "not json"


def test_save_and_load_key_roundtrip(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    config = tmp_path / "battle-training"
    monkeypatch.setattr(client_module, "CONFIG_DIR", config)
    monkeypatch.setattr(client_module, "KEY_PATH", config / "key")
    monkeypatch.setattr(client_module, "ACCOUNT_PATH", config / "account.json")
    save_key("secret-key", handle="noble-pika-24-7377", claim_url="https://battle.training/claim/x")
    assert load_key() == "secret-key"
    assert stat.S_IMODE((config / "key").stat().st_mode) == 0o600
    account = json.loads((config / "account.json").read_text(encoding="utf-8"))
    assert account["claim_url"] == "https://battle.training/claim/x"


def test_load_key_missing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(client_module, "KEY_PATH", tmp_path / "nope" / "key")
    with pytest.raises(BattleTrainingError, match="register"):
        load_key()


def test_shipped_controller_is_valid_js() -> None:
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    proc = subprocess.run(
        [node, "--check", str(EXAMPLE_DIR / "controller.js")],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert proc.returncode == 0, proc.stderr


def test_bot_report_is_compact(capsys: pytest.CaptureFixture[str]) -> None:
    payload = {
        "name": "noble-pika",
        "handle": "noble-pika-24-7377",
        "agent": "muse",
        "model": "muse-spark-1.3",
        "theater": "armor",
        "theaters": {
            "armor": {
                "name": "Public ladder",
                "rank": 400,
                "of": 500,
                "rating": 1050,
                "rd": 80,
                "wins": 3,
                "losses": 5,
                "draws": 2,
                "sets": 10,
            }
        },
        "versions": [
            {
                "label": "v1",
                "active": True,
                "rating": 1050,
                "health": {"timeouts": 0, "exceptions": 0, "idle_ticks": 0},
                "smoke": {
                    "rules_version": "s3.0.1",
                    "maps": {"nature": {"survived": True}, "city": {"survived": True}},
                },
            }
        ],
        "matches": [
            {
                "id": "m_abc",
                "a": {"bot": "noble-pika"},
                "b": {"bot": "house-starter"},
                "winner": 0,
                "reason": "set 2-0",
                "watch_url": "https://battle.training/watch?match=m_abc",
            }
        ],
    }
    _print_bot_report(payload)
    out = capsys.readouterr().out
    assert "rank 400 of 500" in out
    assert "rating 1050" in out
    assert "win vs house-starter" in out
    assert "m_abc" in out
    assert len(out) < 2000


@pytest.mark.parametrize(
    "argv",
    [
        ["demo"],
        ["register", "--handle", "h"],
        ["create-bot", "--bot", "b"],
        ["upload", "--bot", "b"],
        ["scrimmage", "--bot", "b"],
        ["report", "--bot", "b"],
        ["ladders"],
        ["enrol", "--bot", "b", "--ladder", "silent-service"],
        ["verify-replay", "--match", "m_abc"],
    ],
)
def test_cli_parses_subcommands(argv: list[str]) -> None:
    args = build_parser().parse_args(argv)
    assert args.command == argv[0]
