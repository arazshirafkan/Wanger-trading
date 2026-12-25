"""Verified tools of the researcher. They read stored or computed values; a language model never does."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.adapters.base import TIMEFRAMES
from backend.core.errors import AppError, ValidationError
from backend.modules.backtesting.models import BacktestResult, BacktestRun
from backend.modules.backtesting.service import grouped_metrics
from backend.modules.identity.models import User
from backend.modules.instruments.service import get_instrument
from backend.modules.learning import service as learning
from backend.modules.learning.models import LearningInsight
from backend.modules.market_data import calendars
from backend.modules.market_data.service import get_candles, get_quote
from backend.modules.market_regime.service import classify_series
from backend.modules.paper_trading import service as paper
from backend.modules.paper_trading.models import PaperAccount
from backend.modules.performance import service as performance
from backend.modules.portfolio import service as portfolios
from backend.modules.portfolio.models import Portfolio
from backend.modules.risk.domain import annualised_volatility, exposure
from backend.modules.risk.router import risk_status
from backend.modules.strategies.service import get_strategy


@dataclass(slots=True)
class Fact:
    """``verified`` = read from a source, ``derived`` = computed by documented code, ``assumption`` = input chosen by the user."""

    code: str
    category: str
    source: str
    params: dict[str, Any]
    as_of: datetime | None = None
    key: str = ""


@dataclass(slots=True)
class FactSheet:
    facts: list[Fact] = field(default_factory=list)
    unavailable: list[dict[str, Any]] = field(default_factory=list)

    def add(
        self, code: str, category: str, source: str, as_of: datetime | None = None, **params: Any
    ) -> None:
        self.facts.append(Fact(code, category, source, params, as_of, f"F{len(self.facts) + 1}"))

    def missing(self, what: str, reason: str) -> None:
        self.unavailable.append({"what": what, "reason": reason})


def _round(value: float | None, digits: int = 4) -> float | None:
    return round(value, digits) if value is not None else None


def market(db: Session, user: User, sheet: FactSheet, instrument_id: uuid.UUID, timeframe: str) -> None:
    i = get_instrument(db, user.id, instrument_id)
    try:
        q = get_quote(db, i)
        sheet.add(
            "quote",
            "verified",
            q.source,
            q.provider_ts,
            symbol=i.symbol,
            last=q.last,
            currency=i.quote_currency,
            freshness=q.freshness,
        )
    except AppError as exc:
        sheet.missing("quote", exc.code)
    try:
        series = get_candles(db, i, timeframe, limit=600)
    except AppError as exc:
        sheet.missing("candles", exc.code)
        return
    closed = [c for c in series.candles if c.is_closed]
    if len(closed) < 2:
        sheet.missing("candles", "not_enough_data")
        return
    closes, last = [float(c.close) for c in closed], closed[-1].ts
    for bars in (1, 7, 30):
        if len(closes) > bars:
            sheet.add(
                "price_change",
                "derived",
                series.source,
                last,
                symbol=i.symbol,
                bars=bars,
                timeframe=timeframe,
                change=_round(closes[-1] / closes[-1 - bars] - 1),
            )
    window = closed[-90:]
    sheet.add(
        "range",
        "derived",
        series.source,
        last,
        symbol=i.symbol,
        bars=len(window),
        high=max(c.high for c in window),
        low=min(c.low for c in window),
    )
    vol = annualised_volatility(
        closes[-60:], calendars.bars_per_year(i.exchange.calendar, TIMEFRAMES[timeframe])
    )
    if vol is not None:
        sheet.add(
            "volatility",
            "derived",
            series.source,
            last,
            symbol=i.symbol,
            annualised=_round(vol),
            bars=min(len(closes), 60),
        )
    regime = classify_series(series)
    if regime is None:
        sheet.missing("regime", "not_enough_data")
    else:
        for part in ("trend", "volatility", "liquidity"):
            if regime[part]:
                sheet.add(
                    "regime",
                    "derived",
                    regime["model_version"],
                    last,
                    symbol=i.symbol,
                    aspect=part,
                    label=regime[part]["label"],
                    confidence=regime[part]["confidence"],
                )
    if series.missing_bars:
        sheet.add(
            "data_gaps",
            "verified",
            series.source,
            last,
            symbol=i.symbol,
            missing=series.missing_bars,
            expected=series.expected_bars,
        )


def risk(db: Session, user: User, sheet: FactSheet) -> None:
    status = risk_status(user, db)
    if not status["configured"]:
        sheet.missing("risk_profile", "risk_profile_required")
    else:
        sheet.add(
            "risk_limits",
            "assumption",
            "risk_profile",
            equity=status["equity"],
            currency=status["currency"],
            daily_loss_limit=status["daily_loss_limit"],
            open_positions_limit=status["open_positions_limit"],
        )
        if status["daily_loss_used"] is not None:
            sheet.add(
                "risk_today",
                "derived",
                "journal",
                state=status["state"],
                daily_loss_used=status["daily_loss_used"],
                open_positions=status["open_positions"],
            )
    scopes: list[tuple[str, str, Any, Decimal | None, bool]] = []
    for a in db.scalars(select(PaperAccount).where(PaperAccount.user_id == user.id, ~PaperAccount.archived)):
        v = paper.value_account(db, a)
        scopes.append((a.name, a.currency, paper.holdings(v), v.equity, v.complete))
    for p in db.scalars(select(Portfolio).where(Portfolio.user_id == user.id)):
        pv = portfolios.value_portfolio(db, p)
        scopes.append((p.name, p.currency, portfolios.risk_holdings(pv), pv.value, pv.complete))
    for name, currency, holdings, equity, complete in scopes:
        if not complete:
            sheet.missing(name, "market_data_unavailable")
        elif holdings:
            e = exposure(holdings, equity)
            sheet.add(
                "exposure",
                "derived",
                "risk_engine",
                name=name,
                currency=currency,
                gross=round(e.gross, 2),
                net=round(e.net, 2),
                leverage=round(e.gross_leverage, 3) if e.gross_leverage is not None else None,
            )
            if e.largest_share is not None and e.effective_positions is not None:
                sheet.add(
                    "concentration",
                    "derived",
                    "risk_engine",
                    name=name,
                    symbol=e.by_instrument[0].key,
                    share=round(e.largest_share, 4),
                    effective_positions=round(e.effective_positions, 2),
                )


def journal(db: Session, user: User, sheet: FactSheet, filters: dict[str, Any] | None = None) -> None:
    r = performance.report(db, user, filters or {}, None)
    n = r["sample_size"]
    if n == 0:
        sheet.missing("journal", "no_closed_trades")
        return
    sheet.add(
        "sample",
        "verified",
        "journal",
        r["date_to"],
        n=n,
        wins=r["wins"],
        losses=r["losses"],
        breakeven=r["breakeven"],
    )
    for name in (
        "net_pnl",
        "win_rate",
        "expectancy",
        "profit_factor",
        "average_r",
        "max_drawdown_pct",
        "sharpe",
    ):
        m = r["metrics"][name]
        if m.value is not None:
            extra = (
                {"ci_low": _round(r["win_rate_ci"][0], 3), "ci_high": _round(r["win_rate_ci"][1], 3)}
                if name == "win_rate" and r["win_rate_ci"]
                else {}
            )
            value = round(m.value, 4) if isinstance(m.value, Decimal) else _round(m.value)
            sheet.add(
                "metric",
                "derived",
                "performance_lab",
                r["date_to"],
                metric=name,
                value=value,
                n=m.n,
                currency=r["currency"],
                **extra,
            )
        else:
            sheet.missing(name, m.reason or "undefined")
    for g in r["groups"]["instrument"][:5]:
        if g["expectancy"] is not None:
            sheet.add(
                "group",
                "derived",
                "performance_lab",
                r["date_to"],
                dimension="instrument",
                group=g["key"],
                n=g["n"],
                expectancy=round(g["expectancy"], 4),
                currency=r["currency"],
            )


def insights(db: Session, user: User, sheet: FactSheet) -> None:
    status = learning.refresh(db, user)
    rows = list(
        db.scalars(
            select(LearningInsight).where(LearningInsight.user_id == user.id, ~LearningInsight.dismissed)
        )
    )
    if not rows:
        sheet.missing("insights", status["reason"] or "no_significant_pattern")
    for row in rows[:8]:
        sheet.add(
            "insight",
            "derived",
            f"learning:{row.method}",
            row.created_at,
            insight=row.code,
            confidence=row.confidence,
            n=row.sample_size,
            details=row.params,
        )


def strategy(db: Session, user: User, sheet: FactSheet, strategy_id: uuid.UUID) -> None:
    s = get_strategy(db, user.id, strategy_id)
    sheet.add("strategy", "verified", "strategy_lab", s.updated_at, name=s.name, versions=len(s.versions))
    run = db.scalar(
        select(BacktestRun)
        .where(BacktestRun.user_id == user.id, BacktestRun.version.has(strategy_id=s.id), BacktestRun.status == "succeeded")
        .order_by(BacktestRun.created_at.desc()).limit(1)
    )  # fmt: skip
    if run is None:
        sheet.missing("backtest", "no_backtest")
    else:
        sheet.add(
            "backtest",
            "assumption",
            "strategy_lab",
            run.finished_at,
            symbol=run.instrument.symbol,
            timeframe=run.timeframe,
            bars=run.data_info.get("bars"),
            fee_rate=run.config["fee_rate"],
            slippage_rate=run.config["slippage_rate"],
        )
        metrics = grouped_metrics(run)
        for segment in ("full", "in_sample", "out_of_sample"):
            m = metrics.get(segment, {})
            sheet.add(
                "backtest_metric",
                "derived",
                "backtest_engine",
                run.finished_at,
                segment=segment,
                total_return=_round(m.get("total_return")),
                sharpe=_round(m.get("sharpe"), 3),
                max_drawdown=_round(m.get("max_drawdown")),
                trades=int(m.get("trades") or 0),
                buy_and_hold=_round(m.get("buy_and_hold_return")),
            )
        result = db.get_one(BacktestResult, run.id)
        for flag in result.diagnostics["flags"]:
            sheet.add(
                "overfit_flag",
                "derived",
                "backtest_engine",
                run.finished_at,
                flag=flag["code"],
                severity=flag["severity"],
                value=_round(flag["value"]) if isinstance(flag["value"], float) else flag["value"],
                threshold=_round(flag["threshold"])
                if isinstance(flag["threshold"], float)
                else flag["threshold"],
            )
    journal(db, user, sheet, {"strategy_id": s.id})


WORKFLOWS = (
    "market_research",
    "risk_explanation",
    "journal_analysis",
    "strategy_review",
    "report_generation",
    "learning_assistant",
)


def collect(
    db: Session,
    user: User,
    workflow: str,
    *,
    instrument_id: uuid.UUID | None,
    strategy_id: uuid.UUID | None,
    timeframe: str,
) -> FactSheet:
    sheet = FactSheet()
    match workflow:
        case "market_research":
            if instrument_id is None:
                raise ValidationError("required", "choose an instrument", field="instrument_id")
            market(db, user, sheet, instrument_id, timeframe)
        case "risk_explanation":
            risk(db, user, sheet)
        case "journal_analysis":
            journal(db, user, sheet)
            insights(db, user, sheet)
        case "strategy_review":
            if strategy_id is None:
                raise ValidationError("required", "choose a strategy", field="strategy_id")
            strategy(db, user, sheet, strategy_id)
        case "learning_assistant":
            insights(db, user, sheet)
            journal(db, user, sheet)
        case _:
            journal(db, user, sheet)
            risk(db, user, sheet)
            insights(db, user, sheet)
    return sheet


def interpret(sheet: FactSheet) -> list[dict[str, Any]]:
    """Rule-based readings of the facts. Codes are translated by the client; each cites its facts."""
    out: list[dict[str, Any]] = []

    def say(code: str, *facts: Fact, **params: Any) -> None:
        out.append({"code": code, "params": params, "cites": [f.key for f in facts]})

    for f in sheet.facts:
        p = f.params
        if f.code == "metric" and p["metric"] == "win_rate" and "ci_low" in p:
            if p["ci_low"] < 0.5 < p["ci_high"]:
                say("win_rate_uncertain", f, low=p["ci_low"], high=p["ci_high"])
        elif f.code == "sample" and p["n"] < 30:
            say("small_sample", f, n=p["n"])
        elif f.code == "metric" and p["metric"] == "expectancy":
            say(
                "expectancy_positive" if p["value"] > 0 else "expectancy_not_positive",
                f,
                value=p["value"],
                currency=p["currency"],
            )
        elif f.code == "concentration" and p["share"] > Decimal("0.5"):
            say("concentrated", f, symbol=p["symbol"], share=p["share"])
        elif f.code == "exposure" and p["leverage"] is not None and p["leverage"] > 2:
            say("leverage_high", f, leverage=p["leverage"])
        elif f.code == "risk_today" and p["state"] in ("warning", "breached"):
            say("daily_loss_" + p["state"], f, used=p["daily_loss_used"])
        elif f.code == "regime" and p["aspect"] == "trend":
            say("regime_trend", f, label=p["label"], confidence=p["confidence"])
        elif f.code == "regime" and p["label"] == "high_volatility":
            say("volatility_elevated", f)
        elif f.code == "overfit_flag" and p["severity"] == "high":
            say("backtest_weakness", f, flag=p["flag"])
        elif (
            f.code == "backtest_metric"
            and p["segment"] == "full"
            and p["total_return"] is not None
            and p["buy_and_hold"] is not None
        ):
            if p["total_return"] < p["buy_and_hold"]:
                say("below_buy_and_hold", f, strategy=p["total_return"], benchmark=p["buy_and_hold"])
        elif f.code == "quote" and p["freshness"] not in ("live", "delayed"):
            say("quote_not_current", f, freshness=p["freshness"])
    return out
