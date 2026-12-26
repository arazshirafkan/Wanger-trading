import contextlib
import re
import tracemalloc

import pytest
from fastapi.testclient import TestClient

from backend.core.config import get_settings
from backend.core.errors import ValidationError
from backend.modules.journal.images import BadImage, strip
from tests.fixture_provider import set_quote
from tests.helpers import JPEG_WITH_EXIF, PNG, WEBP_WITH_EXIF, decision, png, rules_strategy, trade

pytestmark = pytest.mark.integration


ALERT = {"name": "a", "timeframe": "1h", "conditions": [{"left": {"kind": "price"}, "op": "above", "right": {"kind": "value", "value": "1"}}]}  # fmt: skip
DRAWING = {"kind": "horizontal", "points": [{"ts": "2026-01-01T00:00:00Z", "price": "1"}]}
# Routes whose identifier in the address is public, or not an identifier of anyone's data.
SHARED = {
    "/auth/oidc/{provider}/start", "/auth/oidc/{provider}/callback", "/learning/lessons/{lesson_id}/complete",
}  # fmt: skip


@pytest.fixture
def owned(api, run_jobs):
    """One of every user-owned resource, as path -> id."""
    set_quote("BTC-USD", "49990", "50000")
    btc = api.instrument("BTC-USD")
    risk = api.post("/risk/profiles", {"name": "r", "account_equity": "10000"})
    d = api.post("/decisions", decision(btc))
    api.post(f"/decisions/{d['id']}/commit", {})
    rule = api.post("/decisions/rules", {"name": "r", "kind": "require_strategy"})
    acc = api.post("/paper/accounts", {"name": "a", "initial_balance": "10000"})
    order = api.post(
        f"/paper/accounts/{acc['id']}/orders",
        {"instrument_id": btc, "side": "buy", "type": "limit", "limit_price": "1000", "quantity": "0.01"},
    )
    api.post(
        f"/paper/accounts/{acc['id']}/orders",
        {"instrument_id": btc, "side": "buy", "type": "market", "quantity": "0.01"},
    )
    pos = api.get(f"/paper/accounts/{acc['id']}")["positions"][0]
    t = api.post("/journal/trades", trade(btc))
    att = api.req(
        "POST", f"/journal/trades/{t['id']}/attachments", files={"file": ("a.png", PNG, "image/png")}
    )
    imp = api.req(
        "POST",
        "/journal/imports",
        files={
            "file": (
                "a.csv",
                "symbol,direction,quantity,entry_price,opened_at\nBTC-USD,long,1,1,2026-01-01\n",
                "text/csv",
            )
        },
    )
    folio = api.post("/portfolios", {"name": "p"})
    folio = api.req(
        "PUT",
        f"/portfolios/{folio['id']}/positions",
        json={"instrument_id": btc, "quantity": "1", "average_price": "1"},
    )
    st = api.post("/strategies", rules_strategy())
    bt = api.post(
        "/backtests", {"version_id": st["versions"][0]["id"], "instrument_id": btc, "timeframe": "1d"}
    )
    rs = api.post(
        "/research/ask", {"workflow": "market_research", "question": "state?", "instrument_id": btc}
    )
    rep = api.post("/reports", {"kind": "full", "title": "r"})
    custom = api.post(
        "/instruments", {"symbol": "MINE", "name": "Mine", "asset_class": "stock", "quote_currency": "USD"}
    )
    session = api.get("/me/sessions")[0]
    watch = api.post("/watchlists", {"name": "w"})
    alert = api.post("/alerts", ALERT | {"instrument_id": btc})
    drawing = api.post(f"/charts/drawings/{btc}", DRAWING)
    layout = api.post(
        "/charts/layouts", {"name": "l", "config": {"panes": [{"instrument_id": btc, "timeframe": "1d"}]}}
    )
    return {
        "watchlist": watch["id"], "alert": alert["id"], "drawing": drawing["id"], "layout": layout["id"],
        "risk": risk["id"], "decision": d["id"], "rule": rule["id"], "account": acc["id"], "order": order["id"], "position": pos["id"],
        "trade": t["id"], "attachment": att["id"], "import": imp["id"], "portfolio": folio["id"], "holding": folio["holdings"][0]["id"],
        "strategy": st["id"], "version": st["versions"][0]["id"], "backtest": bt["id"], "research": rs["id"], "report": rep["id"],
        "instrument": custom["id"], "session": session["id"], "btc": btc,
    }  # fmt: skip


