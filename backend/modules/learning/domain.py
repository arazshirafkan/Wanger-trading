"""Behavioural pattern detection on the user's own trades.

Every detector states its sample, its method and the trades behind it. Wording is about trading
behaviour only; nothing here is a medical or psychological statement.
"""

from __future__ import annotations

import math
from bisect import bisect_right
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from statistics import NormalDist
from typing import Any

import numpy as np

MIN_TOTAL = 20
MIN_GROUP = 8
ALPHA = 0.05
_NORMAL = NormalDist()


@dataclass(frozen=True, slots=True)
class Observation:
    id: str
    opened_at: datetime
    closed_at: datetime
    net_pnl: Decimal
    r_multiple: float | None
    risk_fraction: float | None
    session: str
    strategy: str | None
    rule_violations: list[str] = field(default_factory=list)
    rules_checked: bool = False


@dataclass(frozen=True, slots=True)
class Insight:
    code: str
    severity: str
    sample_size: int
    p_value: float | None
    method: str
    params: dict[str, Any]
    evidence: list[str]

    @property
    def confidence(self) -> str:
        if self.p_value is None:
            return "descriptive"
        return (
            "high"
            if self.p_value < 0.01 and self.sample_size >= 50
            else "medium"
            if self.p_value < 0.02
            else "low"
        )


def permutation_test(a: Sequence[float], b: Sequence[float], *, runs: int = 5000, seed: int = 11) -> float:
    """Two-sided permutation test on the difference of means. No normality assumption.

    With more than 1000 values and at least 100 on each side the permutation distribution is practically
    normal with a known variance, so its closed form replaces the slow simulation.
    """
    x, y = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    pooled, observed = np.concatenate([x, y]), abs(x.mean() - y.mean())
    if len(pooled) > 1000 and min(len(x), len(y)) >= 100:
        spread = float(pooled.std(ddof=1)) * math.sqrt(1 / len(x) + 1 / len(y))
        return 1.0 if spread == 0 else max(2 * _NORMAL.cdf(-observed / spread), 1 / (runs + 1))
    rng = np.random.default_rng(seed)
    order = np.argsort(rng.random((runs, len(pooled))), axis=1)
    shuffled = pooled[order]
    diffs = np.abs(shuffled[:, : len(x)].mean(axis=1) - shuffled[:, len(x) :].mean(axis=1))
    return float((np.sum(diffs >= observed - 1e-12) + 1) / (runs + 1))


def _scored(obs: Sequence[Observation]) -> list[tuple[Observation, float]]:
    return [(o, o.r_multiple) for o in obs if o.r_multiple is not None]


def _violations(obs: Sequence[Observation]) -> list[Insight]:
    checked = [o for o in obs if o.rules_checked]
    out = []
    if len(checked) >= MIN_GROUP:
        counts: dict[str, list[str]] = {}
        for o in checked:
            for rule in o.rule_violations:
                counts.setdefault(rule, []).append(o.id)
        for rule, ids in counts.items():
            share = len(ids) / len(checked)
            if len(ids) >= 3 and share >= 0.15:
                out.append(
                    Insight("repeated_rule_violation", "high" if share >= 0.35 else "medium", len(checked), None,
                            "frequency", {"rule": rule, "count": len(ids), "share": round(share, 3)}, ids)
                )  # fmt: skip
        broke = [r for o, r in _scored(checked) if o.rule_violations]
        kept = [r for o, r in _scored(checked) if not o.rule_violations]
        if len(broke) >= MIN_GROUP and len(kept) >= MIN_GROUP:
            p = permutation_test(broke, kept)
            if p < ALPHA:
                worse = np.mean(broke) < np.mean(kept)
                out.append(
                    Insight("violations_cost" if worse else "violations_outperform", "high" if worse else "low",
                            len(broke) + len(kept), p, "permutation",
                            {"violating_r": round(float(np.mean(broke)), 3), "compliant_r": round(float(np.mean(kept)), 3)},
                            [o.id for o in checked if o.rule_violations])
                )  # fmt: skip
    return out


def _groups(obs: Sequence[Observation], attribute: str, code: str) -> list[Insight]:
    scored = _scored(obs)
    if len(scored) < MIN_TOTAL:
        return []
    groups: dict[str, list[tuple[Observation, float]]] = {}
    for o, r in scored:
        if key := getattr(o, attribute):
            groups.setdefault(key, []).append((o, r))
    tested = {k: v for k, v in groups.items() if len(v) >= MIN_GROUP and len(scored) - len(v) >= MIN_GROUP}
    out = []
    for key, items in tested.items():
        inside = [r for _, r in items]
        members = {o.id for o, _ in items}
        outside = [r for o, r in scored if o.id not in members]
        # Bonferroni: testing several groups must not manufacture findings.
        p = min(permutation_test(inside, outside) * len(tested), 1.0)
        if p < ALPHA:
            diff = float(np.mean(inside) - np.mean(outside))
            out.append(
                Insight(code, "medium", len(scored), p, "permutation_bonferroni",
                        {"group": key, "group_n": len(inside), "group_r": round(float(np.mean(inside)), 3),
                         "other_r": round(float(np.mean(outside)), 3), "better": diff > 0},
                        sorted(members))
            )  # fmt: skip
    return out


