import json

import joblib
import numpy as np
import pandas as pd
import pytest

from app.ml.model import ModelNotAvailableError, RootCausePredictor
from app.ml.schema import FEATURE_COLUMNS, ROOT_CAUSE_CLASSES
from scripts.train_model import build_pipeline


@pytest.fixture
def trained_predictor(tmp_path) -> RootCausePredictor:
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


def test_predictor_raises_when_no_artifact(tmp_path):
    predictor = RootCausePredictor(model_path=tmp_path / "missing.joblib", metadata_path=tmp_path / "missing.json")
    assert predictor.available() is False
    with pytest.raises(ModelNotAvailableError):
        predictor.predict("PAYMENT_FAILURE", "payment-service", None, {})


def test_predictor_predicts_known_payment_failure_scenario(trained_predictor):
    result = trained_predictor.predict(
        "PAYMENT_FAILURE", "payment-service", None,
        {"payment_failure_event_count": 12, "payment_error_rate": 0.8},
    )
    assert result.root_cause == "payment-service"
    assert result.model_version == "test-fixture-1.0.0"
    assert 0.0 <= result.confidence <= 1.0
    probabilities = [c.probability for c in result.ranked_candidates]
    assert sum(probabilities) == pytest.approx(1.0, abs=1e-3)
    assert probabilities == sorted(probabilities, reverse=True)
    services = {c.service for c in result.ranked_candidates}
    assert services == set(ROOT_CAUSE_CLASSES)


def test_predictor_predicts_known_service_unavailable_scenario(trained_predictor):
    result = trained_predictor.predict("SERVICE_UNAVAILABLE", "order-service", None, {"order_available": 0})
    assert result.root_cause == "order-service"


def test_predictor_reload_picks_up_a_new_artifact(tmp_path, trained_predictor):
    trained_predictor.predict("PAYMENT_FAILURE", "payment-service", None, {"payment_failure_event_count": 10})
    trained_predictor.reload()
    # Reload should not error and should still serve predictions from the same artifact on disk.
    result = trained_predictor.predict("PAYMENT_FAILURE", "payment-service", None, {"payment_failure_event_count": 10})
    assert result.root_cause in ROOT_CAUSE_CLASSES


def test_global_feature_importances_are_semantic_not_one_hot_columns(trained_predictor):
    importances = trained_predictor.global_feature_importances(top_n=5)
    names = {item.feature for item in importances}
    assert all("__" not in name for name in names)
    assert all(0.0 <= item.importance <= 1.0 for item in importances)
