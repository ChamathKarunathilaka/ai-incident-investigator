"""Tool: get_root_cause_prediction.

Calls the existing Step 6 classifier in-process (same FastAPI app - no HTTP
hop needed, so no ML_SERVICE_URL is introduced; see docs/ai-investigation.md
for why). This module only builds the feature vector Step 6 expects from
whatever real evidence the collector gathered; it does not retrain or
replace the Step 6 model.
"""
from __future__ import annotations

from datetime import timedelta

from app.investigation.schema import EvidenceDTO, IncidentDTO
from app.ml.model import ModelNotAvailableError, PredictionResult, RootCausePredictor


EVENT_FEATURES = {
    "PaymentFailed": ("payment-service", "payment_failure_event_count"),
    "InventoryReservationFailed": ("inventory-service", "inventory_failure_event_count"),
    "OrderRejected": ("order-service", "order_failure_event_count"),
    "OrderReviewRequired": ("order-service", "order_failure_event_count"),
}


def correlated_failure_events(incident: IncidentDTO, related: list[IncidentDTO]) -> list[EvidenceDTO]:
    """Only actual event IDs sharing this incident's request correlations/window.

    Do not copy another incident's aggregate count: it can contain unrelated
    requests. Recorded evidence is bounded by the backend's evidence retention.
    """
    correlations = {e.correlation_id for e in incident.evidence if e.event_id and e.correlation_id}
    if not correlations:
        return []
    window = max((e.window_seconds for e in incident.evidence), default=0)
    lower = incident.updated_at - timedelta(seconds=window)
    events = {}
    for source in [incident, *related]:
        for item in source.evidence:
            contract = EVENT_FEATURES.get(item.signal)
            if (contract and source.affected_service == contract[0] and item.event_id
                    and item.correlation_id in correlations
                    and lower <= item.timestamp <= incident.updated_at):
                events.setdefault(item.event_id, item)
    return list(events.values())


def correlated_event_features(events: list[EvidenceDTO]) -> dict[str, float]:
    counts: dict[str, float] = {}
    for event in events:
        feature = EVENT_FEATURES[event.signal][1]
        counts[feature] = counts.get(feature, 0.0) + 1.0
    return counts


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
