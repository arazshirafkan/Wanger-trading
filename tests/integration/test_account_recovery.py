"""Email links and the second factor, with a real SMTP conversation."""

import re
import time

import pytest
from sqlalchemy import select, text

from backend.core.config import get_settings
from backend.modules.identity import twofactor
from backend.modules.identity.models import User
from tests import mail_sink

pytestmark = pytest.mark.integration
PASSWORD, NEW = "correct-horse-9", "battery-staple-7"


@pytest.fixture
def inbox(monkeypatch):
    messages = []
    for key, value in {
        "smtp_host": "127.0.0.1", "smtp_port": mail_sink.start(messages.append), "smtp_security": "none",
        "smtp_from": "Wanger <no-reply@example.com>", "public_url": "https://wanger.example",
    }.items():  # fmt: skip
        monkeypatch.setattr(get_settings(), key, value)
    return messages


def link(message, purpose):
    return re.search(rf"https://wanger\.example/{purpose}#(\S+)", message.get_content()).group(1)


def anonymous(api, path, body, status=200):
    r = api.http.post("/api/v1" + path, json=body, cookies={})
    assert r.status_code == status, r.text
    return r.json()


def login(api, email, password, status=200, **kw):
    return anonymous(api, "/auth/login", {"email": email, "password": password, **kw}, status)


def test_address_is_confirmed_by_link(inbox, make_user, run_jobs):
    api = make_user()
    run_jobs()
    assert len(inbox) == 1 and api.get("/auth/session")["email_verified"] is False
    token = link(inbox[0], "verify")
    anonymous(api, "/auth/password/reset", {"token": token, "new_password": NEW}, 422)  # wrong purpose
    anonymous(api, "/auth/email/verify", {"token": token})
    assert api.get("/auth/session")["email_verified"] is True
    assert anonymous(api, "/auth/email/verify", {"token": token}, 422)["error"]["code"] == "link_invalid"
    api.post("/me/email/verify", {})
    run_jobs()
    assert len(inbox) == 1  # nothing left to confirm


def test_password_reset(inbox, make_user, run_jobs, db):
    api = make_user()
    email = api.get("/auth/session")["user"]["email"]
    run_jobs()
    inbox.clear()
    known = anonymous(api, "/auth/password/forgot", {"email": email.upper()})
    unknown = anonymous(api, "/auth/password/forgot", {"email": "nobody@example.com"})
    assert known == unknown
    run_jobs()
    assert [m["To"] for m in inbox] == [email]
    first = link(inbox[0], "reset")
    # The secret is neither in the job queue nor readable in the token table.
    stored = db.scalar(text("SELECT string_agg(payload::text, ' ') FROM jobs")) + db.scalar(
        text("SELECT string_agg(token_hash, ' ') FROM email_tokens")
    )
    assert first not in stored

    anonymous(api, "/auth/password/forgot", {"email": email})
    run_jobs()
    token = link(inbox[1], "reset")
    anonymous(
        api, "/auth/password/reset", {"token": first, "new_password": NEW}, 422
    )  # replaced by the newer
    r = anonymous(api, "/auth/password/reset", {"token": token, "new_password": "short"}, 422)
    assert r["error"]["code"] == "password_length"  # and the link survives the typing mistake
    anonymous(api, "/auth/password/reset", {"token": token, "new_password": NEW})
    api.get("/auth/session", 401)  # every session ended
    login(api, email, PASSWORD, 401)
    login(api, email, NEW)
    anonymous(api, "/auth/password/reset", {"token": token, "new_password": PASSWORD}, 422)


def test_expired_link(inbox, make_user, run_jobs, db):
    api = make_user()
    run_jobs()
    db.execute(text("UPDATE email_tokens SET expires_at = now() - interval '1 second'"))
    db.commit()
    anonymous(api, "/auth/email/verify", {"token": link(inbox[0], "verify")}, 422)


def test_without_email_the_feature_is_off(api):
    assert api.get("/auth/providers")["email"] is False
    anonymous(api, "/auth/password/forgot", {"email": "a@example.com"}, 403)


def code(secret, offset=0):
    import base64

    return twofactor.code_at(base64.b32decode(secret), int(time.time()) // 30 + offset)


def test_second_factor(make_user, db, inbox, run_jobs):
    api = make_user()
    email = api.get("/auth/session")["user"]["email"]
    assert api.post("/me/2fa/start", {"password": "wrong-password"}, 422)["error"]["code"] == "wrong_password"
    setup = api.post("/me/2fa/start", {"password": PASSWORD})
    assert setup["uri"].startswith("otpauth://totp/") and setup["secret"] in setup["uri"]
    assert setup["secret"] not in db.scalar(select(User.totp_secret).where(User.email == email))
    login(api, email, PASSWORD)  # not active until a code proves the app works
    api.http.headers["x-csrf-token"] = api.get("/auth/session")["csrf_token"]

    now = code(setup["secret"], -1)
    api.post("/me/2fa/confirm", {"code": "000000" if now != "000000" else "000001"}, 422)
    codes = api.post("/me/2fa/confirm", {"code": now})["codes"]
    assert len(set(codes)) == 10
    assert api.get("/auth/session")["two_factor"] is True

    assert login(api, email, PASSWORD, 401)["error"]["code"] == "mfa_required"
    assert (
        login(api, email, "wrong-password", 401, code=code(setup["secret"]))["error"]["code"]
        == "invalid_credentials"
    )
    assert login(api, email, PASSWORD, 401, code=now)["error"]["code"] == "mfa_invalid"  # used above
    current = code(setup["secret"])
    login(api, email, PASSWORD, code=current)
    login(api, email, PASSWORD, 401, code=current)  # a code works once
    login(api, email, PASSWORD, code=codes[0].upper())
    login(api, email, PASSWORD, 401, code=codes[0])
    assert login(api, email, PASSWORD, code=codes[1])["recovery_codes_left"] == 8

    # A stolen mailbox alone is not enough: the second factor survives a password reset.
    run_jobs()
    inbox.clear()
    anonymous(api, "/auth/password/forgot", {"email": email})
    run_jobs()
    anonymous(api, "/auth/password/reset", {"token": link(inbox[0], "reset"), "new_password": NEW})
    assert login(api, email, NEW, 401)["error"]["code"] == "mfa_required"
    api.http.headers["x-csrf-token"] = login(api, email, NEW, code=codes[2])["csrf_token"]

    export = str(api.get("/me/export"))
    assert "totp" not in export and "recovery" not in export.replace("recovery_code_used", "")
    api.post("/me/2fa/disable", {"password": NEW, "code": "123456"}, 422)
    api.post("/me/2fa/disable", {"password": NEW, "code": codes[3]})
    login(api, email, NEW)


def test_a_changed_server_key_locks_nobody_out_for_good(make_user, monkeypatch):
    from pydantic import SecretStr

    api = make_user()
    email = api.get("/auth/session")["user"]["email"]
    setup = api.post("/me/2fa/start", {"password": PASSWORD})
    codes = api.post("/me/2fa/confirm", {"code": code(setup["secret"])})["codes"]
    monkeypatch.setattr(get_settings(), "secret_key", SecretStr("another-secret-key-with-enough-length"))
    login(api, email, PASSWORD, 401, code=code(setup["secret"], 1))
    login(api, email, PASSWORD, code=codes[0])


def test_persian_accounts_start_with_the_persian_calendar(api):
    body = {"email": "fa-calendar@example.com", "password": PASSWORD, "display_name": "x", "locale": "fa"}
    assert anonymous(api, "/auth/register", body, 201)["user"]["calendar"] == "persian"
