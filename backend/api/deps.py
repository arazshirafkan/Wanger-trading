"""Request dependencies: database, authenticated user, CSRF and rate limiting."""

from __future__ import annotations

from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from backend.core.cache import rate_limiter
from backend.core.config import get_settings
from backend.core.db import get_db
from backend.core.errors import AuthError, ForbiddenError, RateLimitedError
from backend.core.security import constant_eq, csrf_for
from backend.modules.identity.models import User, UserSession
from backend.modules.identity.service import resolve_session

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def cookie_name() -> str:
    # The __Host- prefix forbids Domain and requires Secure, blocking subdomain cookie injection.
    return "__Host-wanger_session" if get_settings().cookie_secure else "wanger_session"


def client_ip(request: Request) -> str:
    """Peer address, or the hop added by our own proxy when WANGER_TRUSTED_PROXY_HOPS says so."""
    hops = get_settings().trusted_proxy_hops
    if hops:
        chain = [p.strip() for p in request.headers.get("x-forwarded-for", "").split(",") if p.strip()]
        if len(chain) >= hops:
            return chain[-hops]
    return request.client.host if request.client else "unknown"


# scope="function": commit before the response is sent, so clients can read their own writes
# and a failed commit is reported as an error.
Db = Annotated[Session, Depends(get_db, scope="function")]


def optional_session(request: Request, db: Db) -> UserSession | None:
    token = request.cookies.get(cookie_name())
    return resolve_session(db, token) if token else None


def current_session(
    request: Request, session: Annotated[UserSession | None, Depends(optional_session)]
) -> UserSession:
    if session is None:
        raise AuthError("not_authenticated", "sign in to continue")
    if request.method not in SAFE_METHODS:
        token = request.cookies.get(cookie_name()) or ""
        if not constant_eq(request.headers.get("x-csrf-token", ""), csrf_for(token)):
            raise ForbiddenError("csrf_failed", "missing or invalid CSRF token")
    settings = get_settings()
    if settings.rate_limit_enabled:
        write = request.method not in SAFE_METHODS
        if not rate_limiter.hit(f"user:{session.user_id}:{'w' if write else 'r'}", 120 if write else 600, 60):
            raise RateLimitedError("rate_limited", "too many requests")
    return session


CurrentSession = Annotated[UserSession, Depends(current_session)]


def current_user(session: CurrentSession) -> User:
    return session.user


CurrentUser = Annotated[User, Depends(current_user)]


def ip_limit(name: str, limit: int, window: int) -> Callable[[Request], None]:
    def check(request: Request) -> None:
        if get_settings().rate_limit_enabled and not rate_limiter.hit(
            f"ip:{name}:{client_ip(request)}", limit, window
        ):
            raise RateLimitedError("rate_limited", "too many requests")

    return check
