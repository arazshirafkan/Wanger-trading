"""Decision checks, regimes, learning, calendars, configuration and other pure logic."""

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D

import numpy as np
import pytest
from pydantic import ValidationError as PydanticError

from backend.core.config import Settings
from backend.core.money import canonical_json, floor_to_step, plain
from backend.modules.decisions.domain import Context, Limits, Plan, UserRule, assess
from backend.modules.learning.domain import Observation, detect, permutation_test
from backend.modules.market_data import calendars
from backend.modules.market_regime import domain as regime
from backend.modules.risk.domain import CostModel, InstrumentSpec

SPEC = InstrumentSpec("BTC-USD", "crypto", "BTC", "USD", D(1), D("0.01"), D("0.001"), D("0.001"), D(1))
NOW = datetime(2026, 3, 4, 10, tzinfo=UTC)


def plan(**kw):
    base = dict(
        direction="long", timeframe="1h", entry=D(100), stop=D(95), targets=[D(110), D(115)], quantity=D(10),
        thesis="Uptrend with a retest of support", entry_rationale="Retest held", invalidation="Close below 95",
        evidence=["chart"], holding_hours=D(24), strategy_id=None,
    )  # fmt: skip
    return Plan(**{**base, **kw})


def ctx(**kw):
    base = dict(
        spec=SPEC,
        equity=D(10_000),
        fx_rate=D(1),
        limits=Limits(),
        costs=CostModel(),
        now=NOW,
        market_price=D(100),
        realised_today=D(0),
        open_positions=0,
        trades_today=0,
    )
    return Context(**{**base, **kw})


def failed(a):
    return {c.code for c in a.checks if c.status == "fail"}


class TestDecision:
    def test_clean_plan(self):
        a = assess(plan(), ctx())
        assert a.score == 1 and a.blockers == a.warnings == 0
        assert a.risk["risk_amount"] == D(50) and a.risk["risk_fraction"] == D("0.005")
        by_code = {s.code: s for s in a.scenarios}
        assert by_code["target_1"].net_pnl == D(100) and by_code["target_1"].r_multiple == D(2)
        assert by_code["gap_through_stop"].net_pnl == D(-75)

    @pytest.mark.parametrize(
        ("change", "code"),
        [
            ({"stop": None}, "stop_defined"), ({"stop": D(105)}, "price_structure"), ({"targets": [D(90)]}, "price_structure"),
            ({"targets": [D(115), D(110)]}, "price_structure"), ({"entry": D("100.001")}, "price_structure"),
            ({"quantity": None}, "size_defined"), ({"quantity": D("0.0005")}, "size_valid"), ({"quantity": D(50)}, "risk_within_limit"),
            ({"quantity": D(200)}, "leverage_within_limit"), ({"targets": [D(102)]}, "reward_risk"), ({"targets": []}, "target_defined"),
            ({"thesis": "up"}, "thesis"), ({"evidence": []}, "evidence"), ({"invalidation": ""}, "invalidation"),
            ({"stop": None}, "invalidation_matches_stop"), ({"holding_hours": D("0.1")}, "holding_vs_timeframe"),
            ({"holding_hours": None}, "holding_period"),
        ],
    )  # fmt: skip
    def test_detects(self, change, code):
        assert code in failed(assess(plan(**change), ctx()))

    def test_short_plan(self):
        a = assess(plan(direction="short", stop=D(105), targets=[D(90), D(85)]), ctx())
        assert not failed(a)

    def test_context_checks(self):
        assert "daily_loss_limit" in failed(assess(plan(), ctx(realised_today=D(-280))))  # 2.8% + 0.5% > 3%
        assert "open_positions_limit" in failed(assess(plan(), ctx(open_positions=5)))
        assert "entry_near_market" in failed(assess(plan(), ctx(market_price=D(110))))

    def test_unknown_facts_are_skipped_not_passed(self):
        a = assess(plan(), ctx(market_price=None, realised_today=None))
        status = {c.code: c.status for c in a.checks}
        assert status["entry_near_market"] == status["daily_loss_limit"] == "skipped"

    @pytest.mark.parametrize(
        ("kind", "params", "ok"),
        [
            ("max_risk_pct", {"value": "0.4"}, False), ("max_risk_pct", {"value": "0.5"}, True),
            ("allowed_sessions", {"values": ["london"]}, True), ("allowed_sessions", {"values": ["asia"]}, False),
            ("blocked_symbols", {"values": ["BTC-USD"]}, False), ("allowed_directions", {"values": ["short"]}, False),
            ("allowed_timeframes", {"values": ["1h"]}, True), ("min_evidence", {"value": "2"}, False),
            ("max_trades_per_day", {"value": "1"}, True), ("require_strategy", {}, False), ("min_thesis_length", {"value": "10"}, True),
            ("min_reward_risk", {"value": "3"}, True),
        ],
    )  # fmt: skip
    def test_user_rules(self, kind, params, ok):
        a = assess(plan(), ctx(user_rules=[UserRule("1", "r", kind, params)]))
        assert ("user_rules" not in failed(a)) is ok

    def test_weights_change_the_score(self):
        p = plan(evidence=[])
        assert assess(p, ctx(), {"evidence": 0}).score == 1
        assert assess(p, ctx(), {"evidence": 100}).score < assess(p, ctx()).score


