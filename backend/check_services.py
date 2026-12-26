"""Tries the configured outside services for real, so that an operator can prove them without showing a secret to anyone.

Prints results only: never a key, a password or the text of a provider's answer.
"""

from __future__ import annotations

from collections.abc import Callable

import httpx

from backend.adapters import mail
from backend.adapters.base import ProviderError
from backend.adapters.market import TwelveDataProvider
from backend.core.config import get_settings
from backend.modules.identity import oidc


def google() -> str:
    """Google answers an invented code with "invalid_grant" only when the client id and the secret are right."""
    provider = oidc.get_provider("google")
    with httpx.Client(timeout=10) as client:
        endpoint = oidc.metadata(client, provider)["token_endpoint"]
        answer = client.post(
            endpoint,
            data={
                "grant_type": "authorization_code",
                "code": "not-a-real-code",
                "redirect_uri": provider.redirect_uri,
                "client_id": provider.client_id,
                "client_secret": provider.client_secret,
            },
        ).json()
    if answer.get("error") != "invalid_grant":
        raise RuntimeError(f"Google refused the client: {str(answer.get('error'))[:60]}")
    return (
        f"client id and secret accepted. Register {provider.redirect_uri} as a redirect URI, then sign in once with a "
        "browser: only that proves the whole path"
    )


def twelve_data() -> str:
    key = get_settings().twelve_data_api_key
    assert key is not None
    quote = TwelveDataProvider(key.get_secret_value()).get_quote("AAPL")
    return f"key accepted; the AAPL quote is from {quote.ts:%Y-%m-%d %H:%M} UTC"


def run(email_to: str | None = None) -> int:
    """Return 0 when every configured service works."""
    s = get_settings()

    def email() -> str:
        assert email_to
        mail.send(email_to, "Wanger Trading: test message", "This installation can send email.")
        return "the server accepted the message; look in the inbox and in the spam folder"

    checks: list[tuple[str, Callable[[], str] | None, str]] = [
        ("Google sign-in", google if s.google_enabled else None, "not configured"),
        ("Twelve Data", twelve_data if s.twelve_data_api_key else None, "not configured"),
        (
            "Email",
            email if s.email_enabled and email_to else None,
            "add --email-to to send a message" if s.email_enabled else "not configured",
        ),
    ]
    failed = 0
    for name, check, reason in checks:
        if check is None:
            print(f"-     {name}: {reason}")
            continue
        try:
            print(f"ok    {name}: {check()}")
        except Exception as exc:  # each service is reported, whatever is wrong with it
            failed += 1
            detail = str(exc) if isinstance(exc, RuntimeError | ProviderError) else type(exc).__name__
            print(f"FAIL  {name}: {detail}")
    return 1 if failed else 0
