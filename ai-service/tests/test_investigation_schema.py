import pytest
from pydantic import ValidationError

from app.investigation.schema import InvestigationRequest
from tests.investigation_fixtures import INCIDENT_JSON, make_incident


def test_incident_dto_parses_backend_camel_case_json():
    incident = make_incident()
    assert incident.incident_id == INCIDENT_JSON["incidentId"]
    assert incident.incident_type == "ORDER_FAILURE"
    assert incident.affected_service == "order-service"
    assert incident.evidence[0].window_seconds == 60
    assert incident.evidence[0].event_id == INCIDENT_JSON["evidence"][0]["eventId"]


def test_incident_dto_handles_null_downstream_and_resolved_at():
    incident = make_incident()
    assert incident.downstream_service is None
    assert incident.resolved_at is None


def test_investigation_request_requires_incident_id():
    with pytest.raises(ValidationError):
        InvestigationRequest.model_validate({})


def test_investigation_request_rejects_unknown_fields():
    with pytest.raises(ValidationError):
        InvestigationRequest.model_validate({"incident_id": "abc", "unexpected": 1})


def test_investigation_request_accepts_valid_payload():
    request = InvestigationRequest.model_validate({"incident_id": "abc-123"})
    assert request.incident_id == "abc-123"
