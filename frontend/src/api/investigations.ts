import { AI_SERVICE_URL } from './config';
import { getJson, postJson } from './http';
import type { InvestigationResult } from '../types/investigation';

export function createInvestigation(incidentId: string): Promise<InvestigationResult> {
  return postJson(`${AI_SERVICE_URL}/api/investigations`, { incident_id: incidentId });
}

export function getInvestigation(id: string): Promise<InvestigationResult> {
  return getJson(`${AI_SERVICE_URL}/api/investigations/${encodeURIComponent(id)}`);
}