def test_no_resource_is_reachable_by_another_user(owned, make_user):
    x, o = make_user(), owned
    d_fields = {k: v for k, v in decision("x").items() if k != "instrument_id"}
    calls = [
        ("PUT", f"/risk/profiles/{o['risk']}", {"name": "h", "account_equity": "1"}), ("DELETE", f"/risk/profiles/{o['risk']}", None),
        ("GET", f"/decisions/{o['decision']}", None), ("PUT", f"/decisions/{o['decision']}", d_fields), ("DELETE", f"/decisions/{o['decision']}", None),
        ("POST", f"/decisions/{o['decision']}/assess", None), ("POST", f"/decisions/{o['decision']}/commit", {}), ("POST", f"/decisions/{o['decision']}/abandon", {}),
        ("GET", f"/decisions/{o['decision']}/events", None), ("POST", f"/decisions/{o['decision']}/events", {"kind": "note", "text": "x"}),
        ("PUT", f"/decisions/rules/{o['rule']}", {"name": "h", "kind": "require_strategy"}), ("DELETE", f"/decisions/rules/{o['rule']}", None),
        ("GET", f"/paper/accounts/{o['account']}", None), ("PATCH", f"/paper/accounts/{o['account']}", {"name": "h"}),
        ("GET", f"/paper/accounts/{o['account']}/orders", None), ("GET", f"/paper/accounts/{o['account']}/ledger", None),
        ("GET", f"/paper/accounts/{o['account']}/executions", None), ("GET", f"/paper/accounts/{o['account']}/positions", None),
        ("GET", f"/paper/accounts/{o['account']}/reconciliation", None), ("POST", f"/paper/accounts/{o['account']}/transfers", {"kind": "deposit", "amount": "1"}),
        ("POST", f"/paper/accounts/{o['account']}/orders", {"instrument_id": o["btc"], "side": "buy", "type": "market", "quantity": "0.01"}),
        ("POST", f"/paper/accounts/{o['account']}/orders/{o['order']}/cancel", None), ("POST", f"/paper/accounts/{o['account']}/positions/{o['position']}/close", None),
        ("GET", f"/journal/trades/{o['trade']}", None), ("PATCH", f"/journal/trades/{o['trade']}", {"notes": "h"}), ("DELETE", f"/journal/trades/{o['trade']}", None),
        ("GET", f"/journal/trades/{o['trade']}/revisions", None), ("GET", f"/journal/attachments/{o['attachment']}", None), ("DELETE", f"/journal/attachments/{o['attachment']}", None),
        ("POST", f"/journal/trades/{o['trade']}/attachments", None),
        ("POST", f"/journal/imports/{o['import']}/validate", {"mapping": {}}), ("POST", f"/journal/imports/{o['import']}/commit", {"mapping": {}}),
        ("GET", f"/portfolios/{o['portfolio']}", None), ("PATCH", f"/portfolios/{o['portfolio']}", {"name": "h"}), ("DELETE", f"/portfolios/{o['portfolio']}", None),
        ("GET", f"/portfolios/{o['portfolio']}/analysis", None), ("PUT", f"/portfolios/{o['portfolio']}/positions", {"instrument_id": o["btc"], "quantity": "1", "average_price": "1"}),
        ("DELETE", f"/portfolios/{o['portfolio']}/positions/{o['holding']}", None),
        ("GET", f"/strategies/{o['strategy']}", None), ("PATCH", f"/strategies/{o['strategy']}", {"name": "h"}), ("DELETE", f"/strategies/{o['strategy']}", None),
        ("POST", f"/strategies/{o['strategy']}/versions", rules_strategy()["version"]),
        ("GET", f"/backtests/{o['backtest']}", None), ("DELETE", f"/backtests/{o['backtest']}", None),
        ("POST", "/backtests", {"version_id": o["version"], "instrument_id": o["btc"], "timeframe": "1d"}),
        ("GET", f"/research/sessions/{o['research']}", None), ("DELETE", f"/research/sessions/{o['research']}", None),
        ("POST", "/research/ask", {"workflow": "market_research", "question": "x?", "session_id": o["research"], "instrument_id": o["btc"]}),
        ("GET", f"/reports/{o['report']}", None), ("DELETE", f"/reports/{o['report']}", None),
        ("GET", f"/instruments/{o['instrument']}", None), ("DELETE", f"/instruments/{o['instrument']}", None), ("GET", f"/market/{o['instrument']}/quote", None),
        ("GET", f"/replay/{o['decision']}", None), ("PUT", f"/replay/{o['decision']}/review", {"decision_rating": 1}),
        ("GET", f"/risk/exposure/paper/{o['account']}", None), ("GET", f"/risk/exposure/portfolio/{o['portfolio']}", None),
        ("POST", "/risk/stress", {"scope": "paper", "scope_id": o["account"], "shocks": {"*": "-0.1"}}),
        ("DELETE", f"/me/sessions/{o['session']}", None),
        ("PATCH", f"/watchlists/{o['watchlist']}", {"name": "h"}), ("DELETE", f"/watchlists/{o['watchlist']}", None),
        ("PUT", f"/watchlists/{o['watchlist']}/items", {"instrument_ids": []}),
        ("PUT", f"/watchlists/favourites/{o['instrument']}", None),
        ("PUT", f"/alerts/{o['alert']}", ALERT | {"instrument_id": o["btc"]}), ("PATCH", f"/alerts/{o['alert']}", {"status": "paused"}), ("DELETE", f"/alerts/{o['alert']}", None),
        ("POST", "/alerts", ALERT | {"instrument_id": o["instrument"]}),
        ("PUT", f"/charts/drawings/item/{o['drawing']}", DRAWING), ("DELETE", f"/charts/drawings/item/{o['drawing']}", None),
        ("GET", f"/charts/drawings/{o['instrument']}", None), ("POST", f"/charts/drawings/{o['instrument']}", DRAWING),
        ("PUT", f"/charts/layouts/{o['layout']}", {"name": "h", "config": {"panes": [{"instrument_id": o["btc"], "timeframe": "1d"}]}}), ("DELETE", f"/charts/layouts/{o['layout']}", None),
        ("GET", f"/analysis/{o['instrument']}", None), ("GET", f"/analysis/{o['instrument']}/series?names=rsi", None), ("GET", f"/analysis/{o['instrument']}/volume-profile", None),
        ("GET", f"/market/{o['instrument']}/candles", None), ("GET", f"/market/{o['instrument']}/quality", None), ("GET", f"/market/{o['instrument']}/status", None),
        ("GET", f"/regime/{o['instrument']}", None), ("GET", f"/paper/accounts/{o['account']}/performance", None),
        ("GET", f"/risk/analytics/paper/{o['account']}", None), ("GET", f"/risk/analytics/portfolio/{o['portfolio']}", None),
        ("POST", f"/portfolios/{o['portfolio']}/rebalance", {"method": "equal"}),
        ("GET", f"/backtests/compare?ids={o['backtest']}&ids={o['backtest']}", None),
        ("PATCH", f"/learning/insights/{o['decision']}", {"dismissed": True}), ("DELETE", f"/me/identities/{o['decision']}", None),
        # Foreign identifiers inside a body must not be accepted either.
        ("POST", "/journal/trades", trade(o["instrument"])), ("POST", "/journal/trades", trade(o["btc"], strategy_id=o["strategy"])),
        ("POST", "/decisions", decision(o["btc"], risk_profile_id=o["risk"])), ("POST", "/decisions", decision(o["btc"], strategy_version_id=o["version"])),
    ]  # fmt: skip
    # Clears the caller's own list only, and answers the same whether or not the instrument exists.
    same = {
        x.http.delete(f"/api/v1/watchlists/favourites/{i}").text
        for i in (o["instrument"], "0b9e2a44-6e0c-4a57-9a53-0c7bb1d3c001")
    }
    assert same == {'{"ok":true}'}
    tried_elsewhere = {"DELETE /api/v1/watchlists/favourites/{instrument_id}"}
    # A new route with an identifier must be added above, or this fails.
    tried = [(m, "/api/v1" + p.split("?")[0]) for m, p, _ in calls]
    untested = [
        f"{method.upper()} {template}"
        for template, methods in x.http.app.openapi()["paths"].items()
        if "{" in template and template.removeprefix("/api/v1") not in SHARED
        for method in methods
        if not any(
            m == method.upper() and re.fullmatch(re.sub(r"\{\w+\}", "[^/]+", template), p) for m, p in tried
        )
    ]
    assert set(untested) == tried_elsewhere
    leaks = []
    for method, path, body in calls:
        kw = (
            {"files": {"file": ("a.png", PNG, "image/png")}}
            if path.endswith("/attachments")
            else {"json": body}
        )
        r = x.http.request(method, "/api/v1" + path, **kw)
        if r.status_code != 404:
            leaks.append((method, path, r.status_code, r.text[:120]))
    assert not leaks, leaks
    foreign = [i["symbol"] for i in x.get("/instruments?q=MINE")]
    assert foreign == []
    for path in ("/journal/trades", "/decisions", "/replay"):
        assert x.get(path)["total"] == 0


