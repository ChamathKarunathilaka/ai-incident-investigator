from app.ml.schema import (
    CATEGORICAL_COLUMNS,
    FEATURE_COLUMNS,
    NUMERIC_COLUMN_NAMES,
    ROOT_CAUSE_CLASSES,
    TARGET_COLUMN,
    row_to_frame,
)


def test_feature_columns_is_categorical_then_numeric_in_fixed_order():
    assert FEATURE_COLUMNS == CATEGORICAL_COLUMNS + NUMERIC_COLUMN_NAMES
    assert TARGET_COLUMN not in FEATURE_COLUMNS


def test_root_cause_classes_are_the_four_real_services():
    assert set(ROOT_CAUSE_CLASSES) == {"user-service", "order-service", "payment-service", "inventory-service"}


def test_row_to_frame_fills_defaults_for_missing_signals():
    frame = row_to_frame({"incident_type": "PAYMENT_FAILURE", "affected_service": "payment-service"})
    assert list(frame.columns) == FEATURE_COLUMNS
    assert frame.loc[0, "downstream_service"] == "none"
    assert frame.loc[0, "payment_available"] == 1.0
    assert frame.loc[0, "payment_failure_event_count"] == 0.0


def test_row_to_frame_preserves_provided_values_and_order():
    row = {"incident_type": "HIGH_LATENCY", "affected_service": "payment-service",
           "downstream_service": None, "payment_latency_ms": 1450.0, "payment_error_rate": 0.7}
    frame = row_to_frame(row)
    assert frame.loc[0, "payment_latency_ms"] == 1450.0
    assert frame.loc[0, "payment_error_rate"] == 0.7
    assert frame.loc[0, "downstream_service"] == "none"


def test_row_to_frame_never_includes_the_target_column():
    frame = row_to_frame({"incident_type": "ORDER_FAILURE", "affected_service": "order-service"})
    assert TARGET_COLUMN not in frame.columns
