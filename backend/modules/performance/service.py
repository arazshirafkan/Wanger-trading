from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session, lazyload

from backend.modules.identity.models import User
from backend.modules.journal.models import Trade
from backend.modules.journal.service import trade_query
from backend.modules.paper_trading.models import PaperAccount
from backend.modules.paper_trading.service import value_account
from backend.modules.performance import domain
from backend.modules.risk.models import RiskProfile

DIMENSIONS = (
    "instrument",
    "asset_class",
    "strategy",
    "setup",
    "timeframe",
    "session",
    "regime",
    "direction",
    "source",
    "weekday",
    "emotion",
    "compliance",
)


def closed_trade(t: Trade, tz: ZoneInfo) -> domain.ClosedTrade:
    assert t.net_pnl is not None and t.fx_rate is not None and t.closed_at is not None
    dims = {
        "instrument": t.instrument.symbol, "asset_class": t.instrument.asset_class, "strategy": t.strategy.name if t.strategy else None,
        "setup": t.setup, "timeframe": t.timeframe, "session": domain.trading_session(t.opened_at), "regime": t.regime,
        "direction": t.direction, "source": t.source, "weekday": t.opened_at.astimezone(tz).strftime("%A").lower(), "emotion": t.emotion,
        "compliance": None if t.rule_compliant is None else "compliant" if t.rule_compliant else "violated",
    }  # fmt: skip
    return domain.ClosedTrade(
        id=str(t.id), net_pnl=t.net_pnl * t.fx_rate, opened_at=t.opened_at, closed_at=t.closed_at, r_multiple=t.r_multiple,
        mae_r=t.mae_r, mfe_r=t.mfe_r, fees=t.fees * t.fx_rate, dimensions={k: v for k, v in dims.items() if v},
    )  # fmt: skip


def load(db: Session, user: User, filters: dict[str, Any]) -> tuple[list[domain.ClosedTrade], dict[str, int]]:
    """Closed trades in base currency plus counts of what had to be left out."""
    unused = (lazyload(Trade.executions), lazyload(Trade.tags), lazyload(Trade.attachments))
    rows = list(db.scalars(trade_query(user.id, {**filters, "status": "closed"}).options(*unused)))
    usable = [t for t in rows if t.fx_rate is not None and t.base_currency == user.base_currency]
    tz = ZoneInfo(user.timezone)
    missing = {
        "no_fx_rate": len(rows) - len(usable),
        "no_stop_loss": sum(t.r_multiple is None for t in usable),
        "no_excursions": sum(t.mae_r is None for t in usable),
        "no_strategy": sum(t.strategy_id is None for t in usable),
    }
    return [closed_trade(t, tz) for t in usable], missing


def starting_equity(db: Session, user: User) -> Decimal | None:
    row = db.scalar(select(RiskProfile).where(RiskProfile.user_id == user.id, RiskProfile.is_default))
    return row.account_equity if row and row.currency == user.base_currency else None


def open_summary(db: Session, user: User) -> dict[str, Any]:
    """Unrealised results are reported separately and never mixed into the statistics."""
    accounts = []
    for a in db.scalars(select(PaperAccount).where(PaperAccount.user_id == user.id, ~PaperAccount.archived)):
        v = value_account(db, a)
        if v.positions:
            accounts.append(
                {
                    "id": a.id,
                    "name": a.name,
                    "currency": a.currency,
                    "positions": len(v.positions),
                    "unrealised_pnl": v.unrealised,
                    "complete": v.complete,
                }
            )
    manual = db.scalar(
        select(func.count())
        .select_from(Trade)
        .where(Trade.user_id == user.id, Trade.status == "open", Trade.source != "paper")
    )
    return {"paper_accounts": accounts, "open_manual_trades": manual or 0}


def report(db: Session, user: User, filters: dict[str, Any], equity: Decimal | None) -> dict[str, Any]:
    trades, missing = load(db, user, filters)
    initial = equity or starting_equity(db, user)
    summary = domain.summarise(trades, initial, ZoneInfo(user.timezone))
    rs = [float(t.r_multiple) for t in trades if t.r_multiple is not None]
    return {
        **summary,
        "currency": user.base_currency,
        "starting_equity": initial,
        "missing": missing,
        "groups": {d: domain.group_by(trades, d) for d in DIMENSIONS},
        "r_multiples": rs,
        "minimums": {
            "trades": domain.MIN_TRADES,
            "ratio_trades": domain.MIN_RATIO_TRADES,
            "days": domain.MIN_DAYS,
        },
        "open": open_summary(db, user),
    }


def compare_strategies(db: Session, user: User, ids: list[uuid.UUID]) -> list[dict[str, Any]]:
    initial = starting_equity(db, user)
    out = []
    for strategy_id in ids:
        trades, _ = load(db, user, {"strategy_id": strategy_id})
        s = domain.summarise(trades, initial, ZoneInfo(user.timezone))
        out.append(
            {
                "strategy_id": strategy_id,
                "sample_size": s["sample_size"],
                "win_rate_ci": s["win_rate_ci"],
                "metrics": s["metrics"],
            }
        )
    return out
