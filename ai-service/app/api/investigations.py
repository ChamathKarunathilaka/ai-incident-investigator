"""POST /api/investigations, GET /api/investigations/{id} - Step 7.

Takes a Step 5 incident_id, gathers evidence (incident record, live
Prometheus telemetry, the Step 6 ML prediction), asks the configured LLM
provider for a structured investigation, validates it, and falls back to a
deterministic evidence-only investigation on any failure. See
docs/ai-investigation.md.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from app.investigation.incident_client import IncidentNotFoundError, IncidentServiceUnavailableError
from app.investigation.schema import InvestigationRequest, InvestigationResult
from app.investigation.service import InvestigationService, get_investigation_service

router = APIRouter(prefix="/api/investigations", tags=["investigations"])


@router.post("", response_model=InvestigationResult)
def create_investigation(
    request: InvestigationRequest, service: InvestigationService = Depends(get_investigation_service)
) -> InvestigationResult:
    try:
        return service.investigate(request.incident_id)
    except IncidentNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except IncidentServiceUnavailableError as error:
        raise HTTPException(status_code=502, detail=str(error)) from error


@router.get("/{investigation_id}", response_model=InvestigationResult)
def get_investigation(
    investigation_id: str, service: InvestigationService = Depends(get_investigation_service)
) -> InvestigationResult:
    result = service.get(investigation_id)
    if result is None:
        raise HTTPException(status_code=404, detail="Investigation not found")
    return result
