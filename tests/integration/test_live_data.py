"""Rate limits, the second venue, repeated bars, live streaming and economic figures."""

import asyncio
import json
import time
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import httpx
import pytest
import websockets
from sqlalchemy import delete, select

from backend.adapters import http
from backend.adapters.base import ProviderError
from backend.adapters.feeds import CoinbaseFeed, KrakenFeed, Tick
from backend.modules.instruments.models import Instrument
from backend.modules.market_data import macro, service, stream
from backend.modules.market_data.models import Candle, IngestionJob, Quote
from tests import fixture_provider as market

# --- requests to providers -------------------------------------------------------------------


def source(replies, sleeps, monkeypatch):
    """A source whose provider answers with ``replies`` in turn; waits are recorded instead of slept."""
    monkeypatch.setattr(http.time, "sleep", sleeps.append)
    answers = iter(replies)
    return http.HttpSource("https://x.test", transport=httpx.MockTransport(lambda _: next(answers)))


def test_retry_after_is_honoured(monkeypatch):
    sleeps = []
    s = source(
        [httpx.Response(429, headers={"retry-after": "2"}), httpx.Response(200, json=[1])],
        sleeps,
        monkeypatch,
    )
    assert s.get("/a").json() == [1] and sleeps == [2.0]


def test_long_retry_after_fails_at_once(monkeypatch):
    sleeps = []
    s = source([httpx.Response(429, headers={"retry-after": "3600"})], sleeps, monkeypatch)
    with pytest.raises(ProviderError):
        s.get("/a")
    assert sleeps == []


def test_backoff_doubles_with_jitter(monkeypatch):
    sleeps = []
    s = source([httpx.Response(503)] * 3, sleeps, monkeypatch)
    with pytest.raises(ProviderError):
        s.get("/a")
    assert len(sleeps) == 2 and 0.28 <= sleeps[0] <= 0.52 and 0.56 <= sleeps[1] <= 1.04


