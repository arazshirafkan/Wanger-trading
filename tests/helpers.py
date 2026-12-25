"""Request bodies shared by the API tests."""

from __future__ import annotations

import io

from PIL import Image


def decision(instrument_id: str, **kw) -> dict:
    return {
        "instrument_id": instrument_id, "direction": "long", "timeframe": "4h", "entry_price": "50000", "stop_loss": "49000",
        "take_profits": ["53000"], "quantity": "0.05", "thesis": "Trend continuation after a consolidation",
        "entry_rationale": "Break of the range high", "invalidation": "Close below the range low", "holding_hours": "48",
        "evidence": ["4h structure"], **kw,
    }  # fmt: skip


def rules_strategy(name: str = "SMA cross") -> dict:
    def sma(p):
        return {"kind": "indicator", "name": "sma", "period": p}

    return {
        "name": name,
        "version": {
            "kind": "rules",
            "definition": {
                "entry_long": {"conditions": [{"left": sma("$fast"), "op": ">", "right": sma("$slow")}]},
                "exit_long": {"conditions": [{"left": sma("$fast"), "op": "<", "right": sma("$slow")}]},
            },
            "parameters": [
                {"name": "fast", "default": 5, "min": 3, "max": 12, "step": 1},
                {"name": "slow", "default": 20, "min": 15, "max": 40, "step": 5},
            ],
        },
    }


def trade(instrument_id: str, **kw) -> dict:
    return {
        "instrument_id": instrument_id, "direction": "long", "quantity": "2", "entry_price": "100", "exit_price": "110",
        "stop_loss": "95", "fees": "1", "opened_at": "2026-03-02T10:00:00Z", "closed_at": "2026-03-03T10:00:00Z", **kw,
    }  # fmt: skip


def _png() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (8, 8), "teal").save(out, "PNG")
    return out.getvalue()


PNG = _png()
