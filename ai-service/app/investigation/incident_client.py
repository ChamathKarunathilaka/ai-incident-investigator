"""Tool: get_incident / get_incident_evidence.

A thin, controlled HTTP client to the Step 5 Java backend's read-only
incident API. This is the only way the investigation agent learns about an
incident - it never queries the backend's internal state directly, and the
LLM never calls this itself (see docs/ai-investigation.md's tool/evidence
layer section).
"""
from __future__ import annotations

import httpx
from urllib.parse import quote

from app.investigation.schema import IncidentDTO


class IncidentNotFoundError(Exception):
    def __init__(self, incident_id: str):
        super().__init__(f"Incident {incident_id} not found")
        self.incident_id = incident_id


class IncidentServiceUnavailableError(Exception):
    """The backend could not be reached or returned an unexpected response."""


class IncidentClient:
    def __init__(self, base_url: str, timeout_seconds: float):
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout_seconds

    def get_incident(self, incident_id: str) -> IncidentDTO:
        """Tool: get_incident. Also returns the incident's own evidence array
        (the backend's /api/incidents/{id} response already includes it), so
        a separate get_incident_evidence call is only needed when just the
        evidence list is wanted on its own."""
        url = f"{self._base_url}/api/incidents/{quote(incident_id, safe='')}"
        try:
            response = httpx.get(url, timeout=self._timeout)
        except httpx.HTTPError as error:
            raise IncidentServiceUnavailableError(f"Backend unreachable at {url}: {error}") from error
        if response.status_code == 404:
            raise IncidentNotFoundError(incident_id)
        if response.status_code != 200:
            raise IncidentServiceUnavailableError(
                f"Backend returned {response.status_code} for {url}: {response.text[:200]}"
            )
        try:
            return IncidentDTO.model_validate(response.json())
        except ValueError as error:
            raise IncidentServiceUnavailableError("Backend returned malformed incident data") from error

    def get_incident_evidence(self, incident_id: str) -> list:
        """Tool: get_incident_evidence."""
        return self.get_incident(incident_id).evidence

    def list_incidents(self) -> list[IncidentDTO]:
        """Read recorded evidence for correlation matching, not a live Kafka query."""
        try:
            response = httpx.get(f"{self._base_url}/api/incidents", timeout=self._timeout)
            response.raise_for_status()
            payload = response.json()
            if not isinstance(payload, list):
                raise ValueError("Expected incident list")
            return [IncidentDTO.model_validate(row) for row in payload]
        except (httpx.HTTPError, ValueError) as error:
            raise IncidentServiceUnavailableError("Related incident evidence unavailable") from error