class TestRegime:
    rng = np.random.default_rng(2)

    def test_trend_and_range(self):
        up = np.exp(np.cumsum(self.rng.normal(0.01, 0.01, 200)))
        assert regime.classify(up)["trend"]["label"] == "trending_up"
        assert regime.classify(1 / up)["trend"]["label"] == "trending_down"
        assert regime.classify(100 + 5 * np.sin(np.arange(200) / 3))["trend"]["label"] == "ranging"

    def test_random_walk_is_rarely_a_trend(self):
        labels = [
            regime.classify(np.exp(np.cumsum(self.rng.normal(0, 0.02, 200))))["trend"]["label"]
            for _ in range(200)
        ]
        assert labels.count("ranging") > 170

    def test_volatility(self):
        calm, wild = self.rng.normal(0, 0.005, 200), self.rng.normal(0, 0.05, 25)
        assert (
            regime.classify(np.exp(np.cumsum(np.r_[calm, wild])))["volatility"]["label"] == "high_volatility"
        )

    def test_needs_history(self):
        assert regime.classify([1.0] * 100) is None

    def test_correlation_shift(self):
        a = self.rng.normal(0, 0.01, 150)
        noise = self.rng.normal(0, 0.01, 150)
        same = np.exp(np.cumsum(a))
        broken = np.exp(np.cumsum(np.r_[a[:120] + noise[:120] * 0.1, -a[120:]]))
        assert regime.correlation_shift(same, broken)["label"] == "correlation_shift"

    def test_history_uses_only_the_past(self):
        closes = np.exp(np.cumsum(self.rng.normal(0, 0.02, 260))).tolist()
        full = {h["index"]: h for h in regime.history(closes)}
        cut = regime.history(closes[:-10])
        assert all(full[h["index"]] == h for h in cut if h["index"] in full)


def obs(i, r, **kw):
    t = NOW + timedelta(days=i)
    base = dict(
        id=str(i),
        opened_at=t,
        closed_at=t + timedelta(hours=2),
        net_pnl=D(str(r)),
        r_multiple=float(r),
        risk_fraction=0.01,
        session="london",
        strategy="A",
    )
    return Observation(**{**base, **kw})


