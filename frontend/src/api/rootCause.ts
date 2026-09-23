import { AI_SERVICE_URL } from './config';
import { getJson } from './http';
import type { RootCausePrediction } from '../types/rootCause';

/** Step 8 convenience endpoint (GET /api/ml/root-cause/for-incident/{id}):
 * a real, telemetry-backed Step 6 prediction for one incident, without
 * running a full Step 7 LLM investigation. Returns null (treated as "no
 * model trained yet") on HTTP 503 so callers can show a clear empty state
 * instead of an error banner for that specific, expected condition. */
export async function getRootCauseForIncident(incidentId: string): Promise<RootCausePrediction | null> {
  try {
    return await getJson<RootCausePrediction>(
      `${AI_SERVICE_URL}/api/ml/root-cause/for-incident/${encodeURIComponent(incidentId)}`,
    );
  } catch (error) {
    const status = (error as { status?: number | null }).status;
    if (status === 503) return null;
    throw error;
  }
}
