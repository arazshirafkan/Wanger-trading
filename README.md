# Wanger Trading

**Think clearly. Trade responsibly.**

A decision-support platform for people who trade: write the plan before the trade, check it against your own
limits, practise with simulated money, and review the decision later without hindsight.

**Status: private beta, not ready for production or public use.** The market-data licences do not yet cover other
people, and no outside reviewer has checked the security: [release readiness](docs/RELEASE_READINESS.md).

It never sends a real order, never holds a broker's credentials, and never predicts profit.

| Module | What it does |
|---|---|
| Market intelligence | Streaming prices from public sources with their age, source and gaps; charts with 15 indicators, volume profile and drawing tools |
| Analysis | Structure, levels, momentum and "if … then" scenarios, each with its evidence, method and limits |
| Scanner, watchlists, alerts | Filter all instruments; alerts on price or indicators, in the app or by email |
| Decision guardian | 20 transparent checks of a plan, plus your own rules; a locked copy once you commit |
| Risk engine | Position size, exposure, VaR and CVaR, margin, stress and risk of ruin |
| Paper trading | Market, limit, stop and stop-limit orders against live quotes, with fees, slippage, partial fills, a ledger and an equity curve |
| Journal | Every trade with its reason; CSV import and export, images, edit history |
| Performance lab | Results with sample sizes and confidence ranges |
| Strategy lab | Rules or sandboxed Python, several timeframes, optimisation, out-of-sample and walk-forward tests, comparison, over-fitting warnings |
| Portfolio | Holdings, concentration, correlation, risk contribution, currency conversion, rebalancing scenarios |
| Market regime | A description of trend, volatility, liquidity and correlation; not a forecast |
| Decision replay | What you knew, before what happened; decision, execution and outcome judged apart |
| Learning engine | Patterns in your own trades, shown only when they pass a statistical test |
| AI researcher | Checked facts first; an optional language model that is refused when it is not grounded |

English and Persian (right to left), light and dark, phone to desktop.

## Run it

Needs Docker with Compose 2.24 or later. Everything it uses is free.

```sh
sh scripts/init-env.sh          # writes .env with random secrets
docker compose up --build -d
```

Open <http://localhost:8000> and create an account. Crypto, forex and index prices work without any key.
Optional free extras (Google sign-in, shares, a local language model) are described in
[.env.example](.env.example).

## Develop

Needs Python 3.12 with [uv](https://docs.astral.sh/uv/), Node 22, PostgreSQL 16 and optionally Redis.

```sh
uv sync && uv run alembic upgrade head && uv run python -m backend.cli seed
uv run uvicorn backend.api.main:app --reload     # API on :8000
uv run python -m backend.workers.main            # orders, backtests, learning
npm ci --prefix apps/web && npm run dev --prefix apps/web    # web app on :5173
```

[CONTRIBUTING.md](CONTRIBUTING.md) lists the checks; [docs/TESTING.md](docs/TESTING.md) explains them.

## Documents

[Product](docs/PRD.md) · [Architecture](ARCHITECTURE.md) · [Decisions](docs/adr/README.md) ·
[API](docs/API_CONTRACT.md) · [Database](docs/DATABASE_SCHEMA.md) · [Risk engine](docs/RISK_ENGINE_SPEC.md) ·
[Methodology](docs/FINANCIAL_METHODOLOGY.md) · [Market data](docs/MARKET_DATA_SPEC.md) · [AI policy](docs/AI_POLICY.md) · [Security](SECURITY.md) ·
[Privacy](docs/PRIVACY.md) · [Risk disclosure](docs/RISK_DISCLOSURE.md) ·
[Testing](docs/TESTING.md) · [Configuration](docs/CONFIGURATION.md) · [Deployment](docs/DEPLOYMENT.md) · [Operations](docs/OPERATIONS.md) ·
[Roadmap and status](ROADMAP.md) · [Release readiness](docs/RELEASE_READINESS.md) · [Changelog](CHANGELOG.md)

<div dir="rtl">

## فارسی

ونگر به شما کمک می‌کند پیش از معامله برنامه بنویسید، آن را با حدهای خودتان بسنجید، با پول شبیه‌سازی‌شده تمرین کنید
و بعد تصمیم را جدا از نتیجه‌اش مرور کنید. هیچ سفارش واقعی ثبت نمی‌کند و هیچ سودی را پیش‌بینی یا تضمین نمی‌کند.

برای اجرا، دو دستور بخش «Run it» را بزنید، نشانی `http://localhost:8000` را باز کنید و دکمهٔ «فارسی» را انتخاب کنید.

</div>

## Licence

[AGPL-3.0-or-later](LICENSE). Market data belongs to its providers; read
[their terms](docs/MARKET_DATA_SPEC.md#sources) before any public or commercial use.
Nothing here is investment advice; read the [risk disclosure](docs/RISK_DISCLOSURE.md).
