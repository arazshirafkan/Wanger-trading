# Data licences

What the terms of each source allow, read on 26 December 2026. This is a technical reading and **not legal advice**; terms
change, and a lawyer or the source itself has the last word.

**Result: the product may not be shown to the public, or offered commercially, with its present sources.** Use by the
operator alone is what these terms were made for, with one exception to settle, FRED's rule on storing.

| Source | You alone | Other people see the data | Commercial use | Decision needed |
|---|---|---|---|---|
| Coinbase Exchange | Allowed: personal or research purposes, for you or your own entity | **Not allowed** without written consent: no application for users outside that group | Written consent | Ask Coinbase, or replace |
| Kraken | Allowed | Unclear; ask | **Prior permission** for any non-personal commercial use, including public market data | Write to `marketdata@kraken.com` |
| FRED: S&P 500, Dow Jones, Nasdaq | Personal, non-commercial use | **Not allowed** without approval of S&P Dow Jones or Nasdaq | Same approval | License, or switch off |
| FRED: VIX, 10-year minus 2-year yield | Allowed with citation | Allowed with citation of the owner and FRED | Internal use and reports to clients, with citation | Check for a public product |
| FRED: policy rate, 10-year yield, CPI, unemployment, dollar index, WTI, Brent, gas | Allowed | Allowed with citation; FRED's own terms still apply to the service | Internal use and reports to clients, with citation | Better fetched from the original agencies |
| FRED service itself | **Terms forbid storing or caching its content in a database**, which this product does | Same | Same | See below |
| Twelve Data, free plan | Allowed: only you see it | **Not allowed**; Venture or Enterprise plan | Not licensed on the free plan | Paid plan, or no shares for others |
| Frankfurter (ECB rates) | Allowed | Allowed; the ECB must be named as the source and the figures shown unchanged | Allowed; inform buyers that the ECB publishes them free of charge | None |

## What follows for a private beta

Inviting even a few people makes them "other people" in the terms of Coinbase, Twelve Data and the index owners. Until
permissions arrive, either the operator remains the only user, or the sources are switched off for the installation:

```sh
WANGER_DISABLED_SOURCES=["coinbase","fred","twelve_data"]
```

Instruments of a source that is off show "not configured"; no other price takes their place.

## FRED and storing

The terms forbid to "store, cache, or archive any portion of the FRED Services or FRED Content" or to put it in a database.
The product keeps daily values so that charts, backtests and alerts work and FRED is not asked again and again. Choices:

1. Switch FRED off. Indices, oil, gas and the economic figures disappear.
2. Ask the St. Louis Fed for permission.
3. Fetch the public-domain figures from the agencies that publish them: Federal Reserve, BLS and EIA. The indices need
   their owners' licence in any case.

Nothing was changed by default, because this decision belongs to the owner of the product.

## Artificial intelligence

Coinbase forbids using its data to train or improve AI systems, and FRED forbids use in connection with developing or
training them. The product trains nothing. With a local model nothing leaves the machine; before using a remote model,
make sure that the provider does not train on what it receives.

## Sources and how they were read

| Terms | Read |
|---|---|
| [FRED legal notices](https://fred.stlouisfed.org/legal/), and the label on each series page | Directly |
| [Twelve Data: how you can use the data](https://support.twelvedata.com/en/articles/18932660-how-you-can-use-the-data) and [pricing](https://twelvedata.com/pricing) | Directly. The price list calls the free plan "non-display", the help page allows charts "only you see"; ask if in doubt |
| [Kraken API introduction](https://docs-legacy.kraken.com/api/docs/guides/global-intro/) | Directly, on the older documentation site |
| [ECB disclaimer](https://www.ecb.europa.eu/services/using-our-site/disclaimer/html/index.en.html), [Frankfurter licence](https://frankfurter.dev/license/) | Directly |
| [Coinbase market data terms](https://www.coinbase.com/legal/market_data) | **Through a search engine's summary only**; the page refuses automated readers. Read it yourself before relying on this |
