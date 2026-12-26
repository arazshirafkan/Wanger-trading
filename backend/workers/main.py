"""Background worker: ``python -m backend.workers.main``.

Runs durable jobs from PostgreSQL and periodic tasks. Several workers can run at once: jobs are
claimed with SKIP LOCKED and periodic work takes a PostgreSQL advisory lock.
"""

from __future__ import annotations

import logging
import os
import signal
import socket
import threading
import time
import uuid
from collections.abc import Callable
from datetime import timedelta
from typing import Any

from sqlalchemy import delete, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from backend import models  # noqa: F401 - registers every table
from backend.core.clock import utcnow
from backend.core.config import get_settings
from backend.core.db import session_factory
from backend.core.logging import error_tracker, request_id_var, setup_logging
from backend.core.platform_models import Job, WorkerHeartbeat
from backend.modules.alerts import service as alerts
from backend.modules.backtesting import service as backtests
from backend.modules.identity.models import EmailToken, User, UserSession
from backend.modules.identity.recovery import send_link
from backend.modules.journal import service as journal
from backend.modules.journal.models import ImportBatch
from backend.modules.learning import service as learning
from backend.modules.market_data.service import prune
from backend.modules.paper_trading.models import PaperAccount
from backend.modules.paper_trading.service import (
    holdings,
    record_equity,
    run_engine,
    thin_equity,
    value_account,
)
from backend.modules.portfolio.models import Portfolio
from backend.modules.portfolio.service import record_valuation, value_portfolio
from backend.modules.risk.domain import exposure
from backend.modules.risk.models import ExposureSnapshot
from backend.modules.watchlists import scanner

log = logging.getLogger("wanger.worker")
JOB_TIMEOUT = timedelta(minutes=15)


def _user_job(fn: Callable[[Session, User], Any]) -> Callable[[Session, dict[str, Any]], None]:
    def run(db: Session, payload: dict[str, Any]) -> None:
        if user := db.get(User, uuid.UUID(payload["user_id"])):
            fn(db, user)

    return run


HANDLERS: dict[str, Callable[[Session, dict[str, Any]], None]] = {
    "backtest": lambda db, p: backtests.execute(db, uuid.UUID(p["run_id"])),
    "trade_enrich": lambda db, p: journal.enrich_trade(db, uuid.UUID(p["trade_id"])),
    "learning_refresh": _user_job(learning.refresh),
    "send_link": lambda db, p: send_link(db, uuid.UUID(p["user_id"]), p["purpose"]),
    "alert_email": lambda db, p: alerts.send_email(db, uuid.UUID(p["event_id"])),
    "rebase_trades": _user_job(journal.rebase_trades),
}


