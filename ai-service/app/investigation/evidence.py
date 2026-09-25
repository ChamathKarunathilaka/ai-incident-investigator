"""Evidence Collector: the only place that assembles what the LLM sees.

Bundles four sources into one InvestigationContext:
  - incident evidence (tool: get_incident / get_incident_evidence)
  - live Prometheus telemetry, best-effort (tool: get_service_metrics)
  - the Step 6 ML prediction (tool: get_root_cause_prediction)
  - recorded events - LIMITED: no live Kafka consumer. Step 10 adds events
    recorded on other backend incidents only when their request correlation
    and timestamp match this incident. Event IDs are deduplicated; aggregate
    counts from unrelated incidents are never copied. See docs/ai-investigation.md.

The LLM never calls these tools itself; the collector calls them once, and
everything it returns is treated as untrusted DATA by the prompt layer, not
instructions (see prompt.py).
"""
from __future__ import annotations

from dataclasses import dataclass, field

from app.investigation.incident_client import IncidentClient, IncidentServiceUnavailableError
from app.investigation.ml_bridge import (get_root_cause_prediction, incident_evidence_to_kafka_features,
                                        correlated_failure_events, correlated_event_features)
from app.investigation.schema import EvidenceDTO, IncidentDTO
from app.investigation.telemetry import PrometheusClient, PrometheusUnavailableError, metrics_to_ml_features
from app.ml.model import PredictionResult, RootCausePredictor


@dataclass
class InvestigationContext:
    incident: IncidentDTO
    prometheus_metrics: dict | None
    prometheus_error: str | None
    ml_prediction: PredictionResult | None
    ml_features_used: dict[str, float]
    recent_events: list[EvidenceDTO] = field(default_factory=list)
    related_evidence_error: str | None = None


def get_recent_events(incident: IncidentDTO) -> list[EvidenceDTO]:
    """Tool: get_recent_events (incident-scoped only - see module docstring)."""
    return [item for item in incident.evidence if item.event_id]


class EvidenceCollector:
    def __init__(self, incident_client: IncidentClient, prometheus_client: PrometheusClient,
                 predictor: RootCausePredictor, window_seconds: int):
        self._incident_client = incident_client
        self._prometheus_client = prometheus_client
        self._predictor = predictor
        self._window_seconds = window_seconds

    def collect(self, incident_id: str) -> InvestigationContext:
        incident = self._incident_client.get_incident(incident_id)

        try:
            metrics = self._prometheus_client.get_service_metrics(self._window_seconds)
            prometheus_error = None
        except PrometheusUnavailableError as error:
            metrics = None
            prometheus_error = str(error)

        features: dict[str, float] = {}
        if metrics is not None:
            features.update(metrics_to_ml_features(metrics))
        features.update(incident_evidence_to_kafka_features(incident))

        related_error = None
        related = []
        if any(e.event_id and e.correlation_id for e in incident.evidence):
            try:
                related = self._incident_client.list_incidents()
            except IncidentServiceUnavailableError as error:
                related_error = str(error)
        linked_events = correlated_failure_events(incident, related)
        for feature, count in correlated_event_features(linked_events).items():
            # The selected incident's aggregate can exceed its retained ten event rows.
            features[feature] = max(features.get(feature, 0.0), count)

        prediction = get_root_cause_prediction(self._predictor, incident, features)
        recent_events = list({e.event_id: e for e in [*get_recent_events(incident), *linked_events]}.values())

        return InvestigationContext(
            incident=incident,
            prometheus_metrics=metrics,
            prometheus_error=prometheus_error,
            ml_prediction=prediction,
            ml_features_used=features,
            recent_events=recent_events,
            related_evidence_error=related_error,
        )
