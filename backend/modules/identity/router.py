from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Annotated, Any, Literal
from zoneinfo import available_timezones

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import EmailStr, Field, field_validator
from sqlalchemy import select

from backend.api.deps import (
    CurrentSession,
    CurrentUser,
    Db,
    client_ip,
    cookie_name,
    ip_limit,
    optional_session,
)
from backend.core.cache import rate_limiter
from backend.core.clock import utcnow
from backend.core.config import get_settings
from backend.core.errors import AppError, NotFoundError, RateLimitedError, ValidationError
from backend.core.platform_models import AuditLog, audit, enqueue
from backend.core.schemas import Currency, In, Ok, Out
from backend.core.security import csrf_for
from backend.core.storage import storage
from backend.modules.entitlements import service as entitlements
from backend.modules.identity import oidc, recovery, service, twofactor
from backend.modules.identity.models import Identity, User, UserSession

router = APIRouter(prefix="/auth", tags=["identity"])
me_router = APIRouter(prefix="/me", tags=["identity"])
STATE_COOKIE = "wanger_oidc"


class RegisterIn(In):
    email: EmailStr
    password: str
    display_name: str = Field(min_length=1, max_length=80)
    locale: Literal["en", "fa"] = "en"
    timezone: str = "UTC"

    @field_validator("timezone")
    @classmethod
    def _zone(cls, v: str) -> str:
        return v if v in available_timezones() else "UTC"


class LoginIn(In):
    email: EmailStr
    password: str = Field(max_length=200)
    code: str | None = Field(default=None, max_length=40)


class UserOut(Out):
    id: uuid.UUID
    email: str
    display_name: str
    locale: str
    timezone: str
    base_currency: str
    calendar: str
    experience: str
    ai_external_consent_at: datetime | None
    created_at: datetime


class SessionOut(Out):
    user: UserOut
    csrf_token: str
    has_password: bool
    email_verified: bool
    two_factor: bool
    recovery_codes_left: int


class ProvidersOut(Out):
    password: bool
    registration: bool
    google: bool
    email: bool


class EmailIn(In):
    email: EmailStr


class TokenIn(In):
    token: str = Field(min_length=20, max_length=100)


class ResetIn(TokenIn):
    new_password: str


class PasswordConfirmIn(In):
    password: str | None = Field(default=None, max_length=200)


class CodeIn(In):
    code: str = Field(min_length=6, max_length=40)


class DisableIn(CodeIn, PasswordConfirmIn):
    pass


class TwoFactorStart(Out):
    secret: str
    uri: str


class RecoveryCodes(Out):
    codes: list[str]


class ProfileIn(In):
    display_name: str | None = Field(default=None, min_length=1, max_length=80)
    locale: Literal["en", "fa"] | None = None
    timezone: str | None = None
    base_currency: Currency | None = None
    calendar: Literal["gregorian", "persian"] | None = None
    experience: Literal["beginner", "intermediate", "professional"] | None = None
    ai_external_consent: bool | None = None

    @field_validator("timezone")
    @classmethod
    def _zone(cls, v: str | None) -> str | None:
        if v is not None and v not in available_timezones():
            raise ValueError("unknown timezone")
        return v


class PasswordIn(In):
    current_password: str | None = Field(default=None, max_length=200)
    new_password: str


class ConfirmIn(In):
    password: str | None = Field(default=None, max_length=200)
    confirm: Literal["DELETE"]


class SessionRow(Out):
    id: uuid.UUID
    created_at: datetime
    last_seen_at: datetime
    expires_at: datetime
    user_agent: str | None
    provider: str
    current: bool = False


class AuditOut(Out):
    id: uuid.UUID
    created_at: datetime
    action: str
    entity: str | None
    entity_id: str | None


def _set_cookie(response: Response, token: str) -> None:
    s = get_settings()
    response.set_cookie(
        cookie_name(),
        token,
        max_age=s.session_hours * 3600,
        httponly=True,
        secure=s.cookie_secure,
        samesite="lax",
        path="/",
    )


def _session_out(user: User, token: str) -> SessionOut:
    return SessionOut(
        user=UserOut.model_validate(user),
        csrf_token=csrf_for(token),
        has_password=bool(user.password_hash),
        email_verified=user.email_verified_at is not None,
        two_factor=user.totp_enabled_at is not None,
        recovery_codes_left=len(user.recovery_hashes),
    )


@router.get("/providers")
def auth_providers() -> ProvidersOut:
    s = get_settings()
    return ProvidersOut(
        password=s.password_auth_enabled,
        registration=s.registration_enabled,
        google=s.google_enabled,
        email=s.email_enabled,
    )


