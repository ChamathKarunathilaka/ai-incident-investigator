import json

import joblib
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.investigation.evidence import EvidenceCollector
from app.investigation.service import get_evidence_collector
from app.main import app
from app.ml.model import RootCausePredictor, get_predictor
from app.ml.prediction_store import InMemoryPredictionStore, get_prediction_store
from app.ml.schema import FEATURE_COLUMNS, ROOT_CAUSE_CLASSES
from scripts.train_model import build_pipeline
from tests.investigation_fixtures import StubIncidentClient, StubPrometheusClient, make_trained_predictor

INCIDENT_ID = "11111111-1111-1111-1111-111111111111"


@pytest.fixture
def client_without_model():
    empty = RootCausePredictor(model_path=__import__("pathlib").Path("/does/not/exist.joblib"),
                                metadata_path=__import__("pathlib").Path("/does/not/exist.json"))
    app.dependency_overrides[get_predictor] = lambda: empty
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def client_with_model(tmp_path):
    rows = []
    for label in ROOT_CAUSE_CLASSES:
        for i in range(6):
            row = {name: 0.0 for name in FEATURE_COLUMNS if name not in
                   ("incident_type", "affected_service", "downstream_service")}
            for key in row:
                if key.endswith("available"):
                    row[key] = 1.0
            if label == "payment-service":
                row["payment_failure_event_count"] = 8 + i
            row["incident_type"] = "PAYMENT_FAILURE"
            row["affected_service"] = label
            row["downstream_service"] = "none"
            row["root_cause_service"] = label
            rows.append(row)
    frame = pd.DataFrame(rows, columns=FEATURE_COLUMNS + ["root_cause_service"])
    pipeline = build_pipeline()
    pipeline.fit(frame[FEATURE_COLUMNS], frame["root_cause_service"])
    model_path = tmp_path / "model.joblib"
    metadata_path = tmp_path / "metadata.json"
    joblib.dump(pipeline, model_path)
    metadata_path.write_text(json.dumps({"model_version": "test-fixture-1.0.0"}), encoding="utf-8")

    predictor = RootCausePredictor(model_path=model_path, metadata_path=metadata_path)
    app.dependency_overrides[get_predictor] = lambda: predictor
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_predict_returns_503_when_model_missing(client_without_model):
    response = client_without_model.post("/api/ml/root-cause/predict", json={
        "incident_type": "PAYMENT_FAILURE", "affected_service": "payment-service", "features": {},
    })
    assert response.status_code == 503
    assert "train_model.py" in response.json()["detail"]


def test_predict_rejects_unknown_incident_type(client_with_model):
    response = client_with_model.post("/api/ml/root-cause/predict", json={
        "incident_type": "NOT_A_REAL_TYPE", "affected_service": "payment-service", "features": {},
    })
    assert response.status_code == 422


def test_predict_rejects_unknown_service_name(client_with_model):
    response = client_with_model.post("/api/ml/root-cause/predict", json={
        "incident_type": "PAYMENT_FAILURE", "affected_service": "not-a-service", "features": {},
    })
    assert response.status_code == 422


def test_predict_rejects_out_of_range_feature_values(client_with_model):
    response = client_with_model.post("/api/ml/root-cause/predict", json={
        "incident_type": "PAYMENT_FAILURE", "affected_service": "payment-service",
        "features": {"payment_error_rate": 1.5},
    })
    assert response.status_code == 422


def test_predict_rejects_unknown_extra_fields(client_with_model):
    response = client_with_model.post("/api/ml/root-cause/predict", json={
        "incident_type": "PAYMENT_FAILURE", "affected_service": "payment-service",
        "features": {}, "unexpected_field": 1,
    })
    assert response.status_code == 422


def test_predict_returns_ranked_candidates_and_valid_probabilities(client_with_model):
    response = client_with_model.post("/api/ml/root-cause/predict", json={
        "incident_type": "PAYMENT_FAILURE", "affected_service": "payment-service",
        "features": {"payment_failure_event_count": 12, "payment_error_rate": 0.8},
    })
    assert response.status_code == 200
    body = response.json()
    assert body["prediction"]["root_cause"] == "payment-service"
    assert set(body["prediction"].keys()) == {"root_cause", "confidence"}
    candidates = body["ranked_candidates"]
    assert len(candidates) == len(ROOT_CAUSE_CLASSES)
    probabilities = [c["probability"] for c in candidates]
    assert probabilities == sorted(probabilities, reverse=True)
    assert sum(probabilities) == pytest.approx(1.0, abs=1e-3)
    assert candidates[0]["service"] == body["prediction"]["root_cause"]
    assert len(body["supporting_features"]) > 0
    assert "model_version" in body and body["model_version"] == "test-fixture-1.0.0"


