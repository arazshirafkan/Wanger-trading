"""Reconstruct what was known at decision time, what happened next, and compare the two."""

from __future__ import annotations

import uuid
from datetime import timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.adapters.base import TIMEFRAMES
from backend.core.clock import utcnow
from backend.core.errors import AppError, ValidationError
from backend.core.money import ZERO, jsonable
from backend.modules.decisions.models import DecisionEvent, TradeThesis
from backend.modules.decisions.service import content_hash
from backend.modules.journal.models import Trade
from backend.modules.market_data.service import get_candles
from backend.modules.replay.models import ReplaySession


def _events(db: Session, thesis: TradeThesis) -> list[dict[str, Any]]:
    rows = db.scalars(
        select(DecisionEvent).where(DecisionEvent.thesis_id == thesis.id).order_by(DecisionEvent.created_at)
    )
    return [{"at": e.created_at, "kind": e.kind, "detail": e.detail} for e in rows]


def _after(db: Session, thesis: TradeThesis, bars: int = 200) -> dict[str, Any]:
    """Prices from the first bar that opened AFTER the decision. Returned apart from the snapshot."""
    assert thesis.snapshot is not None
    span = timedelta(seconds=TIMEFRAMES[thesis.timeframe])
    start = thesis.snapshot.decided_at
    try:
        series = get_candles(
            db,
            thesis.instrument,
            thesis.timeframe,
            start=start + span,
            end=min(start + span * bars, utcnow()),
            limit=bars,
        )
    except AppError as exc:
        return {"available": False, "reason": exc.code, "candles": []}
    rows = [
        {"ts": c.ts, "o": c.open, "h": c.high, "l": c.low, "c": c.close, "closed": c.is_closed}
        for c in series.candles
        if c.ts > start
    ]
    return {"available": bool(rows), "reason": None if rows else "no_bars_yet", "candles": rows}


def _execution(plan: dict[str, Any], trade: Trade | None) -> dict[str, Any]:
    """How closely the fills followed the plan. Independent of whether money was made."""
    if trade is None:
        return {"status": "not_executed", "findings": []}
    sign = 1 if plan["direction"] == "long" else -1
    planned, stop = Decimal(plan["entry_price"]), Decimal(plan["stop_loss"]) if plan["stop_loss"] else None
    risk = abs(planned - stop) if stop else None
    slip = (trade.entry_price - planned) * sign
    slip_r = slip / risk if risk else None
    findings: list[dict[str, Any]] = []

    def add(code: str, ok: bool, **params: Any) -> None:
        findings.append({"code": code, "ok": ok, "params": params})

    add(
        "entry_price",
        slip_r is None or slip_r <= Decimal("0.1"),
        planned=planned,
        actual=trade.entry_price,
        slippage_r=slip_r,
    )
    quantity = Decimal(plan["quantity"])
    add("quantity", trade.quantity == quantity, planned=quantity, actual=trade.quantity)
    exit_kind = None
    if trade.exit_price is not None:
        targets = [Decimal(t) for t in plan["take_profits"]]
        tolerance = risk * Decimal("0.1") if risk else planned * Decimal("0.001")
        if stop is not None and (trade.exit_price - stop) * sign < -tolerance:
            exit_kind = "beyond_stop"
        elif stop is not None and abs(trade.exit_price - stop) <= tolerance:
            exit_kind = "at_stop"
        elif any(abs(trade.exit_price - t) <= tolerance for t in targets) or (
            targets and (trade.exit_price - max(targets, key=lambda t: t * sign)) * sign > 0
        ):
            exit_kind = "at_target"
        else:
            exit_kind = "discretionary"
        add("exit", exit_kind in ("at_stop", "at_target"), kind=exit_kind, exit_price=trade.exit_price)
        if plan["holding_hours"] and trade.closed_at:
            held = Decimal(str(round((trade.closed_at - trade.opened_at).total_seconds() / 3600, 4)))
            expected = Decimal(plan["holding_hours"])
            add("holding_time", held <= expected * 2, planned_hours=expected, actual_hours=held)
    good = sum(f["ok"] for f in findings)
    return {
        "status": trade.status,
        "findings": findings,
        "score": Decimal(good) / len(findings),
        "exit_kind": exit_kind,
    }


def build(db: Session, thesis: TradeThesis) -> dict[str, Any]:
    if thesis.snapshot is None:
        raise ValidationError("not_committed", "only committed decisions can be replayed")
    snap = thesis.snapshot
    content = snap.content
    trade = db.scalar(select(Trade).where(Trade.thesis_id == thesis.id).order_by(Trade.opened_at).limit(1))
    execution = _execution(content["plan"], trade)
    closed = trade is not None and trade.net_pnl is not None
    assessment = content["assessment"]
    decision_good = Decimal(assessment["score"]) >= Decimal("0.75") and assessment["blockers"] == 0
    outcome: dict[str, Any] = {"status": "none" if trade is None else trade.status}
    if closed and trade is not None:
        outcome |= {
            "net_pnl": trade.net_pnl, "currency": trade.quote_currency, "r_multiple": trade.r_multiple, "fees": trade.fees,
            "exit_price": trade.exit_price, "mae_r": trade.mae_r, "mfe_r": trade.mfe_r, "profitable": (trade.net_pnl or ZERO) > 0,
        }  # fmt: skip
    review = db.scalar(select(ReplaySession).where(ReplaySession.thesis_id == thesis.id))
    limitations = list(content["limitations"])
    if not content["market"]["candles"]:
        limitations.append("no_market_snapshot")
    return dict(
        jsonable(
            {
                "id": thesis.id, "status": thesis.status, "decided_at": snap.decided_at, "content": content,
                "integrity": {"hash": snap.content_hash, "verified": content_hash(content) == snap.content_hash},
                "events": _events(db, thesis), "after": _after(db, thesis), "trade_id": trade.id if trade else None,
                "analysis": {
                    "decision": {"score": assessment["score"], "blockers": assessment["blockers"], "warnings": assessment["warnings"],
                                 "good": decision_good, "acknowledged": content["acknowledged_blockers"]},
                    "execution": execution,
                    "outcome": outcome,
                    "quadrant": None if not closed or trade is None
                    else f"{'good' if decision_good else 'weak'}_decision_{'gain' if (trade.net_pnl or ZERO) > 0 else 'loss'}",
                },
                "review": {"decision_rating": review.decision_rating, "execution_rating": review.execution_rating, "lessons": review.lessons,
                           "updated_at": review.updated_at} if review else None,
                "limitations": sorted(set(limitations)),
            }
        )
    )  # fmt: skip


def save_review(db: Session, user_id: uuid.UUID, thesis: TradeThesis, data: dict[str, Any]) -> None:
    if thesis.snapshot is None:
        raise ValidationError("not_committed", "only committed decisions can be replayed")
    row = db.scalar(select(ReplaySession).where(ReplaySession.thesis_id == thesis.id))
    if row is None:
        db.add(ReplaySession(thesis_id=thesis.id, user_id=user_id, **data))
    else:
        for key, value in data.items():
            setattr(row, key, value)
    db.add(DecisionEvent(thesis_id=thesis.id, kind="reviewed", detail=jsonable(data)))
    db.flush()
