"""InvestigationService: orchestrates evidence collection, prompt
construction, the LLM call, response validation, and the deterministic
fallback - the only class the API layer talks to.

Depends on the LLMProvider abstraction and EvidenceCollector, never on a
vendor SDK directly, so either can be swapped/injected (see llm.py, and how
tests/conftest overrides get_investigation_service with a FakeLLMProvider).
"""
from __future__ import annotations

import json
import logging
import time
import uuid
from datetime import datetime, timezone

from pydantic import ValidationError

from app.investigation.config import get_settings
from app.investigation.evidence import EvidenceCollector
from app.investigation.fallback import build_fallback_investigation
from app.investigation.incident_client import IncidentClient
from app.investigation.llm import (
    LLMProvider,
    LLMProviderError,
    LLMRateLimitError,
    LLMTimeoutError,
    LLMUnavailableError,
    MissingApiKeyError,
    get_llm_provider,
)
from app.investigation.prompt import SYSTEM_PROMPT, build_user_prompt, parse_investigation_payload
from app.investigation.schema import GeneratedBy, InvestigationResult
from app.investigation.store import InvestigationStoreProtocol, get_investigation_store
from app.investigation.telemetry import PrometheusClient
from app.ml.model import get_predictor

logger = logging.getLogger("app.investigation")


class InvestigationService:
    def __init__(self, collector: EvidenceCollector, llm_provider: LLMProvider, store: InvestigationStoreProtocol):
        self._collector = collector
        self._llm = llm_provider
        self._store = store

    def investigate(self, incident_id: str) -> InvestigationResult:
        """May raise IncidentNotFoundError / IncidentServiceUnavailableError
        from the evidence collector - the API layer translates those to
        HTTP 404 / 502. LLM failures never propagate as exceptions from
        here: they always resolve to a fallback investigation instead."""
        investigation_id = str(uuid.uuid4())
        started = time.monotonic()

        context = self._collector.collect(incident_id)

        payload = None
        model_name: str | None = None
        failure_reason: str | None = None
        try:
            user_prompt = build_user_prompt(context)
            response = self._llm.generate(SYSTEM_PROMPT, user_prompt)
            payload = parse_investigation_payload(response.text)
            model_name = response.model
        except MissingApiKeyError:
            failure_reason = "missing_api_key"
        except LLMTimeoutError:
            failure_reason = "timeout"
        except LLMRateLimitError:
            failure_reason = "rate_limited"
        except LLMUnavailableError:
            failure_reason = "provider_unavailable"
        except (json.JSONDecodeError, ValidationError):
            failure_reason = "invalid_llm_output"
        except LLMProviderError:
            failure_reason = "provider_error"

        if payload is not None:
            generated_by = GeneratedBy.LLM
        else:
            payload = build_fallback_investigation(context)
            generated_by = GeneratedBy.FALLBACK

        duration_ms = (time.monotonic() - started) * 1000
        # Never log settings.llm_api_key or any other secret - only provider/model identifiers.
        logger.info(
            "investigation_id=%s incident_id=%s provider=%s model=%s generated_by=%s "
            "duration_ms=%.1f llm_failure_reason=%s",
            investigation_id, incident_id, self._llm.name, model_name, generated_by.value,
            duration_ms, failure_reason,
        )

        result = InvestigationResult(
            investigation_id=investigation_id,
            incident_id=incident_id,
            generated_by=generated_by,
            provider=self._llm.name,
            model_name=model_name,
            created_at=datetime.now(timezone.utc),
            **payload.model_dump(),
        )
        return self._store.save(result)

    def get(self, investigation_id: str) -> InvestigationResult | None:
        return self._store.find(investigation_id)


_collector: EvidenceCollector | None = None
_service: InvestigationService | None = None


def get_evidence_collector() -> EvidenceCollector:
    """Builds the singleton EvidenceCollector from current environment
    settings on first use. Shared by InvestigationService (the full LLM/
    fallback pipeline) and the Step 8 dashboard's lighter
    GET /api/ml/root-cause/for-incident/{id} endpoint, which needs the same
    real-telemetry-backed Step 6 prediction without the LLM step."""
    global _collector
    if _collector is None:
        settings = get_settings()
        _collector = EvidenceCollector(
            incident_client=IncidentClient(settings.backend_base_url, settings.http_timeout_seconds),
            prometheus_client=PrometheusClient(settings.prometheus_url, settings.http_timeout_seconds),
            predictor=get_predictor(),
            window_seconds=settings.investigation_window_seconds,
        )
    return _collector


def get_investigation_service() -> InvestigationService:
    """Builds the singleton InvestigationService from current environment
    settings on first use. Call app.investigation.service.reset() (or just
    construct InvestigationService directly, as tests do) to inject a
    FakeLLMProvider instead."""
    global _service
    if _service is None:
        settings = get_settings()
        _service = InvestigationService(
            collector=get_evidence_collector(), llm_provider=get_llm_provider(settings),
            store=get_investigation_store(),
        )
    return _service
