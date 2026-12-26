"""Each loss period is judged against its own limit."""

from decimal import Decimal

import pytest

from backend.modules.ai_research.facts import FactSheet, interpret


@pytest.mark.parametrize(
    ("day", "week", "expected"),
    [
        ("0.01", "0.05", ["weekly_loss_warning"]),
        ("0.03", "0.03", ["daily_loss_breached"]),
        ("0.025", "0.06", ["daily_loss_warning", "weekly_loss_breached"]),
        ("0", "0.01", []),
        ("0", None, []),
    ],
)
def test_loss_readings(day: str, week: str | None, expected: list[str]) -> None:
    sheet = FactSheet()
    sheet.add("risk_limits", "assumption", "risk_profile", daily_loss_limit=Decimal("0.03"), weekly_loss_limit=Decimal("0.06"))  # fmt: skip
    sheet.add("risk_today", "derived", "journal", state="x", daily_loss_used=Decimal(day), weekly_loss_used=week and Decimal(week))  # fmt: skip
    assert [r["code"] for r in interpret(sheet)] == expected
