"""Analysis API, watchlists, scanner, alerts and chart tools, including access by other users."""

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select, update

from backend.core.db import session_factory
from backend.modules.alerts import service as alerts
from backend.modules.alerts.models import Alert
from backend.modules.identity.models import User
from backend.modules.instruments.models import Instrument
from backend.modules.watchlists import scanner
from backend.modules.watchlists.models import MarketSnapshot
from tests import fixture_provider as market

PRICE = {"kind": "price"}


def value(x):
    return {"kind": "value", "value": x}


def alert(instrument, *conditions, **kw):
    return {
        "instrument_id": instrument,
        "name": "Mine",
        "timeframe": "1h",
        "conditions": list(conditions),
        **kw,
    }


def above(x):
    return {"left": PRICE, "op": "above", "right": value(x)}


def quote(price):
    market.set_quote("BTC-USD", str(price), str(price))


def tick():
    """One round of the worker, with quotes read afresh."""
    from backend.modules.market_data.models import Quote

    with session_factory().begin() as db:
        db.execute(update(Quote).values(fetched_at=datetime.now(UTC) - timedelta(minutes=5)))
    return alerts.run_round(session_factory())


# --- analysis --------------------------------------------------------------------------------


def test_analysis_sheet(api):
    r = api.get(f"/analysis/{api.instrument('ETH-USD')}?timeframe=1d")
    assert r["status"] == "ok" and r["currency"] == "USD" and r["data"]["source"] == "coinbase"
    assert r["relative_strength"]["benchmark"] == "BTC-USD" and r["regime"]
    assert {t["timeframe"] for t in r["timeframes"]} == {"1h", "4h", "1d", "1w"}
    assert {s["code"] for s in r["scenarios"]} == {"bullish", "bearish", "neutral"}
    codes = {e["code"] for e in r["evidence"]}
    assert all(set(s["supported_by"]) <= codes for s in r["scenarios"])


def test_analysis_without_enough_or_any_data(api):
    custom = api.post(
        "/instruments",
        {"symbol": "MINE", "name": "Mine", "asset_class": "stock", "quote_currency": "USD"},
    )
    api.error("GET", f"/analysis/{custom['id']}", "no_data_source", 503)
    api.error("GET", f"/analysis/{api.instrument('ETH-USD')}?timeframe=2d", "invalid_request", 422)


def test_series(api):
    eth = api.instrument("ETH-USD")
    r = api.get(f"/analysis/{eth}/series?timeframe=1d&limit=100&names=sma:50,macd,supertrend:7:2.5")
    assert len(r["ts"]) == 100 and [i["name"] for i in r["indicators"]] == ["sma", "macd", "supertrend"]
    assert all(
        v is not None for v in r["indicators"][0]["outputs"]["sma"]
    )  # warmed up before the first shown bar
    assert r["provisional_from"] == r["ts"][-1]
    candles = api.get(f"/market/{eth}/candles?timeframe=1d&limit=100")["candles"]
    assert [c["ts"] for c in candles][:99] == [t.replace("+00:00", "Z") for t in r["ts"]][:99]
    mean = sum(float(c["close"]) for c in candles[-51:-1]) / 50
    assert r["indicators"][0]["outputs"]["sma"][-2] == pytest.approx(mean)


@pytest.mark.parametrize(
    "names", ["nope", "sma:0", "sma:abc", "sma:nan", "sma:1.5", "sma:5:5", ",".join(["sma"] * 13)]
)
def test_series_rejects(api, names):
    r = api.http.get(f"/api/v1/analysis/{api.instrument('ETH-USD')}/series?names={names}")
    assert r.status_code == 422, r.text


def test_range_indicators_are_refused_for_single_prices(api):
    r = api.get(f"/analysis/{api.instrument('SP500')}/series?names=atr,sma:20,obv")
    assert [i["reason"] for i in r["indicators"]] == ["single_daily_price", None, "no_volume"]
    assert api.get(f"/analysis/{api.instrument('SP500')}/volume-profile")["reason"] == "single_daily_price"


# --- watchlists ------------------------------------------------------------------------------