class TestLearning:
    def test_needs_data(self):
        assert detect([obs(i, 1) for i in range(5)]) == ([], "insufficient_sample")

    def test_noise_gives_no_statistical_insight(self):
        rng = np.random.default_rng(4)
        hits = 0
        for _ in range(20):
            data = [
                obs(i, round(float(r), 3), session=("asia", "london", "new_york")[i % 3])
                for i, r in enumerate(rng.normal(0, 1, 60))
            ]
            hits += any(i.p_value is not None for i in detect(data)[0])
        assert hits <= 5

    def test_repeated_violation(self):
        data = [
            obs(i, 1, rules_checked=True, rule_violations=["Max risk"] if i % 2 else []) for i in range(20)
        ]
        found = next(i for i in detect(data)[0] if i.code == "repeated_rule_violation")
        assert found.params["count"] == 10 and len(found.evidence) == 10

    def test_risk_after_loss(self):
        data, previous = [], 1
        for i in range(40):
            r = 1 if i % 2 else -1
            data.append(obs(i, r, risk_fraction=0.03 if previous < 0 else 0.01))
            previous = r
        assert "risk_increases_after_loss" in {i.code for i in detect(data)[0]}

    def test_session_and_degradation(self):
        data = [
            obs(i, 1.0 + 0.01 * i if i < 20 else -1.0 + 0.01 * i / 10, session="asia" if i < 20 else "london")
            for i in range(40)
        ]
        codes = {i.code for i in detect(data)[0]}
        assert {"session_performance", "strategy_degradation"} <= codes

    def test_losers_held_longer(self):
        data = []
        for i in range(30):
            o = obs(i, 1 if i % 2 else -1)
            data.append(
                Observation(
                    **{
                        **{f: getattr(o, f) for f in o.__dataclass_fields__},
                        "closed_at": o.opened_at + timedelta(hours=1 if i % 2 else 10),
                    }
                )
            )
        assert "losers_held_longer" in {i.code for i in detect(data)[0]}


class TestCalendars:
    @pytest.mark.parametrize(
        ("calendar", "when", "open_"),
        [
            ("24x7", datetime(2026, 1, 3, tzinfo=UTC), True),
            ("24x5", datetime(2026, 1, 3, 12, tzinfo=UTC), False),  # Saturday
            ("24x5", datetime(2026, 1, 4, 23, tzinfo=UTC), True),  # Sunday 18:00 New York
            ("24x5", datetime(2026, 1, 2, 22, 30, tzinfo=UTC), False),  # Friday 17:30 New York
            ("us_equity", datetime(2026, 1, 5, 15, tzinfo=UTC), True),
            ("us_equity", datetime(2026, 1, 1, 15, tzinfo=UTC), False),  # New Year's Day
            ("us_equity", datetime(2026, 12, 25, 16, tzinfo=UTC), False),
            ("us_equity", datetime(2026, 7, 6, 13, 45, tzinfo=UTC), True),  # 09:45 with daylight saving
            ("us_equity", datetime(2026, 1, 5, 13, 45, tzinfo=UTC), False),  # 08:45 in winter
            ("none", datetime(2026, 1, 5, tzinfo=UTC), None),
        ],
    )
    def test_open(self, calendar, when, open_):
        assert calendars.is_open(calendar, when) is open_

    def test_next_open_skips_weekend(self):
        assert calendars.next_open("us_equity", datetime(2026, 1, 3, 12, tzinfo=UTC)) == datetime(
            2026, 1, 5, 14, 30, tzinfo=UTC
        )


class TestMoney:
    def test_floor(self):
        assert floor_to_step(D("1.2399"), D("0.01")) == D("1.23")
        assert floor_to_step(D(7), D("2.5")) == D(5)

    @pytest.mark.parametrize(
        ("raw", "text"), [("1E+3", "1000"), ("1.500", "1.5"), ("-0.0", "0"), ("0.00000001", "0.00000001")]
    )
    def test_plain(self, raw, text):
        assert plain(D(raw)) == text

    def test_canonical_json_is_stable(self):
        assert (
            canonical_json({"b": D("1.50"), "a": [1]})
            == canonical_json({"a": [1], "b": D("1.5")})
            == '{"a":[1],"b":"1.5"}'
        )


