"""Step 6 feature schema for root-cause prediction.

This module is the single source of truth for the feature contract shared by
dataset generation (scripts/generate_dataset.py), training
(scripts/train_model.py) and the prediction API (app/api/ml_root_cause.py).
Column names, order and categorical vocabularies must not diverge between
those three uses, so everything imports from here instead of redefining them.

The features mirror what the existing Java backend's incident-detection
telemetry already observes (see backend's DetectionRules.MetricSnapshot and
PrometheusTelemetry, and Kafka's PaymentFailed/InventoryReservationFailed/
OrderRejected/OrderReviewRequired events) - nothing here is invented outside
the project's real telemetry surface, and none of it encodes the answer
(root_cause_service) directly.
"""
from __future__ import annotations

import pandas as pd

# Root-cause classes: the four real simulated services that can be a root
# cause in this architecture (see docs/ml-root-cause.md for how each class is
# produced by a controlled scenario).
ROOT_CAUSE_CLASSES = ["user-service", "order-service", "payment-service", "inventory-service"]

# Mirrors backend's Incident.Type enum (backend/src/main/java/.../incidents/Incident.java).
INCIDENT_TYPES = [
    "SERVICE_UNAVAILABLE",
    "HIGH_ERROR_RATE",
    "HIGH_LATENCY",
    "PAYMENT_FAILURE",
    "INVENTORY_FAILURE",
    "ORDER_FAILURE",
    "DOWNSTREAM_FAILURE",
]

# Mirrors backend's Incident.downstreamService, which is only set for
# DOWNSTREAM_FAILURE incidents raised against order-service.
DOWNSTREAM_SERVICES = ["payment-service", "inventory-service", "none"]

TARGET_COLUMN = "root_cause_service"

CATEGORICAL_COLUMNS = ["incident_type", "affected_service", "downstream_service"]

# (name, default) - default is used when a caller omits an optional signal.
# Availability defaults to 1 (up) because most services are healthy during
# any single incident; counts/rates default to 0 (no observed abnormality).
NUMERIC_COLUMNS: list[tuple[str, float]] = [
    ("user_available", 1.0),
    ("order_available", 1.0),
    ("payment_available", 1.0),
    ("inventory_available", 1.0),
    ("user_request_count", 0.0),
    ("user_error_rate", 0.0),
    ("user_latency_ms", 0.0),
    ("order_request_count", 0.0),
    ("order_error_rate", 0.0),
    ("order_latency_ms", 0.0),
    ("payment_request_count", 0.0),
    ("payment_error_rate", 0.0),
    ("payment_latency_ms", 0.0),
    ("inventory_request_count", 0.0),
    ("inventory_error_rate", 0.0),
    ("inventory_latency_ms", 0.0),
    ("payment_failure_event_count", 0.0),
    ("inventory_failure_event_count", 0.0),
    ("order_failure_event_count", 0.0),
    ("downstream_payment_failure_count", 0.0),
    ("downstream_inventory_failure_count", 0.0),
]
NUMERIC_COLUMN_NAMES = [name for name, _ in NUMERIC_COLUMNS]
NUMERIC_DEFAULTS = dict(NUMERIC_COLUMNS)

FEATURE_COLUMNS = CATEGORICAL_COLUMNS + NUMERIC_COLUMN_NAMES


def row_to_frame(row: dict) -> pd.DataFrame:
    """Build the single-row DataFrame the trained pipeline expects.

    Applies the same column order, categorical defaults ("none" for an unset
    downstream_service) and numeric defaults used when building the training
    dataset, so training and prediction see identically shaped input.
    """
    ordered: dict[str, object] = {}
    for column in CATEGORICAL_COLUMNS:
        value = row.get(column)
        ordered[column] = "none" if value in (None, "") else value
    for name, default in NUMERIC_COLUMNS:
        value = row.get(name)
        ordered[name] = float(default if value is None else value)
    return pd.DataFrame([ordered], columns=FEATURE_COLUMNS)
