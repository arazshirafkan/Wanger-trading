"""Portfolio risk, rebalancing, margin and the paper performance panel through the API."""

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D

import pytest
from sqlalchemy import select

from backend.core.db import session_factory
from backend.modules.paper_trading.models import PaperEquityPoint
from backend.modules.paper_trading.service import thin_equity
from tests import fixture_provider as market
from tests.helpers import decision, trade


def folio(api, *holdings, cash="0"):
    p = api.post("/portfolios", {"name": f"P{uuid.uuid4().hex[:6]}", "currency": "USD", "cash": cash})
    for symbol, quantity in holdings:
        p = api.req("PUT", f"/portfolios/{p['id']}/positions", json={"instrument_id": api.instrument(symbol), "quantity": quantity, "average_price": "100"})  # fmt: skip
    return p


def test_portfolio_analytics(api):
    p = folio(api, ("BTC-USD", "0.1"), ("ETH-USD", "2"), ("EURUSD", "1000"), cash="1000")
    r = api.get(f"/risk/analytics/portfolio/{p['id']}")
    assert r["status"] == "ok" and r["benchmark"]["symbol"] == "BTC-USD"
    assert sum(h["risk_share"] for h in r["holdings"]) == pytest.approx(1)
    tail = {(t["confidence"], t["horizon_days"]): t for t in r["tail"]}
    one = tail[(0.95, 1)]
    assert D(one["historical_var_amount"]) == pytest.approx(D(r["equity"]) * D(repr(one["historical_var"])))
    assert (
        one["historical_cvar"] >= one["historical_var"]
        and tail[(0.99, 1)]["parametric_var"] > one["parametric_var"]
    )
    assert D(p["value"]) == pytest.approx(D(r["equity"]), rel=D("0.01"))


def test_analytics_says_why_there_is_none(api):
    assert api.get(f"/risk/analytics/portfolio/{folio(api)['id']}")["status"] == "no_positions"
    custom = api.post(
        "/instruments", {"symbol": "HOUSE", "name": "House", "asset_class": "stock", "quote_currency": "USD"}
    )["id"]
    p = folio(api, ("BTC-USD", "0.1"))
    body = {"instrument_id": custom, "quantity": "1", "average_price": "100"}
    api.req("PUT", f"/portfolios/{p['id']}/positions", json=body)
    assert api.get(f"/risk/analytics/portfolio/{p['id']}")["status"] == "incomplete_valuation"
    api.req("PUT", f"/portfolios/{p['id']}/positions", json=body | {"manual_price": "120"})
    r = api.get(f"/risk/analytics/portfolio/{p['id']}")
    assert r["status"] == "missing_history" and r["missing"] == ["HOUSE"]


def test_rebalance(api):
    p = folio(api, ("BTC-USD", "0.1"), ("ETH-USD", "2"), cash="500")
    path = f"/portfolios/{p['id']}/rebalance"
    r = api.post(path, {"method": "equal", "cash_weight": "0.1"})
    after = [D(x["weight_after"]) for x in r["rows"]]
    assert after == pytest.approx([D("0.45"), D("0.45")], abs=D("0.001"))
    total = sum(D(x["value_change"]) for x in r["rows"])
    assert D(r["cash_after"]) == pytest.approx(D(r["cash_before"]) - total - D(r["estimated_fees"]))
    assert D(r["turnover"]) == pytest.approx(sum(abs(D(x["value_change"])) for x in r["rows"]))
    assert r["before"]["annual_volatility"] > 0 and r["after"]["var_95"] > 0
    low = api.post(path, {"method": "inverse_volatility"})
    assert low["after"]["annual_volatility"] > 0
    assert sum(D(x["target_weight"]) for x in low["rows"]) == pytest.approx(1)
    btc, eth = api.instrument("BTC-USD"), api.instrument("ETH-USD")
    api.error(
        "POST", path, "weights_sum", 422, json={"method": "custom", "targets": {btc: "0.5", eth: "0.6"}}
    )
    api.error("POST", path, "weights_incomplete", 422, json={"method": "custom", "targets": {btc: "1"}})
    done = api.post(path, {"method": "custom", "targets": {btc: "1", eth: "0"}})
    assert D(done["rows"][1]["quantity_change"]) == -2
    # Fees are kept back from the purchases, so a plan never spends money that is not there.
    for cash in ("500", "0", "0.03", "77.7"):
        api.req("PATCH", f"/portfolios/{p['id']}", json={"cash": cash})
        for rate in ("0.05", "0.0004", "0.01"):
            dear = api.post(path, {"method": "equal", "cash_weight": "0", "fee_rate": rate})
            assert 0 <= D(dear["cash_after"]) <= D(dear["estimated_fees"]) / 2 + 1, (cash, rate)
    assert D(dear["estimated_fees"]) == pytest.approx(D(dear["turnover"]) * D("0.01"))
    unchanged = {h["symbol"]: D(h["quantity"]) for h in api.get(f"/portfolios/{p['id']}")["holdings"]}
    assert unchanged == {"BTC-USD": D("0.1"), "ETH-USD": D(2)}


