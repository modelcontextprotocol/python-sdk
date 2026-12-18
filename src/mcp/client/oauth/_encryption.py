"""How `FileOAuthStore` writes a value to its file."""

import secrets

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

_KEY_BYTES = 32
_NONCE_BYTES = 12
_KDF_INFO = b"mcp/oauth-store/v1/aes-256-gcm"


class PlaintextCodec:
    """Stores a value as text."""

    def encode(self, store_key: str, value: str) -> str:
        return value

    def decode(self, store_key: str, stored: str | bytes) -> str | None:
        return stored if isinstance(stored, str) else None


class EncryptedCodec:
    """Stores a value as bytes that decrypt only with the same encryption key and `store_key`."""

    def __init__(self, encryption_key: str | bytes) -> None:
        secret = encryption_key.encode() if isinstance(encryption_key, str) else encryption_key
        if len(secret) < _KEY_BYTES:
            raise ValueError("encryption_key= must be at least 32 bytes. Generate one with secrets.token_hex(32)")
        self._cipher = AESGCM(HKDF(algorithm=SHA256(), length=_KEY_BYTES, salt=None, info=_KDF_INFO).derive(secret))

    def encode(self, store_key: str, value: str) -> bytes:
        nonce = secrets.token_bytes(_NONCE_BYTES)
        return nonce + self._cipher.encrypt(nonce, value.encode(), store_key.encode())

    def decode(self, store_key: str, stored: str | bytes) -> str | None:
        if isinstance(stored, str):
            return None
        try:
            return self._cipher.decrypt(stored[:_NONCE_BYTES], stored[_NONCE_BYTES:], store_key.encode()).decode()
        except (InvalidTag, ValueError):
            return None