def test_watchlists(api):
    btc, eth, sol = (api.instrument(s) for s in ("BTC-USD", "ETH-USD", "SOL-USD"))
    w = api.post("/watchlists", {"name": "Majors"})
    api.error("POST", "/watchlists", "name_taken", 409, json={"name": "Majors"})
    path = f"/watchlists/{w['id']}/items"
    r = api.req("PUT", path, json={"instrument_ids": [btc, eth, btc, sol]})
    assert [i["symbol"] for i in r["items"]] == ["BTC-USD", "ETH-USD", "SOL-USD"]
    r = api.req("PUT", path, json={"instrument_ids": [sol, btc]})
    assert [i["symbol"] for i in r["items"]] == ["SOL-USD", "BTC-USD"]
    for _ in range(2):
        api.req("PUT", f"/watchlists/favourites/{eth}")
    lists = api.get("/watchlists")
    assert lists[0]["is_favourites"] and [i["symbol"] for i in lists[0]["items"]] == ["ETH-USD"]
    api.req("DELETE", f"/watchlists/favourites/{eth}")
    assert api.get("/watchlists")[0]["items"] == []
    api.req("DELETE", f"/watchlists/{w['id']}")
    assert len(api.get("/watchlists")) == 1


# --- scanner ---------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def scanned(database):
    result = scanner.refresh("1d")
    assert result["done"] > 10 and result["failed"] == 0, result