@router.post("/register", status_code=201, dependencies=[Depends(ip_limit("register", 10, 3600))])
def register(body: RegisterIn, request: Request, response: Response, db: Db) -> SessionOut:
    user = service.register(db, body.email, body.password, body.display_name, body.locale, body.timezone)
    token = service.start_session(db, user, "password", request.headers.get("user-agent"))
    db.refresh(user)
    _set_cookie(response, token)
    return _session_out(user, token)


@router.post("/login", dependencies=[Depends(ip_limit("login", 30, 300))])
def login(body: LoginIn, request: Request, response: Response, db: Db) -> SessionOut:
    # A second limit per account slows distributed guessing against one user.
    if get_settings().rate_limit_enabled and not rate_limiter.hit(
        f"login:{service.normalise_email(body.email)}", 10, 300
    ):
        raise RateLimitedError("rate_limited", "too many attempts")
    user = service.authenticate(db, body.email, body.password)
    twofactor.require(db, user, body.code)
    token = service.start_session(db, user, "password", request.headers.get("user-agent"))
    _set_cookie(response, token)
    return _session_out(user, token)


@router.post("/password/forgot", dependencies=[Depends(ip_limit("forgot", 10, 3600))])
def forgot_password(body: EmailIn, db: Db) -> Ok:
    """Answers the same for unknown addresses."""
    # Quietly send at most three an hour to one address, so nobody's inbox can be flooded.
    address = service.normalise_email(body.email)
    if not get_settings().rate_limit_enabled or rate_limiter.hit(f"forgot:{address}", 3, 3600):
        recovery.request_reset(db, address)
    return Ok()


@router.post("/password/reset", dependencies=[Depends(ip_limit("reset", 20, 3600))])
def reset_password(body: ResetIn, db: Db) -> Ok:
    recovery.reset_password(db, body.token, body.new_password)
    return Ok()


@router.post("/email/verify", dependencies=[Depends(ip_limit("verify", 20, 3600))])
def verify_email(body: TokenIn, db: Db) -> Ok:
    recovery.verify_email(db, body.token)
    return Ok()


@router.get("/session")
def get_session(request: Request, session: CurrentSession) -> SessionOut:
    return _session_out(session.user, request.cookies[cookie_name()])


@router.post("/logout")
def logout(session: CurrentSession, response: Response, db: Db) -> Ok:
    service.end_session(db, session.user_id, session.id)
    response.delete_cookie(
        cookie_name(), path="/", secure=get_settings().cookie_secure, httponly=True, samesite="lax"
    )
    return Ok()


@router.get("/oidc/{provider}/start", dependencies=[Depends(ip_limit("oidc", 30, 300))])
def oidc_start(
    provider: str, session: Annotated[UserSession | None, Depends(optional_session)], link: bool = False
) -> RedirectResponse:
    p = oidc.get_provider(provider)
    url, cookie = oidc.begin(p, str(session.user_id) if link and session else None)
    response = RedirectResponse(url, status_code=303)
    response.set_cookie(
        STATE_COOKIE, cookie, max_age=oidc.STATE_TTL, httponly=True, secure=get_settings().cookie_secure,
        samesite="lax", path="/api/v1/auth/oidc",
    )  # fmt: skip
    return response


@router.get("/oidc/{provider}/callback", dependencies=[Depends(ip_limit("oidc", 30, 300))])
def oidc_callback(
    provider: str, request: Request, db: Db, session: Annotated[UserSession | None, Depends(optional_session)],
    state: str = "", code: str = "",
) -> RedirectResponse:  # fmt: skip
    p, base = oidc.get_provider(provider), get_settings().public_url
    try:
        claims, link = oidc.complete(p, request.cookies.get(STATE_COOKIE), state, code)
        # Linking requires that the same user is still signed in on return.
        if link is not None and (session is None or str(session.user_id) != link):
            raise ValidationError("oidc_state", "session changed during linking")
        user = oidc.resolve_user(db, p, claims, session.user if link and session else None)
    except AppError as exc:
        response = RedirectResponse(f"{base}/login?error={exc.code}", status_code=303)
    else:
        response = RedirectResponse(f"{base}/settings" if link else base, status_code=303)
        if not link:
            _set_cookie(response, service.start_session(db, user, p.id, request.headers.get("user-agent")))
    response.delete_cookie(STATE_COOKIE, path="/api/v1/auth/oidc")
    return response


@me_router.patch("")
def update_profile(body: ProfileIn, user: CurrentUser, db: Db) -> UserOut:
    changes = body.model_dump(exclude_none=True)
    consent = changes.pop("ai_external_consent", None)
    if consent is not None:
        user.ai_external_consent_at = utcnow() if consent else None
        audit(db, user.id, "user.ai_consent", "user", user.id, granted=consent)
    rebase = "base_currency" in changes and changes["base_currency"] != user.base_currency
    for key, value in changes.items():
        setattr(user, key, value)
    db.flush()
    if rebase:
        enqueue(db, "rebase_trades", user_id=user.id)
    return UserOut.model_validate(user)


