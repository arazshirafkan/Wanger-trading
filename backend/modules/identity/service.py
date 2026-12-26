"""Accounts, password login and server-side sessions."""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from backend.core.clock import utcnow
from backend.core.config import get_settings
from backend.core.db import Base
from backend.core.errors import AuthError, ConflictError, ForbiddenError, ValidationError
from backend.core.money import jsonable
from backend.core.platform_models import allow_purge, audit, enqueue
from backend.core.security import hash_password, hash_token, new_token, verify_password
from backend.modules.identity.models import User, UserSession

COMMON_PASSWORDS = {"1234567890", "password123", "qwertyuiop", "0123456789", "1111111111", "passwordpassword"}


def normalise_email(email: str) -> str:
    return email.strip().lower()


def check_password_policy(password: str, email: str) -> None:
    if len(password) < 10 or len(password) > 200:
        raise ValidationError(
            "password_length", "password must have 10 to 200 characters", field="password", min=10
        )
    if password.lower() in COMMON_PASSWORDS or password.lower() == email or len(set(password)) < 4:
        raise ValidationError("password_weak", "this password is too easy to guess", field="password")


def register(db: Session, email: str, password: str, display_name: str, locale: str, timezone: str) -> User:
    settings = get_settings()
    if not settings.password_auth_enabled or not settings.registration_enabled:
        raise ForbiddenError("registration_disabled", "registration is disabled")
    return create_user(db, email, password, display_name, locale, timezone)


def create_user(
    db: Session, email: str, password: str, display_name: str, locale: str = "en", timezone: str = "UTC"
) -> User:
    settings = get_settings()
    email = normalise_email(email)
    check_password_policy(password, email)
    if db.scalar(select(User.id).where(User.email == email)):
        raise ConflictError("email_taken", "an account with this email already exists", field="email")
    user = User(
        email=email,
        password_hash=hash_password(password),
        display_name=display_name,
        locale=locale,
        timezone=timezone,
        calendar="persian" if locale == "fa" else "gregorian",
    )
    db.add(user)
    db.flush()
    audit(db, user.id, "user.registered", "user", user.id)
    if settings.email_enabled:
        enqueue(db, "send_link", user_id=user.id, purpose="verify")
    return user


def authenticate(db: Session, email: str, password: str) -> User:
    if not get_settings().password_auth_enabled:
        raise ForbiddenError("password_auth_disabled", "password login is disabled")
    user = db.scalar(select(User).where(User.email == normalise_email(email)))
    if (
        not verify_password(password, user.password_hash if user else None)
        or user is None
        or not user.is_active
    ):
        raise AuthError("invalid_credentials", "email or password is incorrect")
    return user


def start_session(db: Session, user: User, provider: str, user_agent: str | None) -> str:
    """Create a session and return its token. Only the token's hash is stored."""
    token, now = new_token(), utcnow()
    db.execute(delete(UserSession).where(UserSession.user_id == user.id, UserSession.expires_at < now))
    db.add(
        UserSession(
            user_id=user.id,
            token_hash=hash_token(token),
            expires_at=now + timedelta(hours=get_settings().session_hours),
            last_seen_at=now,
            user_agent=(user_agent or "")[:300] or None,
            provider=provider,
        )
    )
    audit(db, user.id, "session.started", "session", provider=provider)
    return token


def resolve_session(db: Session, token: str) -> UserSession | None:
    row = db.scalar(select(UserSession).where(UserSession.token_hash == hash_token(token)))
    now = utcnow()
    if row is None or row.expires_at <= now or not row.user.is_active:
        return None
    if now - row.last_seen_at > timedelta(hours=get_settings().session_idle_hours):
        return None
    if now - row.last_seen_at > timedelta(minutes=5):
        row.last_seen_at = now
    return row


def end_session(db: Session, user_id: uuid.UUID, session_id: uuid.UUID) -> bool:
    done = db.execute(delete(UserSession).where(UserSession.id == session_id, UserSession.user_id == user_id))
    audit(db, user_id, "session.ended", "session", session_id)
    return bool(done.rowcount)  # type: ignore[attr-defined]


def change_password(db: Session, user: User, session_id: uuid.UUID, current: str | None, new: str) -> None:
    if user.password_hash and not verify_password(current or "", user.password_hash):
        raise ValidationError("wrong_password", "current password is incorrect", field="current_password")
    check_password_policy(new, user.email)
    user.password_hash = hash_password(new)
    db.execute(delete(UserSession).where(UserSession.user_id == user.id, UserSession.id != session_id))
    audit(db, user.id, "user.password_changed", "user", user.id)


def confirm_identity(user: User, password: str | None) -> None:
    if user.password_hash and not verify_password(password or "", user.password_hash):
        raise ValidationError("wrong_password", "current password is incorrect", field="password")


def delete_account(db: Session, user: User) -> list[str]:
    """Erase the user and everything they own. Returns storage keys of files to remove."""
    from backend.modules.journal.models import Attachment

    keys = list(db.scalars(select(Attachment.storage_key).where(Attachment.user_id == user.id)))
    # Append-only triggers allow deletion only inside a transaction that sets this flag.
    allow_purge(db)
    db.execute(delete(User).where(User.id == user.id))
    return keys


EXPORT_SKIP = {"sessions", "email_tokens", "entitlements"}


def export_account(db: Session, user: User) -> dict[str, Any]:
    """Every row that belongs to the user, following ownership one or two levels down."""
    out: dict[str, Any] = {"exported_at": utcnow().isoformat(), "user": {}}
    owned: dict[str, list[uuid.UUID]] = {}
    for table in Base.metadata.sorted_tables:
        if table.name in EXPORT_SKIP or table.name == "users":
            continue
        if "user_id" in table.c:
            condition = table.c.user_id == user.id
        elif "owner_id" in table.c:
            condition = table.c.owner_id == user.id
        else:
            parents = [
                (c, fk.column.table.name)
                for c in table.c
                for fk in c.foreign_keys
                if fk.column.table.name in owned and fk.ondelete == "CASCADE"
            ]
            if not parents:
                continue
            column, parent = parents[0]
            condition = column.in_(owned[parent])
        rows = db.execute(select(table).where(condition)).mappings().all()
        if "id" in table.c:
            owned[table.name] = [r["id"] for r in rows]
        if rows:
            out[table.name] = [jsonable(dict(r)) for r in rows]
    out["user"] = {
        k: jsonable(getattr(user, k))
        for k in ("id", "email", "display_name", "locale", "timezone", "base_currency", "created_at")
    }
    audit(db, user.id, "user.exported", "user", user.id)
    return out


def active_users(db: Session) -> int:
    return db.scalar(select(func.count()).select_from(User).where(User.is_active)) or 0
