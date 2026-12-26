from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter
from pydantic import Field
from sqlalchemy import func, select

from backend.api.deps import CurrentUser, Db
from backend.core.errors import NotFoundError
from backend.core.schemas import In, Ok, Out
from backend.modules.ai_research import service
from backend.modules.ai_research.models import AiUsage, Report, ResearchSession
from backend.modules.market_data.router import Timeframe

router = APIRouter(prefix="/research", tags=["ai research"])
reports_router = APIRouter(prefix="/reports", tags=["reports"])
Workflow = Literal[
    "market_research",
    "risk_explanation",
    "journal_analysis",
    "strategy_review",
    "report_generation",
    "learning_assistant",
    "indicator_explanation",
    "historical_comparison",
    "portfolio_review",
    "macro_overview",
]


class AskIn(In):
    workflow: Workflow
    question: str = Field(min_length=1, max_length=2000)
    instrument_id: uuid.UUID | None = None
    strategy_id: uuid.UUID | None = None
    timeframe: Timeframe = "1d"
    use_ai: bool = True
    session_id: uuid.UUID | None = None


class CitationOut(Out):
    key: str
    category: str
    source: str
    as_of: datetime | None
    fact: dict[str, Any]


class MessageOut(Out):
    id: uuid.UUID
    created_at: datetime
    role: str
    engine: str
    prompt_version: str | None
    content: dict[str, Any]
    citations: list[CitationOut]


class SessionSummary(Out):
    id: uuid.UUID
    title: str
    workflow: str
    created_at: datetime
    updated_at: datetime


class SessionDetail(SessionSummary):
    messages: list[MessageOut]


class ReportIn(In):
    kind: Literal["performance", "risk", "full"]
    title: str = Field(min_length=1, max_length=160)
    use_ai: bool = False


class ReportOut(Out):
    id: uuid.UUID
    created_at: datetime
    kind: str
    title: str
    content: dict[str, Any]


@router.get("/status")
def status(user: CurrentUser) -> dict[str, Any]:
    return service.status(user)


@router.get("/usage")
def usage(user: CurrentUser, db: Db) -> list[dict[str, Any]]:
    rows = db.execute(
        select(
            AiUsage.engine,
            AiUsage.status,
            func.count(),
            func.sum(AiUsage.input_tokens),
            func.sum(AiUsage.output_tokens),
            func.sum(AiUsage.cost_usd),
        )
        .where(AiUsage.user_id == user.id)
        .group_by(AiUsage.engine, AiUsage.status)
    )
    return [
        {"engine": e, "status": s, "requests": n, "input_tokens": i, "output_tokens": o, "cost_usd": str(c)}
        for e, s, n, i, o, c in rows
    ]


@router.get("/sessions")
def list_sessions(user: CurrentUser, db: Db) -> list[SessionSummary]:
    rows = db.scalars(
        select(ResearchSession)
        .where(ResearchSession.user_id == user.id)
        .order_by(ResearchSession.updated_at.desc())
        .limit(100)
    )
    return [SessionSummary.model_validate(r) for r in rows]


@router.post("/ask", status_code=201)
def ask(body: AskIn, user: CurrentUser, db: Db) -> SessionDetail:
    session = service.get_session(db, user.id, body.session_id) if body.session_id else None
    result = service.research(
        db, user, body.workflow, body.question, instrument_id=body.instrument_id, strategy_id=body.strategy_id,
        timeframe=body.timeframe, use_ai=body.use_ai,
    )  # fmt: skip
    if session is None:
        session = ResearchSession(
            user_id=user.id, title=body.question[:160], workflow=body.workflow, messages=[]
        )
        db.add(session)
        db.flush()
    service.add_exchange(db, session, result)
    return SessionDetail.model_validate(session)


@router.get("/sessions/{session_id}")
def get_session(session_id: uuid.UUID, user: CurrentUser, db: Db) -> SessionDetail:
    return SessionDetail.model_validate(service.get_session(db, user.id, session_id))


@router.delete("/sessions/{session_id}")
def delete_session(session_id: uuid.UUID, user: CurrentUser, db: Db) -> Ok:
    db.delete(service.get_session(db, user.id, session_id))
    return Ok()


@reports_router.get("")
def list_reports(user: CurrentUser, db: Db) -> list[ReportOut]:
    rows = db.scalars(
        select(Report).where(Report.user_id == user.id).order_by(Report.created_at.desc()).limit(100)
    )
    return [ReportOut.model_validate(r) for r in rows]


@reports_router.post("", status_code=201)
def create_report(body: ReportIn, user: CurrentUser, db: Db) -> ReportOut:
    return ReportOut.model_validate(service.create_report(db, user, body.kind, body.title, body.use_ai))


def _report(db: Db, user_id: uuid.UUID, report_id: uuid.UUID) -> Report:
    row = db.scalar(select(Report).where(Report.id == report_id, Report.user_id == user_id))
    if row is None:
        raise NotFoundError("report")
    return row


@reports_router.get("/{report_id}")
def get_report(report_id: uuid.UUID, user: CurrentUser, db: Db) -> ReportOut:
    return ReportOut.model_validate(_report(db, user.id, report_id))


@reports_router.delete("/{report_id}")
def delete_report(report_id: uuid.UUID, user: CurrentUser, db: Db) -> Ok:
    db.delete(_report(db, user.id, report_id))
    return Ok()