@me_router.post("/password")
def change_password(body: PasswordIn, session: CurrentSession, db: Db) -> Ok:
    _limit_codes(session.user)  # a borrowed session must not become a way to guess the password
    service.change_password(db, session.user, session.id, body.current_password, body.new_password)
    return Ok()


def _limit_codes(user: User) -> None:
    if get_settings().rate_limit_enabled and not rate_limiter.hit(f"2fa:{user.id}", 10, 300):
        raise RateLimitedError("rate_limited", "too many attempts")


@me_router.post("/email/verify")
def send_verification(user: CurrentUser, db: Db) -> Ok:
    if get_settings().rate_limit_enabled and not rate_limiter.hit(f"verify:{user.id}", 3, 3600):
        raise RateLimitedError("rate_limited", "too many attempts")
    recovery.request_verification(db, user)
    return Ok()


@me_router.post("/2fa/start")
def start_two_factor(body: PasswordConfirmIn, user: CurrentUser, db: Db) -> TwoFactorStart:
    _limit_codes(user)
    return TwoFactorStart(**twofactor.start(db, user, body.password))


@me_router.post("/2fa/confirm")
def confirm_two_factor(body: CodeIn, session: CurrentSession, db: Db) -> RecoveryCodes:
    _limit_codes(session.user)
    return RecoveryCodes(codes=twofactor.confirm(db, session.user, session, body.code))


@me_router.post("/2fa/disable")
def disable_two_factor(body: DisableIn, user: CurrentUser, db: Db) -> Ok:
    _limit_codes(user)
    twofactor.disable(db, user, body.password, body.code)
    return Ok()


@me_router.get("/sessions")
def list_sessions(session: CurrentSession, db: Db) -> list[SessionRow]:
    rows = db.scalars(
        select(UserSession)
        .where(
            UserSession.user_id == session.user_id,
            UserSession.expires_at > utcnow(),
            UserSession.last_seen_at > utcnow() - timedelta(hours=get_settings().session_idle_hours),
        )
        .order_by(UserSession.last_seen_at.desc())
    )
    return [SessionRow.model_validate(r).model_copy(update={"current": r.id == session.id}) for r in rows]


@me_router.delete("/sessions/{session_id}")
def revoke_session(session_id: uuid.UUID, user: CurrentUser, db: Db) -> Ok:
    if not service.end_session(db, user.id, session_id):
        raise NotFoundError("session")
    return Ok()


@me_router.get("/identities")
def list_identities(user: CurrentUser, db: Db) -> list[dict[str, Any]]:
    rows = db.scalars(select(Identity).where(Identity.user_id == user.id))
    return [{"id": r.id, "provider": r.provider, "email": r.email, "created_at": r.created_at} for r in rows]


@me_router.delete("/identities/{identity_id}")
def unlink_identity(identity_id: uuid.UUID, user: CurrentUser, db: Db) -> Ok:
    row = db.scalar(select(Identity).where(Identity.id == identity_id, Identity.user_id == user.id))
    if row is None:
        raise NotFoundError("identity")
    others = db.scalar(select(Identity.id).where(Identity.user_id == user.id, Identity.id != identity_id))
    if not user.password_hash and others is None:
        raise ValidationError("last_login_method", "set a password before removing your only login")
    db.delete(row)
    audit(db, user.id, "identity.unlinked", "identity", identity_id)
    return Ok()


@me_router.get("/audit")
def audit_trail(user: CurrentUser, db: Db) -> list[AuditOut]:
    rows = db.scalars(
        select(AuditLog).where(AuditLog.user_id == user.id).order_by(AuditLog.created_at.desc()).limit(100)
    )
    return [AuditOut.model_validate(r) for r in rows]


@me_router.get("/entitlements")
def my_entitlements(user: CurrentUser, db: Db) -> dict[str, Any]:
    return entitlements.overview(db, user.id)


@me_router.get("/export")
def export_account(user: CurrentUser, db: Db) -> dict[str, Any]:
    return service.export_account(db, user)


@me_router.post("/delete")
def delete_account(body: ConfirmIn, user: CurrentUser, db: Db, response: Response, request: Request) -> Ok:
    if get_settings().rate_limit_enabled and not rate_limiter.hit(f"delete:{client_ip(request)}", 10, 3600):
        raise RateLimitedError("rate_limited", "too many attempts")
    service.confirm_identity(user, body.password)
    keys = service.delete_account(db, user)
    db.commit()
    for key in keys:
        storage().delete(key)
    response.delete_cookie(
        cookie_name(), path="/", secure=get_settings().cookie_secure, httponly=True, samesite="lax"
    )
    return Ok()
