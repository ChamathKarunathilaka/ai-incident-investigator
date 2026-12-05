"""LLM provider abstraction.

InvestigationService depends only on LLMProvider, never on a vendor SDK, so
the provider can be swapped later (see docs/ai-investigation.md). Three
implementations exist:

- OpenAIProvider: a real OpenAI-compatible chat-completions call over
  httpx (already a project dependency - no new SDK added). LLM_BASE_URL is
  configurable so any OpenAI-compatible endpoint works, not only OpenAI's.
- NullProvider: used automatically when no API key is configured. Raising
  MissingApiKeyError here (rather than crashing) is what lets
  InvestigationService fall back to a deterministic, clearly-labeled
  evidence-only investigation instead of failing the request.
- FakeLLMProvider: deterministic, no network call, used by the test suite
  and by live verification when LLM_PROVIDER=fake - see verify_step7.py.

No API key is ever logged: only settings.llm_model/provider are, never
settings.llm_api_key (see service.py's logging calls).
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

import httpx

from app.investigation.config import Settings


@dataclass(frozen=True)
class LLMResponse:
    text: str
    model: str


class LLMProviderError(Exception):
    """Base class for every recoverable LLM failure mode."""


class MissingApiKeyError(LLMProviderError):
    pass


class LLMTimeoutError(LLMProviderError):
    pass


class LLMRateLimitError(LLMProviderError):
    pass


class LLMUnavailableError(LLMProviderError):
    """Network failure, non-2xx response, or a malformed provider response."""


class LLMProvider(ABC):
    name: str

    @abstractmethod
    def generate(self, system_prompt: str, user_prompt: str) -> LLMResponse:
        """Returns the raw text response (expected to be JSON - parsed and
        validated by prompt.parse_investigation_payload, not here)."""


class NullProvider(LLMProvider):
    name = "none"

    def generate(self, system_prompt: str, user_prompt: str) -> LLMResponse:
        raise MissingApiKeyError("No LLM provider configured: LLM_API_KEY is not set.")


class OpenAIProvider(LLMProvider):
    name = "openai"

    def __init__(self, api_key: str, model: str, base_url: str, timeout_seconds: float):
        if not api_key:
            raise MissingApiKeyError("OpenAIProvider requires an API key (LLM_API_KEY).")
        self._api_key = api_key
        self._model = model
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout_seconds

    def generate(self, system_prompt: str, user_prompt: str) -> LLMResponse:
        try:
            response = httpx.post(
                f"{self._base_url}/chat/completions",
                headers={"Authorization": f"Bearer {self._api_key}", "Content-Type": "application/json"},
                json={
                    "model": self._model,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                    "temperature": 0.2,
                    "response_format": {"type": "json_object"},
                },
                timeout=self._timeout,
            )
        except httpx.TimeoutException as error:
            raise LLMTimeoutError(f"LLM request timed out after {self._timeout}s") from error
        except httpx.HTTPError as error:
            raise LLMUnavailableError(f"LLM provider unreachable: {error}") from error

        if response.status_code == 401:
            raise MissingApiKeyError("LLM provider rejected the API key (401).")
        if response.status_code == 429:
            raise LLMRateLimitError("LLM provider rate-limited this request (429).")
        if response.status_code >= 500:
            raise LLMUnavailableError(f"LLM provider returned {response.status_code}")
        if response.status_code != 200:
            raise LLMUnavailableError(f"LLM provider returned {response.status_code}")

        try:
            payload = response.json()
            text = payload["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError) as error:
            raise LLMUnavailableError("Malformed response from LLM provider") from error
        if not isinstance(text, str) or not text.strip():
            raise LLMUnavailableError("LLM provider returned empty or non-text content")
        return LLMResponse(text=text, model=self._model)


class FakeLLMProvider(LLMProvider):
    """Deterministic provider for tests and key-free live verification.
    Returns a fixed response (or raises a fixed error) with no network call."""

    name = "fake"

    def __init__(self, response_text: str | None = None, error: Exception | None = None):
        self._response_text = response_text or DEFAULT_FAKE_RESPONSE
        self._error = error
        self.calls: list[tuple[str, str]] = []

    def generate(self, system_prompt: str, user_prompt: str) -> LLMResponse:
        self.calls.append((system_prompt, user_prompt))
        if self._error is not None:
            raise self._error
        return LLMResponse(text=self._response_text, model="fake-deterministic-v1")


DEFAULT_FAKE_RESPONSE = """{
  "summary": "Deterministic fake investigation for testing.",
  "likely_root_cause": {"service": "payment-service", "confidence": 0.5, "reasoning": "fake"},
  "timeline": [],
  "evidence": [],
  "contradicting_evidence": [],
  "missing_evidence": [],
  "recommended_checks": [],
  "recommended_actions": [],
  "investigation_notes": "fake provider"
}"""


def get_llm_provider(settings: Settings) -> LLMProvider:
    if settings.llm_provider == "fake":
        return FakeLLMProvider()
    if not settings.llm_api_key:
        return NullProvider()
    if settings.llm_provider == "openai":
        return OpenAIProvider(
            api_key=settings.llm_api_key, model=settings.llm_model,
            base_url=settings.llm_base_url, timeout_seconds=settings.llm_timeout_seconds,
        )
    raise ValueError(f"Unknown LLM_PROVIDER: {settings.llm_provider!r}")
