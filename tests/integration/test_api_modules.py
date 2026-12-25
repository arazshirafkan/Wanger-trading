import io
from decimal import Decimal as D

import pytest
from PIL import Image

from tests.fixture_provider import DOWN, set_quote
from tests.helpers import PNG, rules_strategy, trade

pytestmark = pytest.mark.integration


class TestMarket:
    def test_quote_and_candles(self, api):
        btc = api.instrument("BTC-USD")
        q = api.get(f"/market/{btc}/quote")
        assert (q["source"], q["freshness"], q["tradable"]) == ("coinbase", "live", True)
        c = api.get(f"/market/{btc}/candles?timeframe=1h&limit=100")
        assert len(c["candles"]) >= 99 and c["missing_bars"] == 0
        again = api.get(f"/market/{btc}/candles?timeframe=1h&limit=100")
        assert again["candles"][:-1] == c["candles"][:-1]

    def test_reference_source_is_not_tradable(self, api):
        q = api.get(f"/market/{api.instrument('SP500')}/quote")
        assert q["tradable"] is False and q["freshness"] != "live"

    def test_old_range_does_not_download_everything_since(self, api, db):
        from sqlalchemy import text

        eth = api.instrument("ETH-USD")
        old = api.get(
            f"/market/{eth}/candles?timeframe=1m&start=2026-01-05T00:00:00Z&end=2026-01-05T02:00:00Z"
        )
        assert len(old["candles"]) == 121
        recent = api.get(f"/market/{eth}/candles?timeframe=1m&limit=50")
        assert len(recent["candles"]) >= 49 and recent["missing_bars"] == 0
        rows = (
            db.execute(
                text("SELECT rows FROM ingestion_jobs WHERE instrument_id = :i AND timeframe = '1m'"),
                {"i": eth},
            )
            .scalars()
            .all()
        )
        assert max(rows) < 6000

    def test_outage_never_invents_a_price(self, api):
        DOWN.add("coinbase")
        r = api.http.get(
            f"/api/v1/market/{api.instrument('ETH-EUR') if 'ETH-EUR' in api._symbols else api.instrument('SOL-USD')}/quote"
        )
        assert r.status_code == 503, r.text

    def test_instrument_without_source(self, api):
        api.error("GET", f"/market/{api.instrument('ES')}/quote", "no_data_source", 503)

    def test_regime(self, api):
        r = api.get(f"/regime/{api.instrument('BTC-USD')}?timeframe=1d")
        assert r["trend"]["label"] in ("trending_up", "trending_down", "ranging")


