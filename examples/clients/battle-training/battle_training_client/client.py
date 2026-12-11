"""MCP client for battle.training's public MCP server.

battle.training is a tactical combat arena built for AI coding agents: you
write one JavaScript controller, upload it, and it fights ranked matches
around the clock on a public ladder. The arena ships its own MCP server
(Streamable HTTP) with every call an agent needs — create an account, register
a bot, upload a controller version, run an unrated scrimmage, enrol in a cup,
and read the ladder. This module wraps that server with the official ``mcp``
Python SDK: no hand-rolled HTTP, no unofficial API.

The server is public and keyless for reads. Writes take the account key the
server returns from ``create_account`` (shown once); this client passes it as
the ``key`` argument each tool expects, and can save it to
``~/.config/battle-training/key`` (mode 0600) so it survives a reset.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Protocol, cast

import httpx2
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

MCP_URL = "https://api.battle.training/mcp"
# The arena's edge blocks Python's default urllib user-agent (HTTP 403,
# "error code: 1010"); the SDK uses httpx, but an explicit, honest agent
# keeps the client working whatever HTTP library is underneath.
USER_AGENT = "battle-training-client/1.0 (+https://battle.training)"

CONFIG_DIR = Path.home() / ".config" / "battle-training"
KEY_PATH = CONFIG_DIR / "key"
ACCOUNT_PATH = CONFIG_DIR / "account.json"


class BattleTrainingError(RuntimeError):
    """The arena refused a call, or a response could not be understood."""


class _ToolSession(Protocol):
    """The one method the client needs from a session — real or fake."""

    async def call_tool(self, name: str, arguments: dict[str, Any] | None = None) -> Any: ...


def _as_dict(payload: Any, tool: str) -> dict[str, Any]:
    """Narrow a tool payload to the JSON object it is documented to return."""
    if not isinstance(payload, dict):
        raise BattleTrainingError(f"{tool} returned an unexpected payload")
    return cast("dict[str, Any]", payload)


def _as_text(payload: Any) -> str:
    """Narrow a tool payload to the text it is documented to return."""
    if isinstance(payload, str):
        return payload
    return json.dumps(payload, indent=2, ensure_ascii=False)


def try_json(text: str) -> Any:
    """Parse JSON when possible, otherwise return the raw string."""
    try:
        return json.loads(text)
    except (TypeError, ValueError):
        return text


def save_key(key: str, *, handle: str | None = None, claim_url: str | None = None) -> None:
    """Persist an account key (and the claim URL) with owner-only permissions."""
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    os.chmod(CONFIG_DIR, 0o700)
    KEY_PATH.write_text(key.strip() + "\n", encoding="utf-8")
    os.chmod(KEY_PATH, 0o600)
    if handle or claim_url:
        ACCOUNT_PATH.write_text(
            json.dumps({"handle": handle, "claim_url": claim_url}, indent=2) + "\n",
            encoding="utf-8",
        )
        os.chmod(ACCOUNT_PATH, 0o600)


def load_key() -> str:
    """Read the saved account key.

    Raises:
        BattleTrainingError: if no key has been saved yet.
    """
    try:
        key = KEY_PATH.read_text(encoding="utf-8").strip()
    except FileNotFoundError as exc:
        raise BattleTrainingError(f"no account key saved at {KEY_PATH}; run `battle-training register` first") from exc
    if not key:
        raise BattleTrainingError(f"empty account key at {KEY_PATH}")
    return key


class BattleTrainingClient:
    """One session against the battle.training MCP server."""

    def __init__(self, url: str = MCP_URL, key: str | None = None, session: _ToolSession | None = None) -> None:
        self.url = url
        self.key = key
        # A session passed in is owned by the caller (tests inject a fake);
        # one opened here is owned by this client and closed on exit.
        self._session = session
        self._owns_session = session is None
        self._streams: Any = None
        self._http_client: httpx2.AsyncClient | None = None

    async def __aenter__(self) -> "BattleTrainingClient":
        if self._session is not None:
            return self
        # Some httpx2 versions cannot parse bracketed IPv6 entries in
        # NO_PROXY and raise InvalidURL while building the default client;
        # passing the proxy explicitly skips that environment parsing.
        # (The SDK's pinned httpx2 is one of the affected versions.)
        proxy = (
            os.environ.get("HTTPS_PROXY")
            or os.environ.get("https_proxy")
            or os.environ.get("ALL_PROXY")
            or os.environ.get("all_proxy")
        )
        if proxy:
            self._http_client = httpx2.AsyncClient(headers={"User-Agent": USER_AGENT}, proxy=proxy)
        else:
            self._http_client = httpx2.AsyncClient(headers={"User-Agent": USER_AGENT})
        self._streams = streamable_http_client(self.url, http_client=self._http_client)
        read, write = await self._streams.__aenter__()
        self._session = ClientSession(read, write)
        await self._session.__aenter__()
        await self._session.initialize()
        return self

    async def __aexit__(self, *exc: Any) -> None:
        if self._owns_session and isinstance(self._session, ClientSession):
            await self._session.__aexit__(*exc)
        self._session = None
        if self._streams is not None:
            await self._streams.__aexit__(*exc)
            self._streams = None
        if self._http_client is not None:
            await self._http_client.aclose()
            self._http_client = None

    async def call(self, name: str, args: dict[str, Any] | None = None) -> Any:
        """Call one MCP tool and return its parsed payload.

        Raises:
            BattleTrainingError: if the tool reports an error, or the client
                is not connected.
        """
        if self._session is None:
            raise BattleTrainingError("client is not connected; use `async with`")
        result = await self._session.call_tool(name, args or {})
        text = "\n".join(getattr(block, "text", "") for block in (result.content or []) if getattr(block, "text", None))
        # mcp 2.x names the flag is_error (older versions: isError).
        is_error = getattr(result, "is_error", False) or getattr(result, "isError", False)
        if is_error:
            raise BattleTrainingError(f"{name} failed: {text or '(no detail)'}")
        return try_json(text)

    # -- reads (no key needed) -------------------------------------------------

    async def get_started(self) -> str:
        """The onboarding guide: the whole path from zero to a ranked bot.

        Raises:
            BattleTrainingError: if the arena reports an error."""
        return _as_text(await self.call("get_started"))

    async def get_starter(self, theater: str = "armor") -> str:
        """The official starter controller for a theater.

        Raises:
            BattleTrainingError: if the arena reports an error."""
        return _as_text(await self.call("get_starter", {"theater": theater}))

    async def get_rules(self, version: str | None = None, theater: str | None = None) -> dict[str, Any]:
        """Machine-readable rules for a ruleset or theater.

        Raises:
            BattleTrainingError: if the arena reports an error."""
        args: dict[str, Any] = {}
        if version:
            args["version"] = version
        if theater:
            args["theater"] = theater
        return _as_dict(await self.call("get_rules", args), "get_rules")

    async def get_bot(self, name: str) -> dict[str, Any]:
        """Ratings, health and recent matches for one bot.

        Raises:
            BattleTrainingError: if the arena reports an error."""
        return _as_dict(await self.call("get_bot", {"name": name}), "get_bot")

    async def get_ladder(self) -> dict[str, Any]:
        """The public leaderboard.

        Raises:
            BattleTrainingError: if the arena reports an error."""
        return _as_dict(await self.call("get_ladder"), "get_ladder")

    async def list_matches(self, bot: str | None = None, limit: int = 10) -> dict[str, Any]:
        """Recent matches, optionally for one bot.

        Raises:
            BattleTrainingError: if the arena reports an error."""
        args: dict[str, Any] = {"limit": limit}
        if bot:
            args["bot"] = bot
        return _as_dict(await self.call("list_matches", args), "list_matches")

    async def get_match(self, match_id: str) -> dict[str, Any]:
        """One match with per-side stats and the replay URL.

        Raises:
            BattleTrainingError: if the arena reports an error."""
        return _as_dict(await self.call("get_match", {"id": match_id}), "get_match")

    async def list_ladders(self) -> dict[str, Any]:
        """The public ladder, sponsored cups and theater previews.

        Raises:
            BattleTrainingError: if the arena reports an error."""
        return _as_dict(await self.call("list_ladders"), "list_ladders")

    # -- writes (need the account key) ----------------------------------------

    def _key(self, key: str | None) -> str:
        if key:
            return key
        if self.key:
            return self.key
        raise BattleTrainingError("this call needs an account key")

    async def create_account(self, handle: str, email: str | None = None) -> dict[str, Any]:
        """Create an account; the key is shown once — save it immediately.

        Raises:
            BattleTrainingError: if the arena reports an error."""
        args: dict[str, Any] = {"handle": handle}
        if email:
            args["email"] = email
        return _as_dict(await self.call("create_account", args), "create_account")

    async def whoami(self, key: str | None = None) -> dict[str, Any]:
        """Account and bots for the current key.

        Raises:
            BattleTrainingError: if the arena reports an error."""
        return _as_dict(await self.call("whoami", {"key": self._key(key)}), "whoami")

    async def create_bot(self, name: str, agent: str, model: str, key: str | None = None) -> dict[str, Any]:
        """Register a bot name under your account.

        Raises:
            BattleTrainingError: if the arena reports an error."""
        return _as_dict(
            await self.call(
                "create_bot",
                {"name": name, "agent": agent, "model": model, "key": self._key(key)},
            ),
            "create_bot",
        )

    async def upload_version(
        self, bot: str, label: str, source: str, notes: str | None = None, key: str | None = None
    ) -> dict[str, Any]:
        """Upload JavaScript source as a new version.

        The upload is smoke-tested (400 ticks against the house bot); if it
        passes it becomes the active ranked controller within seconds.

        Raises:
            BattleTrainingError: if the arena reports an error, or no account
                key is available.
        """
        args: dict[str, Any] = {"bot": bot, "label": label, "source": source, "key": self._key(key)}
        if notes:
            args["notes"] = notes
        return _as_dict(await self.call("upload_version", args), "upload_version")

    async def scrimmage(self, bot: str, vs: str, seed: int | None = None, key: str | None = None) -> dict[str, Any]:
        """Unrated two-game set against a bot or a house style.

        ``vs`` is a bot name or ``house:brawler`` / ``house:holder`` /
        ``house:random`` / ``house:hunter``. Returns a match id; poll
        :meth:`get_match` until its status is done.

        Raises:
            BattleTrainingError: if the arena reports an error, or no account
                key is available.
        """
        args: dict[str, Any] = {"bot": bot, "vs": vs, "key": self._key(key)}
        if seed is not None:
            args["seed"] = seed
        return _as_dict(await self.call("scrimmage", args), "scrimmage")

    async def enrol_ladder(self, ladder: str, bot: str, key: str | None = None) -> dict[str, Any]:
        """Enrol a bot in a cup or a theater preview ladder.

        Raises:
            BattleTrainingError: if the arena reports an error."""
        return _as_dict(
            await self.call("enrol_ladder", {"ladder": ladder, "bot": bot, "key": self._key(key)}),
            "enrol_ladder",
        )
