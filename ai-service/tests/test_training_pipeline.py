"""Tests the training pipeline's plumbing (build, fit, determinism) using a
small synthetic-but-schema-correct fixture. This does NOT stand in for the
real dataset produced by scripts/generate_dataset.py - it only proves the
pipeline/reproducibility mechanics are correct, independent of live infra.
"""
import numpy as np
import pandas as pd
import pytest

from app.ml.schema import FEATURE_COLUMNS, ROOT_CAUSE_CLASSES
from scripts.train_model import RANDOM_STATE, build_pipeline


@pytest.fixture
def fixture_frame() -> pd.DataFrame:
    rng = np.random.default_rng(0)
    rows = []
    for label in ROOT_CAUSE_CLASSES:
        for _ in range(6):
            row = {name: 0.0 for name in FEATURE_COLUMNS if name not in
                   ("incident_type", "affected_service", "downstream_service")}
            for key in row:
                if key.endswith("available"):
                    row[key] = 1.0
                else:
                    row[key] = float(rng.integers(0, 5))
            # Give each class's dominant signal a clear boost so the fixture is learnable,
            # proving the pipeline can actually fit a pattern (not just run without crashing).
            if label == "payment-service":
                row["payment_failure_event_count"] += 10
            elif label == "inventory-service":
                row["inventory_failure_event_count"] += 10
            elif label == "order-service":
                row["order_available"] = 0.0
            elif label == "user-service":
                row["user_available"] = 0.0
            row["incident_type"] = "PAYMENT_FAILURE"
            row["affected_service"] = label
            row["downstream_service"] = "none"
            row["root_cause_service"] = label
            rows.append(row)
    return pd.DataFrame(rows, columns=FEATURE_COLUMNS + ["root_cause_service"])


def test_pipeline_fits_and_predict_proba_sums_to_one(fixture_frame):
    X = fixture_frame[FEATURE_COLUMNS]
    y = fixture_frame["root_cause_service"]
    pipeline = build_pipeline()
    pipeline.fit(X, y)
    probabilities = pipeline.predict_proba(X.iloc[[0]])[0]
    assert probabilities.sum() == pytest.approx(1.0, abs=1e-6)
    assert len(probabilities) == len(ROOT_CAUSE_CLASSES)


def test_pipeline_learns_the_fixture_pattern(fixture_frame):
    X = fixture_frame[FEATURE_COLUMNS]
    y = fixture_frame["root_cause_service"]
    pipeline = build_pipeline()
    pipeline.fit(X, y)
    predictions = pipeline.predict(X)
    accuracy = (predictions == y.values).mean()
    assert accuracy >= 0.9  # fixture has a strong, unambiguous per-class signal


def test_same_random_state_gives_identical_predictions(fixture_frame):
    X = fixture_frame[FEATURE_COLUMNS]
    y = fixture_frame["root_cause_service"]
    first = build_pipeline()
    first.fit(X, y)
    second = build_pipeline()
    second.fit(X, y)
    np.testing.assert_array_equal(first.predict_proba(X), second.predict_proba(X))
    assert first.named_steps["classifier"].random_state == RANDOM_STATE
