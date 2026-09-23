import { getRootCauseForIncident } from '../api/rootCause';
import { useAsync } from './useAsync';
import type { RootCausePrediction } from '../types/rootCause';

/** data is `null` (status "success") when the Step 6 model isn't trained
 * yet - a real, expected condition distinct from a request failure. */
export function useRootCause(incidentId: string) {
  return useAsync<RootCausePrediction | null>(() => getRootCauseForIncident(incidentId), [incidentId]);
}
