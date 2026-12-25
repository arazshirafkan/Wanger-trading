"""Home-screen aggregate. Every value comes from the same services the detail pages use."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from sqlalchemy import select

from backend.api.deps import CurrentUser, Db
from backend.core.money import jsonable
from backend.modules.decisions.models import TradeThesis
from backend.modules.decisions.router import DecisionOut
from backend.modules.journal.models import Trade
from backend.modules.journal.router import TradeOut
from backend.modules.learning.models import LearningInsight
from backend.modules.market_data.service import source_status
from backend.modules.paper_trading.models import PaperAccount
from backend.modules.paper_trading.service import value_account
from backend.modules.performance.service import report
from backend.modules.portfolio.models import Portfolio
from backend.modules.portfolio.service import value_portfolio
from backend.modules.risk.router import risk_status

router = APIRouter(prefix="/overview", tags=["overview"])


@router.get("")
def overview(user: CurrentUser, db: Db) -> dict[str, Any]:
    folios = []
    for p in db.scalars(select(Portfolio).where(Portfolio.user_id == user.id).order_by(Portfolio.created_at)):
        v = value_portfolio(db, p)
        folios.append(
            {
                "id": p.id,
                "name": p.name,
                "currency": p.currency,
                "value": v.value,
                "unrealised_pnl": v.unrealised_pnl,
                "complete": v.complete,
                "holdings": len(v.holdings),
            }
        )
    accounts = []
    for a in db.scalars(
        select(PaperAccount)
        .where(PaperAccount.user_id == user.id, ~PaperAccount.archived)
        .order_by(PaperAccount.created_at)
    ):
        va = value_account(db, a)
        accounts.append(
            {
                "id": a.id,
                "name": a.name,
                "currency": a.currency,
                "balance": va.balance,
                "equity": va.equity,
                "unrealised_pnl": va.unrealised,
                "complete": va.complete,
                "positions": len(va.positions),
            }
        )
    perf = report(db, user, {}, None)
    trades = db.scalars(
        select(Trade).where(Trade.user_id == user.id).order_by(Trade.opened_at.desc()).limit(6)
    )
    decisions = db.scalars(
        select(TradeThesis)
        .where(TradeThesis.user_id == user.id)
        .order_by(TradeThesis.created_at.desc())
        .limit(6)
    )
    insights = db.scalars(
        select(LearningInsight).where(LearningInsight.user_id == user.id, ~LearningInsight.dismissed).limit(3)
    )
    # The overview draws a small chart; a long history is thinned to every n-th point plus the last one.
    curve = perf["equity_curve"]
    step = len(curve) // 300 + 1
    perf["equity_curve"] = [p for i, p in enumerate(curve) if (len(curve) - 1 - i) % step == 0]
    result = {
        "portfolios": folios,
        "paper_accounts": accounts,
        "risk": risk_status(user, db),
        "performance": {
            k: perf[k]
            for k in ("sample_size", "metrics", "equity_curve", "currency", "starting_equity", "win_rate_ci")
        },
        "decisions": [DecisionOut.of(t) for t in decisions],
        "trades": [TradeOut.of(t) for t in trades],
        "insights": [
            {
                "id": i.id,
                "code": i.code,
                "severity": i.severity,
                "confidence": i.confidence,
                "params": i.params,
                "sample_size": i.sample_size,
            }
            for i in insights
        ],
        "sources": source_status(db),
    }
    return dict(jsonable(result))
