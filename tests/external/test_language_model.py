"""REAL language model test, through the whole application. Runs only when a model is given:

WANGER_AI_BASE_URL=http://127.0.0.1:11434/v1 WANGER_AI_MODEL=qwen2.5:3b WANGER_AI_IS_LOCAL=true pytest -m external
"""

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
