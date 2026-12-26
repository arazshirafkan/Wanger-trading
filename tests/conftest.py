"""Integration tests run against a real PostgreSQL built by the real migrations.

Each xdist worker gets its own database. Tests isolate themselves by using fresh users, which
also exercises multi-user isolation all the time.
"""

from __future__ import annotations

import os
import re
import tempfile
import uuid

BASE_URL = os.environ.get(
    "WANGER_TEST_DATABASE_URL", "postgresql+psycopg://wanger:wanger@localhost:5432/wanger_test"
)
WORKER = os.environ.get("PYTEST_XDIST_WORKER", "main")
TEST_URL = f"{BASE_URL}_{WORKER}"
os.environ.update(
    WANGER_ENV="test",
    WANGER_DATABASE_URL=TEST_URL,
    WANGER_MARKET_DATA_FIXTURE="true",
    WANGER_RATE_LIMIT_ENABLED="false",
    WANGER_REDIS_URL=os.environ.get("WANGER_TEST_REDIS_URL", ""),
    WANGER_UPLOAD_DIR=tempfile.mkdtemp(prefix="wanger-uploads-"),
    WANGER_SANDBOX_CPU_SECONDS="2",
    WANGER_LOG_LEVEL="ERROR",
)

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text, update


@pytest.fixture(scope="session")
def database():
    name = TEST_URL.rsplit("/", 1)[1]
    assert re.fullmatch(r"\w*test\w*", name), "refusing to recreate a database that is not a test database"
    admin = create_engine(BASE_URL, isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        c.execute(text(f'CREATE DATABASE "{name}"'))
    admin.dispose()
    command.upgrade(Config("alembic.ini"), "head")
    from backend.core.db import get_engine, session_factory
    from backend.modules.instruments.seed import seed

    with session_factory().begin() as db:
        seed(db)
    yield TEST_URL
    get_engine().dispose()


@pytest.fixture
def db(database):
    from backend.core.db import session_factory

    with session_factory()() as session:
        yield session
        session.rollback()


@pytest.fixture(autouse=True)
def _reset_fixture_market(request):
    from tests import fixture_provider

    fixture_provider.OVERRIDES.clear()
    fixture_provider.DOWN.clear()
    if "database" in request.fixturenames:
        from backend.modules.analysis.router import recent

        recent.clear()
    yield
    if "database" in request.fixturenames:
        # An outage staged by this test must not leave its source cooling down for the next one.
        from backend.core.db import session_factory
        from backend.modules.market_data.models import DataSource

        with session_factory().begin() as db:
            db.execute(update(DataSource).values(consecutive_failures=0))


class Api:
    """A signed-in user. ``req`` asserts the status, so a failure shows the error body."""

    def __init__(self, client, email: str, password: str) -> None:
        self.http, self.email, self.password = client, email, password
        r = client.post(
            "/api/v1/auth/register", json={"email": email, "password": password, "display_name": "Tester"}
        )
        assert r.status_code == 201, r.text
        self.user = r.json()["user"]
        client.headers["x-csrf-token"] = r.json()["csrf_token"]
        self._symbols: dict[str, dict] = {}

    def req(self, method: str, path: str, expect: int | None = None, **kw):
        r = self.http.request(method, "/api/v1" + path, **kw)
        if expect is None:
            assert r.status_code < 300, f"{method} {path} -> {r.status_code}: {r.text}"
        else:
            assert r.status_code == expect, f"{method} {path} -> {r.status_code}: {r.text}"
        return r.json() if "json" in r.headers.get("content-type", "") else r

    def get(self, path, expect=None, **kw):
        return self.req("GET", path, expect, **kw)

    def post(self, path, json=None, expect=None, **kw):
        return self.req("POST", path, expect, json=json, **kw)

    def error(self, method, path, code, status=None, **kw):
        r = self.http.request(method, "/api/v1" + path, **kw)
        assert r.status_code >= 400, r.text
        body = r.json()["error"]
        assert body["code"] == code, body
        if status:
            assert r.status_code == status
        return body

    def instrument(self, symbol: str) -> str:
        if not self._symbols:
            self._symbols = {i["symbol"]: i for i in self.get("/instruments")}
        return self._symbols[symbol]["id"]


@pytest.fixture
def make_user(database):
    from fastapi.testclient import TestClient

    from backend.api.main import app

    opened = []

    def make(password: str = "correct-horse-9") -> Api:
        client = TestClient(app, raise_server_exceptions=False)
        opened.append(client)
        return Api(client, f"user-{uuid.uuid4().hex[:12]}@example.com", password)

    yield make
    for c in opened:
        c.close()


@pytest.fixture
def api(make_user) -> Api:
    return make_user()


@pytest.fixture
def run_jobs(database):
    """Drain the job queue with the real worker code."""
    from backend.workers.main import run_next_job

    def drain(limit: int = 50) -> int:
        n = 0
        while n < limit and run_next_job():
            n += 1
        return n

    return drain
