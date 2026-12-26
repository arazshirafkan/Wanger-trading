"""Simulates many people using the site at once and reports response times.

Point it only at your own test installation, started with WANGER_RATE_LIMIT_ENABLED=false:
    python scripts/load_test.py http://localhost:8100 --users 50 --seconds 30
It creates throwaway accounts there. With --pid (the server's process) it also reports processor time and memory, and
with --database (postgresql://...) the connections PostgreSQL holds for that database.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import random
import statistics
import time
import uuid
from collections import defaultdict
from pathlib import Path

import httpx

READS = [
    "/overview", "/journal/trades", "/performance", "/decisions", "/paper/accounts", "/portfolios",
    "/watchlists", "/alerts", "/scanner?timeframe=1d", "/analysis/{btc}", "/market/{btc}/quote",
]  # fmt: skip


def usage(pid: int) -> tuple[float, float]:
    """Processor seconds so far and resident memory in MB of a process and its children (Linux)."""
    cpu = memory = 0.0
    waiting = [pid]
    while waiting:
        one = waiting.pop()
        try:
            stat = Path(f"/proc/{one}/stat").read_text().rsplit(")", 1)[1].split()
            waiting += map(int, Path(f"/proc/{one}/task/{one}/children").read_text().split())
        except OSError:
            continue
        cpu += (int(stat[11]) + int(stat[12])) / os.sysconf("SC_CLK_TCK")
        memory += int(stat[21]) * os.sysconf("SC_PAGE_SIZE") / 1e6
    return cpu, memory


async def watch(pid: int | None, database: str | None, until: float) -> str:
    """Sample the server once a second until the test ends."""
    import psycopg

    started, first, peak, connections, active = time.monotonic(), usage(pid) if pid else (0, 0), 0.0, 0, 0
    db = await psycopg.AsyncConnection.connect(database, autocommit=True) if database else None
    while time.monotonic() < until:
        if pid:
            peak = max(peak, usage(pid)[1])
        if db:
            row = await (
                await db.execute(
                    "SELECT count(*), count(*) FILTER (WHERE state <> 'idle') FROM pg_stat_activity"
                    " WHERE datname = current_database() AND pid <> pg_backend_pid()"
                )
            ).fetchone()
            connections, active = max(connections, row[0]), max(active, row[1])  # type: ignore[index]
        await asyncio.sleep(1)
    parts = []
    if pid:
        cores = (usage(pid)[0] - first[0]) / (time.monotonic() - started)
        parts.append(f"server: {cores:.2f} processor cores on average, {peak:.0f} MB memory at most")
    if db:
        await db.close()
        parts.append(f"database: {connections} connections at most, {active} of them busy")
    return "; ".join(parts)


async def person(base: str, until: float, times: dict[str, list[float]], errors: dict[str, int]) -> None:
    await asyncio.sleep(random.uniform(0, 10))  # people do not all arrive in the same instant
    async with httpx.AsyncClient(base_url=f"{base}/api/v1", timeout=60) as http:
        who = {
            "email": f"load-{uuid.uuid4().hex}@example.com", "password": "correct-horse-9", "display_name": "L",
        }  # fmt: skip
        while (r := await http.post("/auth/register", json=who)).status_code == 503:
            times["POST /auth/register, turned away"].append(r.elapsed.total_seconds() * 1000)
            errors["POST /auth/register, turned away"] += 1
            if time.monotonic() > until:
                return
            await asyncio.sleep(5)
        r.raise_for_status()
        http.headers["x-csrf-token"] = r.json()["csrf_token"]
        btc = next(i["id"] for i in (await http.get("/instruments")).json() if i["symbol"] == "BTC-USD")

        async def call(method: str, path: str, name: str = "", **kw: object) -> None:
            started = time.perf_counter()
            try:
                response = await http.request(method, path, **kw)  # type: ignore[arg-type]
                ok = response.is_success
            except httpx.HTTPError:
                ok = False
            times[f"{method} {name or path}"].append((time.perf_counter() - started) * 1000)
            if not ok:
                errors[f"{method} {name or path}"] += 1

        while time.monotonic() < until:
            if random.random() < 0.15:
                body = {
                    "instrument_id": btc, "direction": "long", "quantity": "0.1", "entry_price": "50000",
                    "exit_price": str(random.randint(48000, 53000)), "stop_loss": "49000",
                    "opened_at": "2026-03-02T10:00:00Z", "closed_at": "2026-03-03T10:00:00Z",
                }  # fmt: skip
                await call("POST", "/journal/trades", json=body)
            else:
                name = random.choice(READS)
                await call("GET", name.replace("{btc}", btc), name)
            await asyncio.sleep(random.uniform(0.5, 1.5))


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("url")
    parser.add_argument("--users", type=int, default=50)
    parser.add_argument("--seconds", type=int, default=30)
    parser.add_argument("--pid", type=int)
    parser.add_argument("--database")
    a = parser.parse_args()
    times: dict[str, list[float]] = defaultdict(list)
    errors: dict[str, int] = defaultdict(int)
    until = time.monotonic() + 10 + a.seconds
    seen, *_ = await asyncio.gather(
        watch(a.pid, a.database, until), *(person(a.url, until, times, errors) for _ in range(a.users))
    )
    everything = sorted(t for v in times.values() for t in v)
    print(
        f"{a.users} users, {len(everything)} requests, {len(everything) / (a.seconds + 10):.0f}/s, {sum(errors.values())} errors"
    )
    for name, values in [("all", everything), *sorted(times.items())]:
        q = statistics.quantiles([*values, values[-1]], n=100)  # needs two values at least
        print(
            f"{name:30} median {q[49]:6.0f} ms   95 % under {q[94]:6.0f} ms   99 % under {q[98]:6.0f} ms   {errors.get(name, 0)} errors"
        )
    if seen:
        print(seen)


if __name__ == "__main__":
    asyncio.run(main())
