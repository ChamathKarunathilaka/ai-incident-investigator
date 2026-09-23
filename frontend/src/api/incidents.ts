import { BACKEND_URL } from './config';
import { getJson } from './http';
import type { Incident, IncidentEvidence } from '../types/incident';

export function getIncidents(): Promise<Incident[]> {
  return getJson(`${BACKEND_URL}/api/incidents`);
}

export function getActiveIncidents(): Promise<Incident[]> {
  return getJson(`${BACKEND_URL}/api/incidents/active`);
}

export function getIncident(id: string): Promise<Incident> {
  return getJson(`${BACKEND_URL}/api/incidents/${encodeURIComponent(id)}`);
}

export function getIncidentEvidence(id: string): Promise<IncidentEvidence[]> {
  return getJson(`${BACKEND_URL}/api/incidents/${encodeURIComponent(id)}/evidence`);
}
