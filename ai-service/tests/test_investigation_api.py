import pytest
from fastapi.testclient import TestClient

from app.investigation.evidence import EvidenceCollector
from app.investigation.llm import FakeLLMProvider
from app.investigation.schema import EvidenceType
from app.investigation.service import InvestigationService, get_investigation_service
from app.investigation.store import InvestigationStore
from app.main import app
from tests.investigation_fixtures import StubIncidentClient, StubPrometheusClient, make_trained_predictor

INCIDENT_ID = "11111111-1111-1111-1111-111111111111"


@pytest.fixture
def client(tmp_path):
    collector = EvidenceCollector(
        incident_client=StubIncidentClient(), prometheus_client=StubPrometheusClient(),
        predictor=make_trained_predictor(tmp_path), window_seconds=20,
    )
    service = InvestigationService(collector=collector, llm_provider=FakeLLMProvider(), store=InvestigationStore())
    app.dependency_overrides[get_investigation_service] = lambda: service
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def client_incident_not_found(tmp_path):
    collector = EvidenceCollector(
        incident_client=StubIncidentClient(not_found=True), prometheus_client=StubPrometheusClient(),
        predictor=make_trained_predictor(tmp_path), window_seconds=20,
    )
    service = InvestigationService(collector=collector, llm_provider=FakeLLMProvider(), store=InvestigationStore())
    app.dependency_overrides[get_investigation_service] = lambda: service
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def client_backend_unavailable(tmp_path):
    collector = EvidenceCollector(
        incident_client=StubIncidentClient(unavailable=True), prometheus_client=StubPrometheusClient(),
        predictor=make_trained_predictor(tmp_path), window_seconds=20,
    )
    service = InvestigationService(collector=collector, llm_provider=FakeLLMProvider(), store=InvestigationStore())
    app.dependency_overrides[get_investigation_service] = lambda: service
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_create_investigation_returns_structured_result(client):
    response = client.post("/api/investigations", json={"incident_id": INCIDENT_ID})
    assert response.status_code == 200
    body = response.json()
    assert body["incident_id"] == INCIDENT_ID
    assert body["generated_by"] in ("llm", "fallback")
    assert "likely_root_cause" in body
    assert set(body["likely_root_cause"].keys()) == {"service", "confidence", "reasoning"}
    assert isinstance(body["evidence"], list)
    assert isinstance(body["missing_evidence"], list)
    assert isinstance(body["recommended_checks"], list)


def test_investigation_evidence_items_distinguish_fact_from_inference(client):
    response = client.post("/api/investigations", json={"incident_id": INCIDENT_ID})
    body = response.json()
    types = {item["type"] for item in body["evidence"]}
    assert types.issubset({t.value for t in EvidenceType})


def test_create_investigation_rejects_missing_incident_id(client):
    response = client.post("/api/investigations", json={})
    assert response.status_code == 422


def test_create_investigation_rejects_unknown_fields(client):
    response = client.post("/api/investigations", json={"incident_id": "x", "extra": 1})
    assert response.status_code == 422


def test_create_investigation_returns_404_for_unknown_incident(client_incident_not_found):
    response = client_incident_not_found.post("/api/investigations", json={"incident_id": "does-not-exist"})
    assert response.status_code == 404


def test_create_investigation_returns_502_when_backend_unreachable(client_backend_unavailable):
    response = client_backend_unavailable.post("/api/investigations", json={"incident_id": INCIDENT_ID})
    assert response.status_code == 502


def test_get_investigation_round_trips(client):
    created = client.post("/api/investigations", json={"incident_id": INCIDENT_ID}).json()
    fetched = client.get(f"/api/investigations/{created['investigation_id']}")
    assert fetched.status_code == 200
    assert fetched.json() == created


def test_get_unknown_investigation_returns_404(client):
    response = client.get("/api/investigations/does-not-exist")
    assert response.status_code == 404


def test_health_endpoint_unaffected_by_investigation_router(client):
    response = client.get("/health")
    assert response.status_code == 200
