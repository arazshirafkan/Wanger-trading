"""Whole application for browser tests: API, built web app and worker, on a throwaway database.

Uses the deterministic TEST-ONLY market of ``fixture_provider``. Start it with
``python -m tests.e2e_server`` after ``npm run build`` in apps/web.
"""

from __future__ import annotations

import os
import re
import signal
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASE_URL = os.environ.get(
    "WANGER_TEST_DATABASE_URL", "postgresql+psycopg://wanger:wanger@localhost:5432/wanger_test"
)
PORT = os.environ.get("WANGER_E2E_PORT", "8100")
os.environ.update(
    WANGER_ENV="test",
    WANGER_DATABASE_URL=f"{BASE_URL}_e2e",
    WANGER_REDIS_URL="",
    WANGER_MARKET_DATA_FIXTURE="true",
    WANGER_STATIC_DIR=str(ROOT / "apps/web/dist"),
    WANGER_PUBLIC_URL=f"http://localhost:{PORT}",
    WANGER_ALLOWED_ORIGINS=f'["http://localhost:{PORT}"]',
    WANGER_UPLOAD_DIR=tempfile.mkdtemp(prefix="wanger-e2e-"),
    WANGER_WORKER_POLL_SECONDS="0.2",
    WANGER_PAPER_POLL_SECONDS="1",
    WANGER_LOG_LEVEL="WARNING",
    # Every browser shares one address here; the limits themselves are covered by tests/security.
    WANGER_RATE_LIMIT_ENABLED="false",
)


def main() -> None:
    import uvicorn
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine, text

    from backend.core.db import session_factory
    from backend.modules.instruments.seed import seed

    name = os.environ["WANGER_DATABASE_URL"].rsplit("/", 1)[1]
    assert re.fullmatch(r"\w*test\w*", name), "refusing to recreate a database that is not a test database"
    admin = create_engine(BASE_URL, isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        c.execute(text(f'CREATE DATABASE "{name}"'))
    admin.dispose()
    command.upgrade(Config(str(ROOT / "alembic.ini")), "head")
    with session_factory().begin() as db:
        seed(db)
    # uvicorn repeats the signal after its own shutdown; without a handler that would skip the clean-up below.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    worker = subprocess.Popen([sys.executable, "-m", "backend.workers.main"], cwd=ROOT)
    try:
        uvicorn.run("backend.api.main:app", port=int(PORT), log_level="warning")
    finally:
        worker.terminate()
        worker.wait(10)


if __name__ == "__main__":
    main()
