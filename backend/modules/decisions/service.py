"""Decision workflow: draft, assess, commit an immutable snapshot, record later events."""

from __future__ import annotations

import contextlib
import hashlib
import uuid
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.core.clock import utcnow
from backend.core.errors import AppError, ConflictError, NotFoundError, UnavailableError, ValidationError
from backend.core.money import ZERO, canonical_json, jsonable, store
from backend.core.platform_models import audit
from backend.modules.decisions import domain
from backend.modules.decisions.models import (
    DecisionCheck,
    DecisionEvent,
    DecisionSnapshot,
    GuardianSettings,
    TradeThesis,
    UserRuleRow,
)
from backend.modules.identity.models import User
from backend.modules.instruments.service import domain_spec
from backend.modules.journal.models import Trade
from backend.modules.market_data.service import convert, get_candles, get_quote
from backend.modules.market_regime.service import classify_series
from backend.modules.risk import service as risk
from backend.modules.risk.models import RiskProfile
from backend.modules.strategies.models import Strategy, StrategyVersion

# A plan that is broken in these ways is not a plan, so it cannot be committed even knowingly.
HARD_CHECKS = {"price_structure", "stop_defined", "size_defined", "size_valid"}
SNAPSHOT_BARS = 200


def get_thesis(db: Session, user_id: uuid.UUID, thesis_id: uuid.UUID, *, lock: bool = False) -> TradeThesis:
    query = select(TradeThesis).where(TradeThesis.id == thesis_id, TradeThesis.user_id == user_id)
    row = db.scalar(query.with_for_update(of=TradeThesis) if lock else query)
    if row is None:
        raise NotFoundError("decision")
    return row


def add_event(db: Session, thesis: TradeThesis, kind: str, **detail: Any) -> None:
    db.add(DecisionEvent(thesis_id=thesis.id, kind=kind, detail=jsonable(detail)))


def active_rules(db: Session, user_id: uuid.UUID) -> list[domain.UserRule]:
    rows = db.scalars(
        select(UserRuleRow)
        .where(UserRuleRow.user_id == user_id, UserRuleRow.is_active)
        .order_by(UserRuleRow.created_at)
    )
    return [domain.UserRule(str(r.id), r.name, r.kind, r.params) for r in rows]


def weights(db: Session, user_id: uuid.UUID) -> dict[str, int]:
    row = db.get(GuardianSettings, user_id)
    return {**domain.DEFAULT_WEIGHTS, **(row.weights if row else {})}


def realised_since(db: Session, user: User, currency: str, since: datetime) -> Decimal | None:
    """Realised P&L in ``currency``, or None when an exchange rate is missing."""
    total = ZERO
    for pnl, quote in db.execute(
        select(func.sum(Trade.net_pnl), Trade.quote_currency)
        .where(Trade.user_id == user.id, Trade.closed_at >= since)
        .group_by(Trade.quote_currency)
    ):
        try:
            total += (pnl or ZERO) * convert(db, quote, currency).rate
        except UnavailableError:
            return None
    return total


@dataclass(frozen=True, slots=True)
class TodayFacts:
    realised: Decimal | None
    realised_week: Decimal | None
    open_trades: int
    opened_today: int


def today_facts(db: Session, user: User, currency: str) -> TodayFacts:
    """The user's day begins at midnight in their own time zone; the week is that day and the six before it."""
    zone = ZoneInfo(user.timezone)
    today_date = utcnow().astimezone(zone).date()
    midnight = datetime.combine(today_date, time(), zone)
    week = datetime.combine(today_date - timedelta(days=6), time(), zone)
    realised = realised_since(db, user, currency, midnight)
    realised_week = realised_since(db, user, currency, week)
    open_count = (
        db.scalar(
            select(func.count()).select_from(Trade).where(Trade.user_id == user.id, Trade.status == "open")
        )
        or 0
    )
    today = (
        db.scalar(
            select(func.count())
            .select_from(Trade)
            .where(Trade.user_id == user.id, Trade.opened_at >= midnight)
        )
        or 0
    )
    return TodayFacts(realised, realised_week, open_count, today)


