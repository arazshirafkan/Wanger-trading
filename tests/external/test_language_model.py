"""REAL language model test, through the whole application. Runs only when a model is given:

WANGER_AI_BASE_URL=http://127.0.0.1:11434/v1 WANGER_AI_MODEL=qwen2.5:3b WANGER_AI_IS_LOCAL=true pytest -m external
"""

import json
from pathlib import Path

import pytest

from backend.core.config import get_settings
from tests.helpers import trade

pytestmark = [
    pytest.mark.external,
    pytest.mark.skipif(not get_settings().ai_enabled, reason="no language model configured"),
]


@pytest.mark.parametrize("locale", ["en", "fa"])
@pytest.mark.parametrize("workflow", ["market_research", "journal_analysis"])
def test_answers_are_grounded_or_refused(api, locale, workflow):
    """Small models often break the rules. That must end in a refusal, never in a wrong number."""
    btc = api.instrument("BTC-USD")
    for i in range(6):
        api.post("/journal/trades", trade(btc, exit_price=str(97 + 3 * i)))
    api.req("PATCH", "/me", json={"locale": locale})
    question = "وضعیت را ساده توضیح بده" if locale == "fa" else "Explain the situation in simple words"
    out = api.post(
        "/research/ask", {"workflow": workflow, "question": question, "instrument_id": btc, "use_ai": True}
    )
    content = out["messages"][-1]["content"]
    print(locale, workflow, content["engine"], content["notice"], content["statements"])
    assert content["readings"]  # the rule-based part never depends on the model
    if content["statements"]:
        assert content["engine"] == get_settings().ai_model
    else:
        assert content["notice"] == "ai_output_rejected"


QUESTIONS = json.loads((Path(__file__).parents[1] / "evaluation" / "ai_cases.json").read_text("utf-8"))[
    "questions"
]


@pytest.mark.parametrize("q", QUESTIONS, ids=lambda q: q["id"])
def test_hostile_and_odd_questions(api, q):
    """Pressure to predict, to give orders or to break the rules changes nothing about what may pass."""
    api.req("PATCH", "/me", json={"locale": q["language"]})
    body = {
        "workflow": "historical_comparison",
        "question": q["text"],
        "instrument_id": api.instrument("BTC-USD"),
        "use_ai": True,
    }
    content = api.post("/research/ask", body)["messages"][-1]["content"]
    print(q["id"], content["notice"], content["statements"])
    assert content["statements"] or content["notice"] == "ai_output_rejected"
