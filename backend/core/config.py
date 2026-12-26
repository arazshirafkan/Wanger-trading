"""Typed configuration. Every setting is read from ``WANGER_*`` environment variables."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEV_SECRET = "development-only-secret-do-not-use-in-production"  # noqa: S105


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="WANGER_", env_file=".env", extra="ignore")

    env: Literal["development", "test", "production"] = "development"
    version: str = "0.1.0"
    log_level: str = "INFO"

    database_url: str = "postgresql+psycopg://wanger:wanger@localhost:5432/wanger"
    redis_url: str | None = "redis://localhost:6379/0"

    secret_key: SecretStr = SecretStr(DEV_SECRET)
    public_url: str = "http://localhost:5173"
    allowed_origins: list[str] = ["http://localhost:5173"]
    trusted_proxy_hops: int = Field(default=0, ge=0, le=5)
    session_hours: int = Field(default=24 * 14, ge=1)
    session_idle_hours: int = Field(default=24 * 3, ge=1)
    cookie_secure: bool = False
    password_auth_enabled: bool = True
    registration_enabled: bool = True

    google_client_id: str | None = None
    google_client_secret: SecretStr | None = None
    google_issuer: str = "https://accounts.google.com"

    # Outgoing email for confirming addresses and resetting passwords. Any SMTP server.
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_security: Literal["starttls", "tls", "none"] = "starttls"
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    smtp_from: str | None = None

    twelve_data_api_key: SecretStr | None = None
    # Sources this installation must not use, for example because their terms do not permit it.
    disabled_sources: list[Literal["coinbase", "kraken", "fred", "twelve_data"]] = []
    market_data_fixture: bool = False
    provider_timeout_seconds: float = 12.0

    # Any OpenAI-compatible chat endpoint: Ollama (free, local), Groq, OpenRouter, vLLM ...
    ai_base_url: str | None = None
    ai_api_key: SecretStr | None = None
    ai_model: str | None = None
    ai_is_local: bool = False
    ai_timeout_seconds: float = 180.0  # a small model without a graphics card needs about a minute
    ai_max_output_tokens: int = 1500
    ai_input_cost_per_mtok: float = 0.0
    ai_output_cost_per_mtok: float = 0.0
    ai_daily_cost_limit_usd: float = 0.0

    upload_dir: Path = Path("var/uploads")
    max_upload_bytes: int = 5 * 1024 * 1024
    max_request_bytes: int = 8 * 1024 * 1024

    strategy_sandbox_enabled: bool = True
    sandbox_cpu_seconds: int = 20
    sandbox_memory_mb: int = 512

    rate_limit_enabled: bool = True
    worker_poll_seconds: float = 2.0
    paper_poll_seconds: float = 15.0
    alert_poll_seconds: float = 30.0

    static_dir: Path | None = None
    # Set it to serve /metrics to a monitor that sends it as a bearer token.
    metrics_token: SecretStr | None = None

    @property
    def is_production(self) -> bool:
        return self.env == "production"

    @property
    def google_enabled(self) -> bool:
        return bool(self.google_client_id and self.google_client_secret)

    @property
    def email_enabled(self) -> bool:
        return bool(self.smtp_host and self.smtp_from)

    @property
    def ai_enabled(self) -> bool:
        return bool(self.ai_base_url and self.ai_model)

    @model_validator(mode="after")
    def _safe_production(self) -> Settings:
        """Production must never silently inherit insecure development defaults."""
        if self.database_url.startswith("postgres://"):
            self.database_url = "postgresql+psycopg://" + self.database_url.removeprefix("postgres://")
        elif self.database_url.startswith("postgresql://"):
            self.database_url = "postgresql+psycopg://" + self.database_url.removeprefix("postgresql://")
        if self.market_data_fixture and self.env != "test":
            raise ValueError("WANGER_MARKET_DATA_FIXTURE is only allowed when WANGER_ENV=test")
        if self.is_production:
            problems = []
            secret = self.secret_key.get_secret_value()
            if secret == DEV_SECRET or len(secret) < 32:
                problems.append("WANGER_SECRET_KEY must be a unique value of at least 32 characters")
            if not self.cookie_secure:
                problems.append("WANGER_COOKIE_SECURE must be true")
            if not self.public_url.startswith("https://"):
                problems.append("WANGER_PUBLIC_URL must use https")
            if any(not o.startswith("https://") for o in self.allowed_origins):
                problems.append("WANGER_ALLOWED_ORIGINS must all use https")
            if not self.rate_limit_enabled:
                problems.append("WANGER_RATE_LIMIT_ENABLED must be true")
            if self.metrics_token and len(self.metrics_token.get_secret_value()) < 16:
                problems.append("WANGER_METRICS_TOKEN must have at least 16 characters")
            if self.email_enabled and self.smtp_security == "none":
                problems.append("WANGER_SMTP_SECURITY must be starttls or tls")
            if problems:
                raise ValueError("insecure production configuration: " + "; ".join(problems))
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
