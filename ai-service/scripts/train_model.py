"""Step 6 training script.

Trains the root-cause classifier from ai-service/data/root_cause_dataset.csv
(produced by scripts/generate_dataset.py), evaluates it on a held-out
stratified split, then refits an identical pipeline on the full dataset and
saves that as the deployed artifact. This is never done at API request time
(see app/ml/model.py).

Usage (from ai-service/, with the venv active):
    python scripts/train_model.py
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import joblib
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import classification_report, confusion_matrix
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.ml.schema import CATEGORICAL_COLUMNS, FEATURE_COLUMNS, NUMERIC_COLUMN_NAMES, TARGET_COLUMN  # noqa: E402

RANDOM_STATE = 42
TEST_SIZE = 0.25
MODEL_VERSION = "rf-baseline-1.0.0"

DATA_PATH = Path(__file__).resolve().parents[1] / "data" / "root_cause_dataset.csv"
MODELS_DIR = Path(__file__).resolve().parents[1] / "models"


def build_pipeline() -> Pipeline:
    preprocess = ColumnTransformer(
        transformers=[
            ("cat", OneHotEncoder(handle_unknown="ignore"), CATEGORICAL_COLUMNS),
            ("num", "passthrough", NUMERIC_COLUMN_NAMES),
        ],
        verbose_feature_names_out=True,
    )
    classifier = RandomForestClassifier(
        n_estimators=200,
        max_depth=8,
        class_weight="balanced",
        random_state=RANDOM_STATE,
    )
    return Pipeline(steps=[("preprocess", preprocess), ("classifier", classifier)])


def main() -> None:
    if not DATA_PATH.exists():
        raise SystemExit(f"No dataset at {DATA_PATH}. Run scripts/generate_dataset.py first.")
    frame = pd.read_csv(DATA_PATH)
    missing = set(FEATURE_COLUMNS + [TARGET_COLUMN]) - set(frame.columns)
    if missing:
        raise SystemExit(f"Dataset is missing expected columns: {sorted(missing)}")

    X = frame[FEATURE_COLUMNS]
    y = frame[TARGET_COLUMN]
    print(f"Loaded {len(frame)} rows. Class counts:\n{y.value_counts().to_string()}\n")

    class_counts = y.value_counts()
    can_stratify = (class_counts >= 2).all()
    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=TEST_SIZE, random_state=RANDOM_STATE,
        stratify=y if can_stratify else None,
    )
    print(f"Train/test split: {len(X_train)} train, {len(X_test)} test "
          f"(stratified={can_stratify}, random_state={RANDOM_STATE})\n")

    evaluation_pipeline = build_pipeline()
    evaluation_pipeline.fit(X_train, y_train)
    predictions = evaluation_pipeline.predict(X_test)

    report = classification_report(y_test, predictions, output_dict=True, zero_division=0)
    print(classification_report(y_test, predictions, zero_division=0))
    labels = sorted(y.unique())
    matrix = confusion_matrix(y_test, predictions, labels=labels)
    print("Confusion matrix (rows=actual, columns=predicted):")
    print("labels:", labels)
    print(matrix)

    print("\nRefitting the final pipeline on the full dataset for deployment...")
    final_pipeline = build_pipeline()
    final_pipeline.fit(X, y)

    MODELS_DIR.mkdir(exist_ok=True)
    model_path = MODELS_DIR / "root_cause_model.joblib"
    joblib.dump(final_pipeline, model_path)

    metadata = {
        "model_version": MODEL_VERSION,
        "algorithm": "RandomForestClassifier",
        "hyperparameters": {"n_estimators": 200, "max_depth": 8, "class_weight": "balanced",
                             "random_state": RANDOM_STATE},
        "feature_columns": FEATURE_COLUMNS,
        "categorical_columns": CATEGORICAL_COLUMNS,
        "numeric_columns": NUMERIC_COLUMN_NAMES,
        "classes": labels,
        "dataset_path": str(DATA_PATH.relative_to(DATA_PATH.parents[2])),
        "dataset_size": len(frame),
        "class_counts": class_counts.to_dict(),
        "train_size": len(X_train),
        "test_size": len(X_test),
        "stratified_split": bool(can_stratify),
        "test_size_fraction": TEST_SIZE,
        "held_out_evaluation": {
            "accuracy": report["accuracy"],
            "macro_avg": report["macro avg"],
            "weighted_avg": report["weighted avg"],
            "per_class": {label: report[label] for label in labels if label in report},
            "confusion_matrix": matrix.tolist(),
            "confusion_matrix_labels": labels,
        },
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "note": "held_out_evaluation is measured on the train/test split above; the "
                "saved artifact is then refit on 100% of the dataset with the same "
                "pipeline/hyperparameters/seed for deployment, per standard practice "
                "for small baseline datasets (see docs/ml-root-cause.md).",
    }
    metadata_path = MODELS_DIR / "model_metadata.json"
    metadata_path.write_text(json.dumps(metadata, indent=2), encoding="utf-8")

    print(f"\nSaved model artifact: {model_path}")
    print(f"Saved metadata: {metadata_path}")
    print(f"Held-out accuracy: {report['accuracy']:.3f}, macro F1: {report['macro avg']['f1-score']:.3f}")


if __name__ == "__main__":
    main()
