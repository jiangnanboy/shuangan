"""Connector-secret encryption (Fernet) and settings (de)serialisation.

Only leaf values whose key *looks* secret are protected; the rest of a
connector's settings (URLs, booleans, integers, nested auth type…) stays
readable so operators can review configs and the UI never round-trips
secrets to the browser.

Encrypted strings are stored as ``enc:v1:<urlsafe-ciphertext>`` inside the
``settings`` JSON column.
"""

from __future__ import annotations

import base64
import functools
import hashlib
from typing import Any

from cryptography.fernet import Fernet, InvalidToken  # type: ignore[import-untyped]

from app.core.config import get_settings

PREFIX = "enc:v1:"
MASK = "••••••••"  # API/UI placeholder for stored secrets

# Keys whose value is treated as a secret and never returned in cleartext.
_SENSITIVE_PARTS = (
    "api_key",
    "apikey",
    "token",
    "secret",
    "password",
    "passwd",
    "access_key",
    "client_secret",
    "app_secret",
    "corpsecret",
)


def _secret_key(key: str) -> bool:
    k = key.lower()
    return any(part in k for part in _SENSITIVE_PARTS)


@functools.lru_cache
def _fernet() -> Fernet:
    settings = get_settings()
    seed = settings.encryption_key
    if not seed:
        # Dev-only fallback: derive a stable key from the JWT secret so local
        # SQLite databases stay readable across restarts. Production must set
        # SHUANG_CONSOLE_ENCRYPTION_KEY.
        seed = settings.jwt_secret + "::shuang-console-connector-secrets"
    key = base64.urlsafe_b64encode(hashlib.sha256(seed.encode("utf-8")).digest())
    return Fernet(key)


def encrypt_text(plain: str) -> str:
    """Encrypt one string value (only used for secret leaves)."""
    token = _fernet().encrypt(plain.encode("utf-8"))
    return PREFIX + base64.urlsafe_b64encode(token).decode("ascii")


def decrypt_text(value: str) -> str:
    """Decrypt an ``enc:v1:`` value; non-encrypted input is returned as-is."""
    if not value.startswith(PREFIX):
        return value
    try:
        token = base64.urlsafe_b64decode(value[len(PREFIX) :])
        return _fernet().decrypt(token).decode("utf-8")
    except (InvalidToken, ValueError, TypeError):
        return value  # stale/foreign key — never crash config reads


def is_encrypted(value: Any) -> bool:
    return isinstance(value, str) and value.startswith(PREFIX)


def encrypt_settings(settings: dict[str, Any]) -> dict[str, Any]:
    """Return a deep copy with secret leaf values encrypted in place."""

    def walk(node: Any, secret_ctx: bool = False) -> Any:
        if isinstance(node, dict):
            return {k: walk(v, secret_ctx or _secret_key(k)) for k, v in node.items()}
        if isinstance(node, list):
            return [walk(v, secret_ctx) for v in node]
        if isinstance(node, str) and secret_ctx and node and not node.startswith(PREFIX):
            return encrypt_text(node)
        return node

    return walk(dict(settings))


def decrypt_settings(settings: dict[str, Any]) -> dict[str, Any]:
    """Return a deep copy with every ``enc:v1:`` leaf decrypted."""

    def walk(node: Any) -> Any:
        if isinstance(node, dict):
            return {k: walk(v) for k, v in node.items()}
        if isinstance(node, list):
            return [walk(v) for v in node]
        if is_encrypted(node):
            return decrypt_text(node)
        return node

    return walk(dict(settings))


def sanitize_settings(settings: dict[str, Any]) -> dict[str, Any]:
    """Alias of :func:`mask_settings` (kept for readable call sites)."""
    return mask_settings(settings)


def mask_settings(settings: dict[str, Any]) -> dict[str, Any]:
    """API view: every secret leaf — encrypted at rest OR under a secret-named
    key — is replaced by :data:`MASK`. Never decrypts for display."""

    def walk(node: Any, secret_ctx: bool = False) -> Any:
        if isinstance(node, dict):
            return {k: walk(v, secret_ctx or _secret_key(k)) for k, v in node.items()}
        if isinstance(node, list):
            return [walk(v, secret_ctx) for v in node]
        if isinstance(node, str):
            if node.startswith(PREFIX) or secret_ctx:
                return MASK
        return node

    return walk(dict(settings))
