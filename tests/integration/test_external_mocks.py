"""MOCK integrations: a local OIDC issuer and a local OpenAI-compatible server.

They prove our side of each protocol. They do not prove that Google or a real model works.
"""

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from pydantic import SecretStr

from backend.core.config import get_settings
from tests.fixture_provider import set_quote

pytestmark = pytest.mark.integration


class FakeServer:
    def __init__(self):
        self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.claims, self.forms, self.prompts, self.answers = {}, [], [], []
        self.plain_only = False
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a): ...

            def send(self, body, status=200):
                raw = json.dumps(body).encode()
                self.send_response(status)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self):
                if "openid-configuration" in self.path:
                    self.send(
                        {
                            "issuer": outer.url,
                            "authorization_endpoint": outer.url + "/auth",
                            "token_endpoint": outer.url + "/token",
                            "jwks_uri": outer.url + "/jwks",
                        }
                    )
                else:
                    self.send(
                        {
                            "keys": [
                                json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(outer.key.public_key()))
                                | {"kid": "k1", "alg": "RS256"}
                            ]
                        }
                    )

            def do_POST(self):
                raw = self.rfile.read(int(self.headers["content-length"])).decode()
                if self.path == "/token":
                    outer.forms.append({k: v[0] for k, v in parse_qs(raw).items()})
                    self.send({"id_token": jwt.encode(outer.claims, outer.key, "RS256", {"kid": "k1"})})
                    return
                outer.prompts.append(json.loads(raw))
                if outer.plain_only and "response_format" in outer.prompts[-1]:
                    self.send({"error": "unknown field"}, 400)
                    return
                answer = outer.answers.pop(0) if outer.answers else None
                if answer is None:
                    self.send({"error": "down"}, 500)
                else:
                    self.send(
                        {
                            "choices": [{"message": {"content": answer}}],
                            "usage": {"prompt_tokens": 1000, "completion_tokens": 200},
                        }
                    )

        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.http.server_port}"
        threading.Thread(target=self.http.serve_forever, daemon=True).start()


@pytest.fixture
def server():
    s = FakeServer()
    yield s
    s.http.shutdown()


@pytest.fixture
def google(server, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "google_client_id", "client-1")
    monkeypatch.setattr(s, "google_client_secret", SecretStr("secret-1"))
    monkeypatch.setattr(s, "google_issuer", server.url)
    return server


def start(client, link=False):
    r = client.get("/api/v1/auth/oidc/google/start" + ("?link=true" if link else ""), follow_redirects=False)
    assert r.status_code in (302, 303, 307), r.text
    return {k: v[0] for k, v in parse_qs(urlparse(r.headers["location"]).query).items()}


def callback(client, server, q, **claims):
    now = int(time.time())
    server.claims = {
        "iss": server.url,
        "aud": "client-1",
        "sub": "g-1",
        "iat": now,
        "exp": now + 300,
        "nonce": q["nonce"],
        "email": "g@example.com",
        "email_verified": True,
        "name": "G",
    } | claims
    return client.get(
        f"/api/v1/auth/oidc/google/callback?state={q['state']}&code=abc", follow_redirects=False
    )


@pytest.fixture
def client(database):
    from fastapi.testclient import TestClient

    from backend.api.main import app

    with TestClient(app, raise_server_exceptions=False) as c:
        yield c


class TestOidc:
    def test_disabled_without_credentials(self, client):
        assert client.get("/api/v1/auth/providers").json()["google"] is False
        assert client.get("/api/v1/auth/oidc/google/start", follow_redirects=False).status_code in (
            302,
            303,
            307,
            404,
        )

    def test_login_with_pkce(self, client, google):
        q = start(client)
        assert q["code_challenge_method"] == "S256"
        callback(client, google, q, sub="s-new", email="oidc-new@example.com")
        s = client.get("/api/v1/auth/session")
        assert s.status_code == 200 and s.json()["user"]["email"] == "oidc-new@example.com"
        import base64
        import hashlib

        form = google.forms[0]
        assert (
            base64.urlsafe_b64encode(hashlib.sha256(form["code_verifier"].encode()).digest())
            .rstrip(b"=")
            .decode()
            == q["code_challenge"]
        )

    @pytest.mark.parametrize(
        "claims",
        [
            {"nonce": "other"},
            {"aud": "someone-else"},
            {"iss": "https://evil.example"},
            {"exp": 1},
            {"email_verified": False, "sub": "unverified"},
        ],
    )
    def test_bad_tokens_are_refused(self, client, google, claims):
        callback(client, google, start(client), **claims)
        assert client.get("/api/v1/auth/session").status_code == 401

    def test_state_is_required(self, client, google):
        q = start(client)
        callback(client, google, q | {"state": "forged"})
        assert client.get("/api/v1/auth/session").status_code == 401

    def test_matching_email_does_not_take_over_an_account(self, api, client, google):
        callback(client, google, start(client), sub="attacker", email=api.email)
        assert client.get("/api/v1/auth/session").status_code == 401

    def test_explicit_link(self, api, client, google):
        callback(api.http, google, start(api.http, link=True), sub="linked", email="other@example.com")
        assert api.get("/me/identities")[0]["provider"] == "google"
        callback(client, google, start(client), sub="linked")
        assert client.get("/api/v1/auth/session").json()["user"]["id"] == api.user["id"]


