# Market data specification

## Sources

| Source | Instruments | Key | Timeliness | Limits |
|---|---|---|---|---|
| [Coinbase Exchange](https://www.coinbase.com/legal/market_data) | Crypto | none | Live, streamed and polled | – |
| [Kraken](https://www.kraken.com/legal) | Forex, stablecoin rates; replacement for 14 crypto pairs | none | Live, streamed and polled | Last 720 bars |
| [FRED](https://fred.stlouisfed.org/legal/) | US indices, oil and gas reference prices | none | Daily close, a day or more late | One value per day; no open, high or low |
| FRED, economic series | Policy rate, 10-year yield, yield curve, CPI, unemployment, VIX, dollar index | none | As published | Monthly series are weeks old |
| [Twelve Data](https://twelvedata.com/terms) | Three US shares and two ETFs, plus your own | free key | May be delayed | 8 requests per minute |
| [Frankfurter](https://frankfurter.dev) | Daily currency rates from the ECB | none | Daily | Major currencies |

- Forex prices are Kraken's own market, not the interbank market.
- Yahoo Finance is not used: it has no official free interface, and its terms restrict automated use.
- ES, MES, CL and GC futures have contract specifications only. No free, permitted price source is known, so they show
  "no data source" and cannot be paper-traded.
- **Most of these terms cover personal use only.** Showing the data to other people needs permission from Coinbase, Kraken,
  Twelve Data and the index owners: see [DATA_LICENSES](DATA_LICENSES.md).

## Freshness

| Label | Meaning | Fills paper orders |
|---|---|---|
| live | From a real-time source, at most 60 seconds old | yes, if the market is open |
| delayed | At most 20 minutes old | no |
| stale | Older, or the source failed and the last stored value is shown | no |
| closed | The exchange is closed | no |

The age is measured from the provider's timestamp, not from the time of the download.

## Candles

- Timeframes: 1m, 5m, 15m, 1h, 4h, 1d. Times are UTC and mark the start of the bar.
- The unfinished bar is marked and is never used by backtests, regimes or replay scores.
- Bars are rejected when high is below low, open or close lies outside the range, or a value is not positive. The number
  rejected is recorded in `ingestion_jobs`.
- Missing bars are counted against the exchange calendar and shown. They are never filled in.
- Stored ranges are contiguous, so a hole between two downloads cannot be mistaken for complete data.

## Failures

After three failures in a row a source rests for 30 seconds. The interface keeps the last stored value, labels it stale
and names the source. For 14 crypto pairs the same market on Kraken may be shown instead, labelled as a replacement. It is
never used for paper orders, portfolios, alerts or backtests, and two venues are never mixed in one series
([ADR-0013](adr/0013-live-prices.md)).

## Adding a source

Implement `MarketDataProvider` from `backend/adapters/base.py`, add it to `backend/adapters/registry.py` with its terms
and delay, add response samples to `tests/integration/test_external_mocks.py`, and a real call to `tests/external`.

## The test market

`tests/fixture_provider.py` makes deterministic prices for automated tests. The application refuses to start with it
unless `WANGER_ENV=test`, and it is not part of the container image.