def test_every_route_needs_a_session(database):
    from backend.api.main import app

    public = {
        "/auth/providers",
        "/auth/register",
        "/auth/login",
        "/auth/logout",
        "/auth/password/forgot",
        "/auth/password/reset",
        "/auth/email/verify",
        "/auth/oidc/{provider}/start",
        "/auth/oidc/{provider}/callback",
        "/system/status",
    }
    with TestClient(app, raise_server_exceptions=False) as c:
        checked = 0
        for path, methods in app.openapi()["paths"].items():
            short = path.removeprefix("/api/v1")
            if not path.startswith("/api/v1") or short in public:
                continue
            for method in methods:
                url = re.sub(r"\{\w+\}", "00000000-0000-0000-0000-000000000000", path)
                assert c.request(method.upper(), url, json={}).status_code == 401, (method, path)
                checked += 1
    assert checked > 80


class TestSessionsAndCsrf:
    def test_csrf_is_required_and_bound_to_the_session(self, api, make_user):
        other = make_user()
        good = api.http.headers["x-csrf-token"]
        for bad in (None, "", "x", other.http.headers["x-csrf-token"]):
            headers = {} if bad is None else {"x-csrf-token": bad}
            api.http.headers.pop("x-csrf-token", None)
            r = api.http.post("/api/v1/portfolios", json={"name": "x"}, headers=headers)
            assert (r.status_code, r.json()["error"]["code"]) == (403, "csrf_failed")
        api.http.headers["x-csrf-token"] = good
        api.post("/portfolios", {"name": "x"})

    def test_cookie_flags_and_storage(self, database, db):
        from sqlalchemy import text

        from backend.api.main import app

        with TestClient(app) as c:
            r = c.post(
                "/api/v1/auth/register",
                json={"email": "cookie@example.com", "password": "correct-horse-9", "display_name": "C"},
            )
            cookie = r.headers["set-cookie"]
            assert "HttpOnly" in cookie and "samesite=lax" in cookie.lower()
            token = cookie.split("=", 1)[1].split(";")[0]
            dump = str(db.execute(text("SELECT * FROM sessions")).all())
            assert token not in dump, "only a hash of the token may be stored"

    def test_logout_and_password_change_revoke(self, api):
        cookies = dict(api.http.cookies)
        from backend.api.main import app

        with TestClient(app) as second:
            r = second.post("/api/v1/auth/login", json={"email": api.email, "password": api.password})
            assert r.status_code == 200
            api.post("/me/password", {"current_password": api.password, "new_password": "another-horse-10"})
            assert second.get("/api/v1/auth/session").status_code == 401
        api.post("/auth/logout")
        with TestClient(app, cookies=cookies) as old:
            assert old.get("/api/v1/auth/session").status_code == 401

    def test_unused_sessions_end(self, api):
        from datetime import timedelta

        from sqlalchemy import update

        from backend.core.clock import utcnow
        from backend.core.db import session_factory
        from backend.modules.identity.models import UserSession

        def seen(hours: int) -> None:
            with session_factory().begin() as db:
                mine = update(UserSession).where(UserSession.user_id == api.user["id"])
                db.execute(mine.values(last_seen_at=utcnow() - timedelta(hours=hours)))

        idle = get_settings().session_idle_hours
        seen(idle - 1)
        assert api.http.get("/api/v1/me/sessions").status_code == 200
        seen(idle + 1)
        assert api.http.get("/api/v1/me/sessions").status_code == 401

    def test_login_does_not_reveal_accounts(self, api, database):
        from backend.api.main import app

        with TestClient(app) as c:
            a = c.post("/api/v1/auth/login", json={"email": api.email, "password": "wrong-password-1"})
            b = c.post(
                "/api/v1/auth/login", json={"email": "nobody@example.com", "password": "wrong-password-1"}
            )
        assert a.status_code == b.status_code == 401
        assert a.json()["error"]["code"] == b.json()["error"]["code"]

    @pytest.mark.parametrize("password", ["short", "aaaaaaaaaaaa", "password123"])
    def test_weak_passwords(self, database, password):
        from backend.api.main import app

        with TestClient(app) as c:
            r = c.post(
                "/api/v1/auth/register",
                json={"email": "weak@example.com", "password": password, "display_name": "W"},
            )
            assert r.status_code == 422


