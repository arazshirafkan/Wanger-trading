"""OpenID Connect authorization-code flow with PKCE. Google today; any compliant issuer later.

A future Wanger Hub login plugs in as another ``OidcProvider`` (docs/adr/0007).
"""

from __future__ import annotations

import base64
import hashlib
import json
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode

import httpx
import jwt
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.core.clock import utcnow
from backend.core.config import get_settings
from backend.core.errors import AuthError, ConflictError, NotFoundError
from backend.core.platform_models import audit
from backend.core.security import constant_eq, new_token, sign
from backend.modules.identity.models import Identity, User
from backend.modules.identity.service import normalise_email

STATE_TTL = 600


@dataclass(frozen=True, slots=True)
class OidcProvider:
    id: str
    issuer: str
    client_id: str
    client_secret: str
    scope: str = "openid email profile"

    @property
    def redirect_uri(self) -> str:
        return f"{get_settings().public_url}/api/v1/auth/oidc/{self.id}/callback"


def get_provider(provider_id: str) -> OidcProvider:
    s = get_settings()
    if provider_id == "google" and s.google_client_id and s.google_client_secret:
        return OidcProvider(
            "google", s.google_issuer, s.google_client_id, s.google_client_secret.get_secret_value()
        )
    raise NotFoundError("identity provider")


def _http() -> httpx.Client:
    return httpx.Client(timeout=10)


def _metadata(client: httpx.Client, provider: OidcProvider) -> dict[str, Any]:
    response = client.get(f"{provider.issuer}/.well-known/openid-configuration")
    response.raise_for_status()
    data: dict[str, Any] = response.json()
    if data["issuer"].rstrip("/") != provider.issuer.rstrip("/"):
        raise AuthError("oidc_failed", "issuer mismatch")
    return data


def begin(provider: OidcProvider, link_user: str | None) -> tuple[str, str]:
    """Return (authorization URL, signed state cookie value)."""
    state, nonce, verifier = new_token(), new_token(), new_token() + new_token()
    payload = json.dumps(
        {"s": state, "n": nonce, "v": verifier, "p": provider.id, "l": link_user, "t": int(time.time())}
    )
    body = base64.urlsafe_b64encode(payload.encode()).decode()
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    try:
        with _http() as client:
            endpoint = _metadata(client, provider)["authorization_endpoint"]
    except (httpx.HTTPError, KeyError, ValueError) as exc:
        raise AuthError("oidc_failed", "identity provider is unavailable") from exc
    query = {
        "response_type": "code",
        "client_id": provider.client_id,
        "redirect_uri": provider.redirect_uri,
        "scope": provider.scope,
        "state": state,
        "nonce": nonce,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    }
    return f"{endpoint}?{urlencode(query)}", f"{body}.{sign('oidc', body)}"


def _read_cookie(cookie: str | None, provider: OidcProvider, state: str) -> dict[str, Any]:
    body, _, mac = (cookie or "").partition(".")
    if not body or not constant_eq(mac, sign("oidc", body)):
        raise AuthError("oidc_state", "login state is missing or invalid")
    data: dict[str, Any] = json.loads(base64.urlsafe_b64decode(body))
    if data["p"] != provider.id or not constant_eq(data["s"], state) or time.time() - data["t"] > STATE_TTL:
        raise AuthError("oidc_state", "login state is missing or invalid")
    return data


def complete(
    provider: OidcProvider, cookie: str | None, state: str, code: str
) -> tuple[dict[str, Any], str | None]:
    """Validate the callback and return (verified ID-token claims, user id to link or None)."""
    saved = _read_cookie(cookie, provider, state)
    try:
        with _http() as client:
            meta = _metadata(client, provider)
            tokens = client.post(
                meta["token_endpoint"],
                data={
                    "grant_type": "authorization_code",
                    "code": code,
                    "redirect_uri": provider.redirect_uri,
                    "client_id": provider.client_id,
                    "client_secret": provider.client_secret,
                    "code_verifier": saved["v"],
                },
            )
            tokens.raise_for_status()
            id_token = tokens.json()["id_token"]
            keys = client.get(meta["jwks_uri"])
            keys.raise_for_status()
            kid = jwt.get_unverified_header(id_token).get("kid")
            key = next(k for k in jwt.PyJWKSet.from_dict(keys.json()).keys if k.key_id == kid)
            claims = jwt.decode(
                id_token,
                key.key,
                algorithms=["RS256", "ES256"],
                audience=provider.client_id,
                issuer=meta["issuer"],
                options={"require": ["exp", "iat", "sub", "nonce"]},
                leeway=30,
            )
    except (httpx.HTTPError, jwt.PyJWTError, KeyError, ValueError, StopIteration) as exc:
        raise AuthError("oidc_failed", "login could not be verified") from exc
    if not constant_eq(str(claims["nonce"]), saved["n"]):
        raise AuthError("oidc_failed", "login could not be verified")
    return claims, saved["l"]


def resolve_user(db: Session, provider: OidcProvider, claims: dict[str, Any], link_to: User | None) -> User:
    """Find or create the user. An existing password account is never taken over by a matching email:
    its owner must sign in and link the provider explicitly."""
    subject = str(claims["sub"])
    identity = db.scalar(
        select(Identity).where(Identity.provider == provider.id, Identity.subject == subject)
    )
    email = normalise_email(str(claims.get("email", "")))
    if link_to is not None:
        if identity and identity.user_id != link_to.id:
            raise ConflictError("identity_taken", "this login is already linked to another account")
        if identity is None:
            db.add(Identity(user_id=link_to.id, provider=provider.id, subject=subject, email=email or None))
            audit(db, link_to.id, "identity.linked", "identity", provider.id)
        return link_to
    if identity:
        user = db.get_one(User, identity.user_id)
        if not user.is_active:
            raise AuthError("invalid_credentials", "account is disabled")
        return user
    if not email or claims.get("email_verified") is not True:
        raise AuthError("oidc_email", "the provider did not supply a verified email")
    if db.scalar(select(User.id).where(User.email == email)):
        raise ConflictError(
            "link_required", "sign in with your password first, then link this provider in settings"
        )
    if not get_settings().registration_enabled:
        raise AuthError("registration_disabled", "registration is disabled")
    name = str(claims.get("name") or email.split("@")[0])[:80]
    user = User(email=email, display_name=name, email_verified_at=utcnow())
    db.add(user)
    db.flush()
    db.add(Identity(user_id=user.id, provider=provider.id, subject=subject, email=email))
    audit(db, user.id, "user.registered", "user", user.id, provider=provider.id)
    return user