class TestConfig:
    GOOD = dict(
        env="production",
        secret_key="x" * 40,
        cookie_secure=True,
        public_url="https://w.example",
        allowed_origins=["https://w.example"],
        rate_limit_enabled=True,
        market_data_fixture=False,
    )

    def test_good(self):
        assert Settings(**self.GOOD).is_production

    @pytest.mark.parametrize(
        "bad",
        [
            {"secret_key": "short"}, {"secret_key": "development-only-secret-do-not-use-in-production"}, {"cookie_secure": False},
            {"public_url": "http://w.example"}, {"allowed_origins": ["http://x"]}, {"market_data_fixture": True}, {"rate_limit_enabled": False},
        ],
    )  # fmt: skip
    def test_insecure_production_refuses_to_start(self, bad):
        with pytest.raises(PydanticError):
            Settings(**{**self.GOOD, **bad})

    def test_fixture_market_is_refused_in_development(self):
        with pytest.raises(PydanticError):
            Settings(env="development", market_data_fixture=True)


def test_large_sample_permutation_matches_simulation():
    """The closed form used above 1000 values must agree with an independent simulation."""
    rng = np.random.default_rng(3)
    for shift in (0.08, 0.12):
        a, b = rng.exponential(1, 300) + shift, rng.exponential(1, 900)
        pooled = np.concatenate([a, b])
        shuffled = pooled[np.argsort(rng.random((4000, len(pooled))), axis=1)]
        simulated = np.abs(shuffled[:, :300].mean(axis=1) - shuffled[:, 300:].mean(axis=1))
        expected = float((simulated >= abs(a.mean() - b.mean())).mean())
        assert permutation_test(a, b) == pytest.approx(expected, abs=0.02)


@pytest.mark.parametrize(
    ("seconds", "expected"),
    [(59, "94287082"), (1111111109, "07081804"), (1234567890, "89005924"), (20000000000, "65353130")],
)
def test_time_codes_match_rfc_6238(seconds, expected):
    from backend.modules.identity.twofactor import code_at

    assert code_at(b"12345678901234567890", seconds // 30, 8) == expected


@pytest.mark.parametrize(
    ("text", "ok"),
    [
        ("Volatility is 72.56% a year [F1].", True),
        ("Volatility is 73 percent [F1].", True),
        ("نوسان سالانه ۷۲٫۶ درصد است [F1].", True),
        ("Volatility is 0.7256 [F1].", True),
        ("نوسان بین ۷۲٫۶ تا 73 درصد است [F1].", True),
        ("Between 0.73 and 73% [F1].", False),
        ("Volatility is 0.73% [F1].", False),
        ("Volatility is 72.56 [F1].", False),
        ("Volatility is 1 [F1].", False),
        ("The price is 72.56% [F2].", False),
        ("The price is 50,012.5 [F2] and volatility 72.6% [F1].", True),
        ("Over 90 days the price was 50012 [F2].", True),
        ("Volatility is 72.56%.", False),
    ],
)
def test_model_numbers_must_match_the_cited_fact_and_its_unit(text, ok):
    from backend.modules.ai_research.grounding import parse_and_check

    facts = [{"key": "F1", "params": {"annualised": 0.7256}}, {"key": "F2", "params": {"last": "50012.5"}}]
    statements, reason = parse_and_check(json.dumps({"interpretation": [text]}), facts, "What about 90 days?")
    assert bool(statements) is ok, reason


def test_facts_are_worded_with_their_unit():
    from backend.modules.ai_research.wording import sentence

    def say(code, **params):
        return sentence({"code": code, "params": params})

    assert (
        say("volatility", symbol="X", annualised=0.7256, bars=60)
        == "Yearly volatility of X is 72.56%, measured on 60 bars"
    )
    assert (
        say("metric", metric="win_rate", value=0.5, n=4)
        == "Win rate (share of winning trades): 50%, from 4 trades"
    )
    assert "8 USD" in say("metric", metric="expectancy", value="8", n=6, currency="USD")
    assert "0.00001234" in say("quote", symbol="X", last="0.00001234", currency="USD", freshness="live")
    assert "unknown" in say("exposure", name="A", gross="1", net="1", currency="USD", leverage=None)
    assert say("new_code", some_value=3) == "new code: some value 3"