class TestInput:
    def test_sql_injection_is_data(self, api):
        api.post("/journal/trades", trade(api.instrument("BTC-USD")))
        for q in ("' OR 1=1 --", "%", "_", "'; DROP TABLE trades; --"):
            assert api.http.get("/api/v1/journal/trades", params={"q": q}).json()["total"] == 0
        assert api.get("/journal/trades")["total"] == 1

    def test_unknown_fields_and_mass_assignment(self, api):
        r = api.http.post("/api/v1/portfolios", json={"name": "x", "user_id": "0" * 32})
        assert r.status_code == 422
        r = api.http.patch("/api/v1/me", json={"is_active": False, "email": "x@example.com"})
        assert r.status_code == 422

    @pytest.mark.parametrize("value", ["NaN", "Infinity", "-1", "1e400", "abc", "9" * 60])
    def test_bad_numbers(self, api, value):
        body = trade(api.instrument("BTC-USD"), quantity=value)
        assert api.http.post("/api/v1/journal/trades", json=body).status_code == 422

    def test_markup_is_returned_as_json_text_only(self, api):
        xss = "<script>alert(1)</script>"
        t = api.post("/journal/trades", trade(api.instrument("BTC-USD"), notes=xss))
        r = api.http.get(f"/api/v1/journal/trades/{t['id']}")
        assert r.headers["content-type"].startswith("application/json") and r.json()["notes"] == xss

    def test_headers(self, api):
        h = api.http.get("/api/v1/auth/session").headers
        assert (
            "default-src 'self'" in h["content-security-policy"]
            and "'unsafe-eval'" not in h["content-security-policy"]
        )
        assert h["x-content-type-options"] == "nosniff"
        assert h.get("x-frame-options") == "DENY" or "frame-ancestors 'none'" in h["content-security-policy"]
        assert "no-store" in h["cache-control"]

    def test_cors_does_not_trust_strangers(self, api):
        r = api.http.get("/api/v1/auth/session", headers={"origin": "https://evil.example"})
        assert "access-control-allow-origin" not in r.headers

    def test_errors_do_not_leak_internals(self, api, monkeypatch):
        from backend.modules.entitlements import service

        def boom(*a, **k):
            raise RuntimeError("secret-internal-detail")

        monkeypatch.setattr(service, "plan_of", boom)
        r = api.http.get("/api/v1/me/entitlements")
        assert r.status_code == 500
        assert "secret-internal-detail" not in r.text and r.json()["error"]["request_id"]


