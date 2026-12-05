"""Profile-selected investigation storage; the backend owns SQL migrations."""
from __future__ import annotations

import os
import uuid
from threading import Lock
from typing import Protocol

import psycopg
from psycopg.types.json import Jsonb

from app.db import postgres_connection_settings
from app.investigation.schema import InvestigationResult


class InvestigationStoreProtocol(Protocol):
    def save(self, result: InvestigationResult) -> InvestigationResult: ...

    def find(self, investigation_id: str) -> InvestigationResult | None: ...


class InvestigationStore:
    def __init__(self):
        self._items: dict[str, InvestigationResult] = {}
        self._lock = Lock()

    def save(self, result: InvestigationResult) -> InvestigationResult:
        with self._lock:
            if result.investigation_id in self._items:
                raise ValueError('Investigation ID already exists')
            self._items[result.investigation_id] = result.model_copy(deep=True)
        return result

    def find(self, investigation_id: str) -> InvestigationResult | None:
        with self._lock:
            result = self._items.get(investigation_id)
            return result.model_copy(deep=True) if result is not None else None


class PostgresInvestigationStore:
    def __init__(self, host: str, port: int, dbname: str, user: str, password: str):
        self._connection = {
            "host": host, "port": port, "dbname": dbname,
            "user": user, "password": password, "connect_timeout": 5,
        }

    def save(self, result: InvestigationResult) -> InvestigationResult:
        with psycopg.connect(**self._connection) as connection:
            connection.execute(
                """INSERT INTO incident_app.investigation_results
                   (investigation_id, incident_id, created_at, generated_by,
                    provider, model_name, result)
                   VALUES (%s, %s, %s, %s, %s, %s, %s)""",
                (uuid.UUID(result.investigation_id), uuid.UUID(result.incident_id),
                 result.created_at, result.generated_by.value, result.provider,
                 result.model_name, Jsonb(result.model_dump(mode="json"))),
            )
        return result

    def find(self, investigation_id: str) -> InvestigationResult | None:
        try:
            identifier = uuid.UUID(investigation_id)
        except ValueError:
            return None
        with psycopg.connect(**self._connection) as connection:
            row = connection.execute(
                "SELECT result FROM incident_app.investigation_results WHERE investigation_id = %s",
                (identifier,),
            ).fetchone()
        return InvestigationResult.model_validate(row[0]) if row else None


_store: InvestigationStoreProtocol | None = None


def get_investigation_store() -> InvestigationStoreProtocol:
    global _store
    if _store is None:
        mode = os.getenv("INVESTIGATION_STORE", "memory")
        if mode == "memory":
            _store = InvestigationStore()
        elif mode == "postgres":
            _store = PostgresInvestigationStore(**postgres_connection_settings())
        else:
            raise ValueError(f"Unsupported INVESTIGATION_STORE: {mode}")
    return _store
