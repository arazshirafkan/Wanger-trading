"""FastAPI application factory."""

from __future__ import annotations

import logging
import re
import time
import uuid
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeout

from backend.api import health, metrics, overview
from backend.api.admission import Admission, BusyError
from backend.core.config import get_settings
from backend.core.errors import AppError
from backend.core.logging import error_tracker, request_id_var, setup_logging
from backend.modules.ai_research.router import reports_router
from backend.modules.ai_research.router import router as research_router
from backend.modules.alerts.router import router as alerts_router
from backend.modules.analysis.router import router as analysis_router
from backend.modules.backtesting.router import router as backtest_router
from backend.modules.charts.router import router as charts_router
from backend.modules.decisions.router import router as decisions_router
from backend.modules.identity.router import me_router
from backend.modules.identity.router import router as auth_router
from backend.modules.instruments.router import router as instruments_router
from backend.modules.journal.router import router as journal_router
from backend.modules.learning.router import router as learning_router
from backend.modules.market_data.router import router as market_router
from backend.modules.market_regime.router import router as regime_router
from backend.modules.notifications.router import router as notifications_router
from backend.modules.paper_trading.router import router as paper_router
from backend.modules.performance.router import router as performance_router
from backend.modules.portfolio.router import router as portfolio_router
from backend.modules.replay.router import router as replay_router
from backend.modules.risk.router import router as risk_router
from backend.modules.strategies.router import router as strategies_router
from backend.modules.watchlists.router import router as watchlists_router
from backend.modules.watchlists.router import scanner_router

log = logging.getLogger("wanger.http")
API = "/api/v1"
SLOW_PATHS = {f"{API}/research/ask", f"{API}/reports"}
ROUTERS = (
    auth_router, me_router, overview.router, instruments_router, market_router, regime_router, analysis_router, watchlists_router, scanner_router, alerts_router, charts_router, decisions_router, risk_router,
    journal_router, performance_router, strategies_router, backtest_router, paper_router, portfolio_router, research_router,
    reports_router, replay_router, learning_router, notifications_router, health.ops_router,
)  # fmt: skip
CSP = (
    "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; font-src 'self' data:; "
    "connect-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'"
)


def _error(status: int, code: str, message: str, **extra: Any) -> JSONResponse:
    body = {
        "code": code,
        "message": message,
        "field": None,
        "params": {},
        "request_id": request_id_var.get(),
        **extra,
    }
    return JSONResponse({"error": body}, status_code=status)