def test_pace_spreads_a_burst(monkeypatch):
    clock, sleeps = [100.0], []
    monkeypatch.setattr(http.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(http.time, "sleep", sleeps.append)
    pace = http.Pace(2, 3)
    for _ in range(5):
        pace.take()
    assert sleeps == [0.5, 1.0]
    clock[0] += 10
    pace.take()
    assert len(sleeps) == 2
    slow = http.Pace(0.01, 1)
    slow.take()
    with pytest.raises(ProviderError):
        slow.take()


# --- second venue ----------------------------------------------------------------------------


def test_fallback_is_labelled_and_never_traded(api, db):
    db.execute(delete(Quote))  # another test may have left a quote that is still fresh
    db.commit()
    btc = api.instrument("BTC-USD")
    path = f"/market/{btc}/candles?timeframe=15m&limit=50"
    market.DOWN.add("coinbase")
    q = api.get(f"/market/{btc}/quote")
    assert (q["source"], q["fallback"], q["tradable"]) == ("kraken", True, False) and q["error"]
    c = api.get(path)
    assert c["source"] == "kraken" and c["fallback"] and len(c["candles"]) == 50
    account = api.post("/paper/accounts", {"name": "A", "currency": "USD", "initial_balance": "10000"})
    order = {"instrument_id": btc, "side": "buy", "type": "market", "quantity": "0.01"}
    r = api.http.post(f"/api/v1/paper/accounts/{account['id']}/orders", json=order)
    assert r.status_code >= 400 or r.json()["status"] == "rejected", r.text
    market.DOWN.clear()
    time.sleep(0.01)
    from backend.core.db import session_factory

    with session_factory()() as db:
        stored = set(db.scalars(select(Candle.source_id).where(Candle.instrument_id == uuid.UUID(btc), Candle.timeframe == "15m")))  # fmt: skip
    assert stored <= {"coinbase"}


def test_no_fallback_means_an_error(api):
    market.DOWN.update({"coinbase", "kraken"})
    assert api.error("GET", f"/market/{api.instrument('GBPUSD')}/quote", "market_data_unavailable", 503)


@pytest.fixture
def healthy(db):
    """Earlier tests took providers down; forget the pause that follows failures."""
    from sqlalchemy import update

    from backend.modules.market_data.models import DataSource

    db.execute(update(DataSource).values(consecutive_failures=0))
    db.commit()


# --- repeated bars ---------------------------------------------------------------------------


def test_repeated_bars_are_counted_not_fatal(db, healthy, monkeypatch):
    i = db.scalar(select(Instrument).where(Instrument.symbol == "LTC-USD"))
    provider = service.provider_for(i)
    real = provider.get_historical_candles
    monkeypatch.setattr(
        type(provider), "get_historical_candles", lambda self, *a: (lambda x: x + x[-2:])(real(*a))
    )
    end = datetime(2025, 5, 1, tzinfo=UTC)
    assert service._ingest(db, i, "4h", end - timedelta(days=5), end, "detached") is None
    job = db.scalar(
        select(IngestionJob)
        .where(IngestionJob.instrument_id == i.id)
        .order_by(IngestionJob.created_at.desc())
    )
    assert job.duplicate_rows == 2 and job.rejected_rows == 0


def test_quality_report(api, db, healthy):
    i = db.scalar(select(Instrument).where(Instrument.symbol == "DOT-USD"))
    api.get(f"/market/{i.id}/candles?timeframe=1h&limit=100")
    q = api.get(f"/market/{i.id}/quality?timeframe=1h")
    assert q["missing"] == 0 and q["bars"] >= 100 and q["currency"] == "USD" and q["source"] == "coinbase"
    rows = db.scalars(
        select(Candle).where(Candle.instrument_id == i.id, Candle.timeframe == "1h").order_by(Candle.ts)
    ).all()
    hole = [r.ts for r in rows[40:43]]
    for r in rows[40:43]:
        db.delete(r)
    db.commit()
    q = api.get(f"/market/{i.id}/quality?timeframe=1h")
    assert q["missing"] == 3 and len(q["gaps"]) == 1
    assert datetime.fromisoformat(q["gaps"][0]["start"]) == hole[0] and q["gaps"][0]["bars"] == 3


# --- feeds -----------------------------------------------------------------------------------

COINBASE = '{"type":"ticker","product_id":"BTC-USD","price":"49980.12","best_bid":"49980.11","best_ask":"49980.13","time":"2026-12-26T02:14:10.123456789Z"}'  # fmt: skip
KRAKEN = '{"channel":"ticker","type":"update","data":[{"symbol":"EUR/USD","bid":1.0697,"ask":1.0698,"last":1.06971,"timestamp":"2026-12-26T02:14:10.5Z"}]}'  # fmt: skip


def test_feed_messages():
    a = CoinbaseFeed().parse(COINBASE)
    assert a == [Tick("BTC-USD", Decimal("49980.12"), Decimal("49980.11"), Decimal("49980.13"), datetime(2026, 12, 26, 2, 14, 10, 123456, UTC))]  # fmt: skip
    b = KrakenFeed().parse(KRAKEN)[0]
    assert (b.symbol, b.last, b.bid) == ("EUR/USD", Decimal("1.06971"), Decimal("1.0697"))


@pytest.mark.parametrize("raw", [
    "[]", "null", '{"type":"heartbeat"}', '{"type":"ticker"}', '{"type":"ticker","product_id":"X","price":"NaN","time":"2026-12-26T00:00:00Z"}',
    '{"type":"ticker","product_id":"X","price":"-1","time":"2026-12-26T00:00:00Z"}', '{"type":"ticker","product_id":"X","price":"1","time":"soon"}',
    '{"channel":"ticker","data":[1,{"symbol":"A"}]}', '{"channel":"ticker","data":5}',
])  # fmt: skip
def test_bad_feed_messages_give_no_price(raw):
    assert CoinbaseFeed().parse(raw) == [] and KrakenFeed().parse(raw) == []


class Venue:
    """A scripted upstream: every connection plays the next script, then stays silent or breaks."""

    def __init__(self, *scripts):
        self.scripts, self.sent, self.connections = list(scripts), [], 0

    def __call__(self, _url):
        self.connections += 1
        self.script = iter(self.scripts.pop(0) if self.scripts else [])
        return self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return None

    async def send(self, raw):
        self.sent.append(json.loads(raw))

    async def recv(self):
        await asyncio.sleep(0.001)
        item = next(self.script, None)
        if item is None:
            await asyncio.sleep(3600)
        if isinstance(item, Exception):
            await asyncio.sleep(0.05)  # long enough for the reader to see the state before
            raise item
        return item


def drive(venue, monkeypatch, *, seconds=0.5, wanted=None):
    monkeypatch.setattr(stream, "SEND_EVERY", 0.01)
    monkeypatch.setattr(stream.random, "uniform", lambda *_: 0.01)

    async def go():
        hub = stream.Hub([CoinbaseFeed()], venue)
        got, loop = [], asyncio.get_running_loop()
        end = loop.time() + seconds

        async def gone():
            return loop.time() > end

        monkeypatch.setattr(stream, "KEEP_ALIVE", 0.05)
        async for event in stream.events(uuid.uuid4(), wanted or {("coinbase", "BTC-USD"): "one"}, gone, hub):
            got.append(event)
        return got, hub

    return asyncio.run(go())


def test_stream_reconnects_and_resubscribes(monkeypatch):
    venue = Venue(
        [COINBASE, websockets.ConnectionClosedError(None, None)], [COINBASE.replace("49980.12", "50000")]
    )
    got, hub = drive(venue, monkeypatch)
    text = "".join(got)
    assert '"last":"49980.12"' in text and '"last":"50000"' in text
    assert text.index('"state":"live"') < text.index('"state":"reconnecting"') < text.rindex('"state":"live"')
    subscriptions = [m for m in venue.sent if m["type"] == "subscribe"]
    assert venue.connections == 2 and [m["product_ids"] for m in subscriptions] == [["BTC-USD"]] * 2
    assert not hub.users and hub.lines["coinbase"]._task is None  # nothing stays open for nobody


def test_silent_line_is_replaced(monkeypatch):
    monkeypatch.setattr(stream, "SILENCE", 0.05)
    venue = Venue([COINBASE], [COINBASE])
    drive(venue, monkeypatch)
    assert venue.connections >= 2


def test_unreadable_message_does_not_stop_the_line(monkeypatch):
    got, _ = drive(Venue(["{broken", COINBASE]), monkeypatch)
    assert '"last":"49980.12"' in "".join(got)


def test_slow_reader_gets_only_the_newest_price():
    client = stream.Client({("coinbase", "BTC-USD"): "one"})
    for n in range(1000):
        client.tick("coinbase", Tick("BTC-USD", Decimal(n + 1), None, None, datetime.now(UTC)))
        client.tick("coinbase", Tick("OTHER", Decimal(1), None, None, datetime.now(UTC)))
    assert len(client.ticks) == 1 and client.ticks["one"][1].last == 1000


def test_stream_needs_a_session(make_user):
    api = make_user()
    btc = api.instrument("BTC-USD")
    api.http.cookies.clear()
    assert api.http.get(f"/api/v1/market/stream?ids={btc}").status_code == 401


# --- economic figures ------------------------------------------------------------------------


def test_macro(api, healthy):
    rows = {r["series"]: r for r in api.get("/market/macro")}
    assert set(rows) == {s[0] for s in macro.SERIES}
    cpi = rows["CPIAUCSL"]
    by_day = {datetime.fromisoformat(d).date(): Decimal(v) for d, v in cpi["history"]}
    last = max(by_day)
    assert Decimal(cpi["change"]) == pytest.approx(
        by_day[last] / by_day[date(last.year - 1, last.month, 1)] - 1
    )
    assert (
        Decimal(rows["DFF"]["change"]) == Decimal("0.01")
        and not rows["DFF"]["stale"]
        and rows["DFF"]["error"] is None
    )


def test_macro_without_provider_says_so(api, db, healthy):
    api.get("/market/macro")
    from sqlalchemy import update

    db.execute(update(macro.MacroObservation).values(fetched_at=datetime.now(UTC) - timedelta(days=1)))
    db.commit()
    market.DOWN.add("fred")
    rows = api.get("/market/macro")
    assert all(r["error"] and r["value"] for r in rows)