def _plan(t: TradeThesis) -> domain.Plan:
    return domain.Plan(
        direction=t.direction,  # type: ignore[arg-type]
        timeframe=t.timeframe,
        entry=t.entry_price,
        stop=t.stop_loss,
        targets=[Decimal(str(x)) for x in t.take_profits],
        quantity=t.quantity,
        thesis=t.thesis,
        entry_rationale=t.entry_rationale,
        invalidation=t.invalidation,
        evidence=t.evidence,
        holding_hours=t.holding_hours,
        strategy_id=str(t.strategy_version_id) if t.strategy_version_id else None,
        order_type=t.order_type,
    )


def assess(
    db: Session, user: User, thesis: TradeThesis
) -> tuple[domain.Assessment, RiskProfile, domain.Context, list[str]]:
    """Evaluate the current draft against live facts. Unavailable facts become skipped checks."""
    profile = risk.get_profile(db, user.id, thesis.risk_profile_id)
    limitations: list[str] = []
    market_price = None
    try:
        quote = get_quote(db, thesis.instrument)
        if quote.freshness in ("live", "delayed"):
            market_price = quote.last
        else:
            limitations.append("quote_not_current")
    except UnavailableError:
        limitations.append("quote_unavailable")
    fx = convert(db, thesis.instrument.quote_currency, profile.currency)
    facts = today_facts(db, user, profile.currency)
    if facts.realised is None or facts.realised_week is None:
        limitations.append("daily_pnl_unknown")
    context = domain.Context(
        spec=domain_spec(thesis.instrument), equity=profile.account_equity, fx_rate=fx.rate, limits=risk.limits_of(profile),
        costs=risk.costs_of(profile), now=utcnow(), market_price=market_price, realised_today=facts.realised, realised_week=facts.realised_week, open_positions=facts.open_trades,
        trades_today=facts.opened_today, user_rules=active_rules(db, user.id),
    )  # fmt: skip
    return domain.assess(_plan(thesis), context, weights(db, user.id)), profile, context, limitations


def _strategy_snapshot(db: Session, version_id: uuid.UUID | None) -> dict[str, Any] | None:
    if version_id is None or (v := db.get(StrategyVersion, version_id)) is None:
        return None
    strategy = db.get_one(Strategy, v.strategy_id)
    return {
        "strategy_id": strategy.id, "name": strategy.name, "version_id": v.id, "number": v.number, "kind": v.kind,
        "definition": v.definition, "code": v.code,
        "parameters": [{"name": p.name, "default": p.default} for p in v.parameters],
    }  # fmt: skip


def _market_snapshot(db: Session, thesis: TradeThesis, limitations: list[str]) -> dict[str, Any]:
    """Exactly what the platform could show at this moment, with its provenance."""
    market: dict[str, Any] = {"quote": None, "candles": [], "regime": None}
    with contextlib.suppress(UnavailableError):  # assess() has already recorded this limitation
        market["quote"] = get_quote(db, thesis.instrument)
    try:
        series = get_candles(db, thesis.instrument, thesis.timeframe, limit=SNAPSHOT_BARS)
        market["candles"] = [
            {
                "ts": c.ts,
                "o": c.open,
                "h": c.high,
                "l": c.low,
                "c": c.close,
                "v": c.volume,
                "closed": c.is_closed,
            }
            for c in series.candles
        ]
        market |= {
            "source": series.source, "timeframe": series.timeframe, "fetched_at": series.fetched_at, "freshness": series.freshness,
            "missing_bars": series.missing_bars, "price_kind": series.price_kind,
        }  # fmt: skip
        market["regime"] = classify_series(series)
        if series.freshness in ("stale", "unavailable"):
            limitations.append("candles_stale")
        if series.price_kind == "reference":
            limitations.append("reference_prices")
    except AppError:
        limitations.append("candles_unavailable")
    return market