class TestUploads:
    @pytest.mark.parametrize("data", [b"<svg onload=alert(1)>", b"<html></html>", b"MZ\x90", b"", b"GIF89a"])
    def test_only_real_images(self, api, data):
        t = api.post("/journal/trades", trade(api.instrument("BTC-USD")))
        r = api.http.post(
            f"/api/v1/journal/trades/{t['id']}/attachments", files={"file": ("x.png", data, "image/png")}
        )
        assert r.status_code == 422, r.text

    @pytest.mark.parametrize(
        "raw", [JPEG_WITH_EXIF, WEBP_WITH_EXIF, png((b"tEXt", b"Model\0SecretCamera"), (b"eXIf", b"GPS"))]
    )
    def test_metadata_and_appended_data_are_removed(self, raw):
        assert b"SecretCamera" in raw
        out, _ = strip(raw + b"<script>payload</script>")
        assert b"SecretCamera" not in out and b"payload" not in out and b"GPS" not in out
        assert strip(out)[0] == out
        if raw is JPEG_WITH_EXIF:  # the rotation is kept, or phone photos would lie on their side
            assert out[2:4] == b"\xff\xe1" and out.count(b"Exif") == 1

    @pytest.mark.parametrize("raw", [PNG, JPEG_WITH_EXIF, WEBP_WITH_EXIF])
    def test_damaged_images_never_crash(self, raw):
        for cut in range(len(raw)):
            with pytest.raises(BadImage):
                strip(raw[:cut])
        for i in range(len(raw)):
            with contextlib.suppress(BadImage):
                strip(raw[:i] + bytes([raw[i] ^ 0xFF]) + raw[i + 1 :])

    def test_path_traversal_and_size(self, api):
        t = api.post("/journal/trades", trade(api.instrument("BTC-USD")))
        a = api.req(
            "POST",
            f"/journal/trades/{t['id']}/attachments",
            files={"file": ("../../etc/passwd.png", PNG, "image/png")},
        )
        assert "/" not in a["filename"] and ".." not in a["filename"]
        big = PNG + b"\0" * (get_settings().max_upload_bytes + 1)
        assert api.http.post(
            f"/api/v1/journal/trades/{t['id']}/attachments", files={"file": ("a.png", big, "image/png")}
        ).status_code in (413, 422)

    def test_body_limit(self, api):
        r = api.http.post(
            "/api/v1/portfolios",
            content=b"x" * (get_settings().max_request_bytes + 1),
            headers={"content-type": "application/json"},
        )
        assert r.status_code == 413


