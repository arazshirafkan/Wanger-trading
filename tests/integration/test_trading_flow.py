"""Decision to replay on a real database. Prices come from the test-only fixture market."""

from datetime import timedelta
from decimal import Decimal as D

import pytest
from sqlalchemy import func, select

from backend.core.clock import utcnow
from backend.core.db import session_factory
from backend.modules.paper_trading.service import run_engine
from tests.fixture_provider import DOWN, set_quote
from tests.helpers import decision

pytestmark = pytest.mark.integration


@pytest.fixture
def account(api):
    set_quote("BTC-USD", "49990", "50000")
    return api.post(
        "/paper/accounts",
        {"name": "Main", "initial_balance": "10000", "fee_rate": "0.001", "slippage_bps": "0"},
    )


def order(api, acc, **kw):
    body = {
        "instrument_id": api.instrument("BTC-USD"),
        "side": "buy",
        "type": "market",
        "quantity": "0.05",
        **kw,
    }
    return api.post(f"/paper/accounts/{acc['id']}/orders", body)


def test_full_loop(api, account, run_jobs):
    btc = api.instrument("BTC-USD")
    api.post("/risk/profiles", {"name": "Main", "account_equity": "10000"})
    d = api.post("/decisions", decision(btc))
    a = api.post(f"/decisions/{d['id']}/assess")
    assert a["blockers"] == 0
    committed = api.post(f"/decisions/{d['id']}/commit", {})
    assert committed["status"] == "committed"
    assert len(committed["snapshot"]["content_hash"]) == 64
    api.error(
        "PUT",
        f"/decisions/{d['id']}",
        "decision_locked",
        409,
        json={k: v for k, v in decision(btc).items() if k != "instrument_id"},
    )

    o = order(api, account, thesis_id=d["id"], stop_loss="49000", take_profit="53000")
    assert o["status"] == "filled"
    view = api.get(f"/paper/accounts/{account['id']}")
    assert D(view["balance"]) == D(10000) - D("2.5")  # 0.05 x 50000 x 0.1%
    assert D(view["positions"][0]["unrealised_pnl"]) == D("-0.5")  # marked at the bid

    set_quote("BTC-USD", "53100", "53110")
    run_engine(session_factory())  # the take-profit limit is reached
    run_jobs()
    view = api.get(f"/paper/accounts/{account['id']}")
    assert view["positions"] == []
    # gross (53100-50000)*0.05 = 155; fees 2.5 + 2.655
    assert D(view["balance"]) == D(10000) + 155 - D("2.5") - D("2.655")
    states = {(x["type"], x["status"]) for x in api.get(f"/paper/accounts/{account['id']}/orders")["items"]}
    assert ("limit", "filled") in states and ("stop", "canceled") in states
    assert api.get(f"/paper/accounts/{account['id']}/reconciliation")["ok"] is True

    (t,) = api.get("/journal/trades")["items"]
    assert (t["source"], t["status"], t["thesis_id"]) == ("paper", "closed", d["id"])
    assert D(t["net_pnl"]) == D("149.845")
    api.error("PATCH", f"/journal/trades/{t['id']}", "paper_locked", json={"exit_price": "60000"})
    assert api.req("PATCH", f"/journal/trades/{t['id']}", json={"notes": "Followed the plan"})["notes"]

    p = api.get("/performance")
    assert p["sample_size"] == 1
    r = api.get(f"/replay/{d['id']}")
    assert r["integrity"]["verified"] is True
    api.req(
        "PUT",
        f"/replay/{d['id']}/review",
        json={"decision_rating": 4, "execution_rating": 5, "lessons": "Kept the plan"},
    )
    dump = api.get("/me/export")
    assert "Followed the plan" in str(dump) and "Kept the plan" in str(dump)


def test_partial_fills_accumulate(api):
    set_quote("BTC-USD", "100", "100", volume="1440")  # 1 per minute, 10% participation = 0.1 per pass
    acc = api.post(
        "/paper/accounts",
        {
            "name": "P",
            "initial_balance": "1000",
            "participation": "0.1",
            "slippage_bps": "0",
            "fee_rate": "0",
        },
    )
    o = order(api, acc, quantity="0.25")
    assert (o["status"], D(o["filled_quantity"])) == ("partially_filled", D("0.1"))
    for _ in range(3):
        run_engine(session_factory())
    items = api.get(f"/paper/accounts/{acc['id']}/orders")["items"]
    assert items[0]["status"] == "filled"
    assert [D(e["quantity"]) for e in api.get(f"/paper/accounts/{acc['id']}/executions")][::-1] == [
        D("0.1"),
        D("0.1"),
        D("0.05"),
    ]
    assert api.get(f"/paper/accounts/{acc['id']}/reconciliation")["ok"]


def test_restart_does_not_double_fill(api, account):
    order(api, account)
    before = len(api.get(f"/paper/accounts/{account['id']}/executions"))
    for _ in range(3):
        run_engine(session_factory())
    assert len(api.get(f"/paper/accounts/{account['id']}/executions")) == before


def test_client_key_makes_orders_idempotent(api, account):
    a, b = order(api, account, client_key="k-1"), order(api, account, client_key="k-1")
    assert a["id"] == b["id"]
    assert len(api.get(f"/paper/accounts/{account['id']}/executions")) == 1