def test_predict_defaults_missing_feature_fields(client_with_model):
    response = client_with_model.post("/api/ml/root-cause/predict", json={
        "incident_type": "SERVICE_UNAVAILABLE", "affected_service": "order-service",
    })
    assert response.status_code == 200


def test_health_endpoint_still_works(client_with_model):
    response = client_with_model.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "UP", "service": "ai-service"}


@pytest.fixture
def client_for_incident(tmp_path):
    collector = EvidenceCollector(
        incident_client=StubIncidentClient(), prometheus_client=StubPrometheusClient(),
        predictor=make_trained_predictor(tmp_path), window_seconds=20,
    )
    app.dependency_overrides[get_evidence_collector] = lambda: collector
    prediction_store = InMemoryPredictionStore()
    app.dependency_overrides[get_prediction_store] = lambda: prediction_store
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def client_for_incident_not_found(tmp_path):
    collector = EvidenceCollector(
        incident_client=StubIncidentClient(not_found=True), prometheus_client=StubPrometheusClient(),
        predictor=make_trained_predictor(tmp_path), window_seconds=20,
    )
    app.dependency_overrides[get_evidence_collector] = lambda: collector
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def client_for_incident_backend_down(tmp_path):
    collector = EvidenceCollector(
        incident_client=StubIncidentClient(unavailable=True), prometheus_client=StubPrometheusClient(),
        predictor=make_trained_predictor(tmp_path), window_seconds=20,
    )
    app.dependency_overrides[get_evidence_collector] = lambda: collector
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_predict_for_incident_returns_real_evidence_backed_prediction(client_for_incident):
    response = client_for_incident.get(f"/api/ml/root-cause/for-incident/{INCIDENT_ID}")
    assert response.status_code == 200
    body = response.json()
    assert len(body["ranked_candidates"]) == len(ROOT_CAUSE_CLASSES)
    probabilities = [c["probability"] for c in body["ranked_candidates"]]
    assert sum(probabilities) == pytest.approx(1.0, abs=1e-3)


def test_recorded_prediction_can_be_retrieved_without_recomputing(client_for_incident):
    response = client_for_incident.post(f"/api/ml/root-cause/for-incident/{INCIDENT_ID}/record")
    assert response.status_code == 200
    recorded = response.json()
    assert recorded["incident_id"] == INCIDENT_ID
    assert recorded["result"]["model_version"] == "test-fixture-1.0.0"
    assert isinstance(recorded["features"], dict)
    fetched = client_for_incident.get(f"/api/ml/root-cause/predictions/{recorded['prediction_id']}")
    assert fetched.status_code == 200
    assert fetched.json() == recorded
    assert client_for_incident.get("/api/ml/root-cause/predictions/invalid").status_code == 404


def test_predict_for_incident_returns_404_for_unknown_incident(client_for_incident_not_found):
    response = client_for_incident_not_found.get(f"/api/ml/root-cause/for-incident/{INCIDENT_ID}")
    assert response.status_code == 404


def test_predict_for_incident_returns_502_when_backend_unreachable(client_for_incident_backend_down):
    response = client_for_incident_backend_down.get(f"/api/ml/root-cause/for-incident/{INCIDENT_ID}")
    assert response.status_code == 502


def test_predict_for_incident_returns_503_when_no_model_trained(tmp_path):
    collector = EvidenceCollector(
        incident_client=StubIncidentClient(), prometheus_client=StubPrometheusClient(),
        predictor=RootCausePredictor(model_path=tmp_path / "missing.joblib", metadata_path=tmp_path / "missing.json"),
        window_seconds=20,
    )
    app.dependency_overrides[get_evidence_collector] = lambda: collector
    try:
        response = TestClient(app).get(f"/api/ml/root-cause/for-incident/{INCIDENT_ID}")
        assert response.status_code == 503
    finally:
        app.dependency_overrides.clear()
