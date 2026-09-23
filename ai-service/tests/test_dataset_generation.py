"""Tests the pure, infra-free parts of scripts/generate_dataset.py: parsing
Event Observer's structured JSON logs into windowed counts, and writing CSV
rows with the correct schema. The live orchestration (booting real
services/Kafka/Prometheus) is exercised by generate_dataset.py itself and by
verify_step6.py, not by these unit tests.
"""
import csv
import io
import json
from datetime import datetime, timedelta, timezone

from app.ml.schema import FEATURE_COLUMNS, TARGET_COLUMN
from scripts import generate_dataset as gen


def _log_line(event_type: str, source_service: str, seconds_ago: float, operation="EVENT_RECEIVED") -> str:
    timestamp = datetime.now(timezone.utc) - timedelta(seconds=seconds_ago)
    return json.dumps({
        "operation": operation, "eventType": event_type, "sourceService": source_service,
        "eventTimestamp": timestamp.isoformat().replace("+00:00", "Z"),
    })


def test_event_counts_includes_events_within_window(tmp_path, monkeypatch):
    log_file = tmp_path / "event-observer-0.log"
    log_file.write_text(
        _log_line("PaymentFailed", "payment-service", 5) + "\n"
        + _log_line("PaymentFailed", "payment-service", 10) + "\n",
        encoding="utf-8",
    )
    monkeypatch.setitem(gen.log_paths, "event-observer", [log_file])
    counts = gen.event_counts(20)
    assert counts["payment-service"]["PaymentFailed"] == 2


def test_event_counts_excludes_events_older_than_window(tmp_path, monkeypatch):
    log_file = tmp_path / "event-observer-0.log"
    log_file.write_text(_log_line("PaymentFailed", "payment-service", 45) + "\n", encoding="utf-8")
    monkeypatch.setitem(gen.log_paths, "event-observer", [log_file])
    counts = gen.event_counts(20)
    assert counts.get("payment-service", {}).get("PaymentFailed", 0) == 0


def test_event_counts_ignores_non_event_received_rows(tmp_path, monkeypatch):
    log_file = tmp_path / "event-observer-0.log"
    log_file.write_text(_log_line("PaymentFailed", "payment-service", 5, operation="EVENT_REJECTED") + "\n",
                         encoding="utf-8")
    monkeypatch.setitem(gen.log_paths, "event-observer", [log_file])
    counts = gen.event_counts(20)
    assert counts.get("payment-service", {}).get("PaymentFailed", 0) == 0


def test_event_counts_skips_malformed_lines(tmp_path, monkeypatch):
    log_file = tmp_path / "event-observer-0.log"
    log_file.write_text("not json\n" + _log_line("PaymentFailed", "payment-service", 5) + "\n", encoding="utf-8")
    monkeypatch.setitem(gen.log_paths, "event-observer", [log_file])
    counts = gen.event_counts(20)
    assert counts["payment-service"]["PaymentFailed"] == 1


def test_write_rows_emits_one_row_per_context_with_full_schema(monkeypatch):
    monkeypatch.setattr(gen, "rows_written", 0)
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=FEATURE_COLUMNS + [TARGET_COLUMN])
    writer.writeheader()
    features = {name: 1.0 for name in FEATURE_COLUMNS
                if name not in ("incident_type", "affected_service", "downstream_service")}
    gen.write_rows(writer, "payment-service",
                    [("PAYMENT_FAILURE", "payment-service", None), ("ORDER_FAILURE", "order-service", None)],
                    features)
    buffer.seek(0)
    rows = list(csv.DictReader(buffer))
    assert len(rows) == 2
    assert {row["incident_type"] for row in rows} == {"PAYMENT_FAILURE", "ORDER_FAILURE"}
    assert all(row[TARGET_COLUMN] == "payment-service" for row in rows)
    assert all(row["downstream_service"] == "none" for row in rows)


def test_write_rows_preserves_downstream_service_when_given(monkeypatch):
    monkeypatch.setattr(gen, "rows_written", 0)
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=FEATURE_COLUMNS + [TARGET_COLUMN])
    writer.writeheader()
    features = {name: 0.0 for name in FEATURE_COLUMNS
                if name not in ("incident_type", "affected_service", "downstream_service")}
    gen.write_rows(writer, "payment-service",
                    [("DOWNSTREAM_FAILURE", "order-service", "payment-service")], features)
    buffer.seek(0)
    row = next(csv.DictReader(buffer))
    assert row["downstream_service"] == "payment-service"
