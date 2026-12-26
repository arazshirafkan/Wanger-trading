"""Reference data. Trading specs were read from the venues' public endpoints on 2026-12-25;
``python -m backend.cli sync-specs`` refreshes them."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from backend.adapters.registry import KNOWN
from backend.modules.instruments.models import Asset, Exchange, Instrument, InstrumentSpecRow
from backend.modules.market_data.models import DataSource

VERIFIED = datetime(2026, 12, 25, tzinfo=UTC)

EXCHANGES = [
    ("COINBASE", "Coinbase Exchange", "24x7", "UTC"),
    ("KRAKEN", "Kraken", "24x7", "UTC"),
    ("NASDAQ", "Nasdaq", "us_equity", "America/New_York"),
    ("NYSE_ARCA", "NYSE Arca", "us_equity", "America/New_York"),
    ("CME", "CME Group", "none", "America/Chicago"),
    ("INDEX", "Index and reference values", "us_equity", "America/New_York"),
    ("CUSTOM", "User defined", "none", "UTC"),
]
ASSETS = [
    ("BTC", "Bitcoin", "crypto"), ("ETH", "Ether", "crypto"), ("SOL", "Solana", "crypto"), ("XRP", "XRP", "crypto"),
    ("ADA", "Cardano", "crypto"), ("DOGE", "Dogecoin", "crypto"), ("LTC", "Litecoin", "crypto"),
    ("LINK", "Chainlink", "crypto"), ("AVAX", "Avalanche", "crypto"), ("DOT", "Polkadot", "crypto"),
    ("BCH", "Bitcoin Cash", "crypto"), ("USD", "US dollar", "fiat"), ("EUR", "Euro", "fiat"),
    ("GBP", "Pound sterling", "fiat"), ("JPY", "Japanese yen", "fiat"), ("CHF", "Swiss franc", "fiat"),
    ("CAD", "Canadian dollar", "fiat"), ("AUD", "Australian dollar", "fiat"),
]  # fmt: skip
SAT = "0.00000001"
# symbol, name, class, exchange, base, quote, source, source symbol, tick, step, min qty, min notional, multiplier
INSTRUMENTS = [
    ("BTC-USD", "Bitcoin / US dollar", "crypto", "COINBASE", "BTC", "USD", "coinbase", "BTC-USD", "0.01", SAT, SAT, "1", "1"),
    ("ETH-USD", "Ether / US dollar", "crypto", "COINBASE", "ETH", "USD", "coinbase", "ETH-USD", "0.01", SAT, SAT, "1", "1"),
    ("SOL-USD", "Solana / US dollar", "crypto", "COINBASE", "SOL", "USD", "coinbase", "SOL-USD", "0.01", SAT, SAT, "1", "1"),
    ("XRP-USD", "XRP / US dollar", "crypto", "COINBASE", "XRP", "USD", "coinbase", "XRP-USD", "0.0001", "0.000001", "0.000001", "1", "1"),
    ("ADA-USD", "Cardano / US dollar", "crypto", "COINBASE", "ADA", "USD", "coinbase", "ADA-USD", "0.00001", SAT, SAT, "1", "1"),
    ("DOGE-USD", "Dogecoin / US dollar", "crypto", "COINBASE", "DOGE", "USD", "coinbase", "DOGE-USD", "0.00001", "0.1", "0.1", "1", "1"),
    ("LTC-USD", "Litecoin / US dollar", "crypto", "COINBASE", "LTC", "USD", "coinbase", "LTC-USD", "0.001", SAT, SAT, "1", "1"),
    ("LINK-USD", "Chainlink / US dollar", "crypto", "COINBASE", "LINK", "USD", "coinbase", "LINK-USD", "0.001", "0.01", "0.01", "1", "1"),
    ("AVAX-USD", "Avalanche / US dollar", "crypto", "COINBASE", "AVAX", "USD", "coinbase", "AVAX-USD", "0.001", SAT, SAT, "1", "1"),
    ("DOT-USD", "Polkadot / US dollar", "crypto", "COINBASE", "DOT", "USD", "coinbase", "DOT-USD", "0.0001", SAT, SAT, "1", "1"),
    ("BCH-USD", "Bitcoin Cash / US dollar", "crypto", "COINBASE", "BCH", "USD", "coinbase", "BCH-USD", "0.01", SAT, SAT, "1", "1"),
    ("BTC-EUR", "Bitcoin / euro", "crypto", "COINBASE", "BTC", "EUR", "coinbase", "BTC-EUR", "0.01", SAT, SAT, "0.84", "1"),
    ("ETH-EUR", "Ether / euro", "crypto", "COINBASE", "ETH", "EUR", "coinbase", "ETH-EUR", "0.01", SAT, SAT, "0.84", "1"),
    ("ETH-BTC", "Ether / bitcoin", "crypto", "COINBASE", "ETH", "BTC", "coinbase", "ETH-BTC", "0.000001", SAT, SAT, "0.00001", "1"),
    ("EURUSD", "Euro / US dollar", "forex", "KRAKEN", "EUR", "USD", "kraken", "EURUSD", "0.00001", SAT, "4", "0.5", "1"),
    ("GBPUSD", "Pound sterling / US dollar", "forex", "KRAKEN", "GBP", "USD", "kraken", "GBPUSD", "0.00001", SAT, "4", "0.5", "1"),
    ("AUDUSD", "Australian dollar / US dollar", "forex", "KRAKEN", "AUD", "USD", "kraken", "AUDUSD", "0.00001", SAT, "7", "0.5", "1"),
    ("USDJPY", "US dollar / Japanese yen", "forex", "KRAKEN", "USD", "JPY", "kraken", "USDJPY", "0.001", SAT, "5", "50", "1"),
    ("USDCAD", "US dollar / Canadian dollar", "forex", "KRAKEN", "USD", "CAD", "kraken", "USDCAD", "0.00001", SAT, "5", "1", "1"),
    ("USDCHF", "US dollar / Swiss franc", "forex", "KRAKEN", "USD", "CHF", "kraken", "USDCHF", "0.00001", SAT, "5", "0.5", "1"),
    ("EURGBP", "Euro / pound sterling", "forex", "KRAKEN", "EUR", "GBP", "kraken", "EURGBP", "0.00001", SAT, "4", "0.43", "1"),
    ("EURJPY", "Euro / Japanese yen", "forex", "KRAKEN", "EUR", "JPY", "kraken", "EURJPY", "0.001", SAT, "4", "50", "1"),
    ("SP500", "S&P 500 index", "index", "INDEX", None, "USD", "fred", "SP500", "0.01", "0.01", "0.01", "0", "1"),
    ("NASDAQCOM", "Nasdaq Composite index", "index", "INDEX", None, "USD", "fred", "NASDAQCOM", "0.01", "0.01", "0.01", "0", "1"),
    ("DJIA", "Dow Jones Industrial Average", "index", "INDEX", None, "USD", "fred", "DJIA", "0.01", "0.01", "0.01", "0", "1"),
    ("WTI", "Crude oil, WTI spot (barrel)", "commodity", "INDEX", None, "USD", "fred", "DCOILWTICO", "0.01", "0.01", "0.01", "0", "1"),
    ("BRENT", "Crude oil, Brent spot (barrel)", "commodity", "INDEX", None, "USD", "fred", "DCOILBRENTEU", "0.01", "0.01", "0.01", "0", "1"),
    ("NATGAS", "Natural gas, Henry Hub spot (MMBtu)", "commodity", "INDEX", None, "USD", "fred", "DHHNGSP", "0.01", "0.01", "0.01", "0", "1"),
    ("AAPL", "Apple Inc.", "stock", "NASDAQ", None, "USD", "twelve_data", "AAPL", "0.01", "1", "1", "0", "1"),
    ("MSFT", "Microsoft Corp.", "stock", "NASDAQ", None, "USD", "twelve_data", "MSFT", "0.01", "1", "1", "0", "1"),
    ("NVDA", "NVIDIA Corp.", "stock", "NASDAQ", None, "USD", "twelve_data", "NVDA", "0.01", "1", "1", "0", "1"),
    ("QQQ", "Invesco QQQ Trust", "etf", "NASDAQ", None, "USD", "twelve_data", "QQQ", "0.01", "1", "1", "0", "1"),
    ("SPY", "SPDR S&P 500 ETF Trust", "etf", "NYSE_ARCA", None, "USD", "twelve_data", "SPY", "0.01", "1", "1", "0", "1"),
    ("ES", "E-mini S&P 500 futures", "future", "CME", None, "USD", None, None, "0.25", "1", "1", "0", "50"),
    ("MES", "Micro E-mini S&P 500 futures", "future", "CME", None, "USD", None, None, "0.25", "1", "1", "0", "5"),
    ("CL", "Crude oil futures", "future", "CME", None, "USD", None, None, "0.01", "1", "1", "0", "1000"),
    ("GC", "Gold futures", "future", "CME", None, "USD", None, None, "0.1", "1", "1", "0", "100"),
]  # fmt: skip


def seed(db: Session) -> int:
    """Insert missing reference rows. Safe to run repeatedly; never overwrites existing rows."""
    for info in KNOWN:
        db.execute(
            insert(DataSource)
            .values(id=info.id, name=info.name, consecutive_failures=0)
            .on_conflict_do_nothing()
        )
    db.execute(
        insert(DataSource)
        .values(id="ecb", name="European Central Bank (via Frankfurter)", consecutive_failures=0)
        .on_conflict_do_nothing()
    )
    have = set(db.scalars(select(Exchange.code)))
    db.add_all(
        Exchange(code=c, name=n, calendar=cal, timezone=tz) for c, n, cal, tz in EXCHANGES if c not in have
    )
    have = set(db.scalars(select(Asset.code)))
    db.add_all(Asset(code=c, name=n, kind=k) for c, n, k in ASSETS if c not in have)
    db.flush()
    exchanges = {e.code: e.id for e in db.scalars(select(Exchange))}
    assets = {a.code: a.id for a in db.scalars(select(Asset))}
    have = set(db.scalars(select(Instrument.symbol).where(Instrument.owner_id.is_(None))))
    added = 0
    for (
        symbol,
        name,
        kind,
        venue,
        base,
        quote,
        source,
        source_symbol,
        tick,
        step,
        min_qty,
        min_notional,
        mult,
    ) in INSTRUMENTS:
        if symbol in have:
            continue
        added += 1
        db.add(
            Instrument(
                symbol=symbol, name=name, asset_class=kind, exchange_id=exchanges[venue],
                base_asset_id=assets[base] if base else None, quote_currency=quote, source_id=source, source_symbol=source_symbol,
                spec=InstrumentSpecRow(
                    multiplier=Decimal(mult), tick_size=Decimal(tick), quantity_step=Decimal(step),
                    min_quantity=Decimal(min_qty), min_notional=Decimal(min_notional),
                    verified_at=VERIFIED if source in ("coinbase", "kraken") else None,
                ),
            )
        )  # fmt: skip
    db.flush()
    return added
