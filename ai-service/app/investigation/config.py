"""Step 7 configuration - environment-variable based, no secrets in source.

No new config-loading dependency is added: this is deliberately a small
dataclass built from os.environ, matching the rest of the project's style
(Java reads SERVER_PORT/KAFKA_BOOTSTRAP_SERVERS the same way, via plain
environment variables with defaults). Always construct it with
get_settings(), not Settings(...) directly, so every call sees the current
environment - useful for tests that monkeypatch os.environ per-test.
"""
from __future__ import annotations

import os
import math
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    # LLM provider selection and credentials. llm_api_key is never logged,
    # never defaulted to a real value, and never committed - see .env.example.
    llm_provider: str
    llm_api_key: str | None
    llm_model: str
    llm_base_url: str
    llm_timeout_seconds: float

    # Cross-service HTTP boundaries; no localhost is hard-coded elsewhere.
    backend_base_url: str
    prometheus_url: str

    # Rolling window used for the live Prometheus snapshot taken at
    # investigation time (independent of whatever window the backend used
    # when it first detected the incident - see docs/ai-investigation.md).
    investigation_window_seconds: int
    http_timeout_seconds: float

    def __post_init__(self):
        for name in ('llm_timeout_seconds', 'http_timeout_seconds', 'investigation_window_seconds'):
            value = getattr(self, name)
            if not math.isfinite(value) or value <= 0:
                raise ValueError(f'{name} must be finite and positive')


def get_settings() -> Settings:
    return Settings(
        llm_provider=os.getenv("LLM_PROVIDER", "openai"),
        llm_api_key=os.getenv("LLM_API_KEY", "").strip() or None,
        llm_model=os.getenv("LLM_MODEL", "gpt-4o-mini"),
        llm_base_url=os.getenv("LLM_BASE_URL", "https://api.openai.com/v1"),
        llm_timeout_seconds=float(os.getenv("LLM_TIMEOUT_SECONDS", "20")),
        backend_base_url=os.getenv("BACKEND_BASE_URL", "http://127.0.0.1:8080"),
        prometheus_url=os.getenv("PROMETHEUS_URL", "http://127.0.0.1:9090"),
        investigation_window_seconds=int(os.getenv("INVESTIGATION_WINDOW_SECONDS", "20")),
        http_timeout_seconds=float(os.getenv("INVESTIGATION_HTTP_TIMEOUT_SECONDS", "5")),
    )
