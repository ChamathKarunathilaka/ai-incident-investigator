"""POST /api/ml/root-cause/predict - Step 6 deterministic ML baseline.

Accepts structured incident/evidence features (not free text) and returns the
trained model's own ranked root-cause probabilities. See
docs/ml-root-cause.md for the feature schema, training pipeline and
limitations.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.investigation.evidence import EvidenceCollector
from app.investigation.incident_client import IncidentNotFoundError, IncidentServiceUnavailableError
from app.investigation.service import get_evidence_collector
from app.ml.prediction_store import PredictionStoreProtocol, get_prediction_store
from app.ml.model import ModelNotAvailableError, RootCausePredictor, get_predictor
from app.ml.schema import DOWNSTREAM_SERVICES, INCIDENT_TYPES, ROOT_CAUSE_CLASSES

router = APIRouter(prefix="/api/ml/root-cause", tags=["ml"])

IncidentType = Literal[tuple(INCIDENT_TYPES)]
ServiceName = Literal[tuple(ROOT_CAUSE_CLASSES)]
DownstreamService = Literal[tuple(DOWNSTREAM_SERVICES)]


class Features(BaseModel):
    """Observable telemetry evidence. All fields are optional; an omitted
    signal defaults to "no observed abnormality" (0), except *_available
    which defaults to 1 (up) - see app/ml/schema.py NUMERIC_COLUMNS."""

    model_config = {"extra": "forbid"}

    user_available: int = Field(default=1, ge=0, le=1)
    order_available: int = Field(default=1, ge=0, le=1)
    payment_available: int = Field(default=1, ge=0, le=1)
    inventory_available: int = Field(default=1, ge=0, le=1)

    user_request_count: float = Field(default=0, ge=0)
    user_error_rate: float = Field(default=0, ge=0, le=1)
    user_latency_ms: float = Field(default=0, ge=0)

    order_request_count: float = Field(default=0, ge=0)
    order_error_rate: float = Field(default=0, ge=0, le=1)
    order_latency_ms: float = Field(default=0, ge=0)

    payment_request_count: float = Field(default=0, ge=0)
    payment_error_rate: float = Field(default=0, ge=0, le=1)
    payment_latency_ms: float = Field(default=0, ge=0)

    inventory_request_count: float = Field(default=0, ge=0)
    inventory_error_rate: float = Field(default=0, ge=0, le=1)
    inventory_latency_ms: float = Field(default=0, ge=0)

    payment_failure_event_count: float = Field(default=0, ge=0)
    inventory_failure_event_count: float = Field(default=0, ge=0)
    order_failure_event_count: float = Field(default=0, ge=0)

    downstream_payment_failure_count: float = Field(default=0, ge=0)
    downstream_inventory_failure_count: float = Field(default=0, ge=0)


class PredictRequest(BaseModel):
    model_config = {"extra": "forbid"}

    incident_type: IncidentType
    affected_service: ServiceName
    downstream_service: DownstreamService | None = None
    features: Features = Field(default_factory=Features)


class Candidate(BaseModel):
    service: str
    probability: float


class Prediction(BaseModel):
    root_cause: str
    confidence: float


class SupportingFeature(BaseModel):
    feature: str
    importance: float


class PredictResponse(BaseModel):
    model_version: str
    prediction: Prediction
    ranked_candidates: list[Candidate]
    supporting_features: list[SupportingFeature]
    disclaimer: str = (
        "Ranked by a classical ML model trained on simulated controlled-failure "
        "scenarios. This reflects learned correlation, not a proof of causality; "
        "deeper multi-source investigation is Step 7."
    )


class PredictionRecord(BaseModel):
    prediction_id: str
    incident_id: str
    created_at: datetime
    features: dict[str, float]
    result: PredictResponse


@router.post("/predict", response_model=PredictResponse)
def predict(request: PredictRequest, predictor: RootCausePredictor = Depends(get_predictor)) -> PredictResponse:
    try:
        result = predictor.predict(
            incident_type=request.incident_type,
            affected_service=request.affected_service,
            downstream_service=request.downstream_service,
            features=request.features.model_dump(),
        )
    except ModelNotAvailableError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    return _to_response(result)


@router.get("/for-incident/{incident_id}", response_model=PredictResponse)
def predict_for_incident(
    incident_id: str, collector: EvidenceCollector = Depends(get_evidence_collector)
) -> PredictResponse:
    """Step 8 convenience endpoint: gathers the same real live telemetry
    Step 7's investigation agent uses (see EvidenceCollector) and returns
    just the Step 6 prediction, without running an LLM call - lets the
    dashboard show an accurate, real-evidence-backed root-cause section
    immediately on selecting an incident, before the user asks for a full
    AI investigation. Does not replace POST /predict."""
    context = _prediction_context(incident_id, collector)
    return _to_response(context.ml_prediction)


@router.post("/for-incident/{incident_id}/record", response_model=PredictionRecord)
def record_prediction_for_incident(
    incident_id: str, collector: EvidenceCollector = Depends(get_evidence_collector),
    store: PredictionStoreProtocol = Depends(get_prediction_store),
) -> PredictionRecord:
    """Take a fresh prediction and save its model output and input features."""
    context = _prediction_context(incident_id, collector)
    record = PredictionRecord(
        prediction_id=str(uuid.uuid4()), incident_id=context.incident.incident_id,
        created_at=datetime.now(timezone.utc), features=context.ml_features_used,
        result=_to_response(context.ml_prediction),
    )
    return PredictionRecord.model_validate(store.save(record.model_dump(mode="json")))


@router.get("/predictions/{prediction_id}", response_model=PredictionRecord)
def get_recorded_prediction(
    prediction_id: str, store: PredictionStoreProtocol = Depends(get_prediction_store),
) -> PredictionRecord:
    record = store.find(prediction_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Prediction not found")
    return PredictionRecord.model_validate(record)


def _prediction_context(incident_id: str, collector: EvidenceCollector):
    try:
        context = collector.collect(incident_id)
    except IncidentNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except IncidentServiceUnavailableError as error:
        raise HTTPException(status_code=502, detail=str(error)) from error
    if context.ml_prediction is None:
        raise HTTPException(status_code=503, detail="No trained root-cause model is available.")
    return context


def _to_response(result) -> PredictResponse:
    return PredictResponse(
        model_version=result.model_version,
        prediction=Prediction(root_cause=result.root_cause, confidence=result.confidence),
        ranked_candidates=[Candidate(service=c.service, probability=c.probability) for c in result.ranked_candidates],
        supporting_features=[SupportingFeature(feature=f.feature, importance=f.importance)
                              for f in result.supporting_features],
    )