def run_next_job() -> bool:
    """Claim and run one job. Returns False when the queue is empty."""
    factory = session_factory()
    with factory.begin() as db:
        job = db.scalar(
            select(Job)
            .where(Job.status == "queued", Job.run_at <= utcnow())
            .order_by(Job.run_at)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        if job is None:
            return False
        job.status, job.started_at, job.attempts = "running", utcnow(), job.attempts + 1
        job_id, kind, payload, attempt, limit = (
            job.id,
            job.kind,
            dict(job.payload),
            job.attempts,
            job.max_attempts,
        )
    token = request_id_var.set(f"job-{job_id}")
    started = time.monotonic()
    values: dict[str, Any]
    try:
        with factory() as db:
            HANDLERS[kind](db, payload)
            db.commit()
        values = {"status": "succeeded", "error": None}
    except Exception as exc:
        error_tracker.capture(exc, job=kind, attempt=attempt)
        retry = attempt < limit
        values = {
            "status": "queued" if retry else "failed",
            "error": f"{type(exc).__name__}: {exc}"[:1000],
            "run_at": utcnow() + timedelta(seconds=10 * 4**attempt),
        }
    with factory.begin() as db:
        db.execute(update(Job).where(Job.id == job_id).values(finished_at=utcnow(), **values))
    log.info(
        "job finished",
        extra={"job": kind, "status": values["status"], "ms": int((time.monotonic() - started) * 1000)},
    )
    request_id_var.reset(token)
    return True


def requeue_abandoned() -> None:
    """Jobs whose worker died are returned to the queue."""
    with session_factory().begin() as db:
        db.execute(
            update(Job)
            .where(Job.status == "running", Job.started_at < utcnow() - JOB_TIMEOUT)
            .values(status="queued", run_at=utcnow())
        )


def paper_tick() -> None:
    result = run_engine(session_factory())
    if result["evaluated"]:
        log.info("paper engine", extra=result)


def alert_tick() -> None:
    result = alerts.run_round(session_factory())
    if result["fired"] or result["failed"]:
        log.info("alerts", extra=result)


def scan_tick() -> None:
    for timeframe in scanner.SCANNED:
        result = scanner.refresh(timeframe)
        if result["due"]:
            log.info("scanner", extra={"timeframe": timeframe, **result})


def equity_tick() -> None:
    factory = session_factory()
    with factory() as db:
        accounts = list(db.scalars(select(PaperAccount.id).where(~PaperAccount.archived)))
    for account_id in accounts:
        try:
            with factory.begin() as db:
                account = db.scalar(
                    select(PaperAccount)
                    .where(PaperAccount.id == account_id)
                    .with_for_update(skip_locked=True)
                )
                if account is not None:
                    record_equity(db, account)
        except Exception as exc:
            error_tracker.capture(exc, task="paper_equity")


def snapshot_valuations() -> None:
    """Daily portfolio values and exposure history."""
    factory = session_factory()
    with factory() as db:
        folios = list(db.scalars(select(Portfolio.id)))
        accounts = list(db.scalars(select(PaperAccount.id).where(~PaperAccount.archived)))
    for portfolio_id in folios:
        try:
            with factory.begin() as db:
                if p := db.get(Portfolio, portfolio_id):
                    record_valuation(db, p, value_portfolio(db, p))
        except Exception as exc:
            error_tracker.capture(exc, task="portfolio_valuation")
    for account_id in accounts:
        try:
            with factory.begin() as db:
                account = db.get(PaperAccount, account_id)
                if account is None:
                    continue
                v = value_account(db, account)
                if v.complete and v.positions:
                    e = exposure(holdings(v), v.equity)
                    detail = {"by_instrument": {s.key: str(s.share) for s in e.by_instrument}}
                    db.add(
                        ExposureSnapshot(
                            user_id=account.user_id, scope="paper", scope_id=account.id, currency=account.currency, gross=e.gross,
                            net=e.net, equity=v.equity, detail=detail,
                        )
                    )  # fmt: skip
        except Exception as exc:
            error_tracker.capture(exc, task="exposure_snapshot")


def cleanup() -> None:
    """Retention rules (docs/DATABASE_SCHEMA.md)."""
    now = utcnow()
    with session_factory().begin() as db:
        db.execute(delete(UserSession).where(UserSession.expires_at < now))
        db.execute(delete(EmailToken).where(EmailToken.expires_at < now))
        db.execute(
            delete(Job).where(
                Job.status.in_(("succeeded", "failed")), Job.finished_at < now - timedelta(days=14)
            )
        )
        db.execute(
            update(ImportBatch)
            .where(ImportBatch.status == "uploaded", ImportBatch.created_at < now - timedelta(days=1))
            .values(content=None, status="expired")
        )
        db.execute(delete(WorkerHeartbeat).where(WorkerHeartbeat.beat_at < now - timedelta(days=1)))
        prune(db)
        thin_equity(db)


def _locked(name: str, fn: Callable[[], None]) -> None:
    """Run ``fn`` only if no other worker is running the same task right now."""
    with session_factory()() as db:
        if not db.scalar(text("SELECT pg_try_advisory_lock(hashtext(:n))"), {"n": f"wanger:{name}"}):
            return
        try:
            fn()
        finally:
            db.execute(text("SELECT pg_advisory_unlock(hashtext(:n))"), {"n": f"wanger:{name}"})


def heartbeat(name: str) -> None:
    now = utcnow()
    with session_factory().begin() as db:
        db.execute(
            insert(WorkerHeartbeat).values(name=name, beat_at=now, detail={"pid": os.getpid()})
            .on_conflict_do_update(index_elements=["name"], set_={"beat_at": now})
        )  # fmt: skip


def main() -> None:
    settings = get_settings()
    setup_logging(settings.log_level)
    stop = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stop.set())
    name = f"{socket.gethostname()}-{os.getpid()}"

    # Heartbeats and order evaluation keep their own threads, so a long backtest cannot delay them.
    def every(seconds: float, task: str, fn: Callable[[], None]) -> threading.Thread:
        def loop() -> None:
            while not stop.is_set():
                try:
                    fn()
                except Exception as exc:
                    error_tracker.capture(exc, task=task)
                stop.wait(seconds)

        thread = threading.Thread(target=loop, name=task, daemon=True)
        thread.start()
        return thread

    threads = [
        every(20, "heartbeat", lambda: heartbeat(name)),
        every(settings.paper_poll_seconds, "paper", lambda: _locked("paper", paper_tick)),
        every(settings.alert_poll_seconds, "alerts", lambda: _locked("alerts", alert_tick)),
        every(60, "scanner", lambda: _locked("scanner", scan_tick)),
        every(900, "equity", lambda: _locked("equity", equity_tick)),
        every(3600, "valuations", lambda: _locked("valuations", snapshot_valuations)),
        every(3600, "cleanup", lambda: _locked("cleanup", cleanup)),
        every(60, "requeue", requeue_abandoned),
    ]
    log.info("worker started", extra={"worker": name})
    while not stop.is_set():
        try:
            busy = run_next_job()
        except Exception as exc:
            error_tracker.capture(exc, task="queue")
            busy = False
        if not busy:
            stop.wait(settings.worker_poll_seconds)
    for thread in threads:
        thread.join(timeout=10)
    log.info("worker stopped", extra={"worker": name})


if __name__ == "__main__":
    main()
