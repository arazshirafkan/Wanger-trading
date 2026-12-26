from __future__ import annotations

import hashlib
import uuid
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, lazyload

from backend.core.errors import AppError
from backend.core.money import canonical_json
from backend.modules.identity.models import User
from backend.modules.journal.models import Trade
from backend.modules.learning import domain
from backend.modules.learning.models import LearningInsight
from backend.modules.market_data.service import convert
from backend.modules.notifications.service import notify
from backend.modules.performance.domain import trading_session
from backend.modules.risk.models import RiskProfile

# Lesson ids; texts live with the UI translations. "pattern" links an insight to its lesson.
LESSONS: list[dict[str, Any]] = [
    {
        "id": "decision-vs-outcome",
        "path": "foundations",
        "pattern": ["violations_cost", "violations_outperform"],
    },
    {
        "id": "position-sizing",
        "path": "foundations",
        "pattern": ["oversized_trades", "risk_increases_after_loss"],
    },
    {"id": "reward-risk-expectancy", "path": "foundations", "pattern": []},
    {"id": "drawdown-and-ruin", "path": "risk", "pattern": ["risk_increases_after_loss"]},
    {"id": "correlation-and-concentration", "path": "risk", "pattern": []},
    {"id": "costs-and-slippage", "path": "risk", "pattern": []},
    {"id": "following-rules", "path": "process", "pattern": ["repeated_rule_violation", "violations_cost"]},
    {"id": "holding-discipline", "path": "process", "pattern": ["losers_held_longer"]},
    {"id": "sample-size", "path": "statistics", "pattern": ["session_performance", "strategy_performance"]},
    {"id": "overfitting", "path": "statistics", "pattern": ["strategy_degradation"]},
]


def observations(db: Session, user: User) -> list[domain.Observation]:
    profile = db.scalar(select(RiskProfile).where(RiskProfile.user_id == user.id, RiskProfile.is_default))
    out = []
    unused = (lazyload(Trade.executions), lazyload(Trade.tags), lazyload(Trade.attachments))
    rates: dict[str, Decimal | None] = {}

    def rate_from(currency: str) -> Decimal | None:
        if profile and currency not in rates:
            try:
                rates[currency] = convert(db, currency, profile.currency).rate
            except AppError:
                rates[currency] = None
        return rates.get(currency)

    query = select(Trade).where(Trade.user_id == user.id, Trade.status == "closed").options(*unused)
    for t in db.scalars(query):
        assert t.closed_at is not None and t.net_pnl is not None
        risk_fraction = None
        if profile and t.stop_loss is not None and t.fx_rate is not None:
            rate = rate_from(t.base_currency)
            if rate is not None:
                distance = abs(t.entry_price - t.stop_loss)
                risk_fraction = float(
                    distance * t.quantity * t.multiplier * t.fx_rate * rate / profile.account_equity
                )
        out.append(
            domain.Observation(
                id=str(t.id), opened_at=t.opened_at, closed_at=t.closed_at, net_pnl=t.net_pnl,
                r_multiple=float(t.r_multiple) if t.r_multiple is not None else None, risk_fraction=risk_fraction,
                session=trading_session(t.opened_at), strategy=t.strategy.name if t.strategy else None,
                rule_violations=list(t.violated_rules) or (["self_reported"] if t.rule_compliant is False else []),
                rules_checked=t.rule_compliant is not None,
            )
        )  # fmt: skip
    return out


def _fingerprint(i: domain.Insight) -> str:
    """Stable identity of a finding: same subject keeps the same row (and its dismissed state)."""
    subject = {k: i.params[k] for k in ("rule", "group", "strategy") if k in i.params}
    return hashlib.sha256(canonical_json([i.code, subject]).encode()).hexdigest()


def refresh(db: Session, user: User) -> dict[str, Any]:
    """Recompute all insights. Findings that no longer hold are removed."""
    obs = observations(db, user)
    found, reason = domain.detect(obs)
    keep = set()
    known = set(db.scalars(select(LearningInsight.fingerprint).where(LearningInsight.user_id == user.id)))
    for i in found:
        fingerprint = _fingerprint(i)
        keep.add(fingerprint)
        values = {
            "code": i.code, "severity": i.severity, "confidence": i.confidence, "sample_size": i.sample_size, "p_value": i.p_value,
            "method": i.method, "params": i.params, "evidence": i.evidence[:200],
        }  # fmt: skip
        db.execute(
            insert(LearningInsight).values(id=uuid.uuid4(), user_id=user.id, fingerprint=fingerprint, dismissed=False, **values)
            .on_conflict_do_update(index_elements=["user_id", "fingerprint"], set_=values)
        )  # fmt: skip
        if fingerprint not in known:
            notify(db, user.id, "new_insight", dedupe=f"insight:{fingerprint}", code=i.code)
    for row in db.scalars(
        select(LearningInsight).where(
            LearningInsight.user_id == user.id, LearningInsight.fingerprint.not_in(keep)
        )
    ):
        db.delete(row)
    db.flush()
    return {"trades": len(obs), "reason": reason, "minimum": domain.MIN_GROUP}