class TestSandbox:
    @pytest.mark.parametrize(
        "body",
        [
            "import os", "from os import system", "__import__('os')", "().__class__.__bases__", "open('/etc/passwd')", "eval('1')", "exec('1')",
            "getattr(self, 'x')", "globals()", "ctx._Context__bars", "breakpoint()",
        ],
    )  # fmt: skip
    def test_escapes_never_succeed(self, api, body):
        """Refused by the source screen or, failing that, by the restricted process."""
        from backend.modules.backtesting.sandbox import run_code

        code = f"from wanger_sdk import Strategy\nclass S(Strategy):\n    def on_bar(self, ctx):\n        {body}\n        return 0\n"
        bars = {k: [1.0] * 5 for k in ("ts", "open", "high", "low", "close", "volume")}
        with pytest.raises(ValidationError):
            run_code(code, bars, [{}])

    @pytest.mark.parametrize("stream", ["stdout", "stderr"])
    def test_a_flood_of_output_cannot_fill_the_memory_of_the_worker(self, stream):
        from backend.modules.backtesting import sandbox

        code = f"""
from wanger_sdk import Strategy
import statistics
class S(Strategy):
    def on_bar(self, ctx):
        return 'flat'
block = "x" * 1_000_000
for i in range(400):
    statistics.sys.{stream}.write(block)
"""
        bars = {k: [1.0] * 5 for k in ("ts", "open", "high", "low", "close", "volume")}
        tracemalloc.start()
        try:
            if stream == "stdout":
                with pytest.raises(ValidationError):
                    sandbox.run_code(code, bars, [{}])
            else:  # goes nowhere, so the strategy itself still works
                assert sandbox.run_code(code, bars, [{}]) == [[0] * 5]
            assert tracemalloc.get_traced_memory()[1] < 5_000_000
        finally:
            tracemalloc.stop()

    def test_a_full_answer_fits(self):
        from backend.modules.backtesting.sandbox import run_code

        code = "from wanger_sdk import Strategy\nclass S(Strategy):\n    def on_bar(self, ctx):\n        return 'short'\n"
        bars = {k: [1.0] * 3000 for k in ("ts", "open", "high", "low", "close", "volume")}
        assert run_code(code, bars, [{}] * 4) == [[-1] * 3000] * 4

    @pytest.mark.parametrize(
        "action", ["os.system('true')", "open('/etc/passwd').read()", "socket.socket()", "os.kill(1, 0)"]
    )
    def test_kernel_filter_holds_when_the_screen_is_bypassed(self, database, monkeypatch, action):
        from backend.modules.backtesting import sandbox

        monkeypatch.setattr(sandbox, "validate_code", lambda code: None)
        code = f"""
from wanger_sdk import Strategy
class S(Strategy):
    def on_bar(self, ctx):
        for c in ().__class__.__base__.__subclasses__():
            g = c.__init__.__globals__ if c.__name__ == "_wrap_close" else None
            if g:
                b = g["__builtins__"]
                os, open = g["sys"].modules["os"], b["open"]
                socket = b["__import__"]("_socket") if "socket" in {action!r} else None
                {action}
                return 1
        return 0
"""
        bars = {k: [1.0] * 3 for k in ("ts", "open", "high", "low", "close", "volume")}
        with pytest.raises(ValidationError) as e:
            sandbox.run_code(code, bars, [{}])
        assert e.value.code == "strategy_killed"