def _risk_after_loss(obs: Sequence[Observation]) -> list[Insight]:
    """Compares risk taken on trades opened after the latest closed trade was a loss vs. a win."""
    after_loss, after_win, ids = [], [], []
    ordered = sorted(obs, key=lambda o: o.opened_at)
    closed = sorted(obs, key=lambda o: o.closed_at)
    closed_times = [c.closed_at for c in closed]
    for o in ordered:
        if o.risk_fraction is None:
            continue
        i = bisect_right(closed_times, o.opened_at) - 1
        if i >= 0 and closed[i].id == o.id:  # opened and closed at the same instant
            i -= 1
        if i < 0 or closed[i].net_pnl == 0:
            continue
        if closed[i].net_pnl < 0:
            after_loss.append(o.risk_fraction)
            ids.append(o.id)
        else:
            after_win.append(o.risk_fraction)
    if len(after_loss) < MIN_GROUP or len(after_win) < MIN_GROUP:
        return []
    p = permutation_test(after_loss, after_win)
    ratio = float(np.mean(after_loss) / np.mean(after_win)) if np.mean(after_win) > 0 else math.inf
    if p >= ALPHA or ratio < 1.15:
        return []
    return [
        Insight("risk_increases_after_loss", "high", len(after_loss) + len(after_win), p, "permutation",
                {"after_loss": round(float(np.mean(after_loss)), 5), "after_win": round(float(np.mean(after_win)), 5),
                 "ratio": round(ratio, 2)}, ids)
    ]  # fmt: skip


def _holding(obs: Sequence[Observation]) -> list[Insight]:
    wins = [o for o in obs if o.net_pnl > 0]
    losses = [o for o in obs if o.net_pnl < 0]
    if len(wins) < MIN_GROUP or len(losses) < MIN_GROUP:
        return []

    def hours(o: Observation) -> float:
        return max((o.closed_at - o.opened_at).total_seconds() / 3600, 1 / 60)

    p = permutation_test([math.log(hours(o)) for o in losses], [math.log(hours(o)) for o in wins])
    lose, win = float(np.median([hours(o) for o in losses])), float(np.median([hours(o) for o in wins]))
    if p >= ALPHA or lose < 1.25 * win:
        return []
    return [
        Insight("losers_held_longer", "medium", len(wins) + len(losses), p, "permutation_log",
                {"loser_hours": round(lose, 2), "winner_hours": round(win, 2)}, [o.id for o in losses])
    ]  # fmt: skip


def _degradation(obs: Sequence[Observation]) -> list[Insight]:
    out = []
    by_strategy: dict[str, list[tuple[Observation, float]]] = {}
    for o, r in _scored(sorted(obs, key=lambda x: x.closed_at)):
        if o.strategy:
            by_strategy.setdefault(o.strategy, []).append((o, r))
    eligible = {k: v for k, v in by_strategy.items() if len(v) >= 2 * MIN_GROUP}
    for name, items in eligible.items():
        half = len(items) // 2
        early, late = [r for _, r in items[:half]], [r for _, r in items[half:]]
        p = min(permutation_test(early, late) * len(eligible), 1.0)
        if p < ALPHA and np.mean(late) < np.mean(early):
            out.append(
                Insight("strategy_degradation", "high", len(items), p, "permutation_bonferroni",
                        {"strategy": name, "early_r": round(float(np.mean(early)), 3),
                         "late_r": round(float(np.mean(late)), 3)}, [o.id for o, _ in items[half:]])
            )  # fmt: skip
    return out


def _risk_consistency(obs: Sequence[Observation]) -> list[Insight]:
    risks = [(o, o.risk_fraction) for o in obs if o.risk_fraction]
    if len(risks) < MIN_TOTAL:
        return []
    values = np.asarray([r for _, r in risks])
    median = float(np.median(values))
    big = [o.id for o, r in risks if r > 2 * median]
    if len(big) < 3 or len(big) / len(risks) < 0.1:
        return []
    return [
        Insight("oversized_trades", "medium", len(risks), None, "frequency",
                {"count": len(big), "median_risk": round(median, 5), "share": round(len(big) / len(risks), 3)}, big)
    ]  # fmt: skip


def detect(obs: Sequence[Observation]) -> tuple[list[Insight], str | None]:
    """Return insights, plus a reason when there is not enough data to look at all."""
    if len(obs) < MIN_GROUP:
        return [], "insufficient_sample"
    found = [
        *_violations(obs),
        *_risk_after_loss(obs),
        *_groups(obs, "session", "session_performance"),
        *_groups(obs, "strategy", "strategy_performance"),
        *_degradation(obs),
        *_holding(obs),
        *_risk_consistency(obs),
    ]
    rank = {"high": 0, "medium": 1, "low": 2}
    return sorted(found, key=lambda i: (rank[i.severity], i.p_value or 0)), None
