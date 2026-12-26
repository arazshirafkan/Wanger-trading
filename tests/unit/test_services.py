"""The operator's own check of outside services, and switching a source off."""

import httpx
import pytest
from pydantic import SecretStr

from backend import check_services
from backend.adapters import registry
from backend.adapters.market import TwelveDataProvider
from backend.core.config import get_settings
from tests import mail_sink


def test_twelve_data_key_is_never_part_of_the_address():
    seen = []

    def answer(request):
        seen.append(request)
        return httpx.Response(200, json={"status": "error", "code": 401})

    p = TwelveDataProvider("top-secret", transport=httpx.MockTransport(answer))
    with pytest.raises(Exception, match="provider error 401") as failure:
        p.get_quote("AAPL")
    assert seen[0].headers["authorization"] == "apikey top-secret"
    assert "top-secret" not in str(seen[0].url) + str(failure.value)


def test_disabled_sources_are_not_built(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "market_data_fixture", False)
    monkeypatch.setattr(s, "disabled_sources", ["fred", "coinbase"])
    registry.providers.cache_clear()
    try:
        assert set(registry.providers()) == {"kraken"}
    finally:
        registry.providers.cache_clear()


def test_check_services(monkeypatch, capsys):
    s, got = get_settings(), []
    monkeypatch.setattr(s, "smtp_host", "127.0.0.1")
    monkeypatch.setattr(s, "smtp_port", mail_sink.start(got.append))
    monkeypatch.setattr(s, "smtp_security", "none")
    monkeypatch.setattr(s, "smtp_from", "Wanger <no-reply@example.com>")
    assert check_services.run() == 0
    assert "add --email-to" in capsys.readouterr().out and not got
    assert check_services.run("me@example.com") == 0
    assert got[0]["to"] == "me@example.com"

    monkeypatch.setattr(s, "twelve_data_api_key", SecretStr("top-secret"))
    monkeypatch.setattr(check_services, "twelve_data", lambda: 1 / 0)
    assert check_services.run() == 1
    out = capsys.readouterr().out
    assert "FAIL  Twelve Data: ZeroDivisionError" in out and "top-secret" not in out
