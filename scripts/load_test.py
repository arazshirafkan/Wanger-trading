"""Simulates many people using the site at once and reports response times.

Point it only at your own test installation, started with WANGER_RATE_LIMIT_ENABLED=false:
    python scripts/load_test.py http://localhost:8100 --users 50 --seconds 30
It creates throwaway accounts there.
"""

from __future__ import annotations

import argparse
import asyncio
import random
import statistics
import time
import uuid
from collections import defaultdict

import httpx

READS = ["/overview", "/journal/trades", "/performance", "/decisions", "/paper/accounts", "/portfolios"]


async def person(base: str, until: float, times: dict[str, list[float]], errors: dict[str, int]) -> None:
    await asyncio.sleep(random.uniform(0, 10))  # people do not all arrive in the same instant
    async with httpx.AsyncClient(base_url=f"{base}/api/v1", timeout=60) as http:
        r = await http.post(
            "/auth/register",
            json={
                "email": f"load-{uuid.uuid4().hex}@example.com",
                "password": "correct-horse-9",
                "display_name": "L",
            },
        )
        r.raise_for_status()
        http.headers["x-csrf-token"] = r.json()["csrf_token"]
        btc = next(i["id"] for i in (await http.get("/instruments")).json() if i["symbol"] == "BTC-USD")

        async def call(method: str, path: str, **kw: object) -> None:
            started = time.perf_counter()
            try:
                response = await http.request(method, path, **kw)  # type: ignore[arg-type]
                ok = response.is_success
            except httpx.HTTPError:
                ok = False
            times[f"{method} {path}"].append((time.perf_counter() - started) * 1000)
            if not ok:
                errors[f"{method} {path}"] += 1

        while time.monotonic() < until:
            if random.random() < 0.15:
                body = {
                    "instrument_id": btc, "direction": "long", "quantity": "0.1", "entry_price": "50000",
                    "exit_price": str(random.randint(48000, 53000)), "stop_loss": "49000",
                    "opened_at": "2026-03-02T10:00:00Z", "closed_at": "2026-03-03T10:00:00Z",
                }  # fmt: skip
                await call("POST", "/journal/trades", json=body)
            else:
                await call("GET", random.choice(READS))
            await asyncio.sleep(random.uniform(0.5, 1.5))


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("url")
    parser.add_argument("--users", type=int, default=50)
    parser.add_argument("--seconds", type=int, default=30)
    a = parser.parse_args()
    times: dict[str, list[float]] = defaultdict(list)
    errors: dict[str, int] = defaultdict(int)
    until = time.monotonic() + 10 + a.seconds
    await asyncio.gather(*(person(a.url, until, times, errors) for _ in range(a.users)))
    everything = sorted(t for v in times.values() for t in v)
    print(
        f"{a.users} users, {len(everything)} requests, {len(everything) / (a.seconds + 10):.0f}/s, {sum(errors.values())} errors"
    )
    for name, values in [("all", everything), *sorted(times.items())]:
        q = statistics.quantiles(values, n=100)
        print(f"{name:26} median {q[49]:6.0f} ms   95 % under {q[94]:6.0f} ms   {errors.get(name, 0)} errors")


if __name__ == "__main__":
    asyncio.run(main())
