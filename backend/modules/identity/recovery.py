"""Links sent by email: confirming an address and choosing a new password."""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Literal

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from backend.adapters import mail
from backend.core.clock import utcnow
from backend.core.config import get_settings
from backend.core.errors import ForbiddenError, ValidationError
from backend.core.platform_models import audit, enqueue
from backend.core.security import hash_password, hash_token, new_token
from backend.modules.identity.models import EmailToken, User, UserSession
from backend.modules.identity.service import check_password_policy, normalise_email

Purpose = Literal["reset", "verify"]
LIFETIME = {"reset": timedelta(hours=1), "verify": timedelta(days=1)}
TEXTS = {
    ("reset", "en"): (
        "Choose a new Wanger Trading password",
        "Someone asked for a new password for this account. If it was you, open this link within one hour:\n\n"
        "{link}\n\nIf it was not you, ignore this message. Your password stays as it is.\n",
    ),
    ("verify", "en"): (
        "Confirm your email for Wanger Trading",
        "Open this link within 24 hours to confirm that this address is yours:\n\n{link}\n\n"
        "If you did not create an account, ignore this message.\n",
    ),
    ("reset", "fa"): (
        "رمز تازه برای Wanger Trading",
        "برای این حساب رمز تازه درخواست شده است. اگر کار شماست، تا یک ساعت این پیوند را باز کنید:\n\n"
        "{link}\n\nاگر کار شما نیست، این پیام را نادیده بگیرید. رمزتان تغییری نمی‌کند.\n",
    ),
    ("verify", "fa"): (
        "تأیید ایمیل در Wanger Trading",
        "برای تأیید اینکه این نشانی مال شماست، تا ۲۴ ساعت این پیوند را باز کنید:\n\n{link}\n\n"
        "اگر حسابی نساخته‌اید، این پیام را نادیده بگیرید.\n",
    ),
}


def _need_email() -> None:
    if not get_settings().email_enabled:
        raise ForbiddenError("email_disabled", "this server does not send email")


def request_reset(db: Session, email: str) -> None:
    """Queue the same work whether or not the account exists, so neither answer nor timing tells."""
    _need_email()
    if not get_settings().password_auth_enabled:
        raise ForbiddenError("password_auth_disabled", "password login is disabled")
    user_id = db.scalar(select(User.id).where(User.email == normalise_email(email), User.is_active))
    enqueue(db, "send_link", user_id=user_id or uuid.uuid4(), purpose="reset")


def request_verification(db: Session, user: User) -> None:
    _need_email()
    if user.email_verified_at is None:
        enqueue(db, "send_link", user_id=user.id, purpose="verify")


def send_link(db: Session, user_id: uuid.UUID, purpose: Purpose) -> None:
    """Runs in the worker. The token is made here, so it never rests in the job queue."""
    user = db.get(User, user_id)
    if user is None or not user.is_active or (purpose == "verify" and user.email_verified_at):
        return
    token = new_token()
    db.execute(delete(EmailToken).where(EmailToken.user_id == user.id, EmailToken.purpose == purpose))
    db.add(
        EmailToken(
            user_id=user.id, purpose=purpose, token_hash=hash_token(token), expires_at=utcnow() + LIFETIME[purpose]
        )
    )  # fmt: skip
    db.commit()  # the link must work by the time it arrives
    subject, body = TEXTS[(purpose, "fa" if user.locale == "fa" else "en")]
    # After "#" the token stays in the browser: it reaches no server log and no Referer header.
    mail.send(user.email, subject, body.format(link=f"{get_settings().public_url}/{purpose}#{token}"))


def _redeem(db: Session, token: str, purpose: Purpose) -> User:
    row = db.scalar(
        select(EmailToken)
        .where(EmailToken.token_hash == hash_token(token), EmailToken.purpose == purpose)
        .with_for_update()
    )
    if row is None or row.expires_at <= utcnow():
        raise ValidationError("link_invalid", "this link is no longer valid")
    user = db.get_one(User, row.user_id)
    if not user.is_active:
        raise ValidationError("link_invalid", "this link is no longer valid")
    # Either link proves that the address belongs to the reader.
    user.email_verified_at = user.email_verified_at or utcnow()
    db.delete(row)
    return user


def verify_email(db: Session, token: str) -> None:
    user = _redeem(db, token, "verify")
    audit(db, user.id, "user.email_verified", "user", user.id)


def reset_password(db: Session, token: str, password: str) -> None:
    """Sets the password and ends every session. A second factor stays on and is still asked for."""
    user = _redeem(db, token, "reset")
    check_password_policy(password, user.email)
    user.password_hash = hash_password(password)
    db.execute(delete(UserSession).where(UserSession.user_id == user.id))
    audit(db, user.id, "user.password_reset", "user", user.id)