def test_no_fill_on_stale_price_or_provider_outage(api, account):
    set_quote("BTC-USD", "49990", "50000", ts=utcnow() - timedelta(hours=3))
    r = api.http.post(
        f"/api/v1/paper/accounts/{account['id']}/orders",
        json={
            "instrument_id": api.instrument("BTC-USD"),
            "side": "buy",
            "type": "market",
            "quantity": "0.01",
        },
    )
    assert r.status_code in (409, 503) or r.json()["status"] == "open", r.text
    DOWN.add("coinbase")
    run_engine(session_factory())
    assert api.get(f"/paper/accounts/{account['id']}/executions") == []


def test_buying_power_and_reduce_only(api, account):
    path = f"/paper/accounts/{account['id']}/orders"
    body = {"instrument_id": api.instrument("BTC-USD"), "side": "buy", "type": "market", "quantity": "5"}
    r = api.http.post("/api/v1" + path, json=body)
    assert r.status_code >= 400 or r.json()["status"] == "rejected"
    r = api.http.post("/api/v1" + path, json={**body, "side": "sell", "quantity": "0.1", "reduce_only": True})
    assert r.status_code >= 400 or r.json()["status"] == "rejected"
    assert api.get(f"/paper/accounts/{account['id']}/executions") == []


def test_ledger_is_the_balance(api, account):
    order(api, account)
    api.post(f"/paper/accounts/{account['id']}/transfers", {"kind": "deposit", "amount": "500"})
    api.post(f"/paper/accounts/{account['id']}/transfers", {"kind": "withdrawal", "amount": "100"})
    api.http.post(
        f"/api/v1/paper/accounts/{account['id']}/transfers", json={"kind": "withdrawal", "amount": "1000000"}
    )
    ledger = api.get(f"/paper/accounts/{account['id']}/ledger")
    balance = D(api.get(f"/paper/accounts/{account['id']}")["balance"])
    assert sum(D(x["amount"]) for x in ledger) == balance == D("10397.5")


def test_soft_blockers_need_an_explicit_acknowledgement(api):
    set_quote("BTC-USD", "49990", "50000")
    api.post("/risk/profiles", {"name": "Main", "account_equity": "1000"})  # 50 at risk is 5% of 1000
    d = api.post("/decisions", decision(api.instrument("BTC-USD")))
    r = api.http.post(f"/api/v1/decisions/{d['id']}/commit", json={})
    assert r.status_code >= 400
    assert api.post(f"/decisions/{d['id']}/commit", {"acknowledge_blockers": True})["status"] == "committed"


def test_hard_blockers_cannot_be_acknowledged(api):
    set_quote("BTC-USD", "49990", "50000")
    api.post("/risk/profiles", {"name": "Main", "account_equity": "10000"})
    d = api.post("/decisions", decision(api.instrument("BTC-USD"), stop_loss="51000"))
    api.error("POST", f"/decisions/{d['id']}/commit", "decision_invalid", json={"acknowledge_blockers": True})


def test_decision_snapshot_is_append_only(api, db):
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError

    set_quote("BTC-USD", "49990", "50000")
    api.post("/risk/profiles", {"name": "Main", "account_equity": "10000"})
    d = api.post("/decisions", decision(api.instrument("BTC-USD")))
    api.post(f"/decisions/{d['id']}/commit", {})
    # The triggers act on rows, so each table must hold one: the opening deposit fills the ledger.
    api.post("/paper/accounts", {"name": "a", "initial_balance": "10000"})
    for statement in (
        "UPDATE decision_snapshots SET score = 0",
        "DELETE FROM decision_snapshots",
        "TRUNCATE decision_snapshots CASCADE",
        "UPDATE ledger_entries SET amount = 1",
        "DELETE FROM audit_logs",
    ):
        with pytest.raises(DBAPIError, match="append-only"):
            db.execute(text(statement))
        db.rollback()


def test_currency_account(api):
    """EUR account, USD instrument: P&L is converted with the reference rate 1 USD = 1/1.10 EUR."""
    set_quote("BTC-USD", "100", "100")
    acc = api.post(
        "/paper/accounts",
        {
            "name": "E",
            "currency": "EUR",
            "initial_balance": "1000",
            "fee_rate": "0",
            "slippage_bps": "0",
            "participation": "1",
        },
    )
    order(api, acc, quantity="1")
    set_quote("BTC-USD", "111", "111")
    pos = api.get(f"/paper/accounts/{acc['id']}")["positions"][0]
    api.post(f"/paper/accounts/{acc['id']}/positions/{pos['id']}/close")
    assert D(api.get(f"/paper/accounts/{acc['id']}")["balance"]) == pytest.approx(D(1010), abs=D("0.000001"))


def test_worker_claims_each_job_once(api, db, run_jobs):
    from backend.core.platform_models import Job

    st = api.post(
        "/journal/trades",
        {
            "instrument_id": api.instrument("BTC-USD"),
            "direction": "long",
            "quantity": "1",
            "entry_price": "1",
            "opened_at": "2026-01-01T00:00:00Z",
        },
    )
    assert st["status"] == "open"
    run_jobs()
    assert db.scalar(select(func.count()).select_from(Job).where(Job.status.in_(("queued", "running")))) == 0