def test_volatility_stop_and_size(api):
    btc = api.instrument("BTC-USD")
    body = {
        "instrument_id": btc,
        "direction": "long",
        "entry_price": "50000",
        "multiple": "2",
        "timeframe": "1d",
    }
    r = api.post(
        "/risk/volatility", body | {"equity": "10000", "currency": "USD", "target_volatility": "0.2"}
    )
    series = api.get(f"/analysis/{btc}/series?names=atr:14&timeframe=1d&limit=50")["indicators"][0][
        "outputs"
    ]["atr"]
    assert float(r["atr"]) == pytest.approx(series[-2], rel=1e-3)  # other first bar, so another seed
    assert D(r["stop_loss"]) == pytest.approx(D(50000) - 2 * D(r["atr"]), abs=D("0.02"))
    t = r["target"]
    assert float(t["notional"]) * t["annual_volatility"] == pytest.approx(2000, rel=0.001)
    assert api.http.post("/api/v1/risk/volatility", json=body | {"equity": "1"}).status_code == 422


def test_margin_endpoint(api):
    body = {
        "direction": "long",
        "entry_price": "100",
        "notional": "1000",
        "leverage": "10",
        "stop_loss": "95",
        "currency": "USD",
    }
    r = api.post("/risk/margin", body)["margin"]
    assert (
        D(r["initial_margin"]) == 100 and 90 < D(r["liquidation_price"]) < 91 and r["stop_before_liquidation"]
    )
    api.error("POST", "/risk/margin", "leverage_range", 422, json=body | {"leverage": "200"})


def test_weekly_loss_limit(api, db):
    profile = {"name": "P", "account_equity": "10000", "currency": "USD"}
    limits = {"max_daily_loss": "0.03", "max_weekly_loss": "0.05"}
    r = api.http.post(
        "/api/v1/risk/profiles", json=profile | {"limits": limits | {"max_weekly_loss": "0.01"}}
    )
    assert r.status_code == 422
    api.post("/risk/profiles", profile | {"limits": limits})
    btc = api.instrument("BTC-USD")
    now = datetime.now(UTC)
    for days in (2, 4, 30):  # two losses of 2.5% within the week, one long ago
        at = now - timedelta(days=days)
        api.post("/journal/trades", trade(btc, quantity="1", entry_price="1000", exit_price="750", stop_loss=None, fees="0",
                                          opened_at=(at - timedelta(hours=1)).isoformat(), closed_at=at.isoformat()))  # fmt: skip
    s = api.get("/risk/status")
    assert D(s["weekly_loss_used"]) == D("0.05") and D(s["daily_loss_used"]) == 0 and s["state"] == "breached"
    market.set_quote("BTC-USD", "50000", "50001")
    d = api.post("/decisions", decision(btc))
    checks = {c["code"]: c for c in api.post(f"/decisions/{d['id']}/assess")["checks"]}
    assert checks["weekly_loss_limit"]["status"] == "fail" and checks["daily_loss_limit"]["status"] == "pass"


