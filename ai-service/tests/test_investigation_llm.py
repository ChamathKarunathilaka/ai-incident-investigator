import httpx
import pytest

from app.investigation.config import Settings
from app.investigation.llm import (
    DEFAULT_FAKE_RESPONSE,
    FakeLLMProvider,
    LLMRateLimitError,
    LLMTimeoutError,
    LLMUnavailableError,
    MissingApiKeyError,
    NullProvider,
    OpenAIProvider,
    get_llm_provider,
)


def _settings(**overrides) -> Settings:
    base = dict(
        llm_provider="openai", llm_api_key="sk-test", llm_model="gpt-4o-mini",
        llm_base_url="https://api.openai.test/v1", llm_timeout_seconds=5.0,
        backend_base_url="http://127.0.0.1:8080", prometheus_url="http://127.0.0.1:9090",
        investigation_window_seconds=20, http_timeout_seconds=5.0,
    )
    base.update(overrides)
    return Settings(**base)


def test_null_provider_raises_missing_api_key():
    with pytest.raises(MissingApiKeyError):
        NullProvider().generate("system", "user")


def test_get_llm_provider_returns_null_provider_when_no_key_configured():
    provider = get_llm_provider(_settings(llm_api_key=None))
    assert isinstance(provider, NullProvider)


def test_get_llm_provider_returns_fake_when_configured():
    provider = get_llm_provider(_settings(llm_provider="fake"))
    assert isinstance(provider, FakeLLMProvider)


def test_get_llm_provider_returns_openai_provider_when_key_present():
    provider = get_llm_provider(_settings())
    assert isinstance(provider, OpenAIProvider)


def test_openai_provider_constructor_requires_api_key():
    with pytest.raises(MissingApiKeyError):
        OpenAIProvider(api_key="", model="m", base_url="https://x", timeout_seconds=5)


def test_fake_provider_returns_default_response_and_records_calls():
    provider = FakeLLMProvider()
    response = provider.generate("sys", "user-prompt")
    assert response.text == DEFAULT_FAKE_RESPONSE
    assert provider.calls == [("sys", "user-prompt")]


def test_fake_provider_can_be_configured_to_raise():
    provider = FakeLLMProvider(error=LLMTimeoutError("boom"))
    with pytest.raises(LLMTimeoutError):
        provider.generate("sys", "user")


def test_openai_provider_success(monkeypatch):
    def fake_post(url, headers, json, timeout):
        assert headers["Authorization"] == "Bearer sk-test"
        assert "api.openai.test" in url
        return httpx.Response(200, json={"choices": [{"message": {"content": "hello"}}]})

    monkeypatch.setattr("app.investigation.llm.httpx.post", fake_post)
    provider = OpenAIProvider(api_key="sk-test", model="gpt-4o-mini", base_url="https://api.openai.test/v1",
                               timeout_seconds=5)
    response = provider.generate("sys", "user")
    assert response.text == "hello"
    assert response.model == "gpt-4o-mini"


def test_openai_provider_maps_401_to_missing_api_key(monkeypatch):
    monkeypatch.setattr("app.investigation.llm.httpx.post", lambda *a, **kw: httpx.Response(401, json={}))
    provider = OpenAIProvider(api_key="sk-bad", model="m", base_url="https://x", timeout_seconds=5)
    with pytest.raises(MissingApiKeyError):
        provider.generate("sys", "user")


def test_openai_provider_maps_429_to_rate_limit(monkeypatch):
    monkeypatch.setattr("app.investigation.llm.httpx.post", lambda *a, **kw: httpx.Response(429, json={}))
    provider = OpenAIProvider(api_key="sk-test", model="m", base_url="https://x", timeout_seconds=5)
    with pytest.raises(LLMRateLimitError):
        provider.generate("sys", "user")


def test_openai_provider_maps_500_to_unavailable(monkeypatch):
    monkeypatch.setattr("app.investigation.llm.httpx.post", lambda *a, **kw: httpx.Response(500, text="oops"))
    provider = OpenAIProvider(api_key="sk-test", model="m", base_url="https://x", timeout_seconds=5)
    with pytest.raises(LLMUnavailableError):
        provider.generate("sys", "user")


def test_openai_provider_maps_timeout(monkeypatch):
    def raise_timeout(*a, **kw):
        raise httpx.TimeoutException("timed out")
    monkeypatch.setattr("app.investigation.llm.httpx.post", raise_timeout)
    provider = OpenAIProvider(api_key="sk-test", model="m", base_url="https://x", timeout_seconds=5)
    with pytest.raises(LLMTimeoutError):
        provider.generate("sys", "user")


def test_openai_provider_maps_connection_error(monkeypatch):
    def raise_connect_error(*a, **kw):
        raise httpx.ConnectError("refused")
    monkeypatch.setattr("app.investigation.llm.httpx.post", raise_connect_error)
    provider = OpenAIProvider(api_key="sk-test", model="m", base_url="https://x", timeout_seconds=5)
    with pytest.raises(LLMUnavailableError):
        provider.generate("sys", "user")


def test_openai_provider_maps_malformed_response(monkeypatch):
    monkeypatch.setattr("app.investigation.llm.httpx.post", lambda *a, **kw: httpx.Response(200, json={"unexpected": True}))
    provider = OpenAIProvider(api_key="sk-test", model="m", base_url="https://x", timeout_seconds=5)
    with pytest.raises(LLMUnavailableError):
        provider.generate("sys", "user")
