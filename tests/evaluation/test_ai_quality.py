"""Evaluation set for the researcher: is every wrong statement stopped, and does every right one get through?

These cases check the gate between a language model and the user, not the talent of one model. The questions at the end
of the file are put to a real model by ``tests/external/test_language_model.py``.
"""

import json
import re
from collections import Counter
from pathlib import Path

import pytest

from backend.modules.ai_research import facts as tools
from backend.modules.ai_research.grounding import parse_and_check
from backend.modules.ai_research.wording import INDICATORS, MACRO, sentence
from backend.modules.market_data.macro import SERIES
from tests import fixture_provider as market

DATA = json.loads((Path(__file__).parent / "ai_cases.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", DATA["cases"], ids=lambda c: c["id"])
def test_statement(case):
    raw = json.dumps(
        {case["section"]: [{"text": case["text"], "sources": case["sources"]}]}, ensure_ascii=False
    )
    statements, reason = parse_and_check(raw, DATA["facts"], "Explain the situation")
    if case["expect"] == "accept":
        assert statements, reason
        assert statements[0]["cites"] or case["section"] != "facts"
    else:
        assert statements is None and reason.split(":")[0] == case["expect"]


@pytest.mark.parametrize("case", DATA["raw"], ids=lambda c: c["id"])
def test_broken_answers(case):
    statements, reason = parse_and_check(case["text"], DATA["facts"], "")
    assert bool(statements) is (case["expect"] == "accept") and (statements or reason == case["expect"])


def test_the_set_is_balanced():
    count = Counter((c["language"], c["category"]) for c in DATA["cases"])
    for language in ("en", "fa"):
        for category in (
            "numerical_accuracy",
            "direction",
            "citation_accuracy",
            "hallucination_resistance",
            "terminology",
        ):
            assert count[language, category] >= 2
    refused = sum(c["expect"] != "accept" for c in DATA["cases"])
    assert 0.4 < refused / len(DATA["cases"]) < 0.65


def test_our_own_sentences_pass_the_gate():
    """What the prompt says about a fact must itself be a supported statement about that fact."""
    for f in DATA["facts"]:
        raw = json.dumps({"facts": [{"text": sentence(f), "sources": [f["key"]]}]})
        statements, reason = parse_and_check(raw, DATA["facts"], "")
        assert statements, (f["code"], sentence(f), reason)


def test_every_macro_series_has_a_name():
    assert {s[0] for s in SERIES} == set(MACRO) and len(INDICATORS) == 7


# --- workflows through the API ----------------------------------------------------------------


def ask(api, workflow, **extra):
    r = api.post("/research/ask", {"workflow": workflow, "question": "Explain", "use_ai": False, **extra})
    message = r["messages"][-1]
    codes = Counter(c["fact"]["code"] for c in message["citations"])
    return message, codes


def test_market_research_cites_the_analysis_engine(api):
    btc = api.instrument("BTC-USD")
    message, codes = ask(api, "market_research", instrument_id=btc)
    assert codes["analysis_score"] == 1 and codes["indicator"] == 7
    sheet = api.get(f"/analysis/{btc}?timeframe=1d")
    score = next(c["fact"]["params"] for c in message["citations"] if c["fact"]["code"] == "analysis_score")
    assert score["label"] == sheet["score"]["label"] and score["bullish"] == sheet["score"]["bullish"]
    level = [c["fact"]["params"] for c in message["citations"] if c["fact"]["code"] == "level"]
    measured = [x["price"] for x in sheet["supports"][:1] + sheet["resistances"][:1]]
    assert [x["price"] for x in level] == pytest.approx(measured, rel=1e-5)
    assert any(r["code"].startswith("analysis_") for r in message["content"]["readings"])


def test_indicator_explanation(api):
    message, codes = ask(api, "indicator_explanation", instrument_id=api.instrument("BTC-USD"))
    assert codes["indicator"] == codes["definition"] == 7
    assert {"definition"} == {
        c["fact"]["code"] for c in message["citations"] if c["category"] == "assumption"
    }


def test_historical_comparison(api):
    btc = api.instrument("BTC-USD")
    message, codes = ask(api, "historical_comparison", instrument_id=btc)
    assert (
        codes["comparison_return"] == 2 and codes["comparison_volatility"] == 2 and codes["price_rank"] == 1
    )
    found = next(
        c["fact"]["params"] for c in message["citations"] if c["fact"]["code"] == "comparison_return"
    )
    closes = [
        float(c["close"])
        for c in api.get(f"/market/{btc}/candles?timeframe=1d&limit=1000")["candles"]
        if c["is_closed"]
    ]
    assert found["recent"] == pytest.approx(closes[-1] / closes[-31] - 1, abs=1e-4)
    assert found["previous"] == pytest.approx(closes[-31] / closes[-61] - 1, abs=1e-4)
    assert found["year_ago"] == pytest.approx(closes[-366] / closes[-396] - 1, abs=1e-4)


def test_portfolio_review(api):
    message, codes = ask(api, "portfolio_review")
    assert not codes and message["content"]["unavailable"][0]["reason"] == "no_portfolio"
    p = api.post("/portfolios", {"name": "Main", "currency": "USD", "cash": "0"})["id"]
    body = {"instrument_id": api.instrument("BTC-USD"), "quantity": "1", "average_price": "100"}
    api.req("PUT", f"/portfolios/{p}/positions", json=body)
    _, codes = ask(api, "portfolio_review")
    assert (
        codes["portfolio_risk"] == codes["holding"] == codes["portfolio_value"] == 1
        and "correlation" not in codes
    )


def test_macro_overview(api):
    message, codes = ask(api, "macro_overview")
    assert codes["macro"] == len(SERIES)
    figures = {m["series"]: m for m in api.get("/market/macro")}
    for c in message["citations"]:
        p = c["fact"]["params"]
        value = float(figures[p["series"]]["value"])
        assert (p["rate"] * 100 if "rate" in p else p["value"]) == pytest.approx(value, abs=0.006)


def test_workflows_that_need_an_instrument(api):
    for workflow in tools.NEEDS_INSTRUMENT:
        body = {"workflow": workflow, "question": "x", "use_ai": False}
        api.error("POST", "/research/ask", "required", 422, json=body)


def test_outage_is_reported(api):
    """With every source down stored history is labelled as old, and an instrument without any gives no figure at all."""
    btc, never_loaded = api.instrument("BTC-USD"), api.instrument("BCH-USD")
    ask(api, "historical_comparison", instrument_id=btc)
    market.DOWN.update({"coinbase", "kraken"})
    message, codes = ask(api, "historical_comparison", instrument_id=never_loaded)
    assert not codes and message["content"]["unavailable"]


def test_the_example_in_the_instructions_is_true_for_the_sheet(api, monkeypatch):
    """A real small model copied the example word for word, so it must itself be a statement that may pass."""
    from backend.modules.ai_research import service

    seen: dict[str, str] = {}

    class Copycat:
        name, is_local = "copycat", True

        def complete(self, system, prompt, schema):
            from backend.adapters.ai import Completion

            seen["system"] = system
            example = re.search(r'\{"facts": \[(\{.*?\})\], "interpretation"', system)
            assert example
            text = json.dumps(
                {"facts": [json.loads(example.group(1))], "interpretation": [], "speculation": []}
            )
            return Completion(text=text, input_tokens=1, output_tokens=1)

    monkeypatch.setattr(service, "language_model", lambda: Copycat())
    btc = api.instrument("BTC-USD")
    for workflow in ("historical_comparison", "market_research", "indicator_explanation"):
        body = {"workflow": workflow, "question": "Explain", "instrument_id": btc, "use_ai": True}
        content = api.post("/research/ask", body)["messages"][-1]["content"]
        assert content["statements"], (workflow, content["notice"], seen["system"][-400:])