def test_rate_limit(api, monkeypatch):
    monkeypatch.setattr(get_settings(), "rate_limit_enabled", True)
    codes = [
        api.http.post(
            "/api/v1/auth/login", json={"email": api.email, "password": "wrong-password-1"}
        ).status_code
        for _ in range(25)
    ]
    assert 429 in codes and codes[0] == 401


def test_secrets_are_not_in_the_export_or_logs(api, db):
    from sqlalchemy import text

    text_ = str(api.get("/me/export"))
    hash_ = db.execute(text("SELECT password_hash FROM users WHERE email = :e"), {"e": api.email}).scalar()
    assert hash_ and hash_ not in text_ and "token_hash" not in text_
    s = repr(get_settings())
    assert get_settings().secret_key.get_secret_value() not in s


def test_metrics_need_their_token_and_hold_no_identifiers(api, monkeypatch):
    from pydantic import SecretStr

    from backend.core.config import get_settings

    assert api.http.get("/metrics").status_code == 404
    monkeypatch.setattr(get_settings(), "metrics_token", SecretStr("a-long-monitor-token"))
    assert api.http.get("/metrics", headers={"authorization": "Bearer wrong"}).status_code == 404
    unknown = "0b9e2a44-6e0c-4a57-9a53-0c7bb1d3c001"
    api.http.get(f"/api/v1/journal/trades/{unknown}")
    text = api.http.get("/metrics", headers={"authorization": "Bearer a-long-monitor-token"}).text
    assert 'route="/journal/trades/{trade_id}",status="404"' in text
    assert unknown not in text
    assert "wanger_database_up 1" in text and 'wanger_jobs{status="failed"} 0' in text


def test_a_part_of_an_older_release_is_missing_not_a_page(database, tmp_path):
    from fastapi import FastAPI

    from backend.api.main import _serve_spa

    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<p>app</p>")
    (tmp_path / "assets" / "new.js").write_text("1")
    app = FastAPI()
    _serve_spa(app, tmp_path)
    with TestClient(app) as c:
        assert c.get("/assets/new.js").status_code == 200
        old = c.get("/assets/old.js")
        assert (old.status_code, old.headers["cache-control"]) == (404, "no-store")
        assert c.get("/journal").text == "<p>app</p>"
        assert "root:" not in c.get("/..%2f..%2f..%2f..%2fetc/passwd").text


def test_a_borrowed_session_cannot_guess_the_password(api, monkeypatch):
    monkeypatch.setattr(get_settings(), "rate_limit_enabled", True)
    wrong = {"current_password": "not-the-password", "new_password": "another-good-1"}
    codes = [api.http.post("/api/v1/me/password", json=wrong).status_code for _ in range(11)]
    assert codes[:10] == [422] * 10 and codes[10] == 429


def test_the_operator_makes_accounts_while_registration_is_closed(api, monkeypatch, capsys):
    import sys
    import uuid

    from backend import cli

    monkeypatch.setattr(get_settings(), "registration_enabled", False)
    monkeypatch.setattr("getpass.getpass", lambda _: "correct-horse-9")
    address = f"{uuid.uuid4().hex}@example.com"
    monkeypatch.setattr(sys, "argv", ["wanger", "create-user", address, "Guest"])
    cli.main()
    assert "account created" in capsys.readouterr().out
    login = {"email": address, "password": "correct-horse-9"}
    assert api.http.post("/api/v1/auth/register", json=login | {"display_name": "x"}).status_code == 403
    assert api.http.post("/api/v1/auth/login", json=login).status_code == 200
    with pytest.raises(SystemExit, match="already exists"):
        cli.main()
