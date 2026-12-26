"""Password hashing, random tokens and CSRF derivation."""

from __future__ import annotations

import hashlib
import hmac
import secrets
from threading import BoundedSemaphore

from argon2 import PasswordHasher
from argon2.exceptions import Argon2Error, InvalidHashError

from backend.core.config import get_settings

_hasher = PasswordHasher()
# Each computation takes 64 MB, so many sign-ins at once must not run side by side.
_turn = BoundedSemaphore(4)
_DUMMY = _hasher.hash("timing-equaliser")


def hash_password(password: str) -> str:
    with _turn:
        return _hasher.hash(password)


def verify_password(password: str, hashed: str | None) -> bool:
    """Verify; spends the same time when the account does not exist."""
    try:
        with _turn:
            return _hasher.verify(hashed or _DUMMY, password) and hashed is not None
    except (Argon2Error, InvalidHashError):
        return False


def new_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def sign(purpose: str, value: str) -> str:
    key = get_settings().secret_key.get_secret_value().encode()
    return hmac.new(key, f"{purpose}:{value}".encode(), hashlib.sha256).hexdigest()


def csrf_for(session_token: str) -> str:
    """CSRF token bound to the session, so it cannot be fixed or reused across sessions."""
    return sign("csrf", session_token)


def constant_eq(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())
