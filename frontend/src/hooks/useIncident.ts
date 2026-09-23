import { getIncident } from '../api/incidents';
import { useAsync } from './useAsync';
import type { Incident } from '../types/incident';

/** Callers only render the component that uses this hook once an incident
 * is actually selected (see pages/Dashboard.tsx) - the "nothing selected
 * yet" empty state is handled there, not here, so this hook never has to
 * fetch with an empty ID. */
export function useIncident(incidentId: string) {
  return useAsync<Incident>(() => getIncident(incidentId), [incidentId]);
}
