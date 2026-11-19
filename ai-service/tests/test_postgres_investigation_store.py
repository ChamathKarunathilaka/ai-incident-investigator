"""Runs after the backend Flyway migration against a disposable PostgreSQL DB."""
import os
import uuid
from datetime import datetime, timezone

import psycopg
import pytest

from app.investigation.schema import GeneratedBy, InvestigationResult, RootCauseHypothesis
from app.investigation.store import PostgresInvestigationStore


pytestmark = pytest.mark.skipif(not os.getenv("POSTGRES_TEST_HOST"), reason="requires PostgreSQL")


def test_investigation_survives_a_new_store_instance():
    connection = dict(
        host=os.environ["POSTGRES_TEST_HOST"],
        port=int(os.getenv("POSTGRES_TEST_PORT", "5432")),
        dbname="ai_incident_investigator", user=os.environ["POSTGRES_TEST_USER"],
        password=os.environ["POSTGRES_TEST_PASSWORD"],
    )
    incident_id = uuid.uuid4()
    with psycopg.connect(**connection) as database:
        database.execute(
            """INSERT INTO incident_app.incidents
               (incident_id, detected_at, updated_at, incident_type, severity,
                affected_service, title, description, status, source)
               VALUES (%s, now(), now(), 'HIGH_ERROR_RATE', 'HIGH',
                       'payment-service', 'Failures', 'Test', 'OPEN', 'PROMETHEUS')""",
            (incident_id,),
        )

    result = InvestigationResult(
        investigation_id=str(uuid.uuid4()), incident_id=str(incident_id),
        generated_by=GeneratedBy.FALLBACK, provider="fake", model_name=None,
        summary="Payment failures observed",
        likely_root_cause=RootCauseHypothesis(service="payment-service", confidence=0.7,
                                              reasoning="Observed failure rate"),
        timeline=["Failure detected"], evidence=[], contradicting_evidence=[],
        missing_evidence=["deployment history"], recommended_checks=["Inspect payment logs"],
        recommended_actions=["Check downstream status"], investigation_notes="fallback",
        created_at=datetime.now(timezone.utc),
    )
    first = PostgresInvestigationStore(**connection)
    assert first.save(result) == result
    second = PostgresInvestigationStore(**connection)
    assert second.find(result.investigation_id) == result
    assert second.find("invalid-id") is None
    assert second.find(str(uuid.uuid4())) is None
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        first.save(result.model_copy(update={
            "investigation_id": str(uuid.uuid4()), "incident_id": str(uuid.uuid4()),
        }))

    with psycopg.connect(**connection) as database:
        row = database.execute(
            "SELECT generated_by, result->>'summary' FROM incident_app.investigation_results "
            "WHERE investigation_id = %s", (uuid.UUID(result.investigation_id),),
        ).fetchone()
    assert row == ("fallback", "Payment failures observed")
