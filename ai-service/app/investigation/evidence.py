"""Evidence Collector: the only place that assembles what the LLM sees.

Bundles four sources into one InvestigationContext:
  - incident evidence (tool: get_incident / get_incident_evidence)
  - live Prometheus telemetry, best-effort (tool: get_service_metrics)
  - the Step 6 ML prediction (tool: get_root_cause_prediction)
  - recent events (tool: get_recent_events) - LIMITED: ai-service has no
    Kafka consumer of its own, so this returns only the Kafka events the
    incident's own detection evidence already recorded (their eventId), not
    a live topic query. This limitation is documented, not hidden - see
    docs/ai-investigation.md.

The LLM never calls these tools itself; the collector calls them once, and
everything it returns is treated as untrusted DATA by the prompt layer, not
instructions (see prompt.py).
"""
from __future__ import annotations

from dataclasses import dataclass, field

from app.investigation.incident_client import IncidentClient
from app.investigation.ml_bridge import get_root_cause_prediction, incident_evidence_to_kafka_features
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

        prediction = get_root_cause_prediction(self._predictor, incident, features)
        recent_events = get_recent_events(incident)

        return InvestigationContext(
            incident=incident,
            prometheus_metrics=metrics,
            prometheus_error=prometheus_error,
            ml_prediction=prediction,
            ml_features_used=features,
            recent_events=recent_events,
        )