class TestJournal:
    def test_crud_and_revisions(self, api, run_jobs):
        t = api.post("/journal/trades", trade(api.instrument("BTC-USD"), tags=["A", "b"], setup="retest"))
        assert D(t["net_pnl"]) == 19 and D(t["gross_pnl"]) == 20
        assert D(t["r_multiple"]) == D("1.9")
        t2 = api.req("PATCH", f"/journal/trades/{t['id']}", json={"exit_price": "90"})
        assert D(t2["net_pnl"]) == -21
        rev = api.get(f"/journal/trades/{t['id']}/revisions")
        assert "exit_price" in rev[0]["changes"]
        assert api.get("/journal/trades?result=loss&q=retest")["total"] == 1
        assert api.get("/journal/trades?result=win")["total"] == 0
        api.req("DELETE", f"/journal/trades/{t['id']}")
        api.get(f"/journal/trades/{t['id']}", 404)

    def test_executions_are_volume_weighted(self, api):
        ex = [
            {
                "side": "buy",
                "quantity": "1",
                "price": "100",
                "fee": "1",
                "executed_at": "2026-01-01T10:00:00Z",
            },
            {
                "side": "buy",
                "quantity": "3",
                "price": "104",
                "fee": "1",
                "executed_at": "2026-01-01T11:00:00Z",
            },
            {
                "side": "sell",
                "quantity": "4",
                "price": "110",
                "fee": "2",
                "executed_at": "2026-01-02T11:00:00Z",
            },
        ]
        t = api.post(
            "/journal/trades",
            {"instrument_id": api.instrument("BTC-USD"), "direction": "long", "executions": ex},
        )
        assert (D(t["entry_price"]), D(t["exit_price"]), D(t["net_pnl"]), t["status"]) == (
            D(103),
            D(110),
            D(24),
            "closed",
        )

    def test_csv_import(self, api, run_jobs):
        csv = (
            "Symbol;Side;Qty;Open Price;Close Price;Open Time;Close Time;Commission\n"
            "BTC/USD;Buy;0,5;100,5;110,5;02.03.2026 10:00;03.03.2026 10:00;-1\n"
            "BTC/USD;Buy;0,5;100,5;110,5;02.03.2026 10:00;03.03.2026 10:00;-1\n"
            "BTC/USD;Sideways;x;100;110;02.03.2026 10:00;03.03.2026 10:00;0\n"
        )
        up = api.req(
            "POST", "/journal/imports", files={"file": ("t.csv", io.BytesIO(csv.encode()), "text/csv")}
        )
        assert up["delimiter"] == ";" and up["rows"] == 3
        mapping = up["mapping"] | {
            "direction": "Side",
            "quantity": "Qty",
            "entry_price": "Open Price",
            "exit_price": "Close Price",
            "opened_at": "Open Time",
            "closed_at": "Close Time",
            "fees": "Commission",
            "symbol": "Symbol",
        }
        opts = {"mapping": mapping, "date_format": "dmy", "decimal_comma": True}
        rep = api.post(f"/journal/imports/{up['id']}/validate", opts)
        assert (rep["valid"], rep["invalid"], rep["duplicates"]) == (1, 1, 1)
        api.error("POST", f"/journal/imports/{up['id']}/commit", "import_has_errors", json=opts)
        assert api.get("/journal/trades")["total"] == 0
        done = api.post(f"/journal/imports/{up['id']}/commit", opts | {"skip_invalid": True})
        assert done["imported"] == 1
        (t,) = api.get("/journal/trades")["items"]
        assert (D(t["quantity"]), D(t["fees"]), D(t["net_pnl"])) == (D("0.5"), 1, 4)
        api.error("POST", f"/journal/imports/{up['id']}/commit", "import_finished", 409, json=opts)

    def test_ambiguous_dates_are_rejected(self, api):
        csv = "symbol,direction,quantity,entry_price,opened_at\nBTC-USD,long,1,1,03/04/2026\n"
        up = api.req("POST", "/journal/imports", files={"file": ("t.csv", csv, "text/csv")})
        rep = api.post(f"/journal/imports/{up['id']}/validate", {"mapping": up["mapping"]})
        assert rep["errors"][0]["errors"][0]["code"] == "invalid_date"

    def test_export_neutralises_formulas(self, api):
        api.post("/journal/trades", trade(api.instrument("BTC-USD"), notes="=HYPERLINK(1)", setup="@cmd"))
        text = api.get("/journal/trades/export").text
        assert "'=HYPERLINK" in text and "'@cmd" in text

    def test_attachment(self, api):
        t = api.post("/journal/trades", trade(api.instrument("BTC-USD")))
        a = api.req(
            "POST", f"/journal/trades/{t['id']}/attachments", files={"file": ("c.png", PNG, "image/png")}
        )
        r = api.get(f"/journal/attachments/{a['id']}")
        # Re-encoded on upload: same picture, not the same bytes.
        same = [Image.open(io.BytesIO(x)).convert("RGBA").tobytes() for x in (r.content, PNG)]
        assert same[0] == same[1] and r.headers["x-content-type-options"] == "nosniff"
        api.req("DELETE", f"/journal/attachments/{a['id']}")
        api.get(f"/journal/attachments/{a['id']}", 404)


class TestPerformanceAndLearning:
    def test_performance_and_learning(self, api, run_jobs):
        btc = api.instrument("BTC-USD")
        for i in range(24):
            win = i % 3 != 0
            api.post(
                "/journal/trades",
                trade(
                    btc,
                    quantity="1",
                    fees="0",
                    exit_price="110" if win else "95",
                    opened_at=f"2026-02-{i + 1:02}T10:00:00Z",
                    closed_at=f"2026-02-{i + 1:02}T15:00:00Z",
                    rule_compliant=win,
                ),
            )
        run_jobs()
        p = api.get("/performance?starting_equity=1000")
        m = p["metrics"]
        assert D(m["win_rate"]["value"]) == pytest.approx(D(16) / 24)
        assert D(m["net_pnl"]["value"]) == 16 * 10 - 8 * 5
        assert D(m["profit_factor"]["value"]) == 4
        assert api.get("/learning/insights")["trades"] == 24

    def test_learning_needs_data(self, api):
        r = api.get("/learning/insights")
        assert r["insights"] == [] and r["reason"] == "insufficient_sample"


class TestPortfolio:
    def test_value_cost_and_gaps(self, api):
        set_quote("BTC-USD", "110", "110")
        p = api.post("/portfolios", {"name": "Long term", "currency": "USD", "cash": "100"})
        p = api.req(
            "PUT",
            f"/portfolios/{p['id']}/positions",
            json={"instrument_id": api.instrument("BTC-USD"), "quantity": "2", "average_price": "100"},
        )
        assert (D(p["value"]), D(p["unrealised_pnl"]), p["complete"]) == (320, 20, True)
        DOWN.add("twelve_data")
        p = api.req(
            "PUT",
            f"/portfolios/{p['id']}/positions",
            json={"instrument_id": api.instrument("AAPL"), "quantity": "1", "average_price": "100"},
        )
        assert p["complete"] is False
        p = api.req(
            "PUT",
            f"/portfolios/{p['id']}/positions",
            json={
                "instrument_id": api.instrument("AAPL"),
                "quantity": "1",
                "average_price": "100",
                "manual_price": "130",
            },
        )
        assert p["complete"] is True and D(p["value"]) == 450
        assert next(h for h in p["holdings"] if h["symbol"] == "AAPL")["freshness"] == "manual"
        a = api.get(f"/portfolios/{p['id']}/analysis?days=90")
        assert a


