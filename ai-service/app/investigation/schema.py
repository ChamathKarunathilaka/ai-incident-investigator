"""Step 7 data contracts.

IncidentDTO/EvidenceDTO mirror the Java backend's Incident/Incident.Evidence
records exactly (backend/src/main/java/.../incidents/Incident.java) - field
names match the JSON the backend actually serializes. Everything below that
is this service's own investigation schema.
"""
from __future__ import annotations

from datetime import datetime
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field


class EvidenceDTO(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    timestamp: datetime
    signal: str
    value: float
    threshold: float
    window_seconds: int = Field(alias="windowSeconds")
    details: str
    event_id: str | None = Field(default=None, alias="eventId")
    correlation_id: str | None = Field(default=None, alias="correlationId")


class IncidentDTO(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    incident_id: str = Field(alias="incidentId")
    detected_at: datetime = Field(alias="detectedAt")
    updated_at: datetime = Field(alias="updatedAt")
    resolved_at: datetime | None = Field(default=None, alias="resolvedAt")
    incident_type: str = Field(alias="incidentType")
    severity: str
    affected_service: str = Field(alias="affectedService")
    downstream_service: str | None = Field(default=None, alias="downstreamService")
    title: str
    description: str
    status: str
    evidence: list[EvidenceDTO] = Field(default_factory=list)
    correlation_id: str | None = Field(default=None, alias="correlationId")
    source: str


# --- Investigation output schema ------------------------------------------------

class EvidenceType(str, Enum):
    """The categories the LLM (or the deterministic fallback) must sort every
    claim into. This distinction is the core safety property of Step 7: a
    hypothesis must never be presented as an observed fact."""

    OBSERVED = "observed"           # a measured value from the incident record or live telemetry
    ML_PREDICTION = "ml_prediction"  # Step 6's classifier output - a model's probability, not truth
    INFERENCE = "inference"          # a hypothesis reasoned from the observed facts above
    MISSING = "missing"              # evidence that would help but was not available


class InvestigationEvidenceItem(BaseModel):
    type: EvidenceType
    signal: str
    value: str | None = None
    interpretation: str


class RootCauseHypothesis(BaseModel):
    service: str
    confidence: float = Field(ge=0.0, le=1.0)
    reasoning: str


class GeneratedBy(str, Enum):
    LLM = "llm"
    FALLBACK = "fallback"


class InvestigationResult(BaseModel):
    investigation_id: str
    incident_id: str
    generated_by: GeneratedBy
    provider: str
    model_name: str | None
    summary: str
    likely_root_cause: RootCauseHypothesis
    timeline: list[str]
    evidence: list[InvestigationEvidenceItem]
    contradicting_evidence: list[str]
    missing_evidence: list[str]
    recommended_checks: list[str]
    recommended_actions: list[str]
    investigation_notes: str
    created_at: datetime


class InvestigationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    incident_id: str


class LLMInvestigationPayload(BaseModel):
    """The subset of InvestigationResult the LLM itself is asked to produce
    as JSON. The service fills in investigation_id/incident_id/provider/
    model_name/generated_by/created_at afterward - the model never invents
    those, and this is also exactly what response parsing validates the raw
    LLM text against before it is trusted."""

    model_config = ConfigDict(extra="forbid")

    summary: str
    likely_root_cause: RootCauseHypothesis
    timeline: list[str]
    evidence: list[InvestigationEvidenceItem]
    contradicting_evidence: list[str]
    missing_evidence: list[str]
    recommended_checks: list[str]
    recommended_actions: list[str]
    investigation_notes: str
