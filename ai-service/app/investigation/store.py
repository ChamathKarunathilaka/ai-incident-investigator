"""In-memory investigation store.

Same trade-off as the Step 5 Java backend's InMemoryIncidentStore:
investigations are lost when the process restarts. No database is
introduced for Step 7. A persistent implementation could replace this
without changing InvestigationService, since it only calls save()/find().
"""
from __future__ import annotations

from app.investigation.schema import InvestigationResult


class InvestigationStore:
    def __init__(self):
        self._items: dict[str, InvestigationResult] = {}

    def save(self, result: InvestigationResult) -> InvestigationResult:
        self._items[result.investigation_id] = result
        return result

    def find(self, investigation_id: str) -> InvestigationResult | None:
        return self._items.get(investigation_id)


_store: InvestigationStore | None = None


def get_investigation_store() -> InvestigationStore:
    global _store
    if _store is None:
        _store = InvestigationStore()
    return _store
