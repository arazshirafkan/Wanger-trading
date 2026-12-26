"""Report figures and run comparison through the real queue."""

import pytest

from tests.helpers import rules_strategy


@pytest.fixture
def runs(api, run_jobs):
    v = api.post("/strategies", rules_strategy())
    version = (v.get("versions") or [v["latest_version"]])[0]["id"]
    body = {"version_id": version, "instrument_id": api.instrument("BTC-USD"), "timeframe": "1d"}
    window = {"range_start": "2024-01-01T00:00:00Z", "range_end": "2025-12-31T00:00:00Z"}
    ids = [
        api.post("/backtests", body | window | {"config": {"fee_rate": fee}})["id"] for fee in (0.001, 0.02)
    ]
    ids.append(api.post("/backtests", body | window | {"instrument_id": api.instrument("ETH-USD")})["id"])
    run_jobs()
    return ids


def test_report(api, runs):
    r = api.get(f"/backtests/{runs[0]}")
    assert r["status"] == "succeeded", r["error"]
    full = r["metrics"]["full"]
    assert {
        "calmar",
        "recovery_factor",
        "average_win",
        "average_loss",
        "total_fees",
        "total_slippage",
        "longest_drawdown_bars",
    } <= set(full)
    months = r["diagnostics"]["monthly_returns"]
    total = 1.0
    for _, _, x in months:
        total *= 1 + x
    assert len(months) == 24 and total - 1 == pytest.approx(full["total_return"], abs=1e-6)
    assert min(p[3] for p in r["equity"]) == pytest.approx(-full["max_drawdown"], abs=1e-6)
    tuned = r["diagnostics"]["optimisation"]
    assert (
        len(tuned["rows"]) == r["diagnostics"]["trials"] and "survivorship" in r["diagnostics"]["limitations"]
    )


def test_compare(api, make_user, runs):
    q = lambda *ids: "/backtests/compare?" + "&".join(f"ids={i}" for i in ids)  # noqa: E731
    r = api.get(q(*runs[:2]))
    assert r["differences"] == ["fee_rate"] and len(r["runs"]) == 2 and r["runs"][0]["curve"]
    assert "instrument_id" in api.get(q(*runs))["differences"]
    api.error("GET", q(runs[0], runs[0]), "not_comparable", 422)
    make_user().error("GET", q(*runs[:2]), "not_found", 404)
