import pytest

from app.investigation.evidence import EvidenceCollector, get_recent_events
from app.investigation.incident_client import IncidentNotFoundError
from tests.investigation_fixtures import StubIncidentClient, StubPrometheusClient, make_incident, make_trained_predictor


def test_get_recent_events_returns_only_evidence_with_event_ids():
    incident = make_incident()
    events = get_recent_events(incident)
    assert len(events) == 1
    assert events[0].event_id == incident.evidence[0].event_id


def test_get_recent_events_excludes_metric_evidence_without_event_id():
    incident = make_incident(evidence=[{
        "timestamp": "2026-09-24T10:00:00Z", "signal": "HIGH_LATENCY", "value": 1200.0,
        "threshold": 1000.0, "windowSeconds": 60, "details": "mean latency", "eventId": None, "correlationId": None,
    }])
    assert get_recent_events(incident) == []


def test_collect_merges_prometheus_features_and_kafka_derived_incident_evidence(tmp_path):
    predictor = make_trained_predictor(tmp_path)
    collector = EvidenceCollector(
        incident_client=StubIncidentClient(), prometheus_client=StubPrometheusClient(),
        predictor=predictor, window_seconds=20,
    )
    context = collector.collect("11111111-1111-1111-1111-111111111111")
    assert context.prometheus_error is None
    assert context.prometheus_metrics is not None
    # order_failure_event_count comes from the incident's own recorded evidence (value=5.0), not Prometheus.
    assert context.ml_features_used["order_failure_event_count"] == 5.0
    assert context.ml_features_used["payment_latency_ms"] == 1200.0
    assert context.ml_prediction is not None


def test_collect_survives_prometheus_being_unavailable(tmp_path):
    predictor = make_trained_predictor(tmp_path)
    collector = EvidenceCollector(
        incident_client=StubIncidentClient(), prometheus_client=StubPrometheusClient(unavailable=True),
        predictor=predictor, window_seconds=20,
    )
    context = collector.collect("11111111-1111-1111-1111-111111111111")
    assert context.prometheus_metrics is None
    assert "prometheus down" in context.prometheus_error
    # ML prediction still runs, using only the incident's own evidence-derived features.
    assert context.ml_prediction is not None


def test_collect_returns_none_prediction_when_no_model_trained(tmp_path):
    predictor_path = tmp_path / "missing.joblib"
    from app.ml.model import RootCausePredictor
    predictor = RootCausePredictor(model_path=predictor_path, metadata_path=tmp_path / "missing.json")
    collector = EvidenceCollector(
        incident_client=StubIncidentClient(), prometheus_client=StubPrometheusClient(),
        predictor=predictor, window_seconds=20,
    )
    context = collector.collect("11111111-1111-1111-1111-111111111111")
    assert context.ml_prediction is None


def test_collect_propagates_incident_not_found(tmp_path):
    predictor = make_trained_predictor(tmp_path)
    collector = EvidenceCollector(
        incident_client=StubIncidentClient(not_found=True), prometheus_client=StubPrometheusClient(),
        predictor=predictor, window_seconds=20,
    )
    with pytest.raises(IncidentNotFoundError):
        collector.collect("does-not-exist")