def commit(db: Session, user: User, thesis: TradeThesis, acknowledge: bool) -> DecisionSnapshot:
    if thesis.status != "draft":
        raise ConflictError("decision_locked", "only a draft can be committed")
    result, profile, context, limitations = assess(db, user, thesis)
    failed = [c for c in result.checks if c.status == "fail" and c.severity == "blocker"]
    if hard := [c.code for c in failed if c.code in HARD_CHECKS]:
        raise ValidationError("decision_invalid", "the plan has errors that must be fixed", checks=hard)
    if failed and not acknowledge:
        raise ValidationError(
            "decision_blocked",
            "the plan breaks your limits; acknowledge to continue",
            checks=[c.code for c in failed],
        )
    decided_at = utcnow()
    content = jsonable(
        {
            "schema": 1,
            "decided_at": decided_at,
            "plan": {
                "direction": thesis.direction, "timeframe": thesis.timeframe, "order_type": thesis.order_type,
                "entry_price": thesis.entry_price, "stop_loss": thesis.stop_loss, "take_profits": thesis.take_profits,
                "quantity": thesis.quantity, "thesis": thesis.thesis, "entry_rationale": thesis.entry_rationale,
                "invalidation": thesis.invalidation, "holding_hours": thesis.holding_hours, "evidence": thesis.evidence,
                "emotional_state": thesis.emotional_state,
            },
            "instrument": {
                "id": thesis.instrument_id, "symbol": thesis.instrument.symbol, "asset_class": thesis.instrument.asset_class,
                "exchange": thesis.instrument.exchange.code, "spec": context.spec,
            },
            "risk_profile": {
                "id": profile.id, "name": profile.name, "equity": profile.account_equity, "currency": profile.currency,
                "limits": context.limits, "costs": context.costs,
            },
            "facts": {
                "market_price": context.market_price, "realised_today": context.realised_today, "realised_week": context.realised_week,
                "open_positions": context.open_positions, "trades_today": context.trades_today, "fx_rate": context.fx_rate,
            },
            "user_rules": context.user_rules,
            "weights": weights(db, user.id),
            "assessment": result,
            "acknowledged_blockers": [c.code for c in failed],
            "strategy": _strategy_snapshot(db, thesis.strategy_version_id),
            "market": _market_snapshot(db, thesis, limitations),
            "limitations": sorted(set(limitations)),
        }
    )  # fmt: skip
    snapshot = DecisionSnapshot(
        user_id=user.id, thesis_id=thesis.id, decided_at=decided_at, content=content,
        content_hash=content_hash(content), score=store(result.score),
        checks=[DecisionCheck(code=c.code, status=c.status, severity=c.severity, weight=c.weight, params=jsonable(c.params)) for c in result.checks],
    )  # fmt: skip
    db.add(snapshot)
    thesis.status = "committed"
    add_event(
        db,
        thesis,
        "committed",
        score=result.score,
        blockers=[c.code for c in failed],
        content_hash=snapshot.content_hash,
    )
    audit(db, user.id, "decision.committed", "decision", thesis.id, hash=snapshot.content_hash)
    risk.record(db, user.id, "decision", {"thesis_id": thesis.id}, result.risk)
    db.flush()
    db.refresh(thesis)
    return snapshot


def content_hash(content: dict[str, Any]) -> str:
    return hashlib.sha256(canonical_json(content).encode()).hexdigest()


def update_draft(db: Session, thesis: TradeThesis, changes: dict[str, Any]) -> None:
    if thesis.status != "draft":
        raise ConflictError("decision_locked", "a committed decision cannot be edited")
    diff = {}
    for key, value in changes.items():
        before = getattr(thesis, key)
        if before != value:
            diff[key] = {"from": before, "to": value}
            setattr(thesis, key, value)
    if diff:
        add_event(db, thesis, "draft_edited", changes=diff)
    db.flush()
    db.refresh(thesis)


def abandon(db: Session, user: User, thesis: TradeThesis, reason: str) -> None:
    from backend.modules.paper_trading.models import PaperOrder

    if thesis.status not in ("draft", "committed"):
        raise ConflictError("decision_locked", "this decision is already finished")
    if db.scalar(
        select(PaperOrder.id)
        .where(
            PaperOrder.thesis_id == thesis.id,
            PaperOrder.status != "canceled",
            PaperOrder.status != "rejected",
        )
        .limit(1)
    ):
        raise ConflictError("decision_has_orders", "cancel or close its orders first")
    thesis.status = "abandoned"
    add_event(db, thesis, "abandoned", reason=reason)
    audit(db, user.id, "decision.abandoned", "decision", thesis.id)
    db.flush()
