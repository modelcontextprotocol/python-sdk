import math
import time
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass

from cryptography.fernet import Fernet

from mcp.client.oauth import StoreKey

SCHEMA = "CREATE TABLE oauth (key TEXT PRIMARY KEY, value TEXT, expires_at DOUBLE PRECISION)"

ROW = "key = :key AND expires_at > :now"
SELECT = f"SELECT value FROM oauth WHERE {ROW}"
INSERT = """
    INSERT INTO oauth VALUES (:key, :value, :expires_at) ON CONFLICT (key)
    DO UPDATE SET value = :value, expires_at = :expires_at WHERE oauth.expires_at <= :now
"""
UPDATE = f"UPDATE oauth SET value = :value, expires_at = :expires_at WHERE {ROW} AND value = :stored"
DELETE = f"DELETE FROM oauth WHERE {ROW} AND value = :stored"


@dataclass
class SQLStore:
    fetch_value: Callable[[str, Mapping[str, object]], Awaitable[str | None]]
    fernet: Fernet

    async def get(self, key: StoreKey) -> str | None:
        return self._decrypt(await self._select(key))

    async def compare_and_set(self, key: StoreKey, expected: str | None, value: str | None, ttl: int | None) -> bool:
        stored = await self._select(key)
        if self._decrypt(stored) != expected:
            return False
        if stored is None:
            statement = INSERT
        elif value is None:
            statement = DELETE
        else:
            statement = UPDATE
        now = time.time()
        expires_at = math.inf if ttl is None else now + ttl
        encrypted = self._encrypt(value)
        params = {"key": str(key), "stored": stored, "value": encrypted, "now": now, "expires_at": expires_at}
        return await self.fetch_value(f"{statement} RETURNING key", params) is not None

    async def _select(self, key: StoreKey) -> str | None:
        return await self.fetch_value(SELECT, {"key": str(key), "now": time.time()})

    def _encrypt(self, value: str | None) -> str | None:
        return None if value is None else self.fernet.encrypt(value.encode()).decode()

    def _decrypt(self, stored: str | None) -> str | None:
        return None if stored is None else self.fernet.decrypt(stored).decode()