def create_app() -> FastAPI:
    settings = get_settings()
    setup_logging(settings.log_level)
    docs = not settings.is_production
    app = FastAPI(
        title="Wanger Trading API",
        version=settings.version,
        openapi_url=f"{API}/openapi.json" if docs else None,
        docs_url=f"{API}/docs" if docs else None,
        redoc_url=None,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["content-type", "x-csrf-token"],
        expose_headers=["x-request-id"],
    )

    admission = Admission()

    async def handle(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        path = request.url.path
        if not path.startswith(API):
            return await call_next(request)
        try:
            async with admission.enter(slow=request.method == "POST" and path in SLOW_PATHS):
                return await call_next(request)
        except BusyError:
            log.warning("turned away: too many requests at once", extra={"path": path})
            response = _error(503, "server_busy", "too many people at once, try again shortly")
            response.headers["retry-after"] = "5"
            return response

    @app.middleware("http")
    async def envelope(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        """Request id, body-size limit, security headers, access log and the last-resort error handler."""
        supplied = request.headers.get("x-request-id", "")
        rid = supplied if re.fullmatch(r"[A-Za-z0-9-]{8,64}", supplied) else uuid.uuid4().hex
        token, started = request_id_var.set(rid), time.monotonic()
        try:
            length = request.headers.get("content-length")
            if request.method in ("POST", "PUT", "PATCH", "DELETE"):
                if length is None and "transfer-encoding" in request.headers:
                    response: Response = _error(411, "length_required", "content-length is required")
                elif length is not None and (
                    not length.isdigit() or int(length) > settings.max_request_bytes
                ):
                    response = _error(413, "request_too_large", "request body is too large")
                else:
                    response = await handle(request, call_next)
            else:
                response = await handle(request, call_next)
        except Exception as exc:
            error_tracker.capture(exc, path=request.url.path, method=request.method)
            response = _error(500, "internal_error", "something went wrong")
        headers = response.headers
        headers["x-request-id"] = rid
        headers["x-content-type-options"] = "nosniff"
        headers["referrer-policy"] = "strict-origin-when-cross-origin"
        headers["permissions-policy"] = "camera=(), microphone=(), geolocation=()"
        headers["cross-origin-opener-policy"] = "same-origin"
        if not request.url.path.startswith(f"{API}/docs"):
            headers.setdefault("content-security-policy", CSP)
        if settings.is_production:
            headers["strict-transport-security"] = "max-age=31536000"
        if request.url.path.startswith(API):
            headers.setdefault("cache-control", "no-store")
        seconds = time.monotonic() - started
        ms = int(seconds * 1000)
        matched = getattr(request.scope.get("route"), "path", None)
        metrics.requests.observe(request.method, matched or "unmatched", response.status_code, seconds)
        route = matched or request.url.path
        log.info(
            "request",
            extra={"method": request.method, "route": route, "status": response.status_code, "ms": ms},
        )
        request_id_var.reset(token)
        return response

    @app.exception_handler(AppError)
    async def app_error(_: Request, exc: AppError) -> JSONResponse:
        return _error(exc.status, exc.code, exc.message, field=exc.field, params=exc.params)

    @app.exception_handler(RequestValidationError)
    async def invalid(_: Request, exc: RequestValidationError) -> JSONResponse:
        # Never echo submitted values back: they may contain a password.
        details = [
            {"field": ".".join(str(p) for p in e["loc"][1:]), "type": e["type"], "message": e["msg"]}
            for e in exc.errors()
        ]
        return _error(
            422,
            "invalid_request",
            "the request is invalid",
            field=details[0]["field"] if details else None,
            details=details[:20],
        )

    @app.exception_handler(IntegrityError)
    async def conflict(_: Request, exc: IntegrityError) -> JSONResponse:
        log.warning(
            "integrity error",
            extra={"constraint": getattr(getattr(exc.orig, "diag", None), "constraint_name", None)},
        )
        return _error(409, "conflict", "the change conflicts with existing data")

    @app.exception_handler(OperationalError)
    @app.exception_handler(PoolTimeout)
    async def db_down(_: Request, exc: Exception) -> JSONResponse:
        log.error("database unavailable", exc_info=exc)
        return _error(503, "database_unavailable", "the service is temporarily unavailable")

    app.include_router(health.router)
    app.include_router(metrics.router)
    for router in ROUTERS:
        app.include_router(router, prefix=API)

    if settings.static_dir:
        _serve_spa(app, settings.static_dir)
    return app


def _serve_spa(app: FastAPI, root: Path) -> None:
    """Single-container mode: serve the built web app, with index.html for client-side routes."""
    root = root.resolve()
    index = root / "index.html"
    if not index.is_file():
        raise RuntimeError(f"WANGER_STATIC_DIR has no index.html: {root}")

    @app.api_route("/{path:path}", methods=["GET", "HEAD"], include_in_schema=False)
    def spa(path: str) -> Response:
        if path.startswith("api/"):
            return _error(404, "not_found", "not found")
        target = (root / path).resolve()
        found = bool(path) and target.is_relative_to(root) and target.is_file()
        if path.startswith("assets/") and not found:
            missing = _error(404, "not_found", "not found")  # part of an older release, not a page
            missing.headers["cache-control"] = "no-store"
            return missing
        if found:
            cache = "public, max-age=31536000, immutable" if path.startswith("assets/") else "no-cache"
            return FileResponse(target, headers={"cache-control": cache})
        return FileResponse(index, headers={"cache-control": "no-cache"})


app = create_app()
