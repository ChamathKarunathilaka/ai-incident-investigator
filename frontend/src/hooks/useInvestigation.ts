import { useCallback, useState } from 'react';
import { createInvestigation } from '../api/investigations';
import { ApiError } from '../api/http';
import type { InvestigationResult } from '../types/investigation';

export type InvestigationRunStatus = 'idle' | 'loading' | 'success' | 'error';

/** Manually triggered (by the "Investigate Incident" button), unlike the
 * other hooks which fetch on mount - there is no "get investigations for
 * this incident" endpoint, only "create one" and "get by investigation
 * id", so state resets whenever the selected incident changes. */
export function useInvestigation(incidentId: string) {
  const [status, setStatus] = useState<InvestigationRunStatus>('idle');
  const [data, setData] = useState<InvestigationResult>();
  const [error, setError] = useState<string | null>(null);

  const run = useCallback(() => {
    setStatus('loading');
    setError(null);
    createInvestigation(incidentId).then(
      (result) => {
        setData(result);
        setStatus('success');
      },
      (err: unknown) => {
        setError(err instanceof ApiError ? err.message : 'Unexpected error.');
        setStatus('error');
      },
    );
  }, [incidentId]);

  return { status, data, error, run };
}
