import { getIncidents } from '../api/incidents';
import { useAsync } from './useAsync';
import type { Incident } from '../types/incident';

export type IncidentFilter = 'active' | 'resolved' | 'all';

/** Active/resolved filtering happens client-side against the "all incidents"
 * list (the backend has no separate "resolved only" endpoint - only
 * /api/incidents and /api/incidents/active), so switching filters never
 * needs a network round trip. */
export function useIncidents(filter: IncidentFilter) {
  const state = useAsync<Incident[]>(() => getIncidents(), []);
  const filtered = filterIncidents(state.data, filter);
  return { ...state, data: filtered };
}

function filterIncidents(incidents: Incident[] | undefined, filter: IncidentFilter): Incident[] | undefined {
  if (!incidents) return incidents;
  if (filter === 'all') return incidents;
  const wanted = filter === 'active' ? 'OPEN' : 'RESOLVED';
  return incidents.filter((incident) => incident.status === wanted);
}
