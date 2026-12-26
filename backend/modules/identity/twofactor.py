"""Second factor for password sign-in: time-based codes (RFC 6238) and single-use recovery codes."""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import secrets
import struct
import time
from urllib.parse import quote, urlencode

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from backend.core.clock import utcnow
from backend.core.errors import AuthError, ConflictError, ValidationError
from backend.core.platform_models import audit
from backend.core.security import hash_token, sign
from backend.modules.identity.models import User, UserSession
from backend.modules.identity.service import confirm_identity

log = logging.getLogger(__name__)
STEP_SECONDS = 30
RECOVERY_CODES = 10


def code_at(secret: bytes, step: int, digits: int = 6) -> str:
    digest = hmac.new(secret, struct.pack(">Q", step), hashlib.sha1).digest()
    offset = digest[-1] & 15
    number = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return str(number % 10**digits).zfill(digits)


def _box() -> Fernet:
    return Fernet(base64.urlsafe_b64encode(bytes.fromhex(sign("totp-key", "v1"))))


def _matching_step(user: User, code: str) -> int | None:
    """The time step a code belongs to, allowing one step of clock drift. Each step works once."""
    if not user.totp_secret:
        return None
    try:
        secret = _box().decrypt(user.totp_secret.encode())
    except InvalidToken:
        log.error("a second factor cannot be read; was WANGER_SECRET_KEY changed?")
        return None
    now = int(time.time()) // STEP_SECONDS
    for step in (now - 1, now, now + 1):
        if hmac.compare_digest(code_at(secret, step), code) and step > (user.totp_last_step or 0):
            return step
    return None


def _lock(db: Session, user: User) -> User:
    """Two requests must not use the same code."""
    return db.scalars(
        select(User).where(User.id == user.id).with_for_update().execution_options(populate_existing=True)
    ).one()


def _use(db: Session, user: User, code: str) -> bool:
    user = _lock(db, user)
    code = code.strip().replace(" ", "").replace("-", "").lower()
    hashed = hash_token(code)
    if hashed in user.recovery_hashes:
        user.recovery_hashes = [h for h in user.recovery_hashes if h != hashed]
        audit(db, user.id, "user.recovery_code_used", "user", user.id, left=len(user.recovery_hashes))
        return True
    step = _matching_step(user, code) if code.isascii() else None
    if step is None:
        return False
    user.totp_last_step = step
    return True


def require(db: Session, user: User, code: str | None) -> None:
    """Called after the password was correct."""
    if user.totp_enabled_at is None:
        return
    if not code:
        raise AuthError("mfa_required", "a code from the authenticator app is needed")
    if not _use(db, user, code):
        raise AuthError("mfa_invalid", "the code is wrong or was already used")


def start(db: Session, user: User, password: str | None) -> dict[str, str]:
    user = _lock(db, user)
    if user.totp_enabled_at:
        raise ConflictError("mfa_already_on", "two-step sign-in is already on")
    if not user.password_hash:
        raise ValidationError("password_needed", "set a password first")
    confirm_identity(user, password)
    raw = secrets.token_bytes(20)
    user.totp_secret, user.totp_last_step = _box().encrypt(raw).decode(), None
    secret = base64.b32encode(raw).decode()
    label = quote(f"Wanger Trading:{user.email}")
    return {
        "secret": secret,
        "uri": f"otpauth://totp/{label}?{urlencode({'secret': secret, 'issuer': 'Wanger Trading'}, quote_via=quote)}",
    }


def confirm(db: Session, user: User, session: UserSession, code: str) -> list[str]:
    """Turn it on once a code proves that the app is set up. Returns the recovery codes, once."""
    user = _lock(db, user)
    if user.totp_enabled_at:
        raise ConflictError("mfa_already_on", "two-step sign-in is already on")
    step = _matching_step(user, code.strip().replace(" ", ""))
    if step is None:
        raise ValidationError("mfa_invalid", "the code is wrong or was already used", field="code")
    codes = [base64.b32encode(secrets.token_bytes(10)).decode().lower() for _ in range(RECOVERY_CODES)]
    user.totp_enabled_at, user.totp_last_step = utcnow(), step
    user.recovery_hashes = [hash_token(c) for c in codes]
    db.execute(delete(UserSession).where(UserSession.user_id == user.id, UserSession.id != session.id))
    audit(db, user.id, "user.mfa_enabled", "user", user.id)
    return ["-".join(c[i : i + 4] for i in range(0, 16, 4)) for c in codes]


def clear(db: Session, user: User) -> None:
    user.totp_secret = user.totp_enabled_at = user.totp_last_step = None
    user.recovery_hashes = []
    audit(db, user.id, "user.mfa_disabled", "user", user.id)


def disable(db: Session, user: User, password: str | None, code: str) -> None:
    confirm_identity(user, password)
    if user.totp_enabled_at and not _use(db, user, code):
        raise ValidationError("mfa_invalid", "the code is wrong or was already used", field="code")
    clear(db, user)
