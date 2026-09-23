"""Tool: get_root_cause_prediction.

Calls the existing Step 6 classifier in-process (same FastAPI app - no HTTP
hop needed, so no ML_SERVICE_URL is introduced; see docs/ai-investigation.md
for why). This module only builds the feature vector Step 6 expects from
whatever real evidence the collector gathered; it does not retrain or
replace the Step 6 model.
"""
from __future__ import annotations

from app.investigation.schema import IncidentDTO
from app.ml.model import ModelNotAvailableError, PredictionResult, RootCausePredictor


def incident_evidence_to_kafka_features(incident: IncidentDTO) -> dict[str, float]:
    """Business (Kafka-sourced) incidents record their triggering event count
    as the first Evidence entry (see backend's DetectionRules.business()).
    This reuses that real, already-recorded count - it does not query Kafka
    live (ai-service has no Kafka consumer; see get_recent_events)."""
    feature_by_type = {
        "PAYMENT_FAILURE": "payment_failure_event_count",
        "INVENTORY_FAILURE": "inventory_failure_event_count",
        "ORDER_FAILURE": "order_failure_event_count",
    }
    feature = feature_by_type.get(incident.incident_type)
    if feature is None or not incident.evidence:
        return {}
    return {feature: float(incident.evidence[0].value)}


def get_root_cause_prediction(
    predictor: RootCausePredictor, incident: IncidentDTO, features: dict[str, float]
) -> PredictionResult | None:
    """Tool: get_root_cause_prediction. Returns None (not an error) when no
    model has been trained yet - the caller treats that as missing evidence,
    matching Step 6's own 503 behavior for the same condition."""
    if not predictor.available():
        return None
    try:
        return predictor.predict(
            incident_type=incident.incident_type,
            affected_service=incident.affected_service,
            downstream_service=incident.downstream_service,
            features=features,
        )
    except ModelNotAvailableError:
        return None
