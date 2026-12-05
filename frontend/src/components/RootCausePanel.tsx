import { ProbabilityBar } from './ProbabilityBar';
import { LoadingState } from './LoadingState';
import { ErrorState } from './ErrorState';
import { EmptyState } from './EmptyState';
import { useRootCause } from '../hooks/useRootCause';

/** Step 6's own ranked prediction, computed from real live telemetry (see
 * ai-service's GET /api/ml/root-cause/for-incident/{id}) - independent of
 * whether the user has run a full Step 7 AI investigation yet. */
export function RootCausePanel({ incidentId }: { incidentId: string }) {
  const { data, status, error, refresh } = useRootCause(incidentId);

  if (status === 'loading') return <LoadingState label="Loading root-cause prediction..." />;
  if (status === 'error') {
    return <ErrorState message={`AI investigation service unavailable. ${error ?? ''}`} onRetry={refresh} />;
  }
  if (!data) {
    return <EmptyState message="No trained root-cause model is available yet." />;
  }

  const ranked = [...data.ranked_candidates].sort((a, b) => b.probability - a.probability);
  const top = ranked[0];
  if (!top) return <EmptyState message="No root-cause candidates are available for this incident." />;

  return (
    <div className="root-cause-panel">
      <div className="root-cause-summary">
        <span className="root-cause-label">Likely root cause</span>
        <span className="root-cause-service">{top.service}</span>
        <span className="root-cause-confidence">{(top.probability * 100).toFixed(1)}% confidence</span>
      </div>
      <div className="probability-list">
        {ranked.map((candidate) => (
          <ProbabilityBar
            key={candidate.service}
            label={candidate.service}
            probability={candidate.probability}
            highlight={candidate.service === top.service}
          />
        ))}
      </div>
      <p className="disclaimer">{data.disclaimer}</p>
      <p className="model-version">Model: {data.model_version}</p>
    </div>
  );
}