@pytest.fixture
def model(server, monkeypatch):
    from backend.adapters.ai import language_model

    s = get_settings()
    for k, v in {"ai_base_url": server.url, "ai_model": "fake-model", "ai_is_local": True}.items():
        monkeypatch.setattr(s, k, v)
    language_model.cache_clear()
    yield server
    language_model.cache_clear()


def ask(api, **kw):
    set_quote("BTC-USD", "49990", "50000", "49995")
    r = api.post(
        "/research/ask",
        {
            "workflow": "market_research",
            "question": "What is the state of BTC?",
            "instrument_id": api.instrument("BTC-USD"),
            "use_ai": True,
            **kw,
        },
    )
    return r["messages"][-1]


class TestAi:
    def test_grounded_answer_is_accepted(self, api, model):
        model.answers = [
            '{"facts": ["The last price is 49,995 [F1]."], "interpretation": ["Conditions may change."], "speculation": []}'
        ]
        m = ask(api)
        assert m["engine"] == "fake-model", m["content"]
        assert m["content"]["statements"][0]["cites"] == ["F1"]
        assert api.get("/research/usage")

    def test_invented_number_is_rejected_after_one_retry(self, api, model):
        model.answers = ['{"facts": ["Price will hit 987654 [F1]."]}'] * 3
        m = ask(api)
        assert m["content"]["notice"] == "ai_output_rejected" and m["content"]["statements"] is None
        assert len(model.prompts) == 2
        assert m["citations"], "facts are still shown"

    def test_sources_in_their_own_field(self, api, model):
        good = '{"facts": [{"text": "The last price is 49,995.", "sources": ["F1"]}]}'
        model.answers = [
            good,
            good.replace("F1", "F2"),
            good.replace('["F1"]', "[]"),
            good.replace("F1", "F99"),
        ]
        assert ask(api)["content"]["statements"][0]["cites"] == ["F1"]
        assert ask(api)["content"]["notice"] == "ai_output_rejected"  # wrong source, then none
        enum = model.prompts[0]["response_format"]["json_schema"]["schema"]["properties"]["facts"]["items"]
        assert "F1" in enum["properties"]["sources"]["items"]["enum"]

    def test_right_number_beside_the_wrong_fact_is_rejected(self, api, model):
        model.answers = ['{"facts": ["The change was 49,995 [F2]."]}'] * 2
        assert ask(api)["content"]["notice"] == "ai_output_rejected"

    def test_citation_without_brackets_counts(self, api, model):
        model.answers = ['{"facts": ["F1 shows a price of 49,995."]}']
        assert ask(api)["content"]["statements"][0]["cites"] == ["F1"]

    def test_server_without_structured_output(self, api, model):
        model.plain_only = True
        model.answers = ['{"interpretation": ["Fine."]}'] * 2
        assert ask(api)["content"]["notice"] is None and ask(api)["content"]["notice"] is None
        assert ["response_format" in p for p in model.prompts] == [True, False, False]

    def test_promises_are_rejected(self, api, model):
        model.answers = ['{"interpretation": ["This is a guaranteed win."]}'] * 2
        assert ask(api)["content"]["notice"] == "ai_output_rejected"

    def test_provider_failure_falls_back(self, api, model):
        assert ask(api)["content"]["notice"] == "ai_unavailable"

    def test_external_model_needs_consent(self, api, model, monkeypatch):
        monkeypatch.setattr(get_settings(), "ai_is_local", False)
        from backend.adapters.ai import language_model

        language_model.cache_clear()
        assert ask(api)["content"]["notice"] == "consent_required"
        assert model.prompts == []
        api.req("PATCH", "/me", json={"ai_external_consent": True})
        model.answers = ['{"interpretation": ["Conditions may change."]}']
        assert ask(api)["content"]["notice"] is None

    def test_cost_ceiling(self, api, model, monkeypatch):
        monkeypatch.setattr(get_settings(), "ai_input_cost_per_mtok", 1.0)
        assert ask(api)["content"]["notice"] == "cost_limit"
        assert model.prompts == []

    def test_prompt_never_contains_the_email(self, api, model):
        model.answers = ['{"interpretation": ["Fine."]}']
        ask(api)
        assert api.email not in json.dumps(model.prompts)
