"""Password hashing (PBKDF2-HMAC-SHA256) and JWT issuance/verification.

Production deployments should keep ``SHUANG_CONSOLE_JWT_SECRET`` out of env
files (secret manager / injected secret).  PBKDF2 lives in the stdlib so no
native dependency is required to run the console.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

import jwt

from app.core.config import get_settings
from app.models import TokenType, User

_ITERATIONS = 600_000
_ALGO = "pbkdf2_sha256"


# --- passwords ------------------------------------------------------------


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, _ITERATIONS)
    return f"{_ALGO}${_ITERATIONS}${base64.b64encode(salt).decode()}${base64.b64encode(digest).decode()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, iterations, salt_b64, digest_b64 = stored.split("$")
        if algo != _ALGO:
            return False
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(digest_b64)
        actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, int(iterations))
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


# --- jwt ------------------------------------------------------------------


def _now() -> datetime:
    return datetime.now(timezone.utc)


def create_token(user_id: str, token_type: TokenType, *, expires_minutes: int | None = None) -> str:
    settings = get_settings()
    ttl = expires_minutes or (
        settings.access_token_minutes
        if token_type == TokenType.ACCESS
        else settings.refresh_token_minutes
    )
    payload = {
        "sub": user_id,
        "type": token_type.value,
        "iat": _now(),
        "exp": _now() + timedelta(minutes=ttl),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_token(token: str, expected_type: TokenType) -> dict:
    """Decode and type-check a JWT; raises ``jwt.PyJWTError`` on failure."""
    settings = get_settings()
    payload = jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
    if payload.get("type") != expected_type.value:
        raise jwt.InvalidTokenError("unexpected token type")
    return payload


def create_invite_token(organization_id: str, email: str, role_value: str, expires_at: datetime) -> str:
    """Stateless invite token (DB row pins org/role/expiry server-side)."""
    settings = get_settings()
    payload = {
        "sub": organization_id,
        "email": email.lower(),
        "role": role_value,
        "iat": _now(),
        "exp": expires_at,
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_invite_token(token: str) -> dict:
    settings = get_settings()
    return jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])


# --- password reset -------------------------------------------------------


_PASSWORD_RESET_SCOPE = "password_reset"


def create_password_reset_token(email: str) -> str:
    """Short-lived signed token that authorises a password change for email."""
    settings = get_settings()
    payload = {
        "scope": _PASSWORD_RESET_SCOPE,
        "email": email.lower(),
        "iat": _now(),
        "exp": _now() + timedelta(hours=settings.password_reset_token_hours),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_password_reset_token(token: str) -> str:
    """Return the reset target email; raises ``jwt.PyJWTError`` on failure."""
    settings = get_settings()
    payload = jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
    if payload.get("scope") != _PASSWORD_RESET_SCOPE:
        raise jwt.InvalidTokenError("unexpected token scope")
    email = payload.get("email")
    if not isinstance(email, str) or not email:
        raise jwt.InvalidTokenError("missing email claim")
    return email.lower()


def sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def token_of_user(user: User) -> dict:
    """Build the token pair returned at registration/login."""
    return {
        "access_token": create_token(user.id, TokenType.ACCESS),
        "refresh_token": create_token(user.id, TokenType.REFRESH),
        "token_type": "bearer",
    }