def test_paper_stop_limit_and_performance(api, run_jobs):
    from backend.modules.paper_trading.service import run_engine

    btc = api.instrument("BTC-USD")
    market.set_quote("BTC-USD", "100", "100")
    account = api.post(
        "/paper/accounts", {"name": "A", "currency": "USD", "initial_balance": "10000", "fee_rate": "0"}
    )["id"]
    orders = f"/paper/accounts/{account}/orders"
    base = {"instrument_id": btc, "side": "buy", "type": "stop_limit", "quantity": "10"}
    api.error("POST", orders, "order_price", 422, json=base | {"stop_price": "110"})
    api.error(
        "POST", orders, "stop_limit_order", 422, json=base | {"stop_price": "110", "limit_price": "105"}
    )
    o = api.post(orders, base | {"stop_price": "110", "limit_price": "112"})
    assert o["status"] == "open"
    market.set_quote("BTC-USD", "120", "120")  # jumps past the limit
    run_engine(session_factory())
    assert api.get(orders)["items"][0]["status"] == "open"
    market.set_quote("BTC-USD", "108", "108")
    run_engine(session_factory())
    assert api.get(orders)["items"][0]["status"] == "filled"
    market.set_quote("BTC-USD", "208", "208")
    api.post(f"/paper/accounts/{account}/transfers", {"kind": "deposit", "amount": "10000"})
    r = api.get(f"/paper/accounts/{account}/performance")
    assert (
        D(r["time_weighted_return"]) == pytest.approx(D("0.1")) and r["executions"] == 1
    )  # 1000 on 10000, not on 20000
    assert D(r["curve"][-1]["equity"]) == 21000 and D(r["max_drawdown"]) == 0
    assert (
        r["trades"]["sample_size"] == 0
        and r["trades"]["metrics"]["win_rate"]["reason"] == "insufficient_sample"
    )
    position = api.get(f"/paper/accounts/{account}")["positions"][0]["id"]
    api.post(f"/paper/accounts/{account}/positions/{position}/close")
    r = api.get(f"/paper/accounts/{account}/performance")
    assert (
        r["trades"]["sample_size"] == 1
        and D(r["realised_pnl"]) == pytest.approx(D(1000), rel=D("0.01"))
        and D(r["slippage"]) > 0
    )


def test_old_equity_points_are_thinned(api):
    account = uuid.UUID(
        api.post("/paper/accounts", {"name": "A", "currency": "USD", "initial_balance": "100"})["id"]
    )
    day = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=60)
    with session_factory().begin() as db:
        db.add_all(PaperEquityPoint(account_id=account, ts=day + timedelta(hours=h), equity=D(h + 1), balance=D(1), deposits=D(1)) for h in range(48))  # fmt: skip
    with session_factory().begin() as db:
        thin_equity(db)
    with session_factory()() as db:
        left = list(
            db.scalars(
                select(PaperEquityPoint.equity)
                .where(PaperEquityPoint.account_id == account)
                .order_by(PaperEquityPoint.ts)
            )
        )
    assert left == [24, 48, 100]


def test_other_users_are_refused(make_user):
    a, b = make_user(), make_user()
    p = folio(a, ("BTC-USD", "0.1"))["id"]
    account = a.post("/paper/accounts", {"name": "A", "currency": "USD", "initial_balance": "100"})["id"]
    for method, path in (
        ("GET", f"/risk/analytics/portfolio/{p}"), ("GET", f"/risk/analytics/paper/{account}"), ("GET", f"/paper/accounts/{account}/performance"),
    ):  # fmt: skip
        b.error(method, path, "not_found", 404)
    b.error("POST", f"/portfolios/{p}/rebalance", "not_found", 404, json={"method": "equal"})