class TestStrategies:
    def run(self, api, run_jobs, body):
        s = api.post("/strategies", body)
        b = api.post(
            "/backtests",
            {
                "version_id": s["versions"][0]["id"],
                "instrument_id": api.instrument("BTC-USD"),
                "timeframe": "1d",
            },
        )
        assert b["status"] == "queued"
        run_jobs()
        return api.get(f"/backtests/{b['id']}")

    def test_backtest_is_reproducible(self, api, run_jobs):
        a = self.run(api, run_jobs, rules_strategy("a"))
        b = self.run(api, run_jobs, rules_strategy("b"))
        assert a["status"] == "succeeded", a["error"]
        assert a["metrics"] == b["metrics"] and a["trades"] == b["trades"]
        assert {"full", "in_sample", "out_of_sample"} <= set(a["metrics"])
        assert a["config"]["fee_rate"] > 0

    def test_python_strategy(self, api, run_jobs):
        code = "from wanger_sdk import Strategy\nclass S(Strategy):\n    def on_bar(self, ctx):\n        a, b = ctx.sma(5), ctx.sma(20)\n        if a is None or b is None:\n            return None\n        return 'long' if a > b else 'flat'\n"
        r = self.run(api, run_jobs, {"name": "py", "version": {"kind": "python", "code": code}})
        assert r["status"] == "succeeded", r["error"]

    @pytest.mark.parametrize(
        ("body", "code"),
        [
            ("while True:\n            pass", "strategy_timeout"),
            ("x = 'a' * (10**10)", "strategy_memory"),
            ("return 7", "strategy_error"),
            ("raise ValueError('x')", "strategy_error"),
        ],
    )
    def test_bad_strategies_fail_cleanly(self, api, run_jobs, body, code):
        r = self.run(
            api,
            run_jobs,
            {
                "name": "bad",
                "version": {
                    "kind": "python",
                    "code": f"from wanger_sdk import Strategy\nclass S(Strategy):\n    def on_bar(self, ctx):\n        {body}\n",
                },
            },
        )
        assert (r["status"], r["error"]["code"]) == ("failed", code)

    def test_versions_are_immutable_and_numbered(self, api):
        s = api.post("/strategies", rules_strategy())
        v = api.post(
            f"/strategies/{s['id']}/versions", rules_strategy()["version"] | {"changelog": "Same rules"}
        )
        assert v["number"] == 2
        assert [x["number"] for x in api.get(f"/strategies/{s['id']}")["versions"]] in ([1, 2], [2, 1])


class TestAccount:
    def test_settings_plan_notifications(self, api):
        u = api.req(
            "PATCH",
            "/me",
            json={"locale": "fa", "calendar": "persian", "timezone": "Asia/Tehran", "base_currency": "EUR"},
        )
        assert (u["locale"], u["base_currency"]) == ("fa", "EUR")
        assert api.get("/me/entitlements")["plan"] == "free"
        api.get("/notifications")
        api.post("/notifications/read", {})
        assert api.get("/overview")

    def test_plan_limit(self, api):
        for i in range(5):
            api.post("/portfolios", {"name": f"p{i}"})
        e = api.error("POST", "/portfolios", "plan_limit", 402, json={"name": "p6"})
        assert e["params"]["limit_key"] == "portfolios"

    def test_deletion_removes_everything(self, api, db):
        from sqlalchemy import text

        api.post("/journal/trades", trade(api.instrument("BTC-USD")))
        acc = api.post("/paper/accounts", {"name": "x", "initial_balance": "10"})
        api.error(
            "POST",
            "/me/delete",
            "wrong_password",
            json={"confirm": "DELETE", "password": "wrong-password"},
        )
        api.post("/me/delete", {"confirm": "DELETE", "password": api.password})
        api.get("/auth/session", 401)
        uid = api.user["id"]
        tables = (
            db.execute(
                text(
                    "SELECT table_name FROM information_schema.columns WHERE table_schema='public' AND column_name='user_id'"
                )
            )
            .scalars()
            .all()
        )
        assert len(tables) > 10
        for table in tables:
            assert (
                db.execute(text(f'SELECT count(*) FROM "{table}" WHERE user_id = :u'), {"u": uid}).scalar()
                == 0
            ), table
        assert (
            db.execute(
                text("SELECT count(*) FROM ledger_entries WHERE account_id = :a"), {"a": acc["id"]}
            ).scalar()
            == 0
        )

    def test_health(self, api):
        assert api.http.get("/health").json()["status"] == "ok"
        assert api.http.get("/ready").json()["database"] == "ok"
