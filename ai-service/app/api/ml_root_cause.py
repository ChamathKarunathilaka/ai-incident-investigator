"""POST /api/ml/root-cause/predict - Step 6 deterministic ML baseline.

Accepts structured incident/evidence features (not free text) and returns the
trained model's own ranked root-cause probabilities. See
docs/ml-root-cause.md for the feature schema, training pipeline and
limitations.
"""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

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
    return PredictResponse(
        model_version=result.model_version,
        prediction=Prediction(root_cause=result.root_cause, confidence=result.confidence),
        ranked_candidates=[Candidate(service=c.service, probability=c.probability) for c in result.ranked_candidates],
        supporting_features=[SupportingFeature(feature=f.feature, importance=f.importance)
                              for f in result.supporting_features],
    )
