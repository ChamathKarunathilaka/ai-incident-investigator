from app.investigation.evidence import InvestigationContext
from app.investigation.fallback import build_fallback_investigation
from app.investigation.schema import EvidenceType
from app.ml.model import Candidate, PredictionResult, SupportingFeature
from tests.investigation_fixtures import make_incident


def _prediction(root_cause="payment-service", confidence=0.7) -> PredictionResult:
    return PredictionResult(
        model_version="v1", root_cause=root_cause, confidence=confidence,
        ranked_candidates=[Candidate(root_cause, confidence), Candidate("order-service", 1 - confidence)],
        supporting_features=[SupportingFeature("payment_failure_event_count", 0.3)],
    )


def test_fallback_is_clearly_labeled_as_non_llm():
    context = InvestigationContext(
        incident=make_incident(), prometheus_metrics=None, prometheus_error="down",
        ml_prediction=None, ml_features_used={}, recent_events=[],
    )
    payload = build_fallback_investigation(context)
    assert "DETERMINISTIC FALLBACK" in payload.investigation_notes
    assert "no language model" in payload.investigation_notes.lower() or "without a language model" in payload.investigation_notes.lower()


def test_fallback_uses_ml_prediction_as_hypothesis_not_fact():
    prediction = _prediction()
    context = InvestigationContext(
        incident=make_incident(), prometheus_metrics=None, prometheus_error=None,
        ml_prediction=prediction, ml_features_used={"payment_failure_event_count": 7.0}, recent_events=[],
    )
    payload = build_fallback_investigation(context)
    assert payload.likely_root_cause.service == "payment-service"
    assert payload.likely_root_cause.confidence == 0.7
    ml_items = [e for e in payload.evidence if e.type == EvidenceType.ML_PREDICTION]
    assert len(ml_items) == 2  # one per ranked candidate
    observed_items = [e for e in payload.evidence if e.type == EvidenceType.OBSERVED]
    assert len(observed_items) >= 1


def test_fallback_reports_unknown_root_cause_without_a_model():
    context = InvestigationContext(
        incident=make_incident(), prometheus_metrics=None, prometheus_error=None,
        ml_prediction=None, ml_features_used={}, recent_events=[],
    )
    payload = build_fallback_investigation(context)
    assert payload.likely_root_cause.service == "unknown"
    assert payload.likely_root_cause.confidence == 0.0
    assert any("no trained" in item.lower() for item in payload.missing_evidence)


def test_fallback_records_missing_prometheus_evidence():
    context = InvestigationContext(
        incident=make_incident(), prometheus_metrics=None, prometheus_error="connection refused",
        ml_prediction=_prediction(), ml_features_used={}, recent_events=[],
    )
    payload = build_fallback_investigation(context)
    assert any("connection refused" in item for item in payload.missing_evidence)


def test_fallback_always_notes_kafka_and_deployment_limitations():
    context = InvestigationContext(
        incident=make_incident(), prometheus_metrics=None, prometheus_error=None,
        ml_prediction=_prediction(), ml_features_used={}, recent_events=[],
    )
    payload = build_fallback_investigation(context)
    joined = " ".join(payload.missing_evidence).lower()
    assert "kafka" in joined
    assert "deployment" in joined


def test_fallback_flags_contradiction_when_predicted_service_looks_healthy():
    context = InvestigationContext(
        incident=make_incident(),
        prometheus_metrics={"payment-service": {"available": True, "error_rate": 0.0, "latency_ms": 5.0}},
        prometheus_error=None, ml_prediction=_prediction(), ml_features_used={}, recent_events=[],
    )
    payload = build_fallback_investigation(context)
    assert len(payload.contradicting_evidence) == 1
    assert "payment-service" in payload.contradicting_evidence[0]


def test_fallback_recommends_checking_predicted_service_when_it_differs_from_affected_service():
    context = InvestigationContext(
        incident=make_incident(affected_service="order-service"), prometheus_metrics=None, prometheus_error=None,
        ml_prediction=_prediction(root_cause="payment-service"), ml_features_used={}, recent_events=[],
    )
    payload = build_fallback_investigation(context)
    assert any("payment-service" in check for check in payload.recommended_checks)
