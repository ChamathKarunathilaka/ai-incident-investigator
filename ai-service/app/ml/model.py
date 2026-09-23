"""Loads the trained root-cause pipeline artifact and serves predictions.

The artifact is produced by scripts/train_model.py and never trained at
request time (see docs/ml-root-cause.md). This module only loads it and
converts sklearn output into the API's response shape.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import joblib

from app.ml.schema import CATEGORICAL_COLUMNS, NUMERIC_COLUMN_NAMES, row_to_frame

MODELS_DIR = Path(__file__).resolve().parents[2] / "models"
MODEL_PATH = MODELS_DIR / "root_cause_model.joblib"
METADATA_PATH = MODELS_DIR / "model_metadata.json"


class ModelNotAvailableError(RuntimeError):
    """Raised when a prediction is requested but no trained artifact exists."""


@dataclass(frozen=True)
class Candidate:
    service: str
    probability: float


@dataclass(frozen=True)
class SupportingFeature:
    feature: str
    importance: float


@dataclass(frozen=True)
class PredictionResult:
    model_version: str
    root_cause: str
    confidence: float
    ranked_candidates: list[Candidate]
    supporting_features: list[SupportingFeature]


class RootCausePredictor:
    """Lazily loads the joblib pipeline once and reuses it for every request."""

    def __init__(self, model_path: Path = MODEL_PATH, metadata_path: Path = METADATA_PATH):
        self._model_path = model_path
        self._metadata_path = metadata_path
        self._pipeline = None
        self._metadata: dict | None = None

    def available(self) -> bool:
        return self._model_path.exists() and self._metadata_path.exists()

    def _load(self) -> None:
        if self._pipeline is not None:
            return
        if not self.available():
            raise ModelNotAvailableError(
                f"No trained model artifact at {self._model_path}. "
                "Run scripts/generate_dataset.py then scripts/train_model.py first."
            )
        self._pipeline = joblib.load(self._model_path)
        self._metadata = json.loads(self._metadata_path.read_text(encoding="utf-8"))

    def reload(self) -> None:
        """Forces the next call to re-read the artifact from disk."""
        self._pipeline = None
        self._metadata = None

    def global_feature_importances(self, top_n: int = 5) -> list[SupportingFeature]:
        self._load()
        classifier = self._pipeline.named_steps["classifier"]
        preprocessor = self._pipeline.named_steps["preprocess"]
        expanded_names = preprocessor.get_feature_names_out()
        importances = classifier.feature_importances_
        # Fold one-hot-encoded categorical columns back to their semantic
        # feature name (e.g. cat__incident_type_PAYMENT_FAILURE ->
        # incident_type) so importances read at the same level callers sent
        # features at, not as exploded encoding columns.
        semantic_totals: dict[str, float] = {}
        for expanded, weight in zip(expanded_names, importances):
            semantic = _fold_feature_name(expanded)
            semantic_totals[semantic] = semantic_totals.get(semantic, 0.0) + float(weight)
        ranked = sorted(semantic_totals.items(), key=lambda item: item[1], reverse=True)
        return [SupportingFeature(feature=name, importance=round(value, 4)) for name, value in ranked[:top_n]]

    def predict(self, incident_type: str, affected_service: str, downstream_service: str | None,
                features: dict) -> PredictionResult:
        self._load()
        row = {"incident_type": incident_type, "affected_service": affected_service,
               "downstream_service": downstream_service, **features}
        frame = row_to_frame(row)
        probabilities = self._pipeline.predict_proba(frame)[0]
        classes = self._pipeline.classes_
        ranked = sorted(zip(classes, probabilities), key=lambda item: item[1], reverse=True)
        candidates = [Candidate(service=str(service), probability=round(float(probability), 4))
                      for service, probability in ranked]
        top_service, top_probability = ranked[0]
        return PredictionResult(
            model_version=self._metadata.get("model_version", "unknown") if self._metadata else "unknown",
            root_cause=str(top_service),
            confidence=round(float(top_probability), 4),
            ranked_candidates=candidates,
            supporting_features=self.global_feature_importances(),
        )


def _fold_feature_name(expanded_name: str) -> str:
    # ColumnTransformer names one-hot columns "cat__<column>_<value>" and
    # passthrough numeric columns "num__<column>".
    body = expanded_name.split("__", 1)[1] if "__" in expanded_name else expanded_name
    for column in CATEGORICAL_COLUMNS:
        if body.startswith(column + "_"):
            return column
    if body in NUMERIC_COLUMN_NAMES:
        return body
    return body


_predictor: RootCausePredictor | None = None


def get_predictor() -> RootCausePredictor:
    global _predictor
    if _predictor is None:
        _predictor = RootCausePredictor()
    return _predictor
