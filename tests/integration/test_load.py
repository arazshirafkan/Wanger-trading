"""Many requests at once must queue, not lock up."""

import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

pytestmark = pytest.mark.integration


def test_a_crowd_does_not_lock_the_server(database):
    """Fails with timeouts if threads can all end up waiting for connections (see api/admission.py)."""
    from backend.api.main import app

    with TestClient(app, raise_server_exceptions=False) as client:
        body = {"email": "crowd@example.com", "password": "correct-horse-9", "display_name": "x"}
        assert client.post("/api/v1/auth/register", json=body).status_code == 201
        started = time.monotonic()
        with ThreadPoolExecutor(150) as pool:
            codes = list(pool.map(lambda _: client.get("/api/v1/journal/trades").status_code, range(600)))
        assert set(codes) == {200}
        assert time.monotonic() - started < 15
