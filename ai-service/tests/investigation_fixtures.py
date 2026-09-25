"""Shared test doubles/fixtures for the Step 7 investigation test suite.
Not a test module itself (no test_ prefix)."""
from __future__ import annotations

import json

import joblib
import pandas as pd

from app.investigation.schema import IncidentDTO
from app.ml.model import RootCausePredictor
from app.ml.schema import FEATURE_COLUMNS, ROOT_CAUSE_CLASSES
from scripts.train_model import build_pipeline


def make_trained_predictor(tmp_path) -> RootCausePredictor:
    """Same small, clearly-separable fixture used by tests/test_model.py -
    a classifier that reliably predicts payment-service when
    payment_failure_event_count is high, for deterministic investigation tests."""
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
                row["payment_latency_ms"] = 1000 + i
            elif label == "inventory-service":
                row["inventory_failure_event_count"] = 8 + i
            elif label == "order-service":
                row["order_available"] = 0.0
            elif label == "user-service":
                row["user_available"] = 0.0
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
    return RootCausePredictor(model_path=model_path, metadata_path=metadata_path)

INCIDENT_JSON = {
    "incidentId": "11111111-1111-1111-1111-111111111111",
    "detectedAt": "2026-09-24T10:00:00Z",
    "updatedAt": "2026-09-24T10:01:00Z",
    "resolvedAt": None,
    "incidentType": "ORDER_FAILURE",
    "severity": "HIGH",
    "affectedService": "order-service",
    "downstreamService": None,
    "title": "ORDER FAILURE: order-service",
    "description": "Repeated order failure",
    "status": "OPEN",
    "evidence": [
        {
            "timestamp": "2026-09-24T10:00:00Z",
            "signal": "ORDER_FAILURE",
            "value": 5.0,
            "threshold": 3.0,
            "windowSeconds": 60,
            "details": "Distinct Kafka event IDs in rolling event-time window",
            "eventId": "22222222-2222-2222-2222-222222222222",
            "correlationId": "corr-1",
        }
    ],
    "correlationId": "corr-1",
    "source": "KAFKA",
}


def make_incident(**overrides) -> IncidentDTO:
    data = dict(INCIDENT_JSON)
    data.update(overrides)
    return IncidentDTO.model_validate(data)


class StubIncidentClient:
    def __init__(self, incident: IncidentDTO | None = None, not_found: bool = False, unavailable: bool = False):
        self._incident = incident or make_incident()
        self._not_found = not_found
        self._unavailable = unavailable

    def get_incident(self, incident_id: str) -> IncidentDTO:
        from app.investigation.incident_client import IncidentNotFoundError, IncidentServiceUnavailableError
        if self._not_found:
            raise IncidentNotFoundError(incident_id)
        if self._unavailable:
            raise IncidentServiceUnavailableError("backend down")
        return self._incident

    def list_incidents(self) -> list[IncidentDTO]:
        return []


class StubPrometheusClient:
    def __init__(self, metrics: dict | None = None, unavailable: bool = False):
        self._metrics = metrics
        self._unavailable = unavailable

    def get_service_metrics(self, window_seconds: int) -> dict:
        from app.investigation.telemetry import PrometheusUnavailableError
        if self._unavailable:
            raise PrometheusUnavailableError("prometheus down")
        if self._metrics is not None:
            return self._metrics
        return {
            "user-service": {"available": True, "request_count": 10.0, "error_rate": 0.0, "latency_ms": 5.0},
            "order-service": {"available": True, "request_count": 10.0, "error_rate": 0.5, "latency_ms": 50.0,
                               "downstream_payment_failure_count": 4.0, "downstream_inventory_failure_count": 0.0},
            "payment-service": {"available": True, "request_count": 10.0, "error_rate": 0.6, "latency_ms": 1200.0},
            "inventory-service": {"available": True, "request_count": 10.0, "error_rate": 0.0, "latency_ms": 10.0},
        }
