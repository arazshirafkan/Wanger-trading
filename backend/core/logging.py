"""Structured JSON logs with request ids. Sensitive keys are redacted."""

from __future__ import annotations

import json
import logging
import sys
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any, Protocol

request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)
_STD = set(logging.makeLogRecord({}).__dict__) | {"message", "asctime", "taskName"}
_SENSITIVE = ("password", "token", "secret", "authorization", "cookie", "api_key", "apikey")


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        entry: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        if rid := request_id_var.get():
            entry["request_id"] = rid
        for key, value in record.__dict__.items():
            if key not in _STD:
                entry[key] = "[redacted]" if any(s in key.lower() for s in _SENSITIVE) else value
        if record.exc_info:
            entry["exc"] = self.formatException(record.exc_info)
        return json.dumps(entry, default=str, ensure_ascii=False)


def setup_logging(level: str) -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level)
    for noisy in ("httpx", "httpcore", "uvicorn.access"):  # provider URLs may carry API keys
        logging.getLogger(noisy).setLevel(logging.WARNING)


class ErrorTracker(Protocol):
    """Port for Sentry/GlitchTip-style trackers. The default implementation is the structured log."""

    def capture(self, exc: BaseException, **context: Any) -> None: ...


class LogErrorTracker:
    def capture(self, exc: BaseException, **context: Any) -> None:
        logging.getLogger("wanger.errors").error("unhandled error", exc_info=exc, extra=context)


error_tracker: ErrorTracker = LogErrorTracker()
