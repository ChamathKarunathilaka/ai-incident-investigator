"""Append-only snapshots for explicitly recorded incident predictions."""
from __future__ import annotations

import os
import uuid
from copy import deepcopy
from threading import Lock
from datetime import datetime
from typing import Protocol

import psycopg
from psycopg.types.json import Jsonb

from app.db import postgres_connection_settings


class PredictionStoreProtocol(Protocol):
    def save(self, record: dict) -> dict: ...

    def find(self, prediction_id: str) -> dict | None: ...


class InMemoryPredictionStore:
    def __init__(self):
        self._items: dict[str, dict] = {}
        self._lock = Lock()

    def save(self, record: dict) -> dict:
        with self._lock:
            if record["prediction_id"] in self._items:
                raise ValueError("Prediction ID already exists")
            self._items[record["prediction_id"]] = deepcopy(record)
        return record

    def find(self, prediction_id: str) -> dict | None:
        with self._lock:
            return deepcopy(self._items.get(prediction_id))


class PostgresPredictionStore:
    def __init__(self, **connection_settings):
        self._connection = {**connection_settings, "connect_timeout": 5}

    def save(self, record: dict) -> dict:
        with psycopg.connect(**self._connection) as database:
            database.execute(
                """INSERT INTO incident_app.prediction_snapshots
                   (prediction_id, incident_id, created_at, model_version, features, result)
                   VALUES (%s, %s, %s, %s, %s, %s)""",
                (uuid.UUID(record["prediction_id"]), uuid.UUID(record["incident_id"]),
                 datetime.fromisoformat(record["created_at"]), record["result"]["model_version"],
                 Jsonb(record["features"]), Jsonb(record["result"])),
            )
        return record

    def find(self, prediction_id: str) -> dict | None:
        try:
            identifier = uuid.UUID(prediction_id)
        except ValueError:
            return None
        with psycopg.connect(**self._connection) as database:
            row = database.execute(
                """SELECT prediction_id, incident_id, created_at, features, result
                   FROM incident_app.prediction_snapshots WHERE prediction_id = %s""",
                (identifier,),
            ).fetchone()
        if row is None:
            return None
        return {
            "prediction_id": str(row[0]), "incident_id": str(row[1]),
            "created_at": row[2], "features": row[3], "result": row[4],
        }


_store: PredictionStoreProtocol | None = None


def get_prediction_store() -> PredictionStoreProtocol:
    global _store
    if _store is None:
        mode = os.getenv("PREDICTION_STORE", os.getenv("INVESTIGATION_STORE", "memory"))
        if mode == "memory":
            _store = InMemoryPredictionStore()
        elif mode == "postgres":
            _store = PostgresPredictionStore(**postgres_connection_settings())
        else:
            raise ValueError(f"Unsupported PREDICTION_STORE: {mode}")
    return _store
