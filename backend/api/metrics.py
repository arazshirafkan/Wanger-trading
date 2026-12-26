"""Counters for an outside monitor in the Prometheus text format.

Off unless ``WANGER_METRICS_TOKEN`` is set. Labels hold route templates only, never ids, addresses or user data.
"""

from __future__ import annotations

import hmac
import threading
from bisect import bisect_left
from collections import Counter

from fastapi import APIRouter, Request, Response
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError

from backend.core.clock import utcnow
from backend.core.config import get_settings
from backend.core.db import get_engine, session_factory
from backend.core.platform_models import Job, WorkerHeartbeat

BUCKETS = (0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0)
METHODS = {"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"}
router = APIRouter(include_in_schema=False)


class RequestMetrics:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._counts: Counter[tuple[str, str, int]] = Counter()
        self._buckets = [0] * (len(BUCKETS) + 1)
        self._seconds = 0.0

    def observe(self, method: str, route: str, status: int, seconds: float) -> None:
        method = method if method in METHODS else "OTHER"
        with self._lock:
            self._counts[method, route, status] += 1
            self._buckets[bisect_left(BUCKETS, seconds)] += 1
            self._seconds += seconds

    def lines(self) -> list[str]:
        with self._lock:
            counts, buckets, seconds = sorted(self._counts.items()), list(self._buckets), self._seconds
        out = ["# TYPE wanger_http_requests_total counter"]
        out += [
            f'wanger_http_requests_total{{method="{m}",route="{r}",status="{s}"}} {n}'
            for (m, r, s), n in counts
        ]
        out.append("# TYPE wanger_http_request_seconds histogram")
        total = 0
        for limit, n in zip((*map(str, BUCKETS), "+Inf"), buckets, strict=True):
            total += n
            out.append(f'wanger_http_request_seconds_bucket{{le="{limit}"}} {total}')
        return [
            *out,
            f"wanger_http_request_seconds_sum {seconds:.6f}",
            f"wanger_http_request_seconds_count {total}",
        ]


requests = RequestMetrics()


def _database_lines() -> list[str]:
    pool = get_engine().pool
    lines = ["# TYPE wanger_db_connections_in_use gauge", f"wanger_db_connections_in_use {pool.checkedout()}"]  # type: ignore[attr-defined]
    try:
        with session_factory()() as db:
            jobs = {s: n for s, n in db.execute(select(Job.status, func.count()).group_by(Job.status))}
            beat = db.scalar(select(func.max(WorkerHeartbeat.beat_at)))
    except SQLAlchemyError:
        return [*lines, "# TYPE wanger_database_up gauge", "wanger_database_up 0"]
    lines += ["# TYPE wanger_database_up gauge", "wanger_database_up 1", "# TYPE wanger_jobs gauge"]
    lines += [f'wanger_jobs{{status="{s}"}} {jobs.get(s, 0)}' for s in ("queued", "running", "failed")]
    if beat is not None:
        age = (utcnow() - beat).total_seconds()
        lines += ["# TYPE wanger_worker_heartbeat_age_seconds gauge", f"wanger_worker_heartbeat_age_seconds {age:.0f}"]  # fmt: skip
    return lines


@router.get("/metrics")
def metrics(request: Request) -> Response:
    token = get_settings().metrics_token
    given = request.headers.get("authorization", "")
    # Without a token, or with a wrong one, the page does not exist.
    if token is None or not hmac.compare_digest(given.encode(), f"Bearer {token.get_secret_value()}".encode()):  # fmt: skip
        return Response(status_code=404)
    lines = [*requests.lines(), *_database_lines()]
    return Response("\n".join(lines) + "\n", media_type="text/plain; version=0.0.4")