def test_scanner_filters(api, scanned):
    everything = api.get("/scanner")["items"]
    assert len(everything) > 10
    scores = [r["snapshot"]["score"] for r in everything]
    assert scores == sorted(scores, reverse=True)
    middle = sorted(r["snapshot"]["rsi"] for r in everything)[len(everything) // 2]
    some = api.get(f"/scanner?rsi_min={middle}&sort=rsi&descending=false")["items"]
    assert {r["symbol"] for r in some} == {r["symbol"] for r in everything if r["snapshot"]["rsi"] >= middle}
    crypto = api.get("/scanner?asset_class=crypto&volume_ratio_min=0")["items"]
    assert crypto and all(r["asset_class"] == "crypto" for r in crypto)
    assert all(r["snapshot"]["volume_ratio"] is not None for r in crypto)
    w = api.post("/watchlists", {"name": "L"})
    api.req("PUT", f"/watchlists/{w['id']}/items", json={"instrument_ids": [api.instrument("BTC-USD")]})
    assert [r["symbol"] for r in api.get(f"/scanner?watchlist_id={w['id']}")["items"]] == ["BTC-USD"]
    assert api.get("/watchlists")[0]["items"][0]["snapshot"]["price"]


def test_snapshot_matches_the_series(api, db, scanned):
    btc = uuid.UUID(api.instrument("BTC-USD"))
    s = db.get(MarketSnapshot, (btc, "1d"))
    closes = [
        Decimal(c["close"])
        for c in api.get(f"/market/{btc}/candles?timeframe=1d&limit=30")["candles"]
        if c["is_closed"]
    ]
    assert s.change_5 == pytest.approx(float(closes[-1] / closes[-6] - 1))
    assert s.change_20 == pytest.approx(float(closes[-1] / closes[-21] - 1))
    assert s.spark[-1] == pytest.approx(float(closes[-1]))


def test_unusual_activity(db):
    """A quiet series, then a jump on heavy volume."""
    i = db.scalar(select(Instrument).where(Instrument.symbol == "BTC-USD"))
    from backend.modules.market_data.models import Candle
    from backend.modules.market_data.service import CandleSeries

    rows, now = [], datetime(2026, 1, 1, tzinfo=UTC)
    for n in range(200):
        price = Decimal(100 + n % 2) if n < 199 else Decimal(110)
        rows.append(Candle(ts=now + timedelta(days=n), open=price, high=price + 1, low=price - 1, close=price,
                           volume=Decimal(10 if n < 199 else 100), is_closed=True))  # fmt: skip
    m = scanner.measure(i, CandleSeries(rows, "coinbase", "1d", now, "live", 200, 0, "ohlc"))
    assert m["unusual"] == ["move_up", "volume"] and m["breakout"] == "breakout_up"


# --- alerts ----------------------------------------------------------------------------------


def test_alert_fires_once_per_crossing(api):
    btc = api.instrument("BTC-USD")
    quote(100)
    a = api.post("/alerts", alert(btc, above(110), repeat=True, cooldown_minutes=1))
    state = lambda: next(x for x in api.get("/alerts") if x["id"] == a["id"])  # noqa: E731
    tick()
    assert state()["trigger_count"] == 0 and state()["checked_at"]
    quote(120)
    tick()
    tick()
    assert state()["trigger_count"] == 1 and state()["status"] == "active"
    quote(100)
    tick()
    quote(120)
    tick()
    assert state()["trigger_count"] == 1  # still inside the pause
    with session_factory().begin() as db:
        db.execute(
            update(Alert)
            .where(Alert.id == uuid.UUID(a["id"]))
            .values(triggered_at=datetime.now(UTC) - timedelta(minutes=2))
        )
    tick()
    assert state()["trigger_count"] == 2
    events = api.get("/alerts/events")
    assert events["total"] == 2 and Decimal(events["items"][0]["price"]) == 120
    assert events["items"][0]["readings"][0]["left"] == 120
    kinds = [n["kind"] for n in api.get("/notifications")["items"]]
    assert kinds.count("alert_triggered") == 2


def test_single_alert_is_done_and_can_be_restarted(api):
    btc = api.instrument("BTC-USD")
    quote(120)
    a = api.post("/alerts", alert(btc, above(110)))
    tick()
    assert api.get("/alerts")[0]["status"] == "done"
    api.req("PATCH", f"/alerts/{a['id']}", json={"status": "paused"})
    tick()
    assert api.get("/alerts")[0]["trigger_count"] == 1


def test_match_all_and_any(api):
    btc = api.instrument("BTC-USD")
    quote(120)
    both = api.post("/alerts", alert(btc, above(110), above(130)))
    either = api.post("/alerts", alert(btc, above(110), above(130), match="any"))
    tick()
    got = {a["id"]: a["trigger_count"] for a in api.get("/alerts")}
    assert got == {both["id"]: 0, either["id"]: 1}


def test_indicator_condition_uses_the_measured_value(api):
    eth = api.instrument("ETH-USD")
    series = api.get(f"/analysis/{eth}/series?names=rsi:14&timeframe=1d&limit=50")
    rsi = series["indicators"][0]["outputs"]["rsi"][-2]  # last closed bar
    left = {"kind": "indicator", "name": "rsi:14"}
    for shift, fires in ((-0.5, True), (0.5, False)):
        a = api.post(
            "/alerts", alert(eth, {"left": left, "op": "above", "right": value(rsi + shift)}, timeframe="1d")
        )
        tick()
        assert next(x for x in api.get("/alerts") if x["id"] == a["id"])["trigger_count"] == int(fires)


def test_crossing():
    from backend.modules.alerts.service import Condition, Missing, check

    class Fake:
        def __init__(self, a, b):
            self.values = iter((a, b))

        def read(self, _):
            return next(self.values)

    close, sma = {"kind": "close"}, {"kind": "indicator", "name": "sma:20"}
    up = Condition.model_validate({"left": close, "op": "crosses_above", "right": sma})
    down = Condition.model_validate({"left": close, "op": "crosses_below", "right": sma})
    assert check(up, Fake((9, 11), (10, 10)))[0] and not check(down, Fake((9, 11), (10, 10)))[0]
    assert not check(up, Fake((11, 12), (10, 10)))[0]
    assert check(down, Fake((10, 8), (10, 9)))[0]
    with pytest.raises(Missing):
        check(up, Fake((None, 12), (10, 10)))


def test_stale_data_never_fires(api):
    btc = api.instrument("BTC-USD")
    quote(120)
    api.get(f"/market/{btc}/quote")
    api.post("/alerts", alert(btc, above(110)))
    market.DOWN.update({"coinbase", "kraken"})
    tick()
    a = api.get("/alerts")[0]
    assert a["trigger_count"] == 0 and a["problem"] == "stale_data"
    market.DOWN.clear()
    tick()
    assert api.get("/alerts")[0]["trigger_count"] == 1


def test_expired_alert(api):
    quote(120)
    a = api.post("/alerts", alert(api.instrument("BTC-USD"), above(110), expires_at="2099-01-01T00:00:00Z"))
    with session_factory().begin() as db:
        db.execute(
            update(Alert)
            .where(Alert.id == uuid.UUID(a["id"]))
            .values(expires_at=datetime(2026, 1, 1, tzinfo=UTC))
        )
    tick()
    row = api.get("/alerts")[0]
    assert row["status"] == "expired" and row["trigger_count"] == 0
    api.error("PATCH", f"/alerts/{a['id']}", "must_be_future", 422, json={"status": "active"})


@pytest.mark.parametrize("bad", [
    {"left": value(1), "op": "above", "right": value(2)},
    {"left": PRICE, "op": "above", "right": PRICE},
    {"left": PRICE, "op": "crosses_above", "right": value(2)},
    {"left": PRICE, "op": "above", "right": {"kind": "value"}},
    {"left": PRICE, "op": "above", "right": value(1e300)},
    {"left": {"kind": "indicator", "name": "sma:20,rsi"}, "op": "above", "right": value(2)},
    {"left": {"kind": "indicator", "name": "rsi", "output": "x"}, "op": "above", "right": value(2)},
    {"left": {"kind": "indicator", "name": "__import__"}, "op": "above", "right": value(2)},
])  # fmt: skip
def test_bad_conditions(api, bad):
    r = api.http.post("/api/v1/alerts", json=alert(api.instrument("BTC-USD"), bad))
    assert r.status_code == 422, r.text


def test_alert_email_needs_a_confirmed_address(api, run_jobs, monkeypatch):
    from backend.adapters import mail
    from backend.core.config import get_settings

    btc = api.instrument("BTC-USD")
    body = alert(btc, above(110), email=True, name="Line\r\nBcc: x@example.com")
    api.error("POST", "/alerts", "email_disabled", 422, json=body)
    monkeypatch.setattr(get_settings(), "smtp_host", "mail.test")
    monkeypatch.setattr(get_settings(), "smtp_from", "wanger@example.com")
    api.error("POST", "/alerts", "email_unverified", 422, json=body)
    with session_factory().begin() as db:
        db.execute(update(User).where(User.email == api.email).values(email_verified_at=datetime.now(UTC)))
    api.post("/alerts", body)
    sent = []
    monkeypatch.setattr(mail, "send", lambda *a: sent.append(a))
    quote(120)
    tick()
    run_jobs()
    mine = [m for m in sent if m[0] == api.email]
    assert len(mine) == 1 and "\n" not in mine[0][1] and "\r" not in mine[0][1] and "120 USD" in mine[0][2]
    assert api.get("/alerts/events")["items"][0]["emailed_at"]


# --- charts ----------------------------------------------------------------------------------


def test_drawings_and_layouts(api):
    btc = api.instrument("BTC-USD")
    at = lambda day, price: {"ts": f"2026-0{day}-01T00:00:00Z", "price": str(price)}  # noqa: E731
    line = {"kind": "trendline", "points": [at(1, 100), at(2, "120.5")]}
    d = api.post(f"/charts/drawings/{btc}", line)
    assert d["points"][1]["price"] == "120.5"
    moved = api.req(
        "PUT",
        f"/charts/drawings/item/{d['id']}",
        json={**line, "color": "up", "points": [at(1, 90), at(3, 130)]},
    )
    assert moved["color"] == "up" and api.get(f"/charts/drawings/{btc}")[0]["points"][0]["price"] == "90"
    for bad in ({"kind": "trendline", "points": [at(1, 1)]}, {"kind": "note", "points": [at(1, 1)]},
                {"kind": "fib_retracement", "points": [at(1, 5), at(2, 5)]}, {"kind": "horizontal", "points": [at(1, -5)]}):  # fmt: skip
        assert api.http.post(f"/api/v1/charts/drawings/{btc}", json=bad).status_code == 422
    api.req("DELETE", f"/charts/drawings/item/{d['id']}")
    assert api.get(f"/charts/drawings/{btc}") == []

    pane = {"instrument_id": btc, "timeframe": "4h", "indicators": ["sma:50", "rsi"]}
    layout = api.post(
        "/charts/layouts",
        {"name": "Two", "config": {"panes": [pane, pane | {"timeframe": "1d", "chart": "line"}]}},
    )
    api.error("POST", "/charts/layouts", "name_taken", 409, json={"name": "Two", "config": {"panes": [pane]}})
    api.req("PUT", f"/charts/layouts/{layout['id']}", json={"name": "One", "config": {"panes": [pane]}})
    assert [(x["name"], len(x["config"]["panes"])) for x in api.get("/charts/layouts")] == [("One", 1)]
    for config in ({"panes": []}, {"panes": [pane] * 5}, {"panes": [pane | {"indicators": ["what"]}]}):
        assert (
            api.http.post("/api/v1/charts/layouts", json={"name": "x", "config": config}).status_code == 422
        )
    api.req("DELETE", f"/charts/layouts/{layout['id']}")


# --- other people ----------------------------------------------------------------------------


def test_nobody_reaches_another_users_objects(make_user):
    a, b = make_user(), make_user()
    btc = a.instrument("BTC-USD")
    private = a.post(
        "/instruments",
        {"symbol": "SECRET", "name": "S", "asset_class": "stock", "quote_currency": "USD"},
    )["id"]
    w = a.post("/watchlists", {"name": "A"})["id"]
    a.req("PUT", f"/watchlists/{w}/items", json={"instrument_ids": [private]})
    al = a.post("/alerts", alert(btc, above(1)))["id"]
    point = {"ts": "2026-01-01T00:00:00Z", "price": "1"}
    line = {"kind": "horizontal", "points": [point]}
    d = a.post(f"/charts/drawings/{btc}", line)["id"]
    config = {"panes": [{"instrument_id": btc, "timeframe": "1d"}]}
    lay = a.post("/charts/layouts", {"name": "A", "config": config})["id"]
    assert (
        b.get("/watchlists")
        == b.get("/alerts")
        == b.get("/charts/layouts")
        == b.get(f"/charts/drawings/{btc}")
        == []
    )
    for method, path, body in (
        ("PATCH", f"/watchlists/{w}", {"name": "x"}), ("DELETE", f"/watchlists/{w}", None), ("PUT", f"/watchlists/{w}/items", {"instrument_ids": []}),
        ("GET", f"/scanner?watchlist_id={w}", None), ("PUT", f"/watchlists/favourites/{private}", None),
        ("PUT", f"/alerts/{al}", alert(btc, above(2))), ("PATCH", f"/alerts/{al}", {"status": "paused"}), ("DELETE", f"/alerts/{al}", None),
        ("POST", "/alerts", alert(private, above(2))),
        ("PUT", f"/charts/drawings/item/{d}", line), ("DELETE", f"/charts/drawings/item/{d}", None),
        ("GET", f"/charts/drawings/{private}", None), ("POST", f"/charts/drawings/{private}", line),
        ("PUT", f"/charts/layouts/{lay}", {"name": "x", "config": config}), ("DELETE", f"/charts/layouts/{lay}", None),
        ("POST", "/charts/layouts", {"name": "x", "config": {"panes": [{"instrument_id": private, "timeframe": "1d"}]}}),
        ("GET", f"/analysis/{private}", None), ("GET", f"/analysis/{private}/series?names=sma", None),
        ("GET", f"/analysis/{private}/volume-profile", None), ("GET", f"/market/{private}/quality", None),
    ):  # fmt: skip
        b.error(method, path, "not_found", 404, json=body)
    assert len(a.get("/watchlists")[0]["items"]) == 1 and a.get("/alerts")[0]["status"] == "active"


def test_export_and_erasure_cover_the_new_objects(api, db):
    btc = api.instrument("BTC-USD")
    w = api.post("/watchlists", {"name": "Mine"})["id"]
    api.req("PUT", f"/watchlists/{w}/items", json={"instrument_ids": [btc]})
    quote(120)
    api.post("/alerts", alert(btc, above(110)))
    tick()
    api.post(
        f"/charts/drawings/{btc}",
        {"kind": "horizontal", "points": [{"ts": "2026-01-01T00:00:00Z", "price": "1"}]},
    )
    api.post(
        "/charts/layouts", {"name": "A", "config": {"panes": [{"instrument_id": btc, "timeframe": "1d"}]}}
    )
    out = api.get("/me/export")
    tables = ("watchlists", "watchlist_items", "alerts", "alert_events", "chart_drawings", "chart_layouts")
    assert all(len(out[t]) == 1 for t in tables)
    api.post("/me/delete", {"confirm": "DELETE", "password": api.password})
    db.expire_all()
    assert db.scalar(select(User).where(User.email == api.email)) is None
    from backend.core.db import Base

    for t in tables:
        if "user_id" in Base.metadata.tables[t].c:
            rows = db.execute(select(Base.metadata.tables[t].c.user_id).where(Base.metadata.tables[t].c.user_id == uuid.UUID(api.user["id"]))).all()  # fmt: skip
            assert rows == []
