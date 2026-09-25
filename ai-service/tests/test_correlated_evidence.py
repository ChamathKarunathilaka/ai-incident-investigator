from datetime import timedelta
from unittest.mock import Mock

import httpx
import pytest

from app.investigation.evidence import EvidenceCollector
from app.investigation.fallback import build_fallback_investigation
from app.investigation.incident_client import IncidentClient, IncidentServiceUnavailableError
from app.investigation.ml_bridge import correlated_failure_events, correlated_event_features
from tests.investigation_fixtures import StubIncidentClient, StubPrometheusClient, make_incident, make_trained_predictor


def inventory():
    return make_incident(incidentType="INVENTORY_FAILURE", affectedService="inventory-service",
        updatedAt="2026-09-24T10:00:05Z", evidence=[
            {"timestamp": "2026-09-24T10:00:00Z", "signal": "INVENTORY_FAILURE", "value": 5,
             "threshold": 3, "windowSeconds": 60, "details": "five events"},
            {"timestamp": "2026-09-24T10:00:00Z", "signal": "InventoryReservationFailed", "value": 1,
             "threshold": 3, "windowSeconds": 60, "details": "recorded failure",
             "eventId": "inventory-event", "correlationId": "request-a"},
        ])


def order_event(correlation="request-a", event_id="order-event"):
    base = inventory()
    event = base.evidence[1].model_copy(update={"signal": "OrderRejected", "event_id": event_id,
                                              "correlation_id": correlation})
    return base.model_copy(update={"incident_type": "ORDER_FAILURE", "affected_service": "order-service",
                                   "incident_id": "another-incident", "evidence": [event]})


def test_linked_order_count_is_collected_without_copying_unrelated_aggregate():
    related = order_event()
    related.evidence.insert(0, inventory().evidence[0].model_copy(update={"signal": "ORDER_FAILURE", "value": 999}))
    counts = correlated_event_features(correlated_failure_events(inventory(), [related]))
    assert counts == {"inventory_failure_event_count": 1, "order_failure_event_count": 1}


def test_unrelated_correlation_cannot_change_root_cause_features():
    counts = correlated_event_features(correlated_failure_events(inventory(), [order_event("other-request")]))
    assert "order_failure_event_count" not in counts


def test_duplicate_event_ids_are_counted_once_across_incident_history():
    counts = correlated_event_features(correlated_failure_events(inventory(), [order_event(), order_event()]))
    assert counts["order_failure_event_count"] == 1


@pytest.mark.parametrize("seconds", [-61, 1])
def test_old_or_future_events_are_not_added(seconds):
    own = inventory()
    related = order_event()
    related.evidence[0] = related.evidence[0].model_copy(update={"timestamp": own.updated_at + timedelta(seconds=seconds)})
    assert "order_failure_event_count" not in correlated_event_features(correlated_failure_events(own, [related]))


def test_event_type_must_match_affected_service():
    related = order_event().model_copy(update={"affected_service": "user-service"})
    assert "order_failure_event_count" not in correlated_event_features(correlated_failure_events(inventory(), [related]))


def test_collector_preserves_own_aggregate_and_exposes_related_observations(tmp_path):
    client = StubIncidentClient(incident=inventory())
    client.list_incidents = lambda: [order_event()]
    context = EvidenceCollector(client, StubPrometheusClient(), make_trained_predictor(tmp_path), 20).collect("inventory")
    assert context.ml_features_used["inventory_failure_event_count"] == 5
    assert context.ml_features_used["order_failure_event_count"] == 1
    assert {e.event_id for e in context.recent_events} == {"inventory-event", "order-event"}
    result = build_fallback_investigation(context)
    assert any(e.signal == "OrderRejected" and e.type.value == "observed" for e in result.evidence)


def test_related_api_failure_keeps_own_evidence_and_reports_missing_data(tmp_path):
    client = StubIncidentClient(incident=inventory())
    client.list_incidents = Mock(side_effect=IncidentServiceUnavailableError("Related evidence unavailable"))
    context = EvidenceCollector(client, StubPrometheusClient(), make_trained_predictor(tmp_path), 20).collect("inventory")
    assert context.ml_features_used["inventory_failure_event_count"] == 5
    assert "order_failure_event_count" not in context.ml_features_used
    assert "Related evidence unavailable" in build_fallback_investigation(context).missing_evidence


def test_incident_list_client_parses_contract(monkeypatch):
    response = httpx.Response(200, json=[inventory().model_dump(mode="json", by_alias=True)],
                              request=httpx.Request("GET", "http://backend/api/incidents"))
    request = Mock(return_value=response)
    monkeypatch.setattr(httpx, "get", request)
    rows = IncidentClient("http://backend", 5).list_incidents()
    assert rows[0].incident_type == "INVENTORY_FAILURE"
    request.assert_called_once_with("http://backend/api/incidents", timeout=5)


@pytest.mark.parametrize("payload", [{"not": "a list"}, [{"invalid": "incident"}]])
def test_incident_list_client_rejects_malformed_data(monkeypatch, payload):
    response = httpx.Response(200, json=payload, request=httpx.Request("GET", "http://backend/api/incidents"))
    monkeypatch.setattr(httpx, "get", Mock(return_value=response))
    with pytest.raises(IncidentServiceUnavailableError):
        IncidentClient("http://backend", 5).list_incidents()


def test_incident_list_client_handles_transport_failure(monkeypatch):
    monkeypatch.setattr(httpx, "get", Mock(side_effect=httpx.ConnectError("unreachable")))
    with pytest.raises(IncidentServiceUnavailableError):
        IncidentClient("http://backend", 5).list_incidents()
